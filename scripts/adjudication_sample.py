"""Blind stratified item adjudication (plan D2-b, AD-019): draw the items and build the page.

Exploratory, post-freeze; no API calls. Population: every checklist item of the semaglutide test
answers with a known verdict from both judges (the 2,712 pairs of the frozen agreement.json).
Strata: D = the judges disagree on satisfaction (present, partial or yes); A = they agree. Draws
30 items from D and 20 from A at random (seeded) and writes, in --out:
  key.json    item id -> record, item, stratum, stratum sizes. The rater must not open it, the
              judgments or the case files before the completed ratings are committed.
  items.json  what the rater sees, in shuffled order: date, message, answer with [E#] markers
              stripped, and ONE checklist item as the judge receives it.
  adjudication.html  a self-contained one-item-per-screen page with keyboard shortcuts.
Usage:

    PYTHONPATH=src .venv/bin/python scripts/adjudication_sample.py \
        --out runs/exploratory/author-adjudication-2026-10-01
"""
import argparse
import hashlib
import json
import random
from pathlib import Path

from glp1rag.analysis2x2 import TIRZEPATIDE, select_judgments
from glp1rag.judge import checklist_items, strip_markers
from glp1rag.scoring import verdict

ROOT = Path(__file__).resolve().parents[1]
RUNS = ["runs/frozen/final-2026-09-30", "runs/frozen/final-2026-09-30-retry1"]
JUDGES = {"claude-opus-5-5": "low", "gpt-6.1-sol": "medium"}
SEED, N_D, N_A = 20261001, 30, 20
SAT = ("present", "partial", "yes")
TEMPLATE = ROOT / "scripts" / "adjudication_page.html"


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def population(records, refs, trajectories, judged) -> list[dict]:
    """Item pairs as in analysis2x2.agreement: semaglutide answers judged ok by both judges and
    items with a known verdict from both."""
    tirz = {t["trajectory_id"] for t in trajectories if t["product_id"] in TIRZEPATIDE}
    a, b = judged["claude-opus-5-5"], judged["gpt-6.1-sol"]
    arm_of = {r["record_id"]: r for r in records}
    out = []
    for rid in sorted(set(a) & set(b) & set(arm_of)):
        ref = refs[a[rid]["encounter_id"]]
        if ref["trajectory_id"] in tirz:
            continue
        for item in ref["items"]:
            va, vb = verdict(item, a[rid]["verdicts"]), verdict(item, b[rid]["verdicts"])
            if va is None or vb is None:
                continue
            out.append({"record_id": rid, "encounter_id": a[rid]["encounter_id"],
                        "arm": arm_of[rid]["arm"], "item_id": item["item_id"],
                        "type": item["type"],
                        "stratum": "A" if (va in SAT) == (vb in SAT) else "D"})
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--out", required=True)
    args = p.parse_args()
    refs = {r["encounter_id"]: r for r in read_jsonl(ROOT / "data/cases/references.jsonl")}
    trajectories = read_jsonl(ROOT / "data/cases/trajectories.jsonl")
    enc = {e["encounter_id"]: e for t in trajectories for e in t["encounters"]}
    records = [r for run in RUNS for r in read_jsonl(ROOT / run / "records.jsonl")]
    by_id = {r["record_id"]: r for r in records}
    judged = {}
    for judge, effort in JUDGES.items():
        every = [j for run in RUNS for j in read_jsonl(ROOT / run / "judgments" / f"{judge}.jsonl")]
        sel, _ = select_judgments(every, id_field="record_id", model=judge, effort=effort,
                                  prompt_hash=None, allow_mock=False)
        judged[judge] = {j["record_id"]: j for j in sel if j["status"] == "ok"}
    pop = population(records, refs, trajectories, judged)
    strata = {s: [x for x in pop if x["stratum"] == s] for s in ("D", "A")}
    rng = random.Random(SEED)
    sample = rng.sample(strata["D"], N_D) + rng.sample(strata["A"], N_A)
    rng.shuffle(sample)
    key, items = [], []
    for n, x in enumerate(sample, 1):
        aid = f"I{n:02d}"
        e = enc[x["encounter_id"]]
        item = next(i for i in checklist_items(refs[x["encounter_id"]]) if i["id"] == x["item_id"])
        key.append({"adjudication_id": aid, **x})
        items.append({"adjudication_id": aid, "date": e["date"], "message": e["message"],
                      "answer": strip_markers(by_id[x["record_id"]]["answer"]), "item": item})
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    meta = {"label": "EXPLORATORY post-freeze blind stratified item adjudication (plan D2-b, "
                     "AD-019): agreement with the checklist author, not clinical validation",
            "seed": SEED, "population": len(pop),
            "stratum_sizes": {s: len(v) for s, v in strata.items()},
            "sample_sizes": {"D": N_D, "A": N_A}, "runs": RUNS, "judges": JUDGES}
    (out / "key.json").write_text(json.dumps({**meta, "key": key}, indent=1) + "\n")
    blob = json.dumps(items, ensure_ascii=False, indent=1)
    (out / "items.json").write_text(blob + "\n")
    sha = hashlib.sha256(blob.encode()).hexdigest()
    page = TEMPLATE.read_text().replace("__ITEMS_SHA__", sha[:12]).replace(
        "__ITEMS__", blob.replace("</", "<\\/"))
    (out / "adjudication.html").write_text(page)
    print(json.dumps({**meta, "items_sha256": sha, "out": str(out)}, indent=1))


if __name__ == "__main__":
    main()
