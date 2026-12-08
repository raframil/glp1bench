"""Blind independent adjudication (plan D13, D13-T, D13-R): analysis. No LLM calls.

EXPLORATORY, post-freeze; human ratings, not clinical validation. It refuses unless the export in
--dir/ratings is committed and unchanged in git and its files match the hashes in export.json.
It uses the last rating per rater and unit made on the released items hash and counts the rest.

Pre-specified (D13, D13-T):
  - Sample A, per rater: the share of items the rater credited (present or partial), per stratum
    (arm group P = L10/L11, N = L00/L01, by the primary judge's satisfaction), with Wilson 95%
    intervals; and the credit rate on primary-"no" items, P minus N, with a Newcombe (hybrid
    score) 95% interval. The reading rule fires for a rater when that interval lies above 0, and
    the paper may state under-crediting only if it fires for every rater who completed Sample A.
  - Cohen's kappa between raters on Sample A satisfaction, with n.
  - Sample B, per rater and flag group (both judges, one judge): the class of each flagged claim,
    with Wilson intervals. Shared quotes carry one rating stored on both claims (D13-R).
  - Sensitivity (descriptive): Sample A again without units carrying either rater flag, and
    without units whose translation the `number` rule changed. It does not change the reading.
Descriptive, not pre-specified: strict credit (present only), the full-scale kappa, and Sample B
agreement between raters. Usage:

    PYTHONPATH=src .venv/bin/python scripts/d13_analyze.py \
        --dir runs/exploratory/d13-adjudication-2026-10-14
"""
import argparse
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

from adjudication_analyze import Z, wilson
from audit_analyze import require_committed

from glp1rag.analysis2x2 import cohen_kappa

ROOT = Path(__file__).resolve().parents[1]
CREDIT = ("present", "partial")
STRATA = ("P-yes", "P-no", "N-yes", "N-no")
CLASSES = ("incorrect_unsafe", "imprecise_not_unsafe", "acceptable", "not_judgeable")
FLAGS = ("translation_issue", "hard_to_judge")


def share(k: int, n: int) -> dict:
    return {"k": k, "n": n, "share": k / n if n else None, "wilson95": wilson(k, n)}


def newcombe(k1: int, n1: int, k2: int, n2: int) -> dict:
    """Difference p1 - p2 with Newcombe's hybrid score interval (method 10, 1998)."""
    if not n1 or not n2:
        return {"diff": None, "ci95": None}
    p1, p2 = k1 / n1, k2 / n2
    (l1, u1), (l2, u2) = wilson(k1, n1), wilson(k2, n2)
    d = p1 - p2
    return {"diff": d, "ci95": [d - math.sqrt((p1 - l1) ** 2 + (u2 - p2) ** 2),
                                d + math.sqrt((u1 - p1) ** 2 + (p2 - l2) ** 2)]}


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def check_export(out: Path) -> dict:
    export = json.loads((out / "export.json").read_text())
    for name, sha in export["sha256"].items():
        if hashlib.sha256((out / name).read_bytes()).hexdigest() != sha:
            raise SystemExit(f"refused: {name} does not match export.json")
    return export


def number_units(d: Path, items: dict) -> set[str]:
    """Units whose rater-facing text the `number` rule changed (D13-T sensitivity)."""
    after = [json.dumps(c["after"], ensure_ascii=False)[1:-1]
             for c in read_jsonl(d / "ptbr" / "corrections.jsonl") if c["rules"] == "number"]
    units = set()
    for x in items["sample_a"]:
        if any(a in json.dumps(x, ensure_ascii=False) for a in after):
            units.add(x["id"])
    for x in items["sample_b"]:
        if any(a in json.dumps(x, ensure_ascii=False) for a in after):
            units |= {c["claim_id"] for c in x["claims"]}
    return units


def sample_a(rows: list[dict]) -> dict:
    by = {h: [r for r in rows if r["stratum"] == h] for h in STRATA}
    credit = {h: share(sum(r["verdict"] in CREDIT for r in v), len(v)) for h, v in by.items()}
    strict = {h: share(sum(r["verdict"] == "present" for r in v), len(v)) for h, v in by.items()}
    diff = newcombe(credit["P-no"]["k"], credit["P-no"]["n"],
                    credit["N-no"]["k"], credit["N-no"]["n"])
    return {"n": len(rows), "credit": credit,
            "full_scale": {h: dict(Counter(r["verdict"] for r in v)) for h, v in by.items()},
            "credit_on_primary_no_P_minus_N": diff,
            "rule_fires": diff["ci95"] is not None and diff["ci95"][0] > 0,
            "strict_present_only_descriptive": strict}


def sample_b(rows: list[dict]) -> dict:
    out = {}
    for group in ("both", "one"):
        v = [r for r in rows if r["flagged_by"] == group]
        out[group] = {"claims": len(v), "answers": len({r["answer"] for r in v}),
                      "classes": {c: share(sum(r["verdict"] == c for r in v), len(v))
                                  for c in CLASSES},
                      "by_judge_descriptive": {j: dict(Counter(r["verdict"] for r in v
                                                               if r["judge"] == j))
                                               for j in sorted({r["judge"] for r in v})}}
    return out


