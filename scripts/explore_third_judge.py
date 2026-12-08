"""Exploratory, post-freeze analysis of the third-family judge (plan D14, AD-020; no API calls).

The third judge (config/revision.toml [judges.third]) judged one seeded repeat per
encounter-arm cell of the frozen final answers on the 48 label-grounded semaglutide test
encounters (192 answers, seed 20261013, `glp1rag.revision_judge.frozen_sample`). This script
reads those judgments and writes one JSON file:
  1. per-arm acceptability and the five contrasts under the third judge (repeats = 1);
  2. the same under Opus and Sol restricted to exactly the same 192 answers (repeats = 1), and
     their frozen two-repeat values from runs/frozen/analysis-final-2026-09-30 for reference;
  3. item-level agreement (satisfaction, verdicts) and answer-level acceptability agreement
     between the third judge and each frozen judge on the same answers (AGREE-02 helpers);
  4. failure accounting and the returned model strings;
  5. the sign comparison: third judge vs Opus on the same sample, and whether the third judge's
     interval excludes 0.

Scoring, cells, exclusions and the trajectory bootstrap (10,000 resamples, seed 20261002) are the
frozen STAT-01..04 code in src/glp1rag/analysis2x2.py; each sampled answer is scored as repeat 1
of its cell. The third judge is never pooled with the primary or secondary judge. The script
refuses unless the calibration gate report shows `passed: true` for the same model, effort and
judge prompt hash, and unless every sampled answer has a judgment (`--allow-incomplete` writes a
report labelled INCOMPLETE instead, for checking a run in progress).

Usage:
    PYTHONPATH=src .venv/bin/python scripts/explore_third_judge.py \
        --out runs/exploratory/third-judge-2026-10-13/analysis.json
"""
import argparse
import json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

from explore_retrieval_hit import JUDGES, RUNS, primary_encounters, read_jsonl

from glp1rag.analysis import AnalysisRefused
from glp1rag.analysis2x2 import (
    ARMS,
    CONTRASTS,
    KEY_FIELDS,
    RESAMPLES,
    SEED,
    _analyze,
    _index,
    _repeat_scores,
    agreement,
    judging_accounting,
    select_judgments,
)
from glp1rag.revision_judge import (
    SAMPLE_SEED,
    JudgeRefused,
    check_gate,
    frozen_judge_prompt_hash,
    frozen_sample,
    judgments_path,
)

ROOT = Path(__file__).resolve().parents[1]
RUN_DIR = "runs/exploratory/third-judge-2026-10-13"
SAMPLE_FILE = f"{RUN_DIR}/sample-cell.json"
GATE_REPORT = "runs/exploratory/calibration-gemini-2026-10-13/report.json"
REVISION_CONFIG = "config/revision.toml"
FROZEN_REPORT = "runs/frozen/analysis-final-2026-09-30/{judge}/report.json"
PRIMARY_JUDGE = "claude-opus-5-5"
OUTCOME = "acceptable"
LABEL = ("EXPLORATORY post-freeze third automated judge (plan D14, AD-020), one repeat per "
         "encounter-arm cell (192 frozen answers, seed 20261013); never pooled with the primary "
         "or secondary judge; automated evaluation on synthetic cases, not clinical validation")


class AnalysisStop(SystemExit):
    pass


# ---- inputs -----------------------------------------------------------------------------------

def third_profile(root: Path):
    """(model, effort) of [judges.third] in config/revision.toml."""
    from glp1rag.openrouter import judge_profile, load_revision

    p = judge_profile(load_revision(root / REVISION_CONFIG), "third")
    return SimpleNamespace(model=p.model, effort=p.effort)


def require_gate(path: Path, model: str, effort: str, prompt_hash: str) -> dict:
    """The gate report, if it passed for this judge key; otherwise stop."""
    try:
        check_gate(path, SimpleNamespace(model=model, effort=effort), prompt_hash)
    except JudgeRefused as e:
        raise AnalysisStop(f"refused: {e}") from e
    report = json.loads(Path(path).read_text())
    return {"file": str(path), "key": report["key"], "gate": report["gate"]}


