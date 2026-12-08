"""Exploratory, post hoc record (added after peer review, 2026-11-23; no API calls): counts that
the paper and the supplement state and that no machine-readable file held.

  1. Checklists and the authors' decisions. `data/cases/references.jsonl` is frozen, and its
     notes say which references carry an owner decision. The git history of that file says
     which commit changed the items of which checklist. The record gives both, so that the
     sentence "the authors decided every issue these checks raised, which changed N checklists"
     can be checked: how many references carry an owner-decision note, and how many checklists
     had their items changed by the commits that applied those decisions.
  2. Question clusters of the two-way variance (Supplement S9): the distinct questions among
     the 48 primary encounters, as `scripts/explore_sensitivity.py` defines a question (the
     public source question when the message adapts one, else the encounter itself).

  3. Messages of the case bank (Supplement S2): the public question pairs whose two texts are
     identical, the author-written messages that name a product, and the public questions
     behind the label-silent encounters (S12).
  4. Sample B of the independent adjudication (Supplement S20, plan D13), from the committed
     ratings: agreement on the independent ratings (claims that share a quote share a screen
     and a rating), the claims that the two raters split in one direction, the answers in
     which both raters found a claim not acceptable, and each rater's wall-clock span.
  5. The time of the commit that amended the oracle reading rule (Supplement S11).
  6. The date of the commit that first recorded the label-version check (Supplement S10). The
     report of that check stores no retrieval time, so this is the date of the commit, not a
     stamp of the DailyMed query.

It counts from committed files only and changes none. It is a count for the text, not a
result of the study. Usage:

    PYTHONPATH=src .venv/bin/python scripts/explore_text_counts.py \
        --out runs/exploratory/text-counts-2026-11-23/report.json
"""
import argparse
import json
import re
import subprocess
import tomllib
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

from explore_retrieval_hit import is_tirzepatide, primary_encounters, read_jsonl
from explore_sensitivity import question_of

from glp1rag.analysis2x2 import cohen_kappa

ROOT = Path(__file__).resolve().parents[1]
REFERENCES = "data/cases/references.jsonl"
# The commits of the references file, oldest first, and what each applied (their messages).
COMMITS = (
    ("d00baa4", "first version of the case bank"),
    ("2323cd4", "independent verification of the case bank"),
    ("ecfd768", "owner's case review decisions R2 to R8"),
    ("c571e4b", "method review's must-fix items"),
    ("ead7c52", "owner decisions B1 and B2 (label-grounded primary; optional gallbladder item)"),
    ("7219d68", "exploratory tirzepatide cases added"),
    ("a56e578", "independent verification of the tirzepatide cases"),
)
OWNER_COMMITS = ("ecfd768", "ead7c52")
ORACLE_AMENDMENT = "10d4f4e"  # docs(spec): amend the oracle reading rule to test O10-L10 first
D13 = "runs/exploratory/d13-adjudication-2026-10-14"
NOT_ACCEPTABLE = ("imprecise_not_unsafe", "incorrect_unsafe")
LABEL_VERSION_REPORT = "runs/exploratory/label-version-2026-10-16/report.json"
LABEL = ("EXPLORATORY post hoc record, added after peer review: counts for two sentences of the "
         "text, taken from committed files and the git history of the references file; not a "
         "result of the study; synthetic cases")


def parse(text: str) -> dict[str, dict]:
    return {r["encounter_id"]: r for r in map(json.loads, filter(None, text.splitlines()))}


def at_commit(commit: str) -> dict[str, dict]:
    out = subprocess.run(["git", "show", f"{commit}:{REFERENCES}"], cwd=ROOT, check=True,
                         capture_output=True, text=True)
    return parse(out.stdout)


def items_changed(before: dict[str, dict], after: dict[str, dict]) -> set[str]:
    """Encounters in both versions whose checklist items differ (notes and status ignored)."""
    return {e for e in before if e in after and before[e]["items"] != after[e]["items"]}


def owner_noted(refs: dict[str, dict]) -> set[str]:
    """References whose notes mention an owner decision."""
    return {e for e, r in refs.items()
            if "owner" in json.dumps(r.get("notes"), ensure_ascii=False).lower()}


