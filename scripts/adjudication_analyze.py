"""Blind stratified item adjudication (plan D2-b, AD-019): analysis.

Exploratory, post-freeze; no API calls. It refuses unless adjudication_ratings.json is committed
and unchanged in git. Per stratum: D (the judges disagree on satisfaction) gives the share where
the author's satisfaction matched Opus and the share where it matched Sol; A (they agree) gives the
share where the author agreed with both. Each comes with a Wilson 95% interval. The weighted
author-judge agreement over all items is sum_h w_h p_h, with variance sum_h w_h^2 p_h (1 - p_h) /
n_h, w_h = N_h / N, and a normal interval clipped to [0, 1]. No kappa: the sample is selected and
agreement is high. This is agreement with the checklist's author, not clinical validation. Usage:

    PYTHONPATH=src .venv/bin/python scripts/adjudication_analyze.py \
        --dir runs/exploratory/author-adjudication-2026-10-01
"""
import argparse
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

from audit_analyze import require_committed
from audit_sample import JUDGES, RUNS, read_jsonl

from glp1rag.analysis2x2 import select_judgments

ROOT = Path(__file__).resolve().parents[1]
SAT = ("present", "partial", "yes")
Z = 1.959964


def wilson(k: int, n: int) -> list[float] | None:
    if not n:
        return None
    p = k / n
    centre = (p + Z * Z / (2 * n)) / (1 + Z * Z / n)
    half = Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n)) / (1 + Z * Z / n)
    return [max(0.0, centre - half), min(1.0, centre + half)]


def share(k: int, n: int) -> dict:
    return {"k": k, "n": n, "share": k / n if n else None, "wilson95": wilson(k, n)}


def weighted(p: dict[str, float], n: dict[str, int], sizes: dict[str, int]) -> dict:
    total = sum(sizes.values())
    w = {h: sizes[h] / total for h in sizes}
    est = sum(w[h] * p[h] for h in sizes)
    var = sum(w[h] ** 2 * p[h] * (1 - p[h]) / n[h] for h in sizes)
    se = math.sqrt(var)
    return {"estimate": est, "se": se,
            "ci95": [max(0.0, est - Z * se), min(1.0, est + Z * se)], "weights": w}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--dir", required=True)
    args = p.parse_args()
    d = ROOT / args.dir
    ratings_sha, ratings_commit = require_committed(d / "adjudication_ratings.json")
    ratings = json.loads((d / "adjudication_ratings.json").read_text())
    meta = json.loads((d / "key.json").read_text())
    items_sha = hashlib.sha256(json.dumps(json.loads((d / "items.json").read_text()),
                                          ensure_ascii=False, indent=1).encode()).hexdigest()
    if not items_sha.startswith(ratings["items_sha256_prefix"]):
        raise SystemExit("refused: the ratings were made on another items file")
    judged = {}
    for judge, effort in JUDGES.items():
        every = [j for run in RUNS for j in read_jsonl(ROOT / run / "judgments" / f"{judge}.jsonl")]
        sel, _ = select_judgments(every, id_field="record_id", model=judge, effort=effort,
                                  prompt_hash=None, allow_mock=False)
        judged[judge] = {j["record_id"]: j for j in sel if j["status"] == "ok"}
    rows = []
    for k in meta["key"]:
        r = ratings["ratings"].get(k["adjudication_id"], {})
        if not r.get("verdict"):
            continue
        v = {j: judged[j][k["record_id"]]["verdicts"][k["item_id"]]["verdict"] for j in JUDGES}
        rows.append({**k, "author": r["verdict"], "opus": v["claude-opus-5-5"],
                     "sol": v["gpt-6.1-sol"], "comment": r.get("comment", "")})
    by = {h: [x for x in rows if x["stratum"] == h] for h in ("D", "A")}

    def sat(v):
        return v in SAT

    out = {"label": meta["label"], "ratings_sha256": ratings_sha, "ratings_commit": ratings_commit,
           "items_sha256": items_sha, "stratum_sizes": meta["stratum_sizes"],
           "n_rated": {h: len(v) for h, v in by.items()},
           "rating_minutes_total": round(sum(r.get("seconds", 0) for r in
                                             ratings["ratings"].values()) / 60, 1)}
    D, A = by["D"], by["A"]
    out["D"] = {
        "sided_with_opus_sat": share(sum(sat(x["author"]) == sat(x["opus"]) for x in D), len(D)),
        "sided_with_sol_sat": share(sum(sat(x["author"]) == sat(x["sol"]) for x in D), len(D)),
        "full_scale_matches_opus": share(sum(x["author"] == x["opus"] for x in D), len(D)),
        "full_scale_matches_sol": share(sum(x["author"] == x["sol"] for x in D), len(D)),
        "full_scale_matches_neither": share(sum(x["author"] not in (x["opus"], x["sol"])
                                                for x in D), len(D)),
    }
    out["A"] = {
        "agreed_with_both_sat": share(sum(sat(x["author"]) == sat(x["opus"]) for x in A), len(A)),
        "full_scale_matches_opus": share(sum(x["author"] == x["opus"] for x in A), len(A)),
    }
    n = {"D": len(D), "A": len(A)}
    if all(n.values()):
        for judge in ("opus", "sol"):
            ph = {h: sum(sat(x["author"]) == sat(x[judge]) for x in by[h]) / n[h] for h in n}
            out[f"weighted_agreement_{judge}_sat"] = weighted(ph, n, meta["stratum_sizes"])
    out["author_vs_opus_disagreements_by_type"] = dict(Counter(
        x["type"] for x in rows if sat(x["author"]) != sat(x["opus"])))
    out["author_vs_opus_disagreements_by_arm"] = dict(Counter(
        x["arm"] for x in rows if sat(x["author"]) != sat(x["opus"])))
    out["rows"] = rows
    (d / "analysis.json").write_text(json.dumps(out, indent=1) + "\n")
    show = {k: v for k, v in out.items() if k != "rows"}
    print(json.dumps(show, indent=1))


if __name__ == "__main__":
    main()