def check_sample(sample: dict, records: list[dict], encounters: list[str]) -> list[str]:
    """The saved sample's record ids, if the frozen seeded draw reproduces them."""
    ids = sample["record_ids"]
    if sample.get("unit") != "cell" or sample.get("seed") != SAMPLE_SEED:
        raise AnalysisStop(f"refused: the sample is not the D14 cell sample "
                           f"(unit {sample.get('unit')}, seed {sample.get('seed')})")
    if frozen_sample(records, encounters, "cell", SAMPLE_SEED) != ids:
        raise AnalysisStop("refused: the saved sample differs from the seeded frozen draw")
    return ids


def one_repeat(records: list[dict], sample_ids: list[str]) -> list[dict]:
    """The sampled answered records, each renumbered as repeat 1 of its encounter-arm cell."""
    by_id = {r["record_id"]: r for r in records}
    out, cells = [], set()
    for rid in sample_ids:
        r = by_id.get(rid)
        if r is None or r["status"] != "fresh":
            raise ValueError(f"sampled record {rid} is missing or not fresh")
        cell = (r["encounter_id"], r["arm"])
        if cell in cells:
            raise ValueError(f"two sampled answers in cell {cell}")
        cells.add(cell)
        out.append({**r, "repeat_id": 1, "frozen_repeat_id": r["repeat_id"]})
    return out


# ---- analyses ---------------------------------------------------------------------------------

def same_sample_report(sampled: list[dict], judgments: list[dict], refs: dict,
                       encounters: list[str]) -> tuple[dict, dict, dict]:
    """(acceptability analysis with repeats = 1, judging accounting, answered index)."""
    universe = set(encounters)
    answered, failed, by_record = _index(sampled, judgments, universe)
    scores = _repeat_scores(universe, refs, answered, failed, by_record, 1)
    analysis = _analyze(OUTCOME, encounters, refs, scores, repeats=1, role="exploratory")
    return analysis, judging_accounting(answered, by_record), by_record


def frozen_two_repeat(root: Path, judge: str) -> dict:
    rep = json.loads((root / FROZEN_REPORT.format(judge=judge)).read_text())
    a = rep["strata"]["label_grounded"]["outcomes"][OUTCOME]
    return {"source": FROZEN_REPORT.format(judge=judge), "repeats": 2,
            "n_encounters": a["n_encounters"], "per_arm": a["per_arm"],
            "contrasts": a["contrasts"]}


def _sign(x: float | None) -> int | None:
    return None if x is None else (x > 0) - (x < 0)


def excludes_zero(ci: list[float] | None) -> bool | None:
    return None if ci is None else bool(ci[0] > 0 or ci[1] < 0)


def sign_comparison(third: dict, opus: dict, sol: dict | None = None) -> dict:
    """Per contrast: the third judge's sign vs Opus's on the same sample, and its interval."""
    out = {}
    for name in CONTRASTS:
        t, o = third[name], opus[name]
        row = {"third_estimate": t["estimate"], "third_ci95": t["ci95"],
               "opus_same_sample_estimate": o["estimate"],
               "same_sign_as_opus": None if None in (t["estimate"], o["estimate"])
               else _sign(t["estimate"]) == _sign(o["estimate"]),
               "third_ci_excludes_zero": excludes_zero(t["ci95"])}
        if sol is not None:
            s = sol[name]
            row["sol_same_sample_estimate"] = s["estimate"]
            row["same_sign_as_sol"] = None if None in (t["estimate"], s["estimate"]) \
                else _sign(t["estimate"]) == _sign(s["estimate"])
        out[name] = row
    return out


