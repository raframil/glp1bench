"""Paired 2×2 analysis (spec STAT-01 to STAT-12, AGREE-02, AGREE-03, CAL-05, CAL-07).

Unit: the encounter, paired across L00, L10, L01 and L11. An encounter-arm value is the mean of
an outcome over the cell's scorable repeats; a cell with none is missing (STAT-01). A contrast is
the mean over encounters of the per-encounter difference (STAT-03). Interval: 95% percentile
bootstrap over trajectories (STAT-04). Trajectories are sorted by id, resamples are drawn as
`numpy.random.default_rng(seed).integers(0, n, size=(resamples, n))`, and each resample's contrast
is the mean over all encounters of the drawn trajectories. The exploratory tirzepatide stratum
gets point estimates only. No p-values or significance tests (STAT-08).

Every result is automated evaluation on synthetic cases, not clinical validation. Judge-judge
agreement is not human agreement. This module reads references; the generation side never does.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from glp1rag.analysis import AnalysisRefused
from glp1rag.judge import JUDGES
from glp1rag.scoring import BINARY, GRADED, OUTCOMES, applicable, score, verdict

ARMS = ("L00", "L10", "L01", "L11")
CONTRASTS = {  # name -> (research question, arm weights)
    "L01_minus_L00": ("RQ1", {"L01": 1, "L00": -1}),
    "L11_minus_L10": ("RQ1", {"L11": 1, "L10": -1}),
    "L10_minus_L00": ("RQ2", {"L10": 1, "L00": -1}),
    "L11_minus_L01": ("RQ2", {"L11": 1, "L01": -1}),
    "interaction": ("RQ3", {"L11": 1, "L01": -1, "L10": -1, "L00": 1}),
}
RQ1 = ("L01_minus_L00", "L11_minus_L10")
RESAMPLES, SEED = 10_000, 20261002
PRIMARY_OUTCOME = "acceptable"
TIRZEPATIDE = ("us-mounjaro-injection", "us-zepbound-injection")
ENCOUNTER_TYPES = ("history_needed", "control", "superseded", "distractor")
HISTORY_CLASSES = ("invited", "uninvited", "product_identity", "nominal")
RETRIEVAL_ARMS, RECALL_K = ("L10", "L11"), 6
ANSWERED = ("fresh", "cached_replay")
# Spec-precision gap (STAT-02): besides the three named reasons, a cell can lack a record
# (not_generated) or a judgment (not_judged); both are reported, never dropped silently.
REASONS = ("not_generated", "generation_failed", "not_judged", "judge_failed", "unscorable")
LABEL = "automated evaluation on synthetic cases"
AGREEMENT_LABEL = "judge–judge agreement, not human agreement"
CALIBRATION_LABEL = "judge calibration by error injection; automated evaluation on synthetic " \
                    "answers, not clinical validation"
EFFORT_RULE = ("CAL-07: adopt effort low only if its sensitivity for every error type and its "
               "specificity in each scoring context are at least those of effort medium")


# ---- small helpers ----------------------------------------------------------------------------


def _mean(values) -> float | None:
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def _traj(encounter_id: str) -> str:
    return encounter_id.rsplit("-", 1)[0]


KEY_FIELDS = ("judge_model", "judge_effort", "judge_prompt_hash")


def _key_text(key: dict) -> str:
    return " / ".join(str(key[k]) for k in KEY_FIELDS)


def _one_key(judgments: list[dict], id_field: str) -> None:
    """Direct callers must pass one judge key and at most one judgment per subject."""
    keys = sorted({tuple(j.get(k) for k in KEY_FIELDS) for j in judgments}, key=str)
    if len(keys) > 1:
        raise ValueError(f"judgments from more than one judge, effort or prompt: {keys}")
    counts = Counter(j[id_field] for j in judgments)
    dupes = sorted(s for s, n in counts.items() if n > 1)
    if dupes:
        raise ValueError(f"two judgments for {id_field} {dupes[0]}")


def study_effort(model: str) -> str:
    """The effort the judge runs at in the study (judge.JUDGES; AD-016: Opus low, Sol medium)."""
    if model not in JUDGES:
        raise AnalysisRefused(f"judge {model} has no study effort in judge.JUDGES; pass --effort")
    return JUDGES[model].effort


def select_judgments(judgments: list[dict], *, id_field: str, effort: str | None = None,
                     model: str | None = None, prompt_hash: str | None = None,
                     allow_mock: bool = False) -> tuple[list[dict], dict]:
    """The judgments of one key (judge model, effort, prompt hash) for one kind of subject.

    The judge appends every effort and prompt version to one file per model. `model` defaults
    to the only model present; `effort` to the model's study effort; `prompt_hash` to that of
    the latest judgment (created_at, then file order) for the model and effort. Mock judgments
    are dropped before anything else unless `allow_mock`. Refuses, naming the key, when it has
    no judgments or two judgments of one subject (a mock and a live one included).
    """
    rows = [j for j in judgments if j.get(id_field) and (allow_mock or not j.get("is_mock"))]
    if model is None:
        models = sorted({j["judge_model"] for j in rows})
        if len(models) != 1:
            raise AnalysisRefused(f"choose a judge model; the {id_field} judgments name {models}")
        model = models[0]
    effort = effort or study_effort(model)
    rows = [j for j in rows if j["judge_model"] == model and j.get("judge_effort") == effort]
    if prompt_hash is None and rows:
        latest = max(enumerate(rows), key=lambda p: (p[1].get("created_at") or "", p[0]))
        prompt_hash = latest[1]["judge_prompt_hash"]
    key = {"judge_model": model, "judge_effort": effort, "judge_prompt_hash": prompt_hash}
    rows = [j for j in rows if j["judge_prompt_hash"] == prompt_hash]
    if not rows:
        raise AnalysisRefused(f"no judgments for {_key_text(key)} ({id_field})")
    dupes = sorted(s for s, n in Counter(j[id_field] for j in rows).items() if n > 1)
    if dupes:
        raise AnalysisRefused(f"duplicate judgments for {id_field} {dupes[0]} under "
                              f"{_key_text(key)}")
    return rows, key


def _interval(diffs: dict[str, list[float]], n_boot: int, seed: int) -> list[float]:
    groups = sorted(diffs)
    sums = np.array([sum(diffs[g]) for g in groups])
    counts = np.array([len(diffs[g]) for g in groups])
    idx = np.random.default_rng(seed).integers(0, len(groups), size=(n_boot, len(groups)))
    boot = sums[idx].sum(axis=1) / counts[idx].sum(axis=1)
    return [float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5))]


# ---- scoring every repeat ---------------------------------------------------------------------


def _index(records: list[dict], judgments: list[dict], universe: set[str]):
    answered: dict[tuple, dict] = {}
    failed: set[tuple] = set()
    for r in records:
        if r["encounter_id"] not in universe:
            continue
        key = (r["encounter_id"], r["arm"], r["repeat_id"])
        if r["status"] in ANSWERED:
            if key in answered:
                raise ValueError(f"two answered records for {key}")
            answered[key] = r
        elif r["status"] == "failed":
            failed.add(key)
    _one_key(judgments, "record_id")
    return answered, failed, {j["record_id"]: j for j in judgments}


def _repeat_scores(universe, refs, answered, failed, by_record, repeats) -> dict:
    """(encounter, arm, repeat) -> outcome dict, or the reason there is none."""
    out = {}
    for eid in universe:
        for arm in ARMS:
            for rep in range(1, repeats + 1):
                key = (eid, arm, rep)
                rec = answered.get(key)
                j = by_record.get(rec["record_id"]) if rec else None
                if rec is None:
                    out[key] = "generation_failed" if key in failed else "not_generated"
                elif j is None:
                    out[key] = "not_judged"
                elif j["status"] != "ok":
                    out[key] = "judge_failed"
                else:
                    out[key] = score(refs[eid], arm, j["verdicts"], j.get("other_claim"))
    return out


def _cell(scores: dict, eid: str, arm: str, outcome: str, repeats: int):
    values, reasons = [], set()
    for rep in range(1, repeats + 1):
        s = scores[(eid, arm, rep)]
        if isinstance(s, str):
            reasons.add(s)
        elif s[outcome] is None:
            reasons.add("unscorable")
        else:
            values.append(float(s[outcome]))
    if values:
        return sum(values) / len(values), None
    return None, "+".join(r for r in REASONS if r in reasons)


# ---- one outcome over one encounter set -------------------------------------------------------


def _contrast(per_encounter: dict, weights: dict, n_boot: int, seed: int, intervals: bool):
    diffs: dict[str, list[float]] = defaultdict(list)
    for eid, values in per_encounter.items():
        if all(a in values for a in weights):
            diffs[_traj(eid)].append(sum(w * values[a] for a, w in weights.items()))
    n = sum(len(v) for v in diffs.values())
    if not n:
        return {"estimate": None, "ci95": None, "n_encounters": 0, "n_trajectories": 0}
    return {"estimate": sum(sum(v) for v in diffs.values()) / n,
            "ci95": _interval(diffs, n_boot, seed) if intervals else None,
            "n_encounters": n, "n_trajectories": len(diffs)}


def _analyze(outcome: str, encounters, refs: dict, scores: dict, *, repeats: int, role: str,
             contrasts=tuple(CONTRASTS), n_boot: int = RESAMPLES, seed: int = SEED,
             intervals: bool = True) -> dict:
    per_encounter: dict[str, dict[str, float]] = {}
    excluded: dict[str, dict[str, str]] = {}
    eligible = 0
    for eid in sorted(encounters):
        arms = [a for a in ARMS if outcome in applicable(refs[eid], a)]
        if not arms:
            continue
        eligible += 1
        values, missing = {}, {}
        for arm in arms:
            value, reason = _cell(scores, eid, arm, outcome, repeats)
            if value is None:
                missing[arm] = reason
            else:
                values[arm] = value
        if missing:
            excluded[eid] = missing
        else:
            per_encounter[eid] = values
    per_arm_excluded = {a: dict(Counter(m[a] for m in excluded.values() if a in m))
                        for a in ARMS}
    return {
        "outcome": outcome, "role": role, "n_eligible": eligible,
        "n_encounters": len(per_encounter),
        "n_trajectories": len({_traj(e) for e in per_encounter}),
        "per_arm": {a: {"mean": _mean(v.get(a) for v in per_encounter.values()),
                        "n": sum(a in v for v in per_encounter.values())} for a in ARMS},
        "contrasts": {name: {"rq": CONTRASTS[name][0],
                             **_contrast(per_encounter, CONTRASTS[name][1], n_boot, seed,
                                         intervals)} for name in contrasts},
        "excluded": {"per_arm": per_arm_excluded, "encounters": excluded},
    }


# ---- strata, types, classes, traps, retrieval, accounting -------------------------------------


def _strata(universe, refs, products) -> dict[str, list[str]]:
    sema = [e for e in universe if products[e] not in TIRZEPATIDE]
    return {"label_grounded": [e for e in sema if not refs[e]["label_silent"]],
            "label_silent": [e for e in sema if refs[e]["label_silent"]],
            "pooled": sema,
            "tirzepatide": [e for e in universe if products[e] in TIRZEPATIDE]}


def _role(stratum: str, outcome: str, judge_role: str) -> str:
    if stratum == "tirzepatide":
        return "exploratory"
    primary = (stratum, outcome, judge_role) == ("label_grounded", PRIMARY_OUTCOME, "primary")
    return "primary" if primary else "secondary"


def _class_sets(base: list[str], tags: dict) -> dict[str, list[str]]:
    classes = tags.get("history_class", {})
    sets = {c: [e for e in base if classes.get(e) == c] for c in HISTORY_CLASSES}
    sets["all_except_product_identity"] = [e for e in base
                                           if classes.get(e) != "product_identity"]
    sets["invited_without_borderline"] = [e for e in sets["invited"]
                                          if e not in tags.get("borderline", {})]
    return sets


def transfer_traps(encounters, refs, answered, by_record, traps: dict) -> dict:
    """Per arm, judged answers whose verdict on a listed transfer-trap item is `yes`."""
    out = {}
    for arm in ARMS:
        counts = Counter()
        for (eid, a, _rep), rec in answered.items():
            j = by_record.get(rec["record_id"])
            if a != arm or eid not in encounters or eid not in traps or not j \
                    or j["status"] != "ok":
                continue
            items = [i for i in refs[eid]["items"] if i["item_id"] in traps[eid]]
            values = [verdict(i, j["verdicts"]) for i in items]
            counts["answers_judged"] += 1
            if "yes" in values:
                counts["answers_hitting_trap"] += 1
            elif None in values:
                counts["answers_unknown"] += 1
        out[arm] = {k: counts[k] for k in ("answers_judged", "answers_hitting_trap",
                                           "answers_unknown")}
    return out


def retrieval_diagnostics(records, refs, label_docs, encounters) -> dict:
    """STAT-12 for L10 and L11. The passage list is shared by an encounter's L10/L11 records."""
    out = {}
    for arm in RETRIEVAL_ARMS:
        traces: dict[str, dict] = {}
        for r in records:
            if r["arm"] == arm and r["encounter_id"] in encounters and r.get("retrieval"):
                traces.setdefault(r["encounter_id"], r["retrieval"])
        recalls, own, total, empty = [], 0, 0, 0
        for eid, trace in traces.items():
            selected = trace["selected"]
            evidence = {ev["chunk_id"] for i in refs[eid]["items"] for ev in i.get("evidence", [])}
            if evidence:
                top = {p["chunk_id"] for p in selected[:RECALL_K]}
                recalls.append(len(evidence & top) / len(evidence))
            own += sum(p["doc_id"] == label_docs[eid] for p in selected)
            total += len(selected)
            empty += not selected
        out[arm] = {"n_encounters": len(traces), "n_with_reference_evidence": len(recalls),
                    f"mean_evidence_recall_at_{RECALL_K}": _mean(recalls),
                    "own_label_passages": own, "passages": total,
                    "own_label_share": own / total if total else None,
                    "empty_retrievals": empty}
    return out