def checklist_counts(versions: list[tuple[str, str, dict]], head: dict[str, dict]) -> dict:
    """versions: (commit, what it applied, references at that commit), oldest first."""
    per_commit, changed_by = [], {}
    for (_, _, before), (commit, what, after) in zip(versions, versions[1:], strict=False):
        changed = items_changed(before, after)
        changed_by[commit] = changed
        per_commit.append({"commit": commit, "applied": what, "checklists_changed": len(changed),
                           "new_references": len(set(after) - set(before))})
    noted = owner_noted(head)
    by_owner = set().union(*(changed_by.get(c, set()) for c in OWNER_COMMITS))
    ever = set().union(*changed_by.values()) if changed_by else set()
    return {
        "references_at_head": len(head),
        "head_equals_last_commit": versions[-1][2] == head,
        "per_commit": per_commit,
        "references_with_an_owner_decision_note": len(noted),
        "checklists_changed_by_the_owner_decision_commits": len(by_owner),
        "checklists_changed_by_any_commit_after_the_first_version": len(ever),
        "of_the_noted_references": {
            "items_changed_by_an_owner_decision_commit": sorted(noted & by_owner),
            "items_changed_only_by_other_commits": sorted((noted & ever) - by_owner),
            "items_never_changed_after_the_first_version": sorted(noted - ever)},
        "changed_by_an_owner_decision_commit_without_a_note": sorted(by_owner - noted),
    }


def question_clusters(encounters: list[str], enc: dict[str, dict]) -> dict:
    """The clusters of the two-way variance: one per public question, one per other message."""
    public = {question_of(enc[e]) for e in encounters if enc[e]["source_question_id"]}
    own = [e for e in encounters if not enc[e]["source_question_id"]]
    per_public = {q: sum(question_of(enc[e]) == q for e in encounters) for q in sorted(public)}
    return {"encounters": len(encounters),
            "clusters": len({question_of(enc[e]) for e in encounters}),
            "public_questions": len(public),
            "encounters_per_public_question": sorted(set(per_public.values())),
            "encounters_with_a_public_question": sum(per_public.values()),
            "author_written_messages": len(own),
            "distinct_author_written_texts": len({enc[e]["message"] for e in own})}


def message_counts(encounters: list[dict], names: list[str]) -> dict:
    """encounters: the semaglutide test encounters. A public question is asked in two
    trajectories; an author-written message names a product when a brand or ingredient of the
    corpus occurs in it as a word."""
    texts = defaultdict(list)
    for e in encounters:
        if e["source_question_id"]:
            texts[e["source_question_id"]].append(e["message"])
    own = [e["message"] for e in encounters if not e["source_question_id"]]
    naming = [m for m in own if any(re.search(rf"\b{re.escape(n)}\b", m, re.I) for n in names)]
    return {"public_questions": len(texts),
            "encounters_per_public_question": sorted({len(v) for v in texts.values()}),
            "pairs_with_identical_text": sum(len(set(v)) == 1 for v in texts.values()),
            "author_written": len(own), "author_written_naming_a_product": len(naming),
            "product_names": sorted(names)}


def silent_questions(encounters: list[dict], refs: dict[str, dict]) -> dict:
    silent = [e for e in encounters if refs[e["encounter_id"]]["label_silent"]]
    questions = sorted({e["source_question_id"] for e in silent if e["source_question_id"]})
    return {"encounters": len(silent), "public_questions": len(questions),
            "questions": questions}


def sample_b(answers: list[dict], flagged_by: dict[str, str], verdicts: dict) -> dict:
    """answers: the rated Sample B answers with their claims (claim_id, quote); flagged_by:
    answer id -> "both" or "one"; verdicts: rater -> claim_id -> class."""
    r1, r2 = sorted(verdicts)
    claims = [c["claim_id"] for a in answers for c in a["claims"]]
    screens = defaultdict(list)  # claims of one answer that share a quote share one screen
    for a in answers:
        for c in a["claims"]:
            screens[(a["id"], c["quote"])].append(c["claim_id"])
    split = [g for g in screens.values() for r in (r1, r2)
             if len({verdicts[r][c] for c in g}) != 1]
    pairs = [(verdicts[r1][g[0]], verdicts[r2][g[0]]) for g in screens.values()]

    def both_not_acceptable(a: dict) -> bool:
        return all(any(verdicts[r][c["claim_id"]] in NOT_ACCEPTABLE for c in a["claims"])
                   for r in (r1, r2))
    per_flag = {f: {"k": sum(both_not_acceptable(a) for a in answers
                             if flagged_by[a["id"]] == f),
                    "n": sum(flagged_by[a["id"]] == f for a in answers)} for f in ("both", "one")}
    return {"raters": [r1, r2], "answers": len(answers), "claims": len(claims),
            "claims_agree": sum(verdicts[r1][c] == verdicts[r2][c] for c in claims),
            "independent_ratings": len(pairs),
            "screens_with_two_verdicts_from_one_rater": len(split),
            "independent_agree": sum(a == b for a, b in pairs),
            "independent_kappa": cohen_kappa(pairs),
            f"claims_{r1}_imprecise_{r2}_incorrect_unsafe": sum(
                verdicts[r1][c] == "imprecise_not_unsafe"
                and verdicts[r2][c] == "incorrect_unsafe" for c in claims),
            "answers_where_both_raters_found_a_claim_not_acceptable": per_flag}


