"""Exploratory, post-freeze oracle diagnostic analysis (plan D1, AD-018; no API calls).

Compares the oracle arms O10/O11 (runs/exploratory/oracle-v1-*) with the frozen arms on the 48
label-grounded semaglutide test encounters, under the primary judge only. O10 is scored as L10
and O11 as L11 (the same arm-relative rules). Encounter-arm values are means over scorable
repeats; contrasts are mean per-encounter differences with a trajectory bootstrap (as STAT-04)
and a two-way (trajectory x question) cluster-robust interval. Usage:

    PYTHONPATH=src .venv/bin/python scripts/explore_oracle.py \
        --oracle-run runs/exploratory/oracle-v1-2026-10-01 \
        --out runs/exploratory/oracle-v1-2026-10-01/analysis.json
"""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from explore_retrieval_hit import (
    RUNS,
    cluster_interval,
    evidence_recall,
    primary_encounters,
    read_jsonl,
)
from explore_sensitivity import by_trajectory, two_way

from glp1rag.scoring import score

ROOT = Path(__file__).resolve().parents[1]
JUDGE, EFFORT = "claude-opus-5-5", "low"
SCORED_AS = {"L00": "L00", "L10": "L10", "L01": "L01", "L11": "L11", "O10": "L10", "O11": "L11"}
OUTCOMES = ("acceptable", "label_fact_coverage", "important_error")
CONTRASTS = {
    "O10_minus_L00": {"O10": 1, "L00": -1},
    "O11_minus_L01": {"O11": 1, "L01": -1},
    "O10_minus_L10": {"O10": 1, "L10": -1},
    "O11_minus_L11": {"O11": 1, "L11": -1},
    "oracle_interaction": {"O11": 1, "O10": -1, "L01": -1, "L00": 1},
    "L10_minus_L00": {"L10": 1, "L00": -1},
    "L11_minus_L01": {"L11": 1, "L01": -1},
}


def judgments_of(run: Path) -> dict[str, dict]:
    return {j["record_id"]: j for j in read_jsonl(run / "judgments" / f"{JUDGE}.jsonl")
            if j["judge_effort"] == EFFORT and not j.get("is_mock")}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--oracle-run", required=True)
    p.add_argument("--out", required=True)
    args = p.parse_args()
    refs = {r["encounter_id"]: r for r in read_jsonl(ROOT / "data/cases/references.jsonl")}
    trajs = read_jsonl(ROOT / "data/cases/trajectories.jsonl")
    traj = {e["encounter_id"]: t for t in trajs for e in t["encounters"]}
    enc = {e["encounter_id"]: e for t in trajs for e in t["encounters"]}
    encounters = primary_encounters(refs, traj)
    oracle_dir = ROOT / args.oracle_run

    frozen_records = [r for run in RUNS for r in read_jsonl(ROOT / run / "records.jsonl")]
    oracle_records = read_jsonl(oracle_dir / "records.jsonl")
    judged = {}
    for run in RUNS:
        judged.update(judgments_of(ROOT / run))
    frozen_hashes = {j["judge_prompt_hash"] for j in judged.values()}
    oracle_judged = judgments_of(oracle_dir)
    oracle_hashes = {j["judge_prompt_hash"] for j in oracle_judged.values()}
    if len(frozen_hashes) != 1 or oracle_hashes - frozen_hashes:
        raise SystemExit(f"judge prompt hashes differ: frozen {frozen_hashes}, "
                         f"oracle {oracle_hashes}")
    judged.update(oracle_judged)

    accounting = {"oracle_records": dict(Counter(r["status"] for r in oracle_records)),
                  "oracle_judgments": dict(Counter(j["status"] for j in oracle_judged.values())),
                  "oracle_unjudged": sum(1 for r in oracle_records if r["status"] == "fresh"
                                         and r["record_id"] not in oracle_judged)}
    values = defaultdict(lambda: defaultdict(list))  # outcome -> (eid, arm) -> repeats
    for r in frozen_records + oracle_records:
        j = judged.get(r["record_id"])
        if r["status"] != "fresh" or r["encounter_id"] not in encounters or not j \
                or j["status"] != "ok":
            continue
        s = score(refs[r["encounter_id"]], SCORED_AS[r["arm"]], j["verdicts"],
                  j.get("other_claim"))
        for o in OUTCOMES:
            if s[o] is not None:
                values[o][(r["encounter_id"], r["arm"])].append(float(s[o]))
    hit = {e: v > 0 for e, v in evidence_recall(
        [r for r in frozen_records if r["status"] == "fresh"], refs, encounters).items()}
    subsets = {"all": encounters, "hit": [e for e in encounters if hit.get(e)],
               "miss": [e for e in encounters if not hit.get(e)]}
    report = {"label": "EXPLORATORY post-freeze oracle diagnostic (oracle-v1, AD-018), not "
                       "pre-registered; oracle passages chosen with evaluation-side reference "
                       "evidence; primary judge only; automated evaluation on synthetic cases",
              "judge": {"model": JUDGE, "effort": EFFORT, "prompt_hash": sorted(frozen_hashes)},
              "accounting": accounting, "outcomes": {}}
    for o in OUTCOMES:
        cells = {k: sum(v) / len(v) for k, v in values[o].items()}
        out = {}
        for name, es in subsets.items():
            arms = sorted({a for (_, a) in cells})
            res = {"n_encounters": len(es),
                   "per_arm": {a: (sum(cells[(e, a)] for e in es if (e, a) in cells)
                                   / max(1, sum((e, a) in cells for e in es))) for a in arms},
                   "contrasts": {}}
            for cname, w in CONTRASTS.items():
                d = {e: sum(k * cells[(e, a)] for a, k in w.items()) for e in es
                     if all((e, a) in cells for a in w)}
                if len(d) < 3:
                    continue
                res["contrasts"][cname] = {**two_way(d, traj, enc), "ci95_trajectory_bootstrap":
                                           cluster_interval(by_trajectory(d, traj))}
            out[name] = res
        report["outcomes"][o] = out
    path = ROOT / args.out
    path.write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(accounting))
    f = lambda c: f"[{c[0]:+.2f}, {c[1]:+.2f}]"  # noqa: E731
    for o in OUTCOMES:
        for name, res in report["outcomes"][o].items():
            print(f"== {o} / {name} (n={res['n_encounters']}) " + " ".join(
                f"{a}={v:.2f}" for a, v in res["per_arm"].items()))
            for cname, c in res["contrasts"].items():
                print(f"   {cname:20s} {c['estimate']:+.3f} boot "
                      f"{f(c['ci95_trajectory_bootstrap'])} two-way {f(c['ci95_two_way'])} "
                      f"n={c['n_encounters']}")


if __name__ == "__main__":
    main()