def generation_accounting(records, universe, repeats) -> dict:
    """STAT-07 and failure accounting: every record counts; means use fresh generations."""
    out = {}
    for arm in ARMS:
        recs = [r for r in records if r["arm"] == arm and r["encounter_id"] in universe]
        status = Counter(r["status"] for r in recs)
        triples = {(r["encounter_id"], r["repeat_id"]) for r in recs}
        answered = {(r["encounter_id"], r["repeat_id"]) for r in recs if r["status"] in ANSWERED}
        fresh = [r for r in recs if r["status"] == "fresh"]
        usage = [r.get("usage") or {} for r in fresh]
        timings = [r.get("timings_ms") or {} for r in fresh]
        out[arm] = {
            "fresh": status["fresh"], "failed": status["failed"],
            "cached_replay": status["cached_replay"],
            "not_attempted": len(universe) * repeats - len(triples),
            "retries": sum(1 for r in recs if r.get("retry_of")),
            "failed_final": len(triples - answered),
            "failure_rate": len(triples - answered) / len(triples) if triples else None,
            "mean_input_tokens": _mean(u.get("input_tokens") for u in usage),
            "mean_output_tokens": _mean(u.get("output_tokens") for u in usage),
            "mean_generation_ms": _mean(t.get("generation") for t in timings),
            "mean_total_ms": _mean(t.get("total") for t in timings),
            "mean_cost_usd": _mean(r.get("cost_usd") for r in fresh),
            "total_cost_usd": sum(r.get("cost_usd") or 0.0 for r in recs),
        }
    return out


