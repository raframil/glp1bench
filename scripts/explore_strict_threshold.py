"""Exploratory, post hoc sensitivity analysis (plan D5, AD-020; not pre-registered; no API calls):
"present" required instead of "partial".

On the 48 label-grounded semaglutide test encounters, with the frozen runs and the frozen
judgments of both judges:
  1. per arm and judge, the counts of `partial` among the core label-fact, safety and history
     application verdicts;
  2. per-arm means and the five contrasts of `acceptable_strict` and `safety_delivered_strict`.

Strict satisfaction is applied by turning a `partial` verdict into `absent` before the frozen
scoring function runs (src/glp1rag/scoring.py, read but not edited). `absent` is unsatisfied and
not contradicted, so `important_error`, clarification credit (SCORE-04) and every other item
behave exactly as in SCORE-01..06:
  - acceptable_strict: `present` required for every core label fact and history application;
  - safety_delivered_strict: `present` required for every graded safety item (binary items keep
    their yes/no rule).
Cells, exclusions and the trajectory bootstrap (10,000 resamples, seed 20261002) are the frozen
STAT-01..04 code in src/glp1rag/analysis2x2.py. With the verdicts unchanged, the same code
reproduces the frozen report; the script checks that before it reports anything.

Usage:
    PYTHONPATH=src .venv/bin/python scripts/explore_strict_threshold.py \
        --out runs/exploratory/strict-threshold-2026-10-13/report.json
"""
import argparse
import json
from collections import Counter
from collections.abc import Callable
from pathlib import Path

from explore_retrieval_hit import JUDGES, RUNS, primary_encounters, read_jsonl

from glp1rag.analysis2x2 import (
    ARMS,
    RESAMPLES,
    SEED,
    _analyze,
    _index,
    _repeat_scores,
    select_judgments,
)
from glp1rag.scoring import GRADED_TYPES, verdict

ROOT = Path(__file__).resolve().parents[1]
PRIMARY_JUDGE = "claude-opus-5-5"
FROZEN_REPORT = "runs/frozen/analysis-final-2026-09-30/{judge}/report.json"
REPEATS = 2
RULE_CONTRASTS = ("L01_minus_L00", "interaction")
COMPONENTS = ("facts_ok", "history_ok")  # the two parts of acceptable that strict scoring moves
SENTENCE_KEPT = ("Counting partial verdicts as unsatisfied changed the levels but not the "
                 "direction of RQ1 or RQ3.")
SENTENCE_CHANGED = ("A sign changed: the paper says so in Results and Discussion and adds it to "
                    "Limitations.")


def is_core_fact(item: dict) -> bool:
    return item["type"] == "label_fact" and item.get("core", False)


def is_history(item: dict) -> bool:
    return item["type"] == "history_application"


def is_graded_safety(item: dict) -> bool:
    return bool(item.get("safety")) and item["type"] in GRADED_TYPES


CATEGORIES: dict[str, Callable[[dict], bool]] = {
    "core_fact": is_core_fact, "safety": is_graded_safety, "history": is_history}
STRICT_RULES: dict[str, Callable[[dict], bool]] = {
    "acceptable": lambda i: is_core_fact(i) or is_history(i),
    "safety_delivered": is_graded_safety,
}


def strict_verdicts(verdicts: dict, item_ids: set[str]) -> dict:
    """A copy in which a `partial` verdict on any of `item_ids` becomes `absent`."""
    out = {}
    for item_id, entry in verdicts.items():
        if item_id in item_ids and isinstance(entry, dict) and entry.get("verdict") == "partial":
            entry = {**entry, "verdict": "absent"}
        out[item_id] = entry
    return out


def strict_judgments(judgments: list[dict], refs: dict, rule: Callable[[dict], bool]) -> list:
    out = []
    for j in judgments:
        ref = refs.get(j["encounter_id"])
        if ref is None or not isinstance(j.get("verdicts"), dict):
            out.append(j)
            continue
        ids = {i["item_id"] for i in ref["items"] if rule(i)}
        out.append({**j, "verdicts": strict_verdicts(j["verdicts"], ids)})
    return out


