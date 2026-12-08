"""Apply the D13-R scope rule to the D13 samples (plan D13-R, "Scope"). No API calls.

EXPLORATORY, post-freeze. Sample A is kept whole. Sample B keeps the first 10 answers flagged by
both judges and the first 5 flagged by one judge, in the seeded screen order (B01, B02, ...). The
rule reads only `flagged_by` from the key: no verdict, arm or rating enters the choice. Answer ids
keep their original numbers, so B ids have gaps. Each kept B answer also gets `history`: the
patient's record as the history arms give it to the model (prompts.history_block: the profile and
every event dated before the message; no answer, no evaluation field). It is shown on every B
screen, whatever the arm, so the rater can check claims about the record. Writes, in --dir:
  items_scoped.json  the English rater material that is translated, reviewed and rated
  scope.json         the rule, the kept and dropped B ids, the composition and the hashes
Usage:

    PYTHONPATH=src .venv/bin/python scripts/d13_scope.py \
        --dir runs/exploratory/d13-adjudication-2026-10-14
"""
import argparse
import hashlib
import json
from pathlib import Path

from glp1rag.cases import load_trajectories
from glp1rag.prompts import history_block

ROOT = Path(__file__).resolve().parents[1]
KEEP_B = {"both": 10, "one": 5}


def select_b(key_b: list[dict], keep: dict[str, int] = KEEP_B) -> list[str]:
    """The ids kept, in screen order: the first keep[group] answers of each flag group."""
    taken = {g: 0 for g in keep}
    out = []
    for x in key_b:
        g = x["flagged_by"]
        if taken[g] < keep[g]:
            taken[g] += 1
            out.append(x["id"])
    return out


def records(pair) -> tuple:
    trajectory, encounter = pair
    return trajectory, encounter.date


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--dir", required=True)
    args = p.parse_args()
    base = ROOT / args.dir
    key = json.loads((base / "key.json").read_text())
    items_path = base / "items.json"
    items = json.loads(items_path.read_text())
    kept = select_b(key["sample_b"])
    trajs = load_trajectories(ROOT / "data/cases/trajectories.jsonl")
    where = {e.encounter_id: (t, e) for t in trajs for e in t.encounters}
    enc_of = {x["id"]: x["encounter_id"] for x in key["sample_b"]}
    scoped = {"sample_a": items["sample_a"],
              "sample_b": [{**b, "history": history_block(*records(where[enc_of[b["id"]]]))}
                           for b in items["sample_b"] if b["id"] in kept]}
    out = base / "items_scoped.json"
    out.write_text(json.dumps(scoped, ensure_ascii=False, indent=1) + "\n")
    by_id = {x["id"]: x for x in key["sample_b"]}
    summary = {
        "label": "EXPLORATORY post-freeze; D13-R scope rule, fixed before any rating",
        "rule": "Sample A whole; Sample B: first 10 answers flagged by both judges and first 5 "
                "flagged by one judge, in screen order",
        "sample_a": len(scoped["sample_a"]),
        "sample_b_kept": kept,
        "sample_b_dropped": [x["id"] for x in key["sample_b"] if x["id"] not in kept],
        "sample_b_kept_by_flag": {g: sum(by_id[i]["flagged_by"] == g for i in kept)
                                  for g in KEEP_B},
        "sample_b_kept_claims": sum(len(b["claims"]) for b in scoped["sample_b"]),
        "sample_b_history": "prompts.history_block, shown on every B screen (D13-R)",
        "items_sha256": hashlib.sha256(items_path.read_bytes()).hexdigest(),
        "items_scoped_sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
    }
    (base / "scope.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
