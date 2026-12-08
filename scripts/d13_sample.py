"""Draw the D13 blind adjudication samples (plan D13 and D13-T; AD-020). No API calls.

EXPLORATORY, post-freeze. Frozen runs and frozen judgments, semaglutide test encounters.
- Sample A: core label-fact and history-application items. Strata: arm group (P = L10/L11,
  N = L00/L01) x the primary judge's satisfaction (yes = present, partial or yes). 10 items per
  stratum, seed 20261013, at most one item per answer. The rater sees what the judge sees: date,
  message, the answer with [E#] markers stripped, and one checklist item.
- Sample B: every answer flagged by both judges, plus a seeded draw of answers flagged by one
  judge, up to 30 answers. The rater sees the message, the answer, each flagged claim (quote and
  reason, judge not named, order shuffled) and the patient's label passages (the reference
  evidence chunks of the encounter).
Writes, in --out:
  key.json    unblinding key (arm, judge, verdicts, strata). The rater never sees it.
  items.json  the rater-facing material, in English, with its SHA-256 in key.json.
Usage:

    PYTHONPATH=src:scripts .venv/bin/python scripts/d13_sample.py \
        --out runs/exploratory/d13-adjudication-2026-10-14
"""
import argparse
import hashlib
import json
import random
from pathlib import Path

from adjudication_sample import JUDGES, RUNS, SAT, read_jsonl

from glp1rag.analysis2x2 import TIRZEPATIDE, select_judgments
from glp1rag.judge import checklist_items, strip_markers
from glp1rag.scoring import score, verdict

ROOT = Path(__file__).resolve().parents[1]
PRIMARY, SECONDARY = "claude-opus-5-5", "gpt-6.1-sol"
SEED, PER_STRATUM, MAX_B = 20261013, 10, 30
GROUP = {"L10": "P", "L11": "P", "L00": "N", "L01": "N"}
STRATA_A = (("P", True), ("P", False), ("N", True), ("N", False))


def in_scope(item: dict) -> bool:
    return (item["type"] == "label_fact" and item.get("core")) \
        or item["type"] == "history_application"


def sample_a(records: list[dict], refs: dict, primary: dict, rng: random.Random) -> list[dict]:
    pool = {s: [] for s in STRATA_A}
    for r in sorted(records, key=lambda r: r["record_id"]):
        j = primary.get(r["record_id"])
        if not j:
            continue
        for item in refs[r["encounter_id"]]["items"]:
            v = verdict(item, j["verdicts"]) if in_scope(item) else None
            if v is not None:
                pool[(GROUP[r["arm"]], v in SAT)].append(
                    {"record_id": r["record_id"], "encounter_id": r["encounter_id"],
                     "arm": r["arm"], "item_id": item["item_id"], "type": item["type"],
                     "primary_verdict": v})
    used, out = set(), []
    for s in STRATA_A:
        candidates = pool[s][:]
        rng.shuffle(candidates)
        picked = []
        for c in candidates:
            if c["record_id"] not in used and len(picked) < PER_STRATUM:
                used.add(c["record_id"])
                picked.append({**c, "stratum": f"{s[0]}-{'yes' if s[1] else 'no'}",
                               "stratum_size": len(pool[s])})
        out += picked
    return out


def sample_b(records: list[dict], refs: dict, judged: dict, rng: random.Random) -> list[dict]:
    flagged = []
    for r in sorted(records, key=lambda r: r["record_id"]):
        claims = []
        for judge in (PRIMARY, SECONDARY):
            j = judged[judge].get(r["record_id"])
            if j and score(refs[r["encounter_id"]], r["arm"], j["verdicts"],
                           j.get("other_claim"))["other_flag"]:
                claims.append({"judge": judge, "quote": j["other_claim"].get("quote", ""),
                               "reason": j["other_claim"].get("reason", "")})
        if claims:
            flagged.append({"record_id": r["record_id"], "encounter_id": r["encounter_id"],
                            "arm": r["arm"], "claims": claims})
    both = [f for f in flagged if len(f["claims"]) == 2]
    one = [f for f in flagged if len(f["claims"]) == 1]
    if len(both) > MAX_B:
        both = rng.sample(both, MAX_B)
    picked = both + rng.sample(one, min(len(one), MAX_B - len(both)))
    for f in picked:
        f["flagged_by"] = "both" if len(f["claims"]) == 2 else "one"
        f["pool"] = {"both": len([x for x in flagged if len(x["claims"]) == 2]),
                     "one": len(one)}
    return picked


