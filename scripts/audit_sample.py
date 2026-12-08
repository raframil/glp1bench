"""Blind author audit (AD-019): draw the seeded sample and write the blind rating page.

Exploratory, post-freeze. It reads the frozen runs and judgments and sends no request to any
provider. Outputs (in --out):
  sample_key.json  audit id -> record id, arm, repeat, set (main / disagreement). The rater must
                   not open it before the completed ratings are committed.
  audit_items.json what the rater sees, in shuffled order: date, message, answer with [E#]
                   markers stripped, and the checklist items exactly as the judge receives them.
  audit.html       a self-contained rating page (saves to the browser, exports ratings JSON).

Sample (plan D2): every one of the 48 label-grounded semaglutide test encounters appears once in
the main sample, assigned at random to an arm (12 per arm, one random repeat). Six frozen-miss
encounters are assigned to L10 first (the omission probe). The judges' verdicts play no part in
the main sample. The disagreement set adds 10 other answers on which Opus and Sol disagree on
acceptability. Usage:

    PYTHONPATH=src .venv/bin/python scripts/audit_sample.py \
        --out runs/exploratory/author-audit-2026-10-01
"""
import argparse
import hashlib
import json
import random
from pathlib import Path

from glp1rag.analysis2x2 import select_judgments
from glp1rag.judge import checklist_items, strip_markers
from glp1rag.scoring import score

ROOT = Path(__file__).resolve().parents[1]
RUNS = ["runs/frozen/final-2026-09-30", "runs/frozen/final-2026-09-30-retry1"]
JUDGES = {"claude-opus-5-5": "low", "gpt-6.1-sol": "medium"}
ARMS = ("L00", "L10", "L01", "L11")
SEED, PER_ARM, MISS_IN_L10, N_DISAGREE, K = 20261001, 12, 6, 10, 6
TEMPLATE = ROOT / "scripts" / "audit_page.html"


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def primary(refs: dict, traj: dict) -> list[str]:
    return sorted(e for e, r in refs.items() if e.startswith("test-") and not r["label_silent"]
                  and not any(p in traj[e]["product_id"] for p in ("mounjaro", "zepbound")))


def is_miss(record: dict, ref: dict) -> bool:
    evidence = {x["chunk_id"] for i in ref["items"] for x in i.get("evidence", [])}
    return not evidence & {p["chunk_id"] for p in record["retrieval"]["selected"][:K]}


def acceptable(judgment: dict | None, ref: dict, arm: str):
    if not judgment or judgment["status"] != "ok":
        return None
    return score(ref, arm, judgment["verdicts"], judgment.get("other_claim"))["acceptable"]


def draw(records, refs, traj, judged, rng) -> list[tuple[str, dict]]:
    encounters = primary(refs, traj)
    by_cell = {}
    for r in records:
        by_cell.setdefault((r["encounter_id"], r["arm"]), []).append(r)
    misses = sorted({r["encounter_id"] for r in records
                     if r["arm"] == "L10" and r["encounter_id"] in encounters
                     and is_miss(r, refs[r["encounter_id"]])})
    probe = rng.sample(misses, MISS_IN_L10)
    rest = [e for e in encounters if e not in probe]
    rng.shuffle(rest)
    slots = ["L10"] * (PER_ARM - MISS_IN_L10) + [a for a in ARMS if a != "L10"
                                                 for _ in range(PER_ARM)]
    assignment = [(e, "L10") for e in probe] + list(zip(rest, slots, strict=True))
    main = []
    for eid, arm in sorted(assignment):
        cell = sorted(by_cell[(eid, arm)], key=lambda r: r["repeat_id"])
        main.append(("main", rng.choice(cell)))
    taken = {r["record_id"] for _, r in main}
    opus, sol = judged["claude-opus-5-5"], judged["gpt-6.1-sol"]
    disagree = sorted(r["record_id"] for r in records
                      if r["encounter_id"] in encounters and r["record_id"] not in taken
                      and None not in (a := acceptable(opus.get(r["record_id"]),
                                                       refs[r["encounter_id"]], r["arm"]),
                                       b := acceptable(sol.get(r["record_id"]),
                                                       refs[r["encounter_id"]], r["arm"]))
                      and a != b)
    by_id = {r["record_id"]: r for r in records}
    return main + [("disagreement", by_id[i]) for i in rng.sample(disagree, N_DISAGREE)], \
        len(disagree)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--out", required=True)
    args = p.parse_args()
    refs = {r["encounter_id"]: r for r in read_jsonl(ROOT / "data/cases/references.jsonl")}
    trajs = read_jsonl(ROOT / "data/cases/trajectories.jsonl")
    traj = {e["encounter_id"]: t for t in trajs for e in t["encounters"]}
    enc = {e["encounter_id"]: e for t in trajs for e in t["encounters"]}
    records = [r for run in RUNS for r in read_jsonl(ROOT / run / "records.jsonl")
               if r["status"] == "fresh"]
    judged = {}
    for judge, effort in JUDGES.items():
        every = [j for run in RUNS for j in read_jsonl(ROOT / run / "judgments" / f"{judge}.jsonl")]
        sel, _ = select_judgments(every, id_field="record_id", model=judge, effort=effort,
                                  prompt_hash=None, allow_mock=False)
        judged[judge] = {j["record_id"]: j for j in sel}
    rng = random.Random(SEED)
    sample, n_disagree_pool = draw(records, refs, traj, judged, rng)
    rng.shuffle(sample)
    key, items = [], []
    for n, (subset, r) in enumerate(sample, 1):
        aid = f"A{n:02d}"
        e = enc[r["encounter_id"]]
        key.append({"audit_id": aid, "set": subset, "record_id": r["record_id"],
                    "encounter_id": r["encounter_id"], "arm": r["arm"],
                    "repeat_id": r["repeat_id"]})
        checklist = checklist_items(refs[r["encounter_id"]])
        rng.shuffle(checklist)
        items.append({"audit_id": aid, "date": e["date"], "message": e["message"],
                      "answer": strip_markers(r["answer"]), "items": checklist})
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    meta = {"label": "EXPLORATORY post-freeze author audit (AD-019); author-judge agreement "
                     "on checklist application, not clinical validation",
            "seed": SEED, "n_main": sum(k["set"] == "main" for k in key),
            "n_disagreement": sum(k["set"] == "disagreement" for k in key),
            "disagreement_pool": n_disagree_pool, "runs": RUNS, "judges": JUDGES}
    (out / "sample_key.json").write_text(json.dumps({**meta, "key": key}, indent=1) + "\n")
    blob = json.dumps(items, ensure_ascii=False, indent=1)
    (out / "audit_items.json").write_text(blob + "\n")
    sha = hashlib.sha256(blob.encode()).hexdigest()
    page = TEMPLATE.read_text().replace("__ITEMS_SHA__", sha[:12]).replace(
        "__ITEMS__", blob.replace("</", "<\\/"))
    (out / "audit.html").write_text(page)
    print(json.dumps({**meta, "items_sha256": sha, "out": str(out)}, indent=1))


if __name__ == "__main__":
    main()