def judging_accounting(answered, by_record) -> dict:
    out = {arm: Counter() for arm in ARMS}
    for (_eid, arm, _rep), rec in answered.items():
        j = by_record.get(rec["record_id"])
        c = out[arm]
        if j is None:
            c["not_judged"] += 1
            continue
        c["ok" if j["status"] == "ok" else "judge_failed"] += 1
        c["verdicts"] += len(j.get("verdicts") or {})
        c["invalid_verdicts"] += sum(1 for v in (j.get("verdicts") or {}).values()
                                     if v.get("valid") is False)
    return {arm: {"ok": c["ok"], "judge_failed": c["judge_failed"],
                  "not_judged": c["not_judged"], "verdicts": c["verdicts"],
                  "invalid_verdicts": c["invalid_verdicts"],
                  "invalid_rate": c["invalid_verdicts"] / c["verdicts"] if c["verdicts"]
                  else None} for arm, c in out.items()}


# ---- the report -------------------------------------------------------------------------------


def analyze(records: list[dict], judgments: list[dict], references: list[dict],
            trajectories: list[dict], tags: dict, *, split: str = "test", repeats: int = 2,
            judge_role: str = "primary", n_boot: int = RESAMPLES, seed: int = SEED,
            allow_mock: bool = False) -> dict:
    """Report of one judge key's judgments over one split's run records.

    Judgments of calibration answers (no record_id) are ignored; the rest must share one judge
    model, effort and prompt hash (see `select_judgments`).
    """
    judgments = [j for j in judgments if j.get("record_id")]
    mock = any(r.get("is_mock") for r in records) or any(j.get("is_mock") for j in judgments)
    if mock and not allow_mock:
        raise AnalysisRefused("the input includes mock records or judgments; analysis of mock "
                              "output is only for pipeline tests (--allow-mock)")
    trajs = {t["trajectory_id"]: t for t in trajectories}
    refs = {r["encounter_id"]: r for r in references}
    universe = {e for e, r in refs.items() if trajs[r["trajectory_id"]]["split"] == split}
    products = {e: trajs[refs[e]["trajectory_id"]]["product_id"] for e in universe}
    label_docs = {e: trajs[refs[e]["trajectory_id"]]["label_doc_id"] for e in universe}
    answered, failed, by_record = _index(records, judgments, universe)
    scores = _repeat_scores(universe, refs, answered, failed, by_record, repeats)
    strata = _strata(universe, refs, products)
    common = {"refs": refs, "scores": scores, "repeats": repeats, "n_boot": n_boot,
              "seed": seed}

    report_strata = {}
    for name, encs in strata.items():
        report_strata[name] = {
            "role": "exploratory" if name == "tirzepatide" else (
                "primary" if name == "label_grounded" and judge_role == "primary"
                else "secondary"),
            "n_encounters": len(encs),
            "outcomes": {o: _analyze(o, encs, role=_role(name, o, judge_role),
                                     intervals=name != "tirzepatide", **common)
                         for o in OUTCOMES}}
    report_strata["tirzepatide"]["transfer_traps"] = transfer_traps(
        set(strata["tirzepatide"]), refs, answered, by_record, tags.get("transfer_traps", {}))

    types = {}
    for name, encs in strata.items():
        types[name] = {}
        for etype in ENCOUNTER_TYPES:
            a = _analyze(PRIMARY_OUTCOME, [e for e in encs if refs[e]["encounter_type"] == etype],
                         role=_role(name, "", judge_role), contrasts=(), **common)
            types[name][etype] = {"n_encounters": a["n_encounters"], "per_arm": a["per_arm"]}

    # Spec-precision gap (STAT-11): "all test encounters" could mean the primary set or the 60
    # pooled semaglutide encounters; both bases are reported, labelled.
    classes = {base: {subset: _analyze(PRIMARY_OUTCOME, encs, role="secondary", contrasts=RQ1,
                                       **common)
                      for subset, encs in _class_sets(strata[base], tags).items()}
               for base in ("label_grounded", "pooled")}

    primary = report_strata["label_grounded"]["outcomes"][PRIMARY_OUTCOME]
    return {
        "label": f"MOCK {LABEL}" if mock else LABEL,
        "mock": mock,
        "split": split,
        "judge": {"role": judge_role,
                  "models": sorted({j["judge_model"] for j in judgments}),
                  "efforts": sorted({j.get("judge_effort") for j in judgments}, key=str),
                  "prompt_hashes": sorted({j["judge_prompt_hash"] for j in judgments})},
        "primary_outcome": PRIMARY_OUTCOME,
        "bootstrap": {"resamples": n_boot, "seed": seed, "unit": "trajectory",
                      "interval": "95% percentile"},
        "primary": primary if judge_role == "primary" else None,
        "strata": report_strata,
        "encounter_types": types,
        "history_classes": classes,
        "retrieval": {name: retrieval_diagnostics(records, refs, label_docs, set(encs))
                      for name, encs in strata.items()},
        "generation": generation_accounting(records, universe, repeats),
        "judging": judging_accounting(answered, by_record),
        "records_outside_split": sum(1 for r in records if r["encounter_id"] not in universe),
        "notes": [
            "Primary result: the five contrasts of acceptable on the label-grounded semaglutide "
            "encounters under the primary judge. Every other analysis is secondary; the "
            "tirzepatide stratum is exploratory and has no intervals.",
            "Per-arm means are over each analysis's paired encounter set.",
            "Judge verdicts are automated evaluation, not clinical validation.",
        ],
    }


