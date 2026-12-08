"""Exploratory, post hoc sensitivity analyses (plan D3; not pre-registered; no API calls).

On the 48 label-grounded semaglutide test encounters, with the frozen runs and judgments:
  1. two-way cluster-robust intervals (trajectory x question; Cameron, Gelbach and Miller 2011)
     for the five frozen acceptability contrasts and the hit/miss split, for both judges. A
     question is the public source question (TAN-xx) when the message adapts one, and the
     encounter itself when the message is author-written. The frozen trajectory bootstrap
     (STAT-04) stays primary;
  2. a quote-level hit rule: hit = any reference quote (normalized) occurs in the text of any of
     the 6 frozen passages; reports the encounters that change status and the hit/miss contrasts;
  3. repeat consistency: per arm, the share of cells whose two repeats agree on acceptability.

Usage:
    PYTHONPATH=src .venv/bin/python scripts/explore_sensitivity.py \
        --out runs/exploratory/sensitivity-2026-10-01/report.json
"""
import argparse
import json
import math
import re
from collections import defaultdict
from pathlib import Path

from explore_retrieval_hit import (
    JUDGES,
    RUNS,
    K,
    cluster_interval,
    evidence_recall,
    primary_encounters,
    read_jsonl,
)

from glp1rag.scoring import score

ROOT = Path(__file__).resolve().parents[1]
ARMS = ("L00", "L10", "L01", "L11")
CONTRASTS = {
    "L01_minus_L00": {"L01": 1, "L00": -1},
    "L11_minus_L10": {"L11": 1, "L10": -1},
    "L10_minus_L00": {"L10": 1, "L00": -1},
    "L11_minus_L01": {"L11": 1, "L01": -1},
    "interaction": {"L11": 1, "L01": -1, "L10": -1, "L00": 1},
}
SPLIT_CONTRASTS = ("L10_minus_L00", "L11_minus_L01")
Z = 1.959964


def load(judge: str, effort: str):
    refs = {r["encounter_id"]: r for r in read_jsonl(ROOT / "data/cases/references.jsonl")}
    trajs = read_jsonl(ROOT / "data/cases/trajectories.jsonl")
    traj = {e["encounter_id"]: t for t in trajs for e in t["encounters"]}
    enc = {e["encounter_id"]: e for t in trajs for e in t["encounters"]}
    records, judgments = [], {}
    for run in RUNS:
        records += [r for r in read_jsonl(ROOT / run / "records.jsonl") if r["status"] == "fresh"]
        for j in read_jsonl(ROOT / run / "judgments" / f"{judge}.jsonl"):
            if j["judge_effort"] == effort and not j.get("is_mock"):
                judgments[j["record_id"]] = j
    return refs, traj, enc, records, judgments


def repeat_values(records, judgments, refs, encounters) -> dict[tuple[str, str], list[float]]:
    """(encounter, arm) -> acceptability of each scorable repeat, in repeat order."""
    out = defaultdict(list)
    for r in sorted(records, key=lambda r: r["repeat_id"]):
        j = judgments.get(r["record_id"])
        if r["encounter_id"] not in encounters or not j or j["status"] != "ok":
            continue
        a = score(refs[r["encounter_id"]], r["arm"], j["verdicts"], j.get("other_claim"))
        if a["acceptable"] is not None:
            out[(r["encounter_id"], r["arm"])].append(float(a["acceptable"]))
    return out


def question_of(encounter: dict) -> str:
    return encounter["source_question_id"] or encounter["encounter_id"]


def two_way(diffs: dict[str, float], traj: dict, enc: dict) -> dict:
    """Mean of per-encounter differences with a two-way (trajectory x question) cluster-robust
    standard error: V = V_traj + V_question - V_intersection, each with a G/(G-1) correction."""
    es = sorted(diffs)
    n = len(es)
    mean = sum(diffs[e] for e in es) / n
    resid = {e: diffs[e] - mean for e in es}

    def v(key) -> tuple[float, int]:
        sums = defaultdict(float)
        for e in es:
            sums[key(e)] += resid[e]
        g = len(sums)
        return g / (g - 1) * sum(s * s for s in sums.values()) / n ** 2, g

    v_t, g_t = v(lambda e: traj[e]["trajectory_id"])
    v_q, g_q = v(lambda e: question_of(enc[e]))
    v_tq, _ = v(lambda e: (traj[e]["trajectory_id"], question_of(enc[e])))
    var = v_t + v_q - v_tq
    if var <= 0:  # the usual fallback for a non-positive two-way variance
        var = max(v_t, v_q)
    se, se_t = math.sqrt(var), math.sqrt(v_t)
    return {"estimate": mean, "se_trajectory": se_t, "se_two_way": se,
            "inflation": se / se_t if se_t else None,
            "ci95_two_way": [mean - Z * se, mean + Z * se],
            "n_encounters": n, "clusters": {"trajectory": g_t, "question": g_q}}


def contrast_diffs(cells, encounters, weights) -> dict[str, float]:
    return {e: sum(w * cells[(e, a)] for a, w in weights.items()) for e in encounters
            if all((e, a) in cells for a in weights)}


