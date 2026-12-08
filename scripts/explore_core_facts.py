"""Exploratory, post hoc breakdown (not pre-registered; no API calls): the components of
acceptability on retrieval hits and misses.

It extends scripts/explore_retrieval_hit.py, which reports only `acceptable`, to the outcomes the
paper uses to explain the miss result: `facts_ok` (every core label fact satisfied) and
`important_error`. The 48 label-grounded semaglutide test encounters, the hit/miss split (any
reference evidence chunk in the top 6 passages), the encounter-arm cell (mean over scorable
repeats) and the frozen scoring function are the ones of that script. The 2026-10-14 methods
re-review (N2) computed the miss values by hand; this script commits them.

Usage:
    PYTHONPATH=src .venv/bin/python scripts/explore_core_facts.py \
        --out runs/exploratory/core-facts-2026-10-14/report.json
"""
import argparse
import json
from collections import defaultdict

from explore_retrieval_hit import (
    ARMS,
    JUDGES,
    ROOT,
    RUNS,
    K,
    evidence_recall,
    primary_encounters,
    read_jsonl,
)

from glp1rag.scoring import score

OUTCOMES = ("acceptable", "facts_ok", "important_error")


def cell_means(records, judgments, refs, encounters, outcome: str) -> dict[tuple[str, str], float]:
    """Encounter-arm mean of one outcome over scorable repeats; None outcomes are left out."""
    values = defaultdict(list)
    for r in records:
        j = judgments.get(r["record_id"])
        if r["encounter_id"] not in encounters or not j or j["status"] != "ok":
            continue
        value = score(refs[r["encounter_id"]], r["arm"], j["verdicts"],
                      j.get("other_claim"))[outcome]
        if value is not None:
            values[(r["encounter_id"], r["arm"])].append(float(value))
    return {k: sum(v) / len(v) for k, v in values.items()}


def subset_means(cells: dict, encounters: list[str]) -> dict:
    es = [e for e in encounters if all((e, a) in cells for a in ARMS)]
    return {"n_encounters": len(es),
            "per_arm": {a: sum(cells[(e, a)] for e in es) / len(es) if es else None
                        for a in ARMS}}


def analyze(judge: str, effort: str) -> dict:
    refs = {r["encounter_id"]: r for r in read_jsonl(ROOT / "data/cases/references.jsonl")}
    traj = {e["encounter_id"]: t for t in read_jsonl(ROOT / "data/cases/trajectories.jsonl")
            for e in t["encounters"]}
    records, judgments = [], {}
    for run in RUNS:
        records += [r for r in read_jsonl(ROOT / run / "records.jsonl") if r["status"] == "fresh"]
        for j in read_jsonl(ROOT / run / "judgments" / f"{judge}.jsonl"):
            if j["judge_effort"] == effort and not j.get("is_mock"):
                judgments[j["record_id"]] = j
    encounters = primary_encounters(refs, traj)
    recall = evidence_recall(records, refs, encounters)
    split = {"hit": [e for e in encounters if recall.get(e, 0.0) > 0],
             "miss": [e for e in encounters if recall.get(e, 0.0) == 0]}
    out = {}
    for outcome in OUTCOMES:
        cells = cell_means(records, judgments, refs, encounters, outcome)
        out[outcome] = {s: subset_means(cells, es) for s, es in split.items()}
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--out", required=True)
    args = p.parse_args()
    report = {"label": "EXPLORATORY post hoc analysis, not pre-registered; automated evaluation "
                       "on synthetic cases",
              "split_rule": f"hit = any reference evidence chunk in the top {K} passages",
              "cell": "encounter-arm mean over scorable repeats; encounters need all four arms",
              "judges": {j: analyze(j, e) for j, e in JUDGES.items()}}
    out = ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1) + "\n")
    for j, res in report["judges"].items():
        for outcome, by_subset in res.items():
            for s, r in by_subset.items():
                print(f"{j} {outcome} {s} n={r['n_encounters']} " + " ".join(
                    f"{a}={v:.3f}" for a, v in r["per_arm"].items()))


if __name__ == "__main__":
    main()
