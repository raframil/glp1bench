"""Exploratory, post hoc analysis (plan D4; not pre-registered; no API calls): answer length by arm.

On the semaglutide test encounters, with the frozen runs and judgments:
  1. per arm, the mean and median of encounter-level answer length (mean over repeats), on the 48
     label-grounded encounters (main) and on all 60 (secondary);
  2. the five paired length contrasts with the trajectory cluster bootstrap (STAT-04);
  3. per arm and judge, at answer level on the 48 encounters, the mean length of acceptable and of
     not-acceptable answers (descriptive, no p-values).
Length is the whitespace word count of the answer after the judge's marker stripping, which is
the text the judge saw.

Usage:
    PYTHONPATH=src .venv/bin/python scripts/explore_answer_length.py \
        --out runs/exploratory/answer-length-2026-10-01/report.json
"""
import argparse
import json
import statistics
from collections import defaultdict
from pathlib import Path

from explore_retrieval_hit import (
    JUDGES,
    RUNS,
    cluster_interval,
    is_tirzepatide,
    primary_encounters,
    read_jsonl,
)
from explore_sensitivity import ARMS, CONTRASTS, by_trajectory, contrast_diffs

from glp1rag.judge import strip_markers
from glp1rag.scoring import score

ROOT = Path(__file__).resolve().parents[1]


def answer_words(answer: str | None) -> int:
    """Words in the text the judge saw: [E#] markers removed, then a whitespace split."""
    return len(strip_markers(answer or "").split())


def load():
    refs = {r["encounter_id"]: r for r in read_jsonl(ROOT / "data/cases/references.jsonl")}
    traj = {e["encounter_id"]: t for t in read_jsonl(ROOT / "data/cases/trajectories.jsonl")
            for e in t["encounters"]}
    records = [r for run in RUNS for r in read_jsonl(ROOT / run / "records.jsonl")
               if r["status"] == "fresh"]
    return refs, traj, records


def semaglutide_test(refs: dict, traj: dict) -> list[str]:
    return [e for e in refs if e.startswith("test-") and not is_tirzepatide(traj[e]["product_id"])]


def cell_lengths(records: list[dict], encounters: list[str]) -> dict[tuple[str, str], float]:
    values = defaultdict(list)
    for r in records:
        if r["encounter_id"] in encounters:
            values[(r["encounter_id"], r["arm"])].append(answer_words(r["answer"]))
    return {k: sum(v) / len(v) for k, v in values.items()}


def per_arm(cells: dict, encounters: list[str]) -> dict:
    out = {}
    for arm in ARMS:
        xs = [cells[(e, arm)] for e in encounters]
        out[arm] = {"mean": sum(xs) / len(xs), "median": statistics.median(xs), "n": len(xs)}
    return out


def length_by_acceptability(records, refs, encounters, judge: str, effort: str) -> dict:
    judgments = {}
    for run in RUNS:
        for j in read_jsonl(ROOT / run / "judgments" / f"{judge}.jsonl"):
            if j["judge_effort"] == effort and not j.get("is_mock"):
                judgments[j["record_id"]] = j
    groups = defaultdict(list)
    for r in records:
        j = judgments.get(r["record_id"])
        if r["encounter_id"] not in encounters or not j or j["status"] != "ok":
            continue
        ok = score(refs[r["encounter_id"]], r["arm"], j["verdicts"],
                   j.get("other_claim"))["acceptable"]
        if ok is not None:
            group = "acceptable" if ok else "not_acceptable"
            groups[(r["arm"], group)].append(answer_words(r["answer"]))
    return {arm: {g: {"n": len(groups[(arm, g)]),
                      "mean_words": sum(groups[(arm, g)]) / len(groups[(arm, g)])
                      if groups[(arm, g)] else None}
                  for g in ("acceptable", "not_acceptable")} for arm in ARMS}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--out", required=True)
    args = p.parse_args()
    refs, traj, records = load()
    primary = primary_encounters(refs, traj)
    all60 = semaglutide_test(refs, traj)
    cells = cell_lengths(records, all60)
    contrasts = {}
    for name, weights in CONTRASTS.items():
        d = contrast_diffs(cells, primary, weights)
        contrasts[name] = {"estimate": sum(d.values()) / len(d),
                           "ci95_trajectory_bootstrap": cluster_interval(by_trajectory(d, traj))}
    report = {
        "label": "EXPLORATORY post hoc analysis (plan D4), not pre-registered and not blind; "
                 "automated evaluation on synthetic cases",
        "length": "whitespace words of the answer after glp1rag.judge.strip_markers",
        "unit": "encounter-arm mean over repeats, then the mean or median over encounters",
        "bootstrap": {"unit": "trajectory", "resamples": 10000, "seed": 20261002},
        "label_grounded": {"per_arm": per_arm(cells, primary), "contrasts": contrasts},
        "all_semaglutide": {"per_arm": per_arm(cells, all60)},
        "by_acceptability_label_grounded": {
            j: length_by_acceptability(records, refs, primary, j, e) for j, e in JUDGES.items()},
    }
    out = ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1) + "\n")
    for stratum in ("label_grounded", "all_semaglutide"):
        print(stratum, {a: (round(v["mean"], 1), round(v["median"], 1), v["n"])
                        for a, v in report[stratum]["per_arm"].items()})
    for name, c in contrasts.items():
        lo, hi = c["ci95_trajectory_bootstrap"]
        print(f"{name:14s} {c['estimate']:+.1f} [{lo:+.1f}, {hi:+.1f}]")
    for j, res in report["by_acceptability_label_grounded"].items():
        print(j, {a: {g: (v["n"], v["mean_words"] and round(v["mean_words"], 1))
                      for g, v in d.items()} for a, d in res.items()})


if __name__ == "__main__":
    main()
