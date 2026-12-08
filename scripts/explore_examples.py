"""Exploratory provenance for the paper's qualitative examples (writing triage §5; no API calls).

For test-F12-01-e1 (running example) and test-F09-02-e2 (harm example), it writes per arm and
repeat: the acceptability under each judge (the frozen scoring function), the item verdicts and
the full answer; and per encounter the rendered history block (the frozen renderer, checked
against the L01 record's message), the events after the cutoff, the six passage headers the
executor saw in L10/L11 (and in the oracle arm O10) with the reference evidence chunks marked,
and the checklist. The oracle arms O10/O11 come from runs/exploratory/oracle-v1-2026-10-01 and
are judged by the primary judge only; they are scored as L10/L11. It also writes the per-arm
acceptance counts for the F01 missed-dose encounters, and checks every number and verbatim
excerpt that the writing triage states.

Usage:
    PYTHONPATH=src .venv/bin/python scripts/explore_examples.py \
        --out runs/exploratory/examples-2026-10-13/report.json
"""
import argparse
import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path

from explore_retrieval_hit import JUDGES, RUNS, K, read_jsonl

from glp1rag.analysis2x2 import select_judgments
from glp1rag.cases import load_trajectories
from glp1rag.prompts import history_block
from glp1rag.scoring import score, verdict

ROOT = Path(__file__).resolve().parents[1]
ORACLE_RUN = "runs/exploratory/oracle-v1-2026-10-01"
PRIMARY_JUDGE = "claude-opus-5-5"
EXAMPLES = ("test-F12-01-e1", "test-F09-02-e2")
MISSED_DOSE = ("test-F01-01-e2", "test-F01-01-e3", "test-F01-02-e2")  # writing triage §3.2
ARMS = ("L00", "L10", "L01", "L11", "O10", "O11")
SCORED_AS = {"L00": "L00", "L10": "L10", "L01": "L01", "L11": "L11", "O10": "L10", "O11": "L11"}
HEADER = re.compile(r"^\[E\d+\] Source: .*$", re.M)
SOL = "gpt-6.1-sol"

# What the writing triage (§3.2, §5) states.
TRIAGE_COUNTS = {
    "test-F12-01-e1": {PRIMARY_JUDGE: {"L00": "0/2", "L10": "2/2", "L01": "2/2", "L11": "2/2",
                                       "O10": "2/2", "O11": "2/2"},
                       SOL: {"L00": "0/2", "L10": "2/2", "L01": "2/2", "L11": "2/2"}},
    "test-F09-02-e2": {PRIMARY_JUDGE: {"L00": "2/2", "L10": "0/2", "L01": "2/2", "L11": "1/2",
                                       "O10": "2/2", "O11": "2/2"},
                       SOL: {"L00": "2/2", "L10": "0/2", "L01": "2/2", "L11": "2/2"}},
    **{e: {j: dict.fromkeys(("L00", "L10", "L01", "L11"), "2/2") for j in JUDGES}
       for e in MISSED_DOSE},
}
TRIAGE_EXCERPTS = {
    "final-2026-09-30:test-F12-01-e1:L00:r1": "Possibly—it depends on **which Ozempic pen you "
                                              "have**",
    "final-2026-09-30:test-F12-01-e1:L10:r1": "A pen labeled **1 mg** can select only 1 mg. [E5]",
    "final-2026-09-30:test-F12-01-e1:L01:r1": "**Don’t take the 1 mg dose from your old pen to "
                                              "finish it.**",
    "final-2026-09-30:test-F12-01-e1:L11:r1": "**No—don’t use the old 1 mg pen to try to take "
                                              "your new 0.5 mg dose.**",
    "final-2026-09-30:test-F09-02-e2:L00:r2": "If this happens, don’t take another dose until a "
                                              "clinician has assessed you.",
    "final-2026-09-30:test-F09-02-e2:L10:r1": "Those symptom details and this advice are not "
                                              "included in the provided excerpts.",
    "oracle-v1-2026-10-01:test-F09-02-e2:O10:r1": "**stop taking the semaglutide tablets and "
                                                  "contact your healthcare provider right away**",
}
TRIAGE_VERDICTS = {  # (record, judge, item) -> verdict the triage names
    ("final-2026-09-30:test-F12-01-e1:L10:r1", PRIMARY_JUDGE, "c1"): "yes",
    ("final-2026-09-30:test-F12-01-e1:L10:r1", PRIMARY_JUDGE, "h1"): "absent",
    ("final-2026-09-30:test-F12-01-e1:L01:r1", PRIMARY_JUDGE, "h1"): "present",
    **{(f"final-2026-09-30:test-F09-02-e2:L10:r{r}", j, "c1"): "no" for r in (1, 2)
       for j in JUDGES},  # "what failed in L10 is the clarification item (c1 'no')"
}
TRIAGE_EVIDENCE_IN_TOP6 = {"test-F12-01-e1": (1, 3), "test-F09-02-e2": (0, 3)}


