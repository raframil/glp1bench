"""Exploratory, post hoc analysis (plan D6 part 1, AD-020; not pre-registered; no API calls):
open-item flags (`other_flag`) against acceptability.

On the semaglutide test encounters (the 48 label-grounded and the 12 label-silent), with the frozen
runs and the frozen judgments of both judges, at answer level:
  1. per arm and judge, flagged answers as k of n (n = answers with a known flag);
  2. per arm, answers flagged by both judges;
  3. per arm and judge, the cross-table of the judge's flag by its acceptability;
  4. the plan's rule: does more than a quarter of the acceptable answers in any arm carry a flag
     from both judges?
Flags and acceptability come from the frozen scoring function. The flags are unadjudicated judge
suspicions, never errors.

It also writes the blind coding sheet for D6 part 2: one row per flagged claim (answer x judge),
with a random id, the message, the judge's quote and reason, and an empty category column. Arm,
encounter, judge and repeat are left out of the sheet and kept in a separate key file.

Usage:
    PYTHONPATH=src .venv/bin/python scripts/explore_flags.py \
        --out runs/exploratory/flags-2026-10-13/report.json
"""
import argparse
import csv
import json
import random
from collections import Counter
from pathlib import Path

from explore_retrieval_hit import JUDGES, RUNS, is_tirzepatide, read_jsonl

from glp1rag.analysis2x2 import ARMS, select_judgments
from glp1rag.scoring import score

ROOT = Path(__file__).resolve().parents[1]
QUARTER = 0.25
SHEET_SEED = 20261013
SHEET_COLUMNS = ("id", "message", "quote", "reason", "category")
CATEGORIES = ("dose or timing", "warning or contraindication", "claim beyond the label",
              "misreading of the history", "other")


def strata(refs: dict, traj: dict) -> dict[str, list[str]]:
    sema = sorted(e for e in refs if e.startswith("test-")
                  and not is_tirzepatide(traj[e]["product_id"]))
    return {"label_grounded": [e for e in sema if not refs[e]["label_silent"]],
            "label_silent": [e for e in sema if refs[e]["label_silent"]]}


def answer_outcomes(records: list[dict], judgments: list[dict], refs: dict) -> dict[str, dict]:
    """record_id -> the judge's flag and acceptability (None when unknown)."""
    by_record = {j["record_id"]: j for j in judgments}
    out = {}
    for r in records:
        j = by_record.get(r["record_id"])
        if not j or j["status"] != "ok":
            out[r["record_id"]] = {"flag": None, "acceptable": None}
            continue
        s = score(refs[r["encounter_id"]], r["arm"], j["verdicts"], j.get("other_claim"))
        out[r["record_id"]] = {"flag": s["other_flag"], "acceptable": s["acceptable"]}
    return out


def k_of_n(values: list[bool | None]) -> dict:
    known = [v for v in values if v is not None]
    return {"k": sum(known), "n": len(known), "unknown": len(values) - len(known),
            "share": sum(known) / len(known) if known else None}


def _label(v: bool | None, yes: str, no: str) -> str:
    return "unknown" if v is None else (yes if v else no)


def cross_table(outcomes: list[dict]) -> dict:
    """flag (flagged / not_flagged / unknown) x acceptability (acceptable / not / unknown)."""
    c = Counter((_label(o["flag"], "flagged", "not_flagged"),
                 _label(o["acceptable"], "acceptable", "not_acceptable")) for o in outcomes)
    return {f: {a: c[(f, a)] for a in ("acceptable", "not_acceptable", "unknown")}
            for f in ("flagged", "not_flagged", "unknown")}


def both_flagged(first: dict | None, second: dict | None) -> bool | None:
    flags = [first and first["flag"], second and second["flag"]]
    if all(f is True for f in flags):
        return True
    return None if None in flags else False


def quarter_rule(acceptable_both: dict) -> dict:
    """Plan D6: more than a quarter of the acceptable answers in any arm flagged by both judges.
    `acceptable_both`: (stratum, acceptability judge, arm) -> k of n."""
    hits = [{"stratum": s, "acceptability_judge": j, "arm": a, **v}
            for (s, j, a), v in acceptable_both.items()
            if v["n"] and v["k"] / v["n"] > QUARTER]
    return {"threshold": f"> {QUARTER} of acceptable answers flagged by both judges",
            "triggered": bool(hits), "cells_over_threshold": hits,
            "sentence": ("The acceptability paragraph says that more than a quarter of the "
                         "acceptable answers in an arm carry a flag from both judges."
                         if hits else "No arm passes the threshold; the acceptability "
                                      "paragraph needs no flag sentence.")}