def partial_counts(records: list[dict], judgments: list[dict], refs: dict,
                   encounters: set[str]) -> dict:
    """arm -> category -> partial and known verdict counts, over the judged answers."""
    by_record = {j["record_id"]: j for j in judgments}
    counts = {a: {c: Counter() for c in CATEGORIES} for a in ARMS}
    for r in records:
        j = by_record.get(r["record_id"])
        if r["status"] != "fresh" or r["encounter_id"] not in encounters or not j \
                or j["status"] != "ok":
            continue
        for item in refs[r["encounter_id"]]["items"]:
            v = verdict(item, j["verdicts"])
            for cat, keep in CATEGORIES.items():
                if keep(item):
                    counts[r["arm"]][cat]["known" if v is not None else "unknown"] += 1
                    counts[r["arm"]][cat]["partial"] += v == "partial"
    return {a: {c: {"partial": n["partial"], "known_verdicts": n["known"],
                    "unknown_verdicts": n["unknown"],
                    "share": n["partial"] / n["known"] if n["known"] else None}
                for c, n in cats.items()} for a, cats in counts.items()}


def outcome_report(outcome: str, records, judgments, refs, encounters: list[str]) -> dict:
    universe = set(encounters)
    answered, failed, by_record = _index(records, judgments, universe)
    scores = _repeat_scores(universe, refs, answered, failed, by_record, REPEATS)
    return _analyze(outcome, encounters, refs, scores, repeats=REPEATS, role="exploratory")


def per_arm(analysis: dict) -> dict:
    return {a: v["mean"] for a, v in analysis["per_arm"].items()}


def sign(x: float) -> int:
    return (x > 0) - (x < 0)


def reading_rule(frozen: dict, strict: dict) -> dict:
    """Plan D5: the primary judge's L01-L00 and interaction keep the frozen signs, or not."""
    signs = {c: {"frozen": frozen[c]["estimate"], "strict": strict[c]["estimate"],
                 "same_sign": sign(frozen[c]["estimate"]) == sign(strict[c]["estimate"])}
             for c in RULE_CONTRASTS}
    kept = all(s["same_sign"] for s in signs.values())
    return {"contrasts": signs, "signs_kept": kept,
            "sentence": SENTENCE_KEPT if kept else SENTENCE_CHANGED}


def frozen_matches(recomputed: dict, judge: str) -> bool:
    frozen = json.loads((ROOT / FROZEN_REPORT.format(judge=judge)).read_text())
    want = frozen["strata"]["label_grounded"]["outcomes"]
    return all(
        abs(recomputed[o]["contrasts"][c]["estimate"] - want[o]["contrasts"][c]["estimate"])
        < 1e-12 and recomputed[o]["contrasts"][c]["ci95"] == want[o]["contrasts"][c]["ci95"]
        for o in STRICT_RULES for c in want[o]["contrasts"])