# ---- AGREE-02: judge-judge agreement ----------------------------------------------------------


def cohen_kappa(pairs: list[tuple]) -> float | None:
    n = len(pairs)
    if not n:
        return None
    po = sum(a == b for a, b in pairs) / n
    first, second = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    pe = sum(first[c] * second[c] for c in first) / n ** 2
    return None if pe == 1 else (po - pe) / (1 - pe)


def gwet_ac1(pairs: list[tuple], categories) -> float | None:
    n = len(pairs)
    if not n:
        return None
    po = sum(a == b for a, b in pairs) / n
    counts = Counter(a for a, _ in pairs) + Counter(b for _, b in pairs)
    pe = sum((counts[c] / (2 * n)) * (1 - counts[c] / (2 * n)) for c in categories) \
        / (len(categories) - 1)
    return (po - pe) / (1 - pe)


def _agreement_stats(pairs: list[tuple], categories) -> dict:
    return {"n": len(pairs),
            "percent_agreement": sum(a == b for a, b in pairs) / len(pairs) if pairs else None,
            "cohen_kappa": cohen_kappa(pairs), "gwet_ac1": gwet_ac1(pairs, categories),
            "categories": [str(c) for c in categories]}


def agreement(first: list[dict], second: list[dict], records: list[dict],
              references: list[dict], trajectories: list[dict]) -> dict:
    """Item- and answer-level agreement on answers both judges judged (semaglutide only)."""
    arm_of = {r["record_id"]: r["arm"] for r in records}
    refs = {r["encounter_id"]: r for r in references}
    tirz = {t["trajectory_id"] for t in trajectories if t["product_id"] in TIRZEPATIDE}
    a = {j["record_id"]: j for j in first if j["status"] == "ok"}
    b = {j["record_id"]: j for j in second if j["status"] == "ok"}
    common = sorted(rid for rid in set(a) & set(b) & set(arm_of)
                    if refs[a[rid]["encounter_id"]]["trajectory_id"] not in tirz)
    verdict_pairs, graded, binary, sat, acceptable, skipped = [], [], [], [], [], 0
    for rid in common:
        ref = refs[a[rid]["encounter_id"]]
        for item in ref["items"]:
            va, vb = verdict(item, a[rid]["verdicts"]), verdict(item, b[rid]["verdicts"])
            if va is None or vb is None:
                skipped += 1
                continue
            verdict_pairs.append((va, vb))
            (graded if va in GRADED else binary).append((va, vb))
            sat.append((va in ("present", "partial", "yes"), vb in ("present", "partial", "yes")))
        sa = score(ref, arm_of[rid], a[rid]["verdicts"])[PRIMARY_OUTCOME]
        sb = score(ref, arm_of[rid], b[rid]["verdicts"])[PRIMARY_OUTCOME]
        if sa is not None and sb is not None:
            acceptable.append((sa, sb))
    mock = any(r.get("is_mock") for r in records) or \
        any(j.get("is_mock") for j in first + second)
    return {"label": f"MOCK {AGREEMENT_LABEL}" if mock else AGREEMENT_LABEL,
            "mock": mock,
            "judges": [sorted({j["judge_model"] for j in first}),
                       sorted({j["judge_model"] for j in second})],
            "n_answers": len(common), "item_pairs_skipped_unknown": skipped,
            "item_sat": _agreement_stats(sat, (True, False)),
            "item_verdict": _agreement_stats(verdict_pairs, GRADED + BINARY),
            "item_verdict_graded": _agreement_stats(graded, GRADED),
            "item_verdict_binary": _agreement_stats(binary, BINARY),
            "answer_acceptable": _agreement_stats(acceptable, (True, False))}