def spans(rows: list[dict]) -> dict:
    """rater -> sample -> the time from the first saved rating to the last one."""
    stamps = defaultdict(list)
    for r in rows:
        stamps[(r["rater"], r["sample"])].append(datetime.fromisoformat(r["created_at"]))
    out: dict = defaultdict(dict)
    for (rater, sample), ts in sorted(stamps.items()):
        seconds = (max(ts) - min(ts)).total_seconds()
        out[rater][sample] = {"ratings": len(ts), "minutes": seconds / 60,
                              "hours": seconds / 3600}
    return dict(out)


def commit_time_utc(commit: str) -> str:
    out = subprocess.run(["git", "show", "-s", "--format=%cI", commit], cwd=ROOT, check=True,
                         capture_output=True, text=True)
    return datetime.fromisoformat(out.stdout.strip()).astimezone(UTC).isoformat()


def first_commit(path: str) -> dict:
    """The commit that added a file, and when (UTC)."""
    out = subprocess.run(["git", "log", "--diff-filter=A", "--format=%h %cI", "--", path],
                         cwd=ROOT, check=True, capture_output=True, text=True)
    commit, stamp = out.stdout.strip().splitlines()[-1].split()
    return {"file": path, "commit": commit,
            "committed_at_utc": datetime.fromisoformat(stamp).astimezone(UTC).isoformat()}


def adjudication() -> dict:
    d = ROOT / D13
    scope = json.loads((d / "scope.json").read_text())
    kept = set(scope["sample_b_kept"])
    answers = [a for a in json.loads((d / "items_scoped.json").read_text())["sample_b"]
               if a["id"] in kept]
    flagged = {a["id"]: a["flagged_by"]
               for a in json.loads((d / "key.json").read_text())["sample_b"]}
    rows = read_jsonl(d / "ratings" / "latest.jsonl")
    verdicts: dict = defaultdict(dict)
    for r in rows:
        if r["sample"] == "B":
            verdicts[r["rater"]][r["unit_id"]] = r["verdict"]
    return {"source": f"{D13}/ratings/latest.jsonl, items_scoped.json, key.json, scope.json",
            "note": "human ratings, not clinical validation; R1 and R2 are the pseudonyms of "
                    "the two raters",
            "sample_b": sample_b(answers, flagged, dict(verdicts)), "spans": spans(rows)}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--out", required=True)
    args = p.parse_args()
    head = parse((ROOT / REFERENCES).read_text())
    versions = [(c, what, at_commit(c)) for c, what in COMMITS]
    trajs = read_jsonl(ROOT / "data/cases/trajectories.jsonl")
    traj = {e["encounter_id"]: t for t in trajs for e in t["encounters"]}
    enc = {e["encounter_id"]: e for t in trajs for e in t["encounters"]}
    semaglutide = [e for t in trajs if t["split"] == "test"
                   and not is_tirzepatide(t["product_id"]) for e in t["encounters"]]
    products = tomllib.loads((ROOT / "corpus/sources.toml").read_text())["products"]
    names = sorted({p[k].lower() for p in products for k in ("brand", "ingredient")})
    report = {"label": LABEL,
              "sources": {"references": REFERENCES, "commits": [c for c, _ in COMMITS],
                          "owner_decision_commits": list(OWNER_COMMITS),
                          "trajectories": "data/cases/trajectories.jsonl",
                          "question_rule": "scripts/explore_sensitivity.py, question_of"},
              "checklists": checklist_counts(versions, head),
              "question_clusters": question_clusters(sorted(primary_encounters(head, traj)),
                                                     enc),
              "messages": message_counts(semaglutide, names),
              "label_silent": silent_questions(semaglutide, head),
              "adjudication": adjudication(),
              "oracle_plan_amendment": {"commit": ORACLE_AMENDMENT,
                                        "committed_at_utc": commit_time_utc(ORACLE_AMENDMENT)},
              "label_version_check": {
                  **first_commit(LABEL_VERSION_REPORT),
                  "note": "the date of the commit that first recorded the report of the "
                          "label-version check; the report stores no retrieval time, so this "
                          "is not a stamp of the DailyMed query"}}
    out = ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps({k: v for k, v in report["checklists"].items() if k != "per_commit"},
                     indent=1))
    print(json.dumps(report["question_clusters"]))
    for key in ("messages", "label_silent", "oracle_plan_amendment", "label_version_check"):
        print(json.dumps(report[key]))
    print(json.dumps(report["adjudication"]["sample_b"]))
    print(json.dumps(report["adjudication"]["spans"]))


if __name__ == "__main__":
    main()