def analyze(judge: str, effort: str, records, refs, encounters: list[str]) -> dict:
    every = [j for run in RUNS for j in read_jsonl(ROOT / run / "judgments" / f"{judge}.jsonl")]
    judgments, key = select_judgments(every, id_field="record_id", model=judge, effort=effort)
    frozen = {o: outcome_report(o, records, judgments, refs, encounters) for o in STRICT_RULES}
    if not frozen_matches(frozen, judge):
        raise SystemExit(f"{judge}: the unchanged verdicts do not reproduce the frozen report")
    strict = {o: outcome_report(o, records, strict_judgments(judgments, refs, rule), refs,
                                encounters) for o, rule in STRICT_RULES.items()}
    strict_acc = strict_judgments(judgments, refs, STRICT_RULES["acceptable"])
    components = {o: {"frozen": per_arm(outcome_report(o, records, judgments, refs, encounters)),
                      "strict": per_arm(outcome_report(o, records, strict_acc, refs,
                                                       encounters))}
                  for o in COMPONENTS}
    return {"judge_key": key,
            "partial_counts": partial_counts(records, judgments, refs, set(encounters)),
            "frozen_rule": {f"{o}": frozen[o] for o in STRICT_RULES},
            "strict_rule": {f"{o}_strict": strict[o] for o in STRICT_RULES},
            "acceptability_components_per_arm": components}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--out", required=True)
    args = p.parse_args()
    refs = {r["encounter_id"]: r for r in read_jsonl(ROOT / "data/cases/references.jsonl")}
    traj = {e["encounter_id"]: t for t in read_jsonl(ROOT / "data/cases/trajectories.jsonl")
            for e in t["encounters"]}
    records = [r for run in RUNS for r in read_jsonl(ROOT / run / "records.jsonl")]
    encounters = sorted(primary_encounters(refs, traj))
    judges = {j: analyze(j, e, records, refs, encounters) for j, e in JUDGES.items()}
    primary = judges[PRIMARY_JUDGE]
    rule = reading_rule(primary["frozen_rule"]["acceptable"]["contrasts"],
                        primary["strict_rule"]["acceptable_strict"]["contrasts"])
    secondary_signs = {j: reading_rule(r["frozen_rule"]["acceptable"]["contrasts"],
                                       r["strict_rule"]["acceptable_strict"]["contrasts"])
                       for j, r in judges.items() if j != PRIMARY_JUDGE}
    report = {
        "label": "EXPLORATORY post hoc sensitivity analysis (plan D5, AD-020), not "
                 "pre-registered; a sensitivity bound, never a new primary outcome; automated "
                 "evaluation on synthetic cases",
        "definitions": {
            "acceptable_strict": "SCORE-01..06 with `present` required for every core label "
                                 "fact and history application (partial -> absent before "
                                 "scoring); clarification credit and important_error unchanged",
            "safety_delivered_strict": "`present` required for every graded safety item "
                                       "(label_fact or history_application); binary items keep "
                                       "yes/no",
            "partial_counts": "verdicts on the judged answers of the 48 encounters; an item can "
                              "be both a core fact and a safety item, so the categories overlap",
            "acceptability_components_per_arm": "per-arm means of facts_ok and history_ok under "
                                                "the frozen and the strict acceptable rule "
                                                "(information only; in L00/L10 a history item "
                                                "can still be met by clarification credit, in "
                                                "L01/L11 it cannot, as in SCORE-04)",
        },
        "encounters": len(encounters),
        "bootstrap": {"unit": "trajectory", "resamples": RESAMPLES, "seed": SEED,
                      "interval": "95% percentile", "code": "glp1rag.analysis2x2 (STAT-04)"},
        "frozen_report_reproduced": True,
        "reading_rule_outcome": {"judge": PRIMARY_JUDGE, **rule},
        "secondary_judge_signs_information_only": secondary_signs,
        "judges": judges,
    }
    out = ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    f = lambda c: f"[{c[0]:+.3f}, {c[1]:+.3f}]"  # noqa: E731
    for j, res in judges.items():
        print(f"== {j}")
        for arm, cats in res["partial_counts"].items():
            print(f"  {arm} partial " + " ".join(
                f"{c} {v['partial']}/{v['known_verdicts']}" for c, v in cats.items()))
        for o, a in {**res["frozen_rule"], **res["strict_rule"]}.items():
            print(f"  {o:24s} n={a['n_encounters']} " + " ".join(
                f"{arm}={v['mean']:.3f}" for arm, v in a["per_arm"].items()))
            for c, v in a["contrasts"].items():
                print(f"    {c:14s} {v['estimate']:+.3f} {f(v['ci95'])}")
        for o, v in res["acceptability_components_per_arm"].items():
            for which, means in v.items():
                print(f"  {o:10s} {which:6s} " + " ".join(f"{a}={m:.3f}"
                                                        for a, m in means.items()))
    print("reading rule:", rule["sentence"])


if __name__ == "__main__":
    main()