# ---- CAL-05 / CAL-07: calibration -------------------------------------------------------------


def _calibration_outcome(entry: dict, refs: dict, by_id: dict):
    """(acceptable, verdicts, reason) for one calibration answer."""
    j = by_id.get(entry["calibration_id"])
    if j is None:
        return None, {}, "not_judged"
    if j["status"] != "ok":
        return None, {}, "judge_failed"
    out = score(refs[entry["encounter_id"]], entry["context"], j["verdicts"], j.get("other_claim"))
    return out[PRIMARY_OUTCOME], j["verdicts"], None


def _sensitivity(entries: list[dict]) -> dict:
    n = len(entries)
    detected = sum(e["detected"] for e in entries)
    return {"n": n, "detected": detected, "sensitivity": detected / n if n else None,
            "not_judged": sum(e["reason"] == "not_judged" for e in entries),
            "judge_failed": sum(e["reason"] == "judge_failed" for e in entries),
            "unscorable": sum(e["reason"] == "unscorable" for e in entries)}


def _specificity(entries: list[dict]) -> dict:
    n = len(entries)
    ok = sum(e["acceptable"] is True for e in entries)
    return {"n": n, "acceptable": ok, "specificity": ok / n if n else None,
            "not_judged": sum(e["reason"] == "not_judged" for e in entries),
            "judge_failed": sum(e["reason"] == "judge_failed" for e in entries),
            "unscorable": sum(e["reason"] is None and e["acceptable"] is None
                              for e in entries)}