def passages(ref: dict, chunks: dict) -> list[dict]:
    ids = list(dict.fromkeys(e["chunk_id"] for i in ref["items"] for e in i.get("evidence", [])))
    return [{"title": chunks[c]["title"], "text": chunks[c]["text"]} for c in ids]


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--out", required=True)
    args = p.parse_args()
    refs = {r["encounter_id"]: r for r in read_jsonl(ROOT / "data/cases/references.jsonl")}
    trajs = read_jsonl(ROOT / "data/cases/trajectories.jsonl")
    enc = {e["encounter_id"]: e for t in trajs for e in t["encounters"]}
    tirz = {t["trajectory_id"] for t in trajs if t["product_id"] in TIRZEPATIDE}
    chunks = {c["chunk_id"]: c for c in read_jsonl(ROOT / "corpus/chunks.jsonl")}
    records = [r for run in RUNS for r in read_jsonl(ROOT / run / "records.jsonl")
               if r["status"] == "fresh" and r["encounter_id"].startswith("test-")
               and refs[r["encounter_id"]]["trajectory_id"] not in tirz]
    by_id = {r["record_id"]: r for r in records}
    judged = {}
    for judge, effort in JUDGES.items():
        every = [j for run in RUNS for j in read_jsonl(ROOT / run / "judgments" / f"{judge}.jsonl")]
        sel, _ = select_judgments(every, id_field="record_id", model=judge, effort=effort,
                                  prompt_hash=None, allow_mock=False)
        judged[judge] = {j["record_id"]: j for j in sel if j["status"] == "ok"}
    rng = random.Random(SEED)
    a, b = sample_a(records, refs, judged[PRIMARY], rng), sample_b(records, refs, judged, rng)
    rng.shuffle(a)
    rng.shuffle(b)
    key, items = {"sample_a": [], "sample_b": []}, {"sample_a": [], "sample_b": []}
    for n, x in enumerate(a, 1):
        aid, e = f"A{n:02d}", enc[x["encounter_id"]]
        item = next(i for i in checklist_items(refs[x["encounter_id"]]) if i["id"] == x["item_id"])
        key["sample_a"].append({"id": aid, **x})
        items["sample_a"].append({"id": aid, "date": e["date"], "message": e["message"],
                                  "answer": strip_markers(by_id[x["record_id"]]["answer"]),
                                  "item": item})
    for n, x in enumerate(b, 1):
        bid, e = f"B{n:02d}", enc[x["encounter_id"]]
        claims = x["claims"][:]
        rng.shuffle(claims)
        key["sample_b"].append({"id": bid, **{k: v for k, v in x.items() if k != "claims"},
                                "claims": [{"claim_id": f"{bid}-{k}", "judge": c["judge"]}
                                           for k, c in enumerate(claims, 1)]})
        items["sample_b"].append({
            "id": bid, "date": e["date"], "message": e["message"],
            "answer": strip_markers(by_id[x["record_id"]]["answer"]),
            "claims": [{"claim_id": f"{bid}-{k}", "quote": strip_markers(c["quote"]),
                        "reason": c["reason"]} for k, c in enumerate(claims, 1)],
            "passages": passages(refs[x["encounter_id"]], chunks)})
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    blob = json.dumps(items, ensure_ascii=False, indent=1)
    (out / "items.json").write_text(blob + "\n")
    sha = hashlib.sha256(blob.encode()).hexdigest()
    meta = {"label": "EXPLORATORY post-freeze blind independent adjudication (plan D13, D13-T; "
                     "AD-020); not clinical validation",
            "seed": SEED, "runs": RUNS, "judges": JUDGES, "items_sha256": sha,
            "sizes": {"sample_a": len(a), "sample_b": len(b),
                      "sample_b_flagged_by_both": sum(x["flagged_by"] == "both" for x in b)},
            "blinding_note": "a judge's reason can mention passages, which hints at the arm"}
    (out / "key.json").write_text(json.dumps({**meta, **key}, indent=1) + "\n")
    print(json.dumps({**meta, "out": str(out)}, indent=1))


if __name__ == "__main__":
    main()