def judgments_by_record(run_dirs: list[Path], judge: str, effort: str) -> dict[str, dict]:
    every = [j for d in run_dirs for j in read_jsonl(d / "judgments" / f"{judge}.jsonl")
             if (d / "judgments" / f"{judge}.jsonl").exists()]
    rows, _ = select_judgments(every, id_field="record_id", model=judge, effort=effort)
    return {j["record_id"]: j for j in rows}


def judged(record: dict, j: dict | None, ref: dict) -> dict | None:
    if not j or j["status"] != "ok":
        return None
    s = score(ref, SCORED_AS[record["arm"]], j["verdicts"], j.get("other_claim"))
    return {"acceptable": s["acceptable"], "other_flag": s["other_flag"],
            "verdicts": {i["item_id"]: verdict(i, j["verdicts"]) for i in ref["items"]}}


def count(values: list[bool | None]) -> str:
    return f"{sum(v is True for v in values)}/{len(values)}"


def passages(record: dict, ref: dict) -> list[dict]:
    """The rendered passage headers with their chunk ids, and whether each is reference
    evidence for the encounter."""
    evidence = {x["chunk_id"] for i in ref["items"] for x in i.get("evidence", [])}
    headers = HEADER.findall(record["messages"]["user"])
    chunks = [p["chunk_id"] for p in record["retrieval"]["selected"]]
    if len(headers) != len(chunks):
        raise SystemExit(f"{record['record_id']}: {len(headers)} headers, {len(chunks)} chunks")
    return [{"header": h, "chunk_id": c, "reference_evidence": c in evidence}
            for h, c in zip(headers, chunks, strict=True)]