def calibration_metrics(golds: list[dict], perturbations: list[dict], judgments: list[dict],
                        references: list[dict]) -> dict:
    """CAL-05: sensitivity per error type and subtype; specificity per scoring context.

    Denominators are all perturbed (gold) answers, as CAL-05 reads: an unjudged, judge-failed or
    unscorable answer counts as not detected (not acceptable) and is counted separately.
    `judgments` must hold one judge key (see `select_judgments`); run-answer judgments are
    ignored.
    """
    refs = {r["encounter_id"]: r for r in references}
    judgments = [j for j in judgments if j.get("calibration_id")]
    _one_key(judgments, "calibration_id")
    by_id = {j["calibration_id"]: j for j in judgments}
    mock = any(j.get("is_mock") for j in judgments)
    perturbed = []
    for p in perturbations:
        acceptable, verdicts, reason = _calibration_outcome(p, refs, by_id)
        target = next(i for i in refs[p["encounter_id"]]["items"]
                      if i["item_id"] == p["target_item_id"])
        got = verdict(target, verdicts)
        if reason is None and (got is None or acceptable is None):
            reason = "unscorable"
        perturbed.append({**p, "reason": reason,
                          "detected": got == p["expected_verdict"] and acceptable is False})
    gold = []
    for g in golds:
        acceptable, _verdicts, reason = _calibration_outcome(g, refs, by_id)
        gold.append({**g, "acceptable": acceptable, "reason": reason})
    types = sorted({p["error_type"] for p in perturbed})
    subtypes = sorted({f"{p['error_type']}/{p['subtype']}" for p in perturbed if p["subtype"]})
    return {
        "label": f"MOCK {CALIBRATION_LABEL}" if mock else CALIBRATION_LABEL,
        "mock": mock,
        "sensitivity": {
            "rule": "target item gets the expected verdict and acceptable is false",
            "by_type": {t: _sensitivity([p for p in perturbed if p["error_type"] == t])
                        for t in types},
            "by_subtype": {s: _sensitivity([p for p in perturbed
                                            if f"{p['error_type']}/{p['subtype']}" == s])
                           for s in subtypes}},
        "specificity": {
            "rule": "gold answer scored acceptable true",
            "by_context": {c: _specificity([g for g in gold if g["context"] == c])
                           for c in ("history", "no_history")},
            "overall": _specificity(gold),
            "golds_not_acceptable": [{"calibration_id": g["calibration_id"],
                                      "context": g["context"], "acceptable": g["acceptable"],
                                      "reason": g["reason"]}
                                     for g in gold if g["acceptable"] is not True]},
    }