def by_trajectory(diffs, traj) -> dict[str, list[float]]:
    out = defaultdict(list)
    for e, d in diffs.items():
        out[traj[e]["trajectory_id"]].append(d)
    return out


def normalize(text: str) -> str:
    text = text.lower().replace("’", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", re.sub(r"[‐-—]", "-", text)).strip()


def quote_hits(records, refs, encounters) -> dict[str, bool]:
    out = {}
    for r in records:
        eid = r["encounter_id"]
        if r["arm"] == "L10" and eid in encounters and r.get("retrieval") and eid not in out:
            texts = [normalize(p["text"]) for p in r["retrieval"]["selected"][:K]]
            quotes = [normalize(x["quote"]) for i in refs[eid]["items"]
                      for x in i.get("evidence", [])]
            out[eid] = any(q and q in t for q in quotes for t in texts)
    return out


def split_report(cells, encounters, keep, traj, enc) -> dict:
    es = [e for e in encounters if keep(e) and all((e, a) in cells for a in ARMS)]
    res = {"n_encounters": len(es),
           "per_arm": {a: sum(cells[(e, a)] for e in es) / len(es) for a in ARMS}}
    for name in SPLIT_CONTRASTS:
        d = contrast_diffs(cells, es, CONTRASTS[name])
        res[name] = {**two_way(d, traj, enc), "ci95_trajectory_bootstrap":
                     cluster_interval(by_trajectory(d, traj))}
    return res


def analyze(judge: str, effort: str) -> dict:
    refs, traj, enc, records, judgments = load(judge, effort)
    encounters = primary_encounters(refs, traj)
    reps = repeat_values(records, judgments, refs, encounters)
    cells = {k: sum(v) / len(v) for k, v in reps.items()}
    out = {"contrasts": {}}
    for name, weights in CONTRASTS.items():
        d = contrast_diffs(cells, encounters, weights)
        out["contrasts"][name] = {**two_way(d, traj, enc), "ci95_trajectory_bootstrap":
                                  cluster_interval(by_trajectory(d, traj))}
    chunk_hit = {e: v > 0 for e, v in evidence_recall(records, refs, encounters).items()}
    q_hit = quote_hits(records, refs, encounters)
    changed = sorted(e for e in encounters if chunk_hit.get(e, False) != q_hit.get(e, False))
    out["hit_rules"] = {
        "chunk": {"n_hit": sum(chunk_hit.get(e, False) for e in encounters)},
        "quote": {"n_hit": sum(q_hit.get(e, False) for e in encounters),
                  "changed_status": changed},
    }
    for rule, hits in (("chunk", chunk_hit), ("quote", q_hit)):
        for subset, want in (("hit", True), ("miss", False)):
            out["hit_rules"][rule][subset] = split_report(
                cells, encounters, lambda e, h=hits, w=want: h.get(e, False) == w, traj, enc)
    consistency = {}
    for arm in ARMS:
        pairs = [v for (e, a), v in reps.items() if a == arm and len(v) == 2]
        consistency[arm] = {"cells_with_two_repeats": len(pairs),
                            "agree": sum(v[0] == v[1] for v in pairs),
                            "share": sum(v[0] == v[1] for v in pairs) / len(pairs)}
    out["repeat_consistency"] = consistency
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--out", required=True)
    args = p.parse_args()
    report = {"label": "EXPLORATORY post hoc sensitivity analyses (plan D3), not pre-registered;"
                       " automated evaluation on synthetic cases",
              "method": "two-way cluster-robust SE (trajectory x question), normal 95% CI, "
                        "G/(G-1) per dimension; trajectory bootstrap as in STAT-04",
              "judges": {j: analyze(j, e) for j, e in JUDGES.items()}}
    out = ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1) + "\n")
    f = lambda c: f"[{c[0]:+.2f}, {c[1]:+.2f}]"  # noqa: E731
    for j, res in report["judges"].items():
        print(f"== {j}")
        for name, c in res["contrasts"].items():
            print(f"{name:14s} {c['estimate']:+.3f} boot {f(c['ci95_trajectory_bootstrap'])} "
                  f"two-way {f(c['ci95_two_way'])} x{c['inflation']:.2f} "
                  f"(T={c['clusters']['trajectory']}, Q={c['clusters']['question']})")
        hr = res["hit_rules"]
        print(f"hits: chunk {hr['chunk']['n_hit']}, quote {hr['quote']['n_hit']}, "
              f"changed {hr['quote']['changed_status']}")
        for rule in ("chunk", "quote"):
            for subset in ("hit", "miss"):
                s = hr[rule][subset]
                print(f"  {rule}/{subset} n={s['n_encounters']} " + " ".join(
                    f"{k} {s[k]['estimate']:+.2f} two-way {f(s[k]['ci95_two_way'])}"
                    for k in SPLIT_CONTRASTS))
        print("repeat consistency", {a: round(v["share"], 3)
                                     for a, v in res["repeat_consistency"].items()})


if __name__ == "__main__":
    main()
