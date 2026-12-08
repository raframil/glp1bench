"""Exploratory, post hoc analysis (not pre-registered): label-concordant acceptability on the 48
label-grounded semaglutide test encounters, split by whether retrieval returned any reference
evidence chunk in its top 6 (a "hit") or none (a "miss").

It reads the frozen runs and judgments and writes one JSON file. It sends no request to any
provider. Usage:

    PYTHONPATH=src .venv/bin/python scripts/explore_retrieval_hit.py \
        --out runs/exploratory/retrieval-hit-2026-09-30/report.json
"""
import argparse
import json
import random
from collections import defaultdict
from pathlib import Path

from glp1rag.scoring import score

ROOT = Path(__file__).resolve().parents[1]
RUNS = ["runs/frozen/final-2026-09-30", "runs/frozen/final-2026-09-30-retry1"]
JUDGES = {"claude-opus-5-5": "low", "gpt-6.1-sol": "medium"}
ARMS = ("L00", "L10", "L01", "L11")
CONTRASTS = (("L10", "L00"), ("L11", "L01"))
K, RESAMPLES, SEED = 6, 10000, 20261002


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def is_tirzepatide(product_id: str) -> bool:
    return "mounjaro" in product_id or "zepbound" in product_id


def primary_encounters(refs: dict, traj: dict) -> list[str]:
    return [e for e, r in refs.items() if e.startswith("test-")
            and not is_tirzepatide(traj[e]["product_id"])
            and not r["label_silent"]]


def evidence_recall(records: list[dict], refs: dict, encounters: list[str]) -> dict[str, float]:
    """Recall at 6 of the reference evidence chunks; L10 and L11 share one passage list."""
    out = {}
    for r in records:
        eid = r["encounter_id"]
        if r["arm"] == "L10" and eid in encounters and r.get("retrieval") and eid not in out:
            evidence = {x["chunk_id"] for i in refs[eid]["items"] for x in i.get("evidence", [])}
            top = {p["chunk_id"] for p in r["retrieval"]["selected"][:K]}
            out[eid] = len(evidence & top) / len(evidence) if evidence else 0.0
    return out


def cell_means(records, judgments, refs, encounters) -> dict[tuple[str, str], float]:
    """Encounter-arm acceptability: the mean over scorable repeats, as in the frozen analysis."""
    values = defaultdict(list)
    for r in records:
        j = judgments.get(r["record_id"])
        if r["encounter_id"] not in encounters or not j or j["status"] != "ok":
            continue
        acceptable = score(refs[r["encounter_id"]], r["arm"], j["verdicts"],
                           j.get("other_claim"))["acceptable"]
        if acceptable is not None:
            values[(r["encounter_id"], r["arm"])].append(float(acceptable))
    return {k: sum(v) / len(v) for k, v in values.items()}


def cluster_interval(diffs_by_trajectory: dict[str, list[float]]) -> list[float]:
    ids = sorted(diffs_by_trajectory)
    rng = random.Random(SEED)
    means = []
    for _ in range(RESAMPLES):
        pick = [rng.choice(ids) for _ in ids]
        d = [x for t in pick for x in diffs_by_trajectory[t]]
        means.append(sum(d) / len(d))
    means.sort()
    return [means[int(0.025 * RESAMPLES)], means[int(0.975 * RESAMPLES) - 1]]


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
    cells = cell_means(records, judgments, refs, encounters)
    out = {}
    for subset, keep in (("hit", lambda e: recall.get(e, 0.0) > 0),
                         ("miss", lambda e: recall.get(e, 0.0) == 0)):
        es = [e for e in encounters if keep(e) and all((e, a) in cells for a in ARMS)]
        res = {"n_encounters": len(es),
               "n_trajectories": len({traj[e]["trajectory_id"] for e in es}),
               "mean_recall_at_6": sum(recall.get(e, 0.0) for e in es) / len(es),
               "per_arm": {a: sum(cells[(e, a)] for e in es) / len(es) for a in ARMS}}
        for a, b in CONTRASTS:
            by_t = defaultdict(list)
            for e in es:
                by_t[traj[e]["trajectory_id"]].append(cells[(e, a)] - cells[(e, b)])
            diffs = [x for v in by_t.values() for x in v]
            res[f"{a}_minus_{b}"] = {"estimate": sum(diffs) / len(diffs),
                                     "ci95": cluster_interval(by_t)}
        out[subset] = res
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--out", required=True)
    args = p.parse_args()
    report = {"label": "EXPLORATORY post hoc analysis, not pre-registered; automated evaluation "
                       "on synthetic cases",
              "split_rule": f"hit = any reference evidence chunk in the top {K} passages",
              "bootstrap": {"unit": "trajectory", "resamples": RESAMPLES, "seed": SEED},
              "judges": {j: analyze(j, e) for j, e in JUDGES.items()}}
    out = ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1) + "\n")
    for j, res in report["judges"].items():
        for subset, r in res.items():
            c = " ".join(f"{k} {v['estimate']:+.2f} [{v['ci95'][0]:+.2f}, {v['ci95'][1]:+.2f}]"
                         for k, v in r.items() if k.endswith(("L00", "L01")))
            print(f"{j} {subset} n={r['n_encounters']} " + " ".join(
                f"{a}={v:.2f}" for a, v in r["per_arm"].items()) + " | " + c)


if __name__ == "__main__":
    main()