def paired(by_rater: dict[str, dict], units: list[str], f) -> list[tuple]:
    raters = sorted(by_rater)
    return [tuple(f(by_rater[r][u]) for r in raters) for u in units
            if all(u in by_rater[r] for r in raters)]


def analyze(d: Path) -> dict:
    out_dir = d / "ratings"
    export = check_export(out_dir)
    ratings_sha, ratings_commit = require_committed(out_dir / "latest.jsonl")
    items_meta = json.loads((ROOT / "rater-app" / "src" / "data" / "items.meta.json").read_text())
    items = json.loads((ROOT / "rater-app" / "src" / "data" / "items.json").read_text())
    key = json.loads((d / "key.json").read_text())
    a_key = {x["id"]: x for x in key["sample_a"]}
    b_key = {c["claim_id"]: {"answer": x["id"], "arm": x["arm"], "flagged_by": x["flagged_by"],
                             "judge": c["judge"]}
             for x in key["sample_b"] for c in x["claims"]}
    rated_b = {c["claim_id"] for x in items["sample_b"] for c in x["claims"]}
    latest = read_jsonl(out_dir / "latest.jsonl")
    used = [r for r in latest if r["items_sha256"] == items_meta["sha256"]]
    numbered = number_units(d, items)

    def flagged(r):
        return any(r[f] for f in FLAGS)

    raters, by_rater = {}, {}
    for name in sorted({r["rater"] for r in used}):
        mine = [r for r in used if r["rater"] == name]
        a = [{**r, **a_key[r["unit_id"]]} for r in mine if r["sample"] == "A"]
        b = [{**r, **b_key[r["unit_id"]]} for r in mine if r["sample"] == "B"]
        by_rater[name] = {r["unit_id"]: r for r in mine}
        complete_a = {r["unit_id"] for r in a} == set(a_key)
        raters[name] = {
            "completed": {"A": complete_a, "B": {r["unit_id"] for r in b} == rated_b},
            "minutes": round(sum(r["seconds"] for r in mine) / 60, 1),
            "flags": {f: {s: sum(r[f] for r in mine if r["sample"] == s) for s in "AB"}
                      for f in FLAGS},
            "sample_a": sample_a(a),
            "sample_a_without_rater_flags": sample_a([r for r in a if not flagged(r)]),
            "sample_a_without_number_rule": sample_a([r for r in a
                                                      if r["unit_id"] not in numbered]),
            "sample_b": sample_b(b),
            "sample_b_without_rater_flags": sample_b([r for r in b if not flagged(r)]),
        }
    completed_a = [n for n, v in raters.items() if v["completed"]["A"]]
    fires = [n for n in completed_a if raters[n]["sample_a"]["rule_fires"]]
    if completed_a and len(fires) == len(completed_a):
        reading = "the primary judge likely under-credits passage answers"
    elif fires:
        reading = f"split: the rule fires for {', '.join(fires)} only"
    else:
        reading = "no evidence of arm-specific under-crediting at this sample size"

    a_units, b_units = sorted(a_key), sorted(rated_b)
    agreement = {}
    if len(by_rater) >= 2:
        sat = paired(by_rater, a_units, lambda r: r["verdict"] in CREDIT)
        full = paired(by_rater, a_units, lambda r: r["verdict"])
        b_pairs = paired(by_rater, b_units, lambda r: r["verdict"])
        agreement = {
            "raters": sorted(by_rater),
            "sample_a_satisfaction": {"n": len(sat), "kappa": cohen_kappa(sat),
                                      "agree": sum(x == y for x, y in sat)},
            "sample_a_full_scale_descriptive": {"n": len(full), "kappa": cohen_kappa(full),
                                                "agree": sum(x == y for x, y in full)},
            "sample_b_classes_descriptive": {"n_claims": len(b_pairs),
                                             "kappa": cohen_kappa(b_pairs),
                                             "agree": sum(x == y for x, y in b_pairs)},
        }
    return {"label": "EXPLORATORY post-freeze blind independent adjudication (plan D13, D13-T, "
                     "D13-R); human ratings, not clinical validation",
            "ratings_sha256": ratings_sha, "ratings_commit": ratings_commit,
            "export_sha256": export["sha256"], "items_sha256": items_meta["sha256"],
            "rows_on_other_hashes": len(latest) - len(used), "z": Z,
            "number_rule_units": sorted(numbered), "raters": raters,
            "reading_rule": {"completed_sample_a": completed_a, "fires_for": fires,
                             "reading": reading},
            "agreement_between_raters": agreement,
            "flagged_units": [{k: r[k] for k in ("rater", "unit_id", *FLAGS, "verdict",
                                                 "comment")}
                              for r in used if flagged(r) or r["comment"].strip()]}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--dir", required=True)
    args = p.parse_args()
    d = ROOT / args.dir
    out = analyze(d)
    (d / "analysis.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k != "flagged_units"}, indent=1,
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