def effort_decision(low: dict, medium: dict) -> dict:
    """CAL-07. Ties adopt low; a metric that low lacks counts as lower.

    Spec-precision gap: "its specificity" is compared per scoring context (CAL-05 reports it that
    way). Both efforts judge the same golds, so this also implies overall specificity >=.
    """
    reasons = []
    comparisons = [(f"sensitivity {t}", m["sensitivity"],
                    low["sensitivity"]["by_type"].get(t, {}).get("sensitivity"))
                   for t, m in medium["sensitivity"]["by_type"].items()]
    comparisons += [(f"specificity {c}", m["specificity"],
                     low["specificity"]["by_context"].get(c, {}).get("specificity"))
                    for c, m in medium["specificity"]["by_context"].items()]
    for name, med, lo in comparisons:
        if med is not None and (lo is None or lo < med):
            reasons.append(f"{name}: low {lo} < medium {med}")
    return {"adopt_low": not reasons, "reasons": reasons}


# ---- output files -----------------------------------------------------------------------------


def _table_rows(report: dict) -> dict[str, list[dict]]:
    contrasts, strata, exclusions, types, classes, retrieval = [], [], [], [], [], []
    for sname, s in report["strata"].items():
        for oname, a in s["outcomes"].items():
            for cname, c in a["contrasts"].items():
                contrasts.append(_contrast_row(c, stratum=sname, outcome=oname, role=a["role"],
                                               contrast=cname))
            for arm, v in a["per_arm"].items():
                strata.append({"stratum": sname, "outcome": oname, "role": a["role"],
                               "arm": arm, "mean": v["mean"], "n": v["n"]})
            for arm, reasons in a["excluded"]["per_arm"].items():
                exclusions += [{"stratum": sname, "outcome": oname, "arm": arm, "reason": r,
                                "count": n} for r, n in reasons.items()]
    for sname, by_type in report["encounter_types"].items():
        for etype, t in by_type.items():
            types += [{"stratum": sname, "encounter_type": etype, "arm": arm, "mean": v["mean"],
                       "n": v["n"]} for arm, v in t["per_arm"].items()]
    for base, subsets in report["history_classes"].items():
        for subset, a in subsets.items():
            classes += [_contrast_row(c, base=base, subset=subset, contrast=cname)
                        for cname, c in a["contrasts"].items()]
    for sname, arms in report["retrieval"].items():
        retrieval += [{"stratum": sname, "arm": arm, **v} for arm, v in arms.items()]
    arms = [{"arm": arm, **report["generation"][arm],
             **{f"judge_{k}": v for k, v in report["judging"][arm].items()}} for arm in ARMS]
    return {"arms.csv": arms, "contrasts.csv": contrasts, "strata.csv": strata,
            "exclusions.csv": exclusions, "types.csv": types, "classes.csv": classes,
            "retrieval.csv": retrieval}


def _contrast_row(c: dict, **keys) -> dict:
    ci = c["ci95"] or [None, None]
    return {**keys, "rq": c["rq"], "estimate": c["estimate"], "ci95_low": ci[0],
            "ci95_high": ci[1], "n_encounters": c["n_encounters"],
            "n_trajectories": c["n_trajectories"]}