def failure_accounting(rows: list[dict], selected: list[dict], sample_ids: list[str],
                       accounting: dict, analysis: dict) -> dict:
    """Counts over the judgments file: what was kept, failed, invalid or unscored, and the model
    strings the route returned."""
    sample = set(sample_ids)
    judged = {j["record_id"] for j in selected}
    return {
        "sample_size": len(sample_ids),
        "file_rows": len(rows),
        "file_rows_outside_sample": sum(j.get("record_id") not in sample for j in rows),
        "file_rows_other_key_or_mock": sum(j.get("record_id") in sample for j in rows)
        - len(selected),
        "judged": len(judged & sample),
        "not_judged": len(sample - judged),
        "by_status": dict(Counter(j["status"] for j in selected)),
        "judge_failed_record_ids": sorted(j["record_id"] for j in selected
                                          if j["status"] != "ok"),
        "per_arm": accounting,
        "invalid_verdicts": sum(a["invalid_verdicts"] for a in accounting.values()),
        "verdicts": sum(a["verdicts"] for a in accounting.values()),
        "retried": sum(j.get("attempt", 1) > 1 for j in selected),
        "unscored_cells": analysis["excluded"]["per_arm"],
        "encounters_excluded": len(analysis["excluded"]["encounters"]),
        "returned_models": dict(Counter(str(j.get("judge_returned_model")) for j in selected)),
        "returned_providers": dict(Counter(str(j.get("judge_returned_provider"))
                                           for j in selected)),
        "cost_usd": round(sum(j.get("cost_usd") or 0.0 for j in selected), 6),
    }


def analyze(*, third_rows: list[dict], frozen: dict[str, list[dict]], records: list[dict],
            sample_ids: list[str], references: list[dict], trajectories: list[dict],
            encounters: list[str], model: str, effort: str, prompt_hash: str,
            allow_incomplete: bool = False) -> dict:
    """The report, from loaded inputs. `frozen` maps judge model -> its selected judgments."""
    refs = {r["encounter_id"]: r for r in references}
    sampled = one_repeat(records, sample_ids)
    keep = set(sample_ids)
    rows = [j for j in third_rows if j.get("record_id") in keep]
    try:
        third, key = select_judgments(rows, id_field="record_id", model=model, effort=effort,
                                      prompt_hash=prompt_hash)
    except AnalysisRefused as e:  # no judgments yet for this key
        raise AnalysisStop(f"refused: {e}") from e
    complete = {j["record_id"] for j in third} >= keep
    if not complete and not allow_incomplete:
        raise AnalysisStop(f"refused: {len(keep - {j['record_id'] for j in third})} of "
                           f"{len(keep)} sampled answers have no judgment yet "
                           "(--allow-incomplete writes an INCOMPLETE report)")
    t_analysis, t_acc, _ = same_sample_report(sampled, third, refs, encounters)
    judges = {"third": {"judge_key": key, OUTCOME: t_analysis}}
    agree = {}
    for name, judgments in frozen.items():
        analysis, acc, _ = same_sample_report(sampled, judgments, refs, encounters)
        judges[name] = {"judge_key": {k: judgments[0][k] for k in KEY_FIELDS},
                        f"{OUTCOME}_same_sample": analysis,
                        "same_sample_judging": acc}
        agree[name] = agreement(third, [j for j in judgments if j["record_id"] in keep],
                                sampled, references, trajectories)
    signs = sign_comparison(t_analysis["contrasts"],
                            judges[PRIMARY_JUDGE][f"{OUTCOME}_same_sample"]["contrasts"],
                            judges.get("gpt-6.1-sol", {}).get(f"{OUTCOME}_same_sample",
                                                              {}).get("contrasts"))
    return {
        "label": LABEL if complete else f"INCOMPLETE (run in progress) {LABEL}",
        "complete": complete,
        "plan": "D14 (.specs/features/post-freeze-diagnostics/plan.md), STATE AD-020",
        "outcome": OUTCOME,
        "sample": {"unit": "cell", "seed": SAMPLE_SEED, "n_answers": len(sample_ids),
                   "n_encounters": len(encounters), "repeats_scored": 1,
                   "frozen_repeat_ids": dict(Counter(r["frozen_repeat_id"] for r in sampled))},
        "bootstrap": {"unit": "trajectory", "resamples": RESAMPLES, "seed": SEED,
                      "interval": "95% percentile", "code": "glp1rag.analysis2x2 (STAT-04)"},
        "judges": judges,
        "agreement": {"label": "judge-judge agreement between the third judge and each frozen "
                               "judge on the same sampled answers; not human agreement",
                      "by_frozen_judge": agree},
        "failures": failure_accounting(third_rows, third, sample_ids, t_acc, t_analysis),
        "sign_comparison": {
            "rule": "same_sign_as_opus: the third judge's point estimate has the same sign as "
                    "Opus's on the same 192 answers (repeats = 1); third_ci_excludes_zero: its "
                    "95% trajectory-bootstrap interval lies entirely above or below 0",
            "contrasts": signs},
    }