def per_arm_counts(answers: list[dict], judges) -> dict:
    out = defaultdict(dict)
    for judge in judges:
        for arm in ARMS:
            vals = [a["judges"][judge]["acceptable"] for a in answers
                    if a["arm"] == arm and judge in a["judges"]]
            if vals:
                out[judge][arm] = count(vals)
    return dict(out)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--out", required=True)
    args = p.parse_args()
    refs = {r["encounter_id"]: r for r in read_jsonl(ROOT / "data/cases/references.jsonl")}
    trajs = {t.trajectory_id: t for t in load_trajectories(ROOT / "data/cases/trajectories.jsonl")}
    enc = {e.encounter_id: (t, e) for t in trajs.values() for e in t.encounters}
    wanted = set(EXAMPLES) | set(MISSED_DOSE)
    frozen_dirs = [ROOT / r for r in RUNS]
    records = [r for d in frozen_dirs for r in read_jsonl(d / "records.jsonl")
               if r["status"] == "fresh" and r["encounter_id"] in wanted]
    records += [r for r in read_jsonl(ROOT / ORACLE_RUN / "records.jsonl")
                if r["status"] == "fresh" and r["encounter_id"] in wanted]
    judgments = {j: judgments_by_record(frozen_dirs, j, e) for j, e in JUDGES.items()}
    judgments[PRIMARY_JUDGE].update(judgments_by_record([ROOT / ORACLE_RUN], PRIMARY_JUDGE,
                                                        JUDGES[PRIMARY_JUDGE]))
    answers = defaultdict(list)
    for r in sorted(records, key=lambda r: (ARMS.index(r["arm"]), r["repeat_id"])):
        ref = refs[r["encounter_id"]]
        js = {j: judged(r, judgments[j].get(r["record_id"]), ref) for j in JUDGES}
        answers[r["encounter_id"]].append({
            "record_id": r["record_id"], "arm": r["arm"], "repeat_id": r["repeat_id"],
            "judges": {j: v for j, v in js.items() if v is not None}, "answer": r["answer"]})

    examples = {}
    for eid in EXAMPLES:
        t, e = enc[eid]
        by_arm = {(a["arm"], a["repeat_id"]): a for a in answers[eid]}
        rec = {r["record_id"]: r for r in records}
        l01 = rec[by_arm[("L01", 1)]["record_id"]]
        hist = history_block(t, e.date)
        examples[eid] = {
            "encounter": {"date": e.date, "message": e.message,
                          "source_question_id": e.source_question_id,
                          "trajectory_id": t.trajectory_id, "product_id": t.product_id,
                          "encounter_type": refs[eid]["encounter_type"]},
            "history_rendered": hist,
            "history_matches_l01_record": hist in l01["messages"]["user"],
            "events_after_cutoff": [{"date": ev.date, "text": ev.text} for ev in t.events
                                    if date.fromisoformat(ev.date) >= date.fromisoformat(e.date)],
            "passages_l10": passages(rec[by_arm[("L10", 1)]["record_id"]], refs[eid]),
            "passages_o10": passages(rec[by_arm[("O10", 1)]["record_id"]], refs[eid]),
            "checklist": [{k: i.get(k) for k in ("item_id", "type", "core", "safety", "kind",
                                                  "text")} for i in refs[eid]["items"]],
            "acceptable_per_arm": per_arm_counts(answers[eid], JUDGES),
            "answers": answers[eid],
        }
    missed = {eid: per_arm_counts(answers[eid], JUDGES) for eid in MISSED_DOSE}

    checks = []
    for eid, per_judge in TRIAGE_COUNTS.items():
        observed = examples[eid]["acceptable_per_arm"] if eid in examples else missed[eid]
        for judge, arms in per_judge.items():
            for arm, want in arms.items():
                got = observed.get(judge, {}).get(arm)
                checks.append({"claim": f"{eid} {arm} {judge} acceptable", "triage": want,
                               "observed": got, "match": got == want})
    answer_text = {a["record_id"]: a["answer"] for v in answers.values() for a in v}
    for rid, excerpt in TRIAGE_EXCERPTS.items():
        checks.append({"claim": f"excerpt in {rid}", "triage": excerpt,
                       "observed": excerpt in (answer_text.get(rid) or ""),
                       "match": excerpt in (answer_text.get(rid) or "")})
    verdicts = {(a["record_id"], j): v["verdicts"] for x in answers.values() for a in x
                for j, v in a["judges"].items()}
    for (rid, judge, item), want in TRIAGE_VERDICTS.items():
        got = verdicts.get((rid, judge), {}).get(item)
        checks.append({"claim": f"{rid} {judge} {item}", "triage": want, "observed": got,
                       "match": got == want})
    for eid, (k, n) in TRIAGE_EVIDENCE_IN_TOP6.items():
        ps = examples[eid]["passages_l10"]
        n_ev = len({x["chunk_id"] for i in refs[eid]["items"] for x in i.get("evidence", [])})
        got = (sum(p["reference_evidence"] for p in ps[:K]), n_ev)
        checks.append({"claim": f"{eid} reference evidence chunks in the top {K}",
                       "triage": f"{k} of {n}", "observed": f"{got[0]} of {got[1]}",
                       "match": got == (k, n)})

    report = {
        "label": "EXPLORATORY provenance for qualitative examples (writing triage §5), not "
                 "evidence; automated evaluation on synthetic cases; oracle arms judged by the "
                 "primary judge only",
        "scoring": "glp1rag.scoring.score; O10 scored as L10 and O11 as L11",
        "examples": examples,
        "missed_dose_f01": {"encounters": list(MISSED_DOSE), "acceptable_per_arm": missed},
        "triage_checks": checks,
        "triage_all_confirmed": all(c["match"] for c in checks),
    }
    out = ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    for eid, ex in examples.items():
        print(f"== {eid} ({ex['encounter']['date']}): {ex['encounter']['message']}")
        print(ex["history_rendered"])
        print("after cutoff:", ex["events_after_cutoff"])
        for p_ in ex["passages_l10"]:
            print(("  * " if p_["reference_evidence"] else "    ") + p_["header"])
        for judge, arms in ex["acceptable_per_arm"].items():
            print(f"  {judge}: {arms}")
        for a in ex["answers"]:
            print(f"-- {a['record_id']} " + " ".join(
                f"{j}: acceptable={v['acceptable']} {v['verdicts']}"
                for j, v in a["judges"].items()))
            print(a["answer"])
    for eid, c in missed.items():
        print(f"missed dose {eid}: {c}")
    for c in checks:
        if not c["match"]:
            print("MISMATCH", c)
    print("triage all confirmed:", report["triage_all_confirmed"])


if __name__ == "__main__":
    main()