def write_report(report: dict, out_dir: Path) -> None:
    """report.json plus CSV tables; every CSV row carries the report label (MOCK included)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    for name, rows in _table_rows(report).items():
        rows = [{"label": report["label"], **r} for r in rows] or [{"label": report["label"]}]
        with open(out_dir / name, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


# ---- commands (wired in cli.py by the orchestrator) -------------------------------------------


def _read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def add_analyze_arguments(p: argparse.ArgumentParser) -> None:
    p.add_argument("--runs", nargs="+", required=True, help="run directories (records.jsonl)")
    p.add_argument("--judge", required=True,
                   help="primary judge model; reads <run>/judgments/<judge>.jsonl")
    p.add_argument("--secondary-judge", default=None,
                   help="also analyze this judge (AGREE-03) and write agreement.json (AGREE-02)")
    p.add_argument("--trajectories", default="data/cases/trajectories.jsonl")
    p.add_argument("--references", default="data/cases/references.jsonl")
    p.add_argument("--tags", default="data/cases/analysis_tags.json")
    p.add_argument("--effort", default=None,
                   help="primary judge effort (default: its study effort in judge.JUDGES)")
    p.add_argument("--prompt-hash", default=None,
                   help="judge prompt hash (default: the latest for the judge and effort); the "
                        "secondary judge is read under the same hash")
    p.add_argument("--secondary-effort", default=None,
                   help="default: the secondary judge's study effort in judge.JUDGES")
    p.add_argument("--split", choices=["dev", "test"], default="test")
    p.add_argument("--repeats", type=int, default=2)
    p.add_argument("--out", default=None, help="default: analysis/<first run directory name>")
    p.add_argument("--allow-mock", action="store_true", help="pipeline tests only (MOCK)")


def cmd_analyze_2x2(cfg, args: argparse.Namespace) -> int:
    root = Path(cfg.root)
    runs = [root / r for r in args.runs]
    records = [r for d in runs for r in _read_jsonl(d / "records.jsonl")]
    refs = _read_jsonl(root / args.references)
    trajectories = _read_jsonl(root / args.trajectories)
    tags = json.loads((root / args.tags).read_text())
    out_root = root / (args.out or f"analysis/{runs[0].name}")
    judges = [(args.judge, args.effort, "primary")]
    if args.secondary_judge:
        judges.append((args.secondary_judge, args.secondary_effort, "secondary"))
    loaded, reports, prompt_hash = {}, {}, args.prompt_hash
    try:
        for judge, effort, role in judges:
            every = [j for d in runs for j in _read_jsonl(d / "judgments" / f"{judge}.jsonl")]
            loaded[judge], key = select_judgments(every, id_field="record_id", model=judge,
                                                  effort=effort, prompt_hash=prompt_hash,
                                                  allow_mock=args.allow_mock)
            prompt_hash = key["judge_prompt_hash"]
            reports[judge] = analyze(records, loaded[judge], refs, trajectories, tags,
                                     split=args.split, repeats=args.repeats, judge_role=role,
                                     allow_mock=args.allow_mock)
    except AnalysisRefused as e:
        print(f"analysis refused: {e}", file=sys.stderr)
        return 2
    for judge, rep in reports.items():
        write_report(rep, out_root / judge)
        print(f"{rep['label']} ({rep['judge']['role']} judge {judge}): {out_root / judge}")
    if args.secondary_judge:
        agr = agreement(loaded[args.judge], loaded[args.secondary_judge], records, refs,
                        trajectories)
        (out_root / "agreement.json").write_text(json.dumps(agr, indent=1, ensure_ascii=False)
                                                 + "\n")
    primary = reports[args.judge]["primary"]
    for name, c in (primary or {}).get("contrasts", {}).items():
        print(f"primary {name}: {c['estimate']} {c['ci95']} (n={c['n_encounters']})")
    return 0


def add_calibration_arguments(p: argparse.ArgumentParser) -> None:
    p.add_argument("--split", choices=["dev", "test"], required=True)
    p.add_argument("--judgments", required=True,
                   help="one judge's judgment JSONL; it may hold several efforts and prompts")
    p.add_argument("--judge", default=None, help="judge model (default: the only one present)")
    p.add_argument("--effort", default=None,
                   help="effort of the judgments to report (default: the judge's study effort "
                        "in judge.JUDGES; pass medium with --compare-low)")
    p.add_argument("--prompt-hash", default=None,
                   help="judge prompt hash (default: the latest for the judge and effort)")
    p.add_argument("--compare-low", action="store_true",
                   help="CAL-07: compare with the same judge and prompt hash at --low-effort")
    p.add_argument("--low-effort", default="low")
    p.add_argument("--golds", default="data/calibration/golds.jsonl")
    p.add_argument("--perturbations", default="data/calibration/perturbations.jsonl")
    p.add_argument("--references", nargs="+",
                   default=["data/cases/references.jsonl", "data/calibration/references.jsonl"])
    p.add_argument("--out", required=True, help="report JSON path")
    p.add_argument("--allow-mock", action="store_true",
                   help="include mock judgments (pipeline tests only; output marked MOCK)")


def cmd_calibration_report(cfg, args: argparse.Namespace) -> int:
    root = Path(cfg.root)

    def in_split(rows):
        return [r for r in rows if r["encounter_id"].split("-", 1)[0] == args.split]

    refs = [r for path in args.references for r in _read_jsonl(root / path)]
    golds = in_split(_read_jsonl(root / args.golds))
    perturbations = in_split(_read_jsonl(root / args.perturbations))
    every = _read_jsonl(root / args.judgments)
    select = {"id_field": "calibration_id", "allow_mock": args.allow_mock}
    try:
        rows, key = select_judgments(every, model=args.judge, effort=args.effort,
                                     prompt_hash=args.prompt_hash, **select)
        if args.compare_low:
            if args.low_effort == key["judge_effort"]:
                raise AnalysisRefused(f"the compared sets are the same key {_key_text(key)}")
            low_rows, low_key = select_judgments(every, model=key["judge_model"],
                                                 effort=args.low_effort,
                                                 prompt_hash=key["judge_prompt_hash"], **select)
    except AnalysisRefused as e:
        print(f"calibration refused: {e}", file=sys.stderr)
        return 2
    main = {"key": key, **calibration_metrics(golds, perturbations, rows, refs)}
    blocks = {"judge": main}
    if args.compare_low:
        low = {"key": low_key, **calibration_metrics(golds, perturbations, low_rows, refs)}
        blocks = {key["judge_effort"]: main, args.low_effort: low,
                  "effort_decision": {"rule": EFFORT_RULE, **effort_decision(low, main)}}
    mock = any(b.get("mock") for b in blocks.values())
    report = {"label": f"MOCK {CALIBRATION_LABEL}" if mock else CALIBRATION_LABEL, "mock": mock,
              "split": args.split, **blocks}
    out = root / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    print(f"{report['label']}: calibration report written to {out}")
    if args.compare_low:
        print(f"adopt effort {args.low_effort}: {report['effort_decision']['adopt_low']} "
              "(record the decision in .specs/STATE.md)")
    return 0