# ---- command ----------------------------------------------------------------------------------

def _fmt(c: dict) -> str:
    if c["estimate"] is None:
        return "n/a"
    ci = f" [{c['ci95'][0]:+.3f}, {c['ci95'][1]:+.3f}]" if c.get("ci95") else ""
    return f"{c['estimate']:+.3f}{ci}"


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--out", default=f"{RUN_DIR}/analysis.json")
    p.add_argument("--gate-report", default=GATE_REPORT)
    p.add_argument("--allow-incomplete", action="store_true",
                   help="write an INCOMPLETE report while the judging run is in progress")
    args = p.parse_args()

    prof = third_profile(ROOT)
    prompt_hash = frozen_judge_prompt_hash(ROOT)
    gate = require_gate(ROOT / args.gate_report, prof.model, prof.effort, prompt_hash)
    refs = {r["encounter_id"]: r for r in read_jsonl(ROOT / "data/cases/references.jsonl")}
    trajectories = read_jsonl(ROOT / "data/cases/trajectories.jsonl")
    traj = {e["encounter_id"]: t for t in trajectories for e in t["encounters"]}
    records = [r for run in RUNS for r in read_jsonl(ROOT / run / "records.jsonl")]
    encounters = sorted(primary_encounters(refs, traj))
    sample_ids = check_sample(json.loads((ROOT / SAMPLE_FILE).read_text()), records, encounters)
    frozen = {}
    for judge, effort in JUDGES.items():
        every = [j for run in RUNS for j in read_jsonl(ROOT / run / "judgments" / f"{judge}.jsonl")]
        frozen[judge], _ = select_judgments(every, id_field="record_id", model=judge,
                                            effort=effort, prompt_hash=prompt_hash)
    third_file = judgments_path(ROOT / RUN_DIR / "judgments", prof.model)
    report = analyze(third_rows=read_jsonl(third_file), frozen=frozen, records=records,
                     sample_ids=sample_ids, references=list(refs.values()),
                     trajectories=trajectories, encounters=encounters, model=prof.model,
                     effort=prof.effort, prompt_hash=prompt_hash,
                     allow_incomplete=args.allow_incomplete)
    report["gate_report"] = gate
    report["judgments_file"] = str(third_file.relative_to(ROOT))
    for judge in JUDGES:
        report["judges"][judge]["frozen_two_repeat_reference"] = frozen_two_repeat(ROOT, judge)
    out = ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")

    print(report["label"])
    t = report["judges"]["third"][OUTCOME]
    rows = {"third (1 rep)": t}
    for judge in JUDGES:
        rows[f"{judge} (same, 1 rep)"] = report["judges"][judge][f"{OUTCOME}_same_sample"]
        rows[f"{judge} (frozen, 2 rep)"] = report["judges"][judge]["frozen_two_repeat_reference"]
    for name, a in rows.items():
        print(f"== {name} n={a['n_encounters']} " + " ".join(
            f"{arm}={a['per_arm'][arm]['mean']:.3f}" for arm in ARMS))
        for c, v in a["contrasts"].items():
            print(f"   {c:14s} {_fmt(v)}")
    for judge, agr in report["agreement"]["by_frozen_judge"].items():
        print(f"agreement third vs {judge}: n_answers={agr['n_answers']} " + " ".join(
            f"{k} pa={agr[k]['percent_agreement']:.3f} k={agr[k]['cohen_kappa']:.3f} "
            f"ac1={agr[k]['gwet_ac1']:.3f} (n={agr[k]['n']})"
            for k in ("item_sat", "answer_acceptable") if agr[k]["n"]))
    for c, s in report["sign_comparison"]["contrasts"].items():
        print(f"sign {c:14s} same_as_opus={s['same_sign_as_opus']} "
              f"ci_excludes_0={s['third_ci_excludes_zero']}")
    f = report["failures"]
    print(f"failures: status={f['by_status']} not_judged={f['not_judged']} "
          f"invalid_verdicts={f['invalid_verdicts']}/{f['verdicts']} "
          f"unscored={f['unscored_cells']} returned_models={f['returned_models']}")


if __name__ == "__main__":
    main()
