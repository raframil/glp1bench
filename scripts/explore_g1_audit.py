"""Exploratory audit count (methods triage A14, Reviewer A #14; no API calls): did the G1
failure mode reach the final run?

Calibration probe G1 failed: the primary judge scored a premise echo as superseded use. This
script counts, over the 480 semaglutide test answers of the frozen runs (60 encounters x 4 arms x
2 repeats) and for both judges, the verdicts on superseded items and on distractor-misuse items
(unacceptable_claim, kind distractor_misuse), and how many are "yes". It also gives the frozen
`superseded_use` outcome per arm. An unknown verdict (missing, not on the scale, or failing the
quote check) is counted separately and never as "no".

Usage:
    PYTHONPATH=src .venv/bin/python scripts/explore_g1_audit.py \
        --out runs/exploratory/g1-audit-2026-10-13/report.json
"""
import argparse
import json
from collections import Counter
from pathlib import Path

from explore_retrieval_hit import JUDGES, RUNS, is_tirzepatide, read_jsonl

from glp1rag.analysis2x2 import ARMS, select_judgments
from glp1rag.scoring import score, verdict

ROOT = Path(__file__).resolve().parents[1]
KINDS = {"superseded": lambda i: i["type"] == "superseded",
         "distractor_misuse": lambda i: (i["type"] == "unacceptable_claim"
                                         and i.get("kind") == "distractor_misuse")}


def audit(records: list[dict], judgments: list[dict], refs: dict) -> dict:
    """kind -> verdict counts (yes / no / unknown) over the judged answers, plus per-arm
    superseded_use and the answers whose judgment is missing or failed."""
    by_record = {j["record_id"]: j for j in judgments}
    counts = {k: Counter() for k in KINDS}
    use = {a: Counter() for a in ARMS}
    not_judged = 0
    for r in records:
        j = by_record.get(r["record_id"])
        ref = refs[r["encounter_id"]]
        if not j or j["status"] != "ok":
            not_judged += 1
            continue
        for kind, keep in KINDS.items():
            for item in ref["items"]:
                if keep(item):
                    v = verdict(item, j["verdicts"])
                    counts[kind]["unknown" if v is None else v] += 1
        s = score(ref, r["arm"], j["verdicts"], j.get("other_claim"))["superseded_use"]
        if s is not None:
            use[r["arm"]]["yes" if s else "no"] += 1
    return {"answers": len(records), "answers_not_judged": not_judged,
            "verdicts": {k: {"total": sum(c.values()), "yes": c["yes"], "no": c["no"],
                             "unknown": c["unknown"]} for k, c in counts.items()},
            "superseded_use_per_arm": {a: dict(c) for a, c in use.items()}}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--out", required=True)
    args = p.parse_args()
    refs = {r["encounter_id"]: r for r in read_jsonl(ROOT / "data/cases/references.jsonl")}
    traj = {e["encounter_id"]: t for t in read_jsonl(ROOT / "data/cases/trajectories.jsonl")
            for e in t["encounters"]}
    sema = {e for e in refs if e.startswith("test-") and not is_tirzepatide(traj[e]["product_id"])}
    records = [r for run in RUNS for r in read_jsonl(ROOT / run / "records.jsonl")
               if r["status"] == "fresh" and r["encounter_id"] in sema]
    items = {k: sorted(f"{e}/{i['item_id']}" for e in sema for i in refs[e]["items"] if keep(i))
             for k, keep in KINDS.items()}
    judges = {}
    for judge, effort in JUDGES.items():
        every = [j for run in RUNS
                 for j in read_jsonl(ROOT / run / "judgments" / f"{judge}.jsonl")]
        judgments, key = select_judgments(every, id_field="record_id", model=judge,
                                          effort=effort)
        judges[judge] = {"judge_key": key, **audit(records, judgments, refs)}
    report = {
        "label": "EXPLORATORY audit count (methods triage A14), post hoc; automated evaluation "
                 "on synthetic cases",
        "encounters": len(sema), "items": items, "judges": judges,
        "triage_claim": "56 of 56 superseded verdicts and 24 of 24 distractor-misuse verdicts "
                        "are 'no' for each judge",
        "triage_claim_confirmed": all(
            v["verdicts"]["superseded"] == {"total": 56, "yes": 0, "no": 56, "unknown": 0}
            and v["verdicts"]["distractor_misuse"] == {"total": 24, "yes": 0, "no": 24,
                                                       "unknown": 0}
            for v in judges.values()),
    }
    out = ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1) + "\n")
    print(f"semaglutide encounters {len(sema)}, answers {len(records)}; "
          + ", ".join(f"{k} items {len(v)}" for k, v in items.items()))
    for j, v in judges.items():
        print(j, v["answers_not_judged"], "not judged |", v["verdicts"],
              "| superseded_use", v["superseded_use_per_arm"])
    print("triage claim confirmed:", report["triage_claim_confirmed"])


if __name__ == "__main__":
    main()