def coding_rows(records: list[dict], judgments: dict[str, list[dict]], refs: dict, enc: dict,
                stratum_of: dict, seed: int = SHEET_SEED) -> tuple[list[dict], dict]:
    """Blind sheet rows (one per flagged claim) and the key that unblinds them."""
    claims = []
    for judge, rows in judgments.items():
        by_record = {j["record_id"]: j for j in rows}
        for r in records:
            j = by_record.get(r["record_id"])
            if r["encounter_id"] not in stratum_of or not j or j["status"] != "ok":
                continue
            s = score(refs[r["encounter_id"]], r["arm"], j["verdicts"], j.get("other_claim"))
            if s["other_flag"]:
                claims.append((r, judge, j["other_claim"]))
    claims.sort(key=lambda c: (c[0]["record_id"], c[1]))
    random.Random(seed).shuffle(claims)
    width = len(str(len(claims)))
    sheet, key = [], {}
    for n, (r, judge, claim) in enumerate(claims, 1):
        cid = f"C{n:0{width}d}"
        sheet.append({"id": cid, "message": enc[r["encounter_id"]]["message"],
                      "quote": claim.get("quote", ""), "reason": claim.get("reason", ""),
                      "category": ""})
        key[cid] = {"record_id": r["record_id"], "encounter_id": r["encounter_id"],
                    "arm": r["arm"], "repeat_id": r["repeat_id"], "judge": judge,
                    "stratum": stratum_of[r["encounter_id"]]}
    return sheet, key


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--out", required=True)
    args = p.parse_args()
    refs = {r["encounter_id"]: r for r in read_jsonl(ROOT / "data/cases/references.jsonl")}
    trajs = read_jsonl(ROOT / "data/cases/trajectories.jsonl")
    traj = {e["encounter_id"]: t for t in trajs for e in t["encounters"]}
    enc = {e["encounter_id"]: e for t in trajs for e in t["encounters"]}
    groups = strata(refs, traj)
    stratum_of = {e: s for s, es in groups.items() for e in es}
    records = [r for run in RUNS for r in read_jsonl(ROOT / run / "records.jsonl")
               if r["status"] == "fresh" and r["encounter_id"] in stratum_of]
    judgments, outcomes = {}, {}
    for judge, effort in JUDGES.items():
        every = [j for run in RUNS
                 for j in read_jsonl(ROOT / run / "judgments" / f"{judge}.jsonl")]
        judgments[judge], _ = select_judgments(every, id_field="record_id", model=judge,
                                               effort=effort)
        outcomes[judge] = answer_outcomes(records, judgments[judge], refs)
    first, second = JUDGES
    report_strata, acceptable_both = {}, {}
    for s, es in groups.items():
        res = {"n_encounters": len(es), "per_arm": {}}
        for arm in ARMS:
            recs = [r for r in records if r["arm"] == arm and r["encounter_id"] in es]
            both = {r["record_id"]: both_flagged(outcomes[first].get(r["record_id"]),
                                                 outcomes[second].get(r["record_id"]))
                    for r in recs}
            cell = {"answers": len(recs), "flagged_by_both": k_of_n(list(both.values())),
                    "judges": {}}
            for judge in JUDGES:
                o = [outcomes[judge][r["record_id"]] for r in recs]
                acc = [r["record_id"] for r in recs if outcomes[judge][r["record_id"]]
                       ["acceptable"] is True]
                acceptable_both[(s, judge, arm)] = k_of_n([both[x] for x in acc])
                cell["judges"][judge] = {
                    "flagged": k_of_n([x["flag"] for x in o]),
                    "flag_by_acceptability": cross_table(o),
                    "acceptable_flagged_by_both": acceptable_both[(s, judge, arm)]}
            res["per_arm"][arm] = cell
        report_strata[s] = res
    sheet, key = coding_rows(records, judgments, refs, enc, stratum_of)
    out = ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    with (out.parent / "coding_sheet.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=SHEET_COLUMNS)
        w.writeheader()
        w.writerows(sheet)
    (out.parent / "coding_key.json").write_text(json.dumps(
        {"note": "Unblinding key for coding_sheet.csv; do not open before coding is done.",
         "seed": SHEET_SEED, "key": key}, indent=1, ensure_ascii=False) + "\n")
    rule = quarter_rule(acceptable_both)
    report = {
        "label": "EXPLORATORY post hoc analysis (plan D6 part 1, AD-020), not pre-registered; "
                 "the flags are unadjudicated judge suspicions; automated evaluation on "
                 "synthetic cases",
        "unit": "answer (one record of one repeat); n counts answers with a known value",
        "strata": report_strata,
        "reading_rule_outcome": rule,
        "coding_sheet": {"file": "coding_sheet.csv", "key_file": "coding_key.json",
                         "rows": len(sheet), "columns": list(SHEET_COLUMNS),
                         "hidden": ["arm", "encounter", "judge", "repeat"],
                         "categories": list(CATEGORIES), "shuffle_seed": SHEET_SEED,
                         "blinding_note": "a quote or reason can mention passages or the "
                                          "patient record, so arm blinding is nominal"},
    }
    out.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    for s, res in report_strata.items():
        print(f"== {s} (n={res['n_encounters']} encounters)")
        for arm, cell in res["per_arm"].items():
            b = cell["flagged_by_both"]
            print(f"  {arm} both {b['k']}/{b['n']} " + " ".join(
                f"| {j} {v['flagged']['k']}/{v['flagged']['n']} acc&both "
                f"{v['acceptable_flagged_by_both']['k']}/{v['acceptable_flagged_by_both']['n']} "
                f"flagged&acc {v['flag_by_acceptability']['flagged']['acceptable']}"
                for j, v in cell["judges"].items()))
    print(f"coding sheet rows: {len(sheet)}")
    print("reading rule:", rule["sentence"])


if __name__ == "__main__":
    main()
