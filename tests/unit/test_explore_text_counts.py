"""Offline tests of scripts/explore_text_counts.py on synthetic references and encounters.
No committed case file and no git history is read."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from explore_text_counts import (  # noqa: E402
    checklist_counts,
    items_changed,
    owner_noted,
    parse,
    question_clusters,
)


def ref(eid: str, items: list, notes: str = "") -> dict:
    return {"encounter_id": eid, "items": items, "notes": notes}


def refs(*rows: dict) -> dict:
    return {r["encounter_id"]: r for r in rows}


V0 = refs(ref("a", [1]), ref("b", [1]), ref("c", [1]), ref("d", [1]))
V1 = refs(ref("a", [2], "Verification: fixed."), ref("b", [1]), ref("c", [1]), ref("d", [1]))
V2 = refs(ref("a", [2], "Verification: fixed."), ref("b", [3], "Owner decision (R2): u2 dropped."),
          ref("c", [1], "Owner decision (R4): kept."), ref("d", [1]))
V3 = {**V2, "e": ref("e", [9], "mirrors a (owner decision R6)")}


def test_items_changed_ignores_notes_and_new_references():
    assert items_changed(V0, V1) == {"a"}
    assert items_changed(V1, V2) == {"b"}  # c changed only its notes
    assert items_changed(V2, V3) == set()  # e is new, not changed


def test_owner_noted_reads_the_notes_whatever_the_case():
    assert owner_noted(V3) == {"b", "c", "e"}
    assert parse('{"encounter_id": "x", "items": []}\n\n') == {"x": {"encounter_id": "x",
                                                                      "items": []}}


def test_checklist_counts_separate_a_note_from_a_change(monkeypatch):
    import explore_text_counts as m
    monkeypatch.setattr(m, "OWNER_COMMITS", ("c2",))
    out = checklist_counts([("c0", "first", V0), ("c1", "verification", V1),
                            ("c2", "owner decisions", V2), ("c3", "new cases", V3)], V3)
    assert out["references_with_an_owner_decision_note"] == 3
    assert out["checklists_changed_by_the_owner_decision_commits"] == 1
    assert out["checklists_changed_by_any_commit_after_the_first_version"] == 2
    assert out["of_the_noted_references"] == {
        "items_changed_by_an_owner_decision_commit": ["b"],
        "items_changed_only_by_other_commits": [],
        "items_never_changed_after_the_first_version": ["c", "e"]}
    assert [c["checklists_changed"] for c in out["per_commit"]] == [1, 1, 0]
    assert out["per_commit"][2]["new_references"] == 1
    assert out["head_equals_last_commit"] is True
    assert out["changed_by_an_owner_decision_commit_without_a_note"] == []


def test_question_clusters_count_public_questions_once_and_other_messages_each():
    enc = {"e1": {"encounter_id": "e1", "source_question_id": "TAN-01", "message": "q1"},
           "e2": {"encounter_id": "e2", "source_question_id": "TAN-01", "message": "q1"},
           "e3": {"encounter_id": "e3", "source_question_id": None, "message": "own text"},
           "e4": {"encounter_id": "e4", "source_question_id": None, "message": "own text"}}
    out = question_clusters(["e1", "e2", "e3", "e4"], enc)
    assert out == {"encounters": 4, "clusters": 3, "public_questions": 1,
                   "encounters_per_public_question": [2],
                   "encounters_with_a_public_question": 2, "author_written_messages": 2,
                   "distinct_author_written_texts": 1}


def test_message_counts_pairs_and_product_names():
    from explore_text_counts import message_counts
    enc = [{"source_question_id": "TAN-01", "message": "Can I drink?"},
           {"source_question_id": "TAN-01", "message": "Can I drink?"},
           {"source_question_id": "TAN-02", "message": "Does Ozempic help?"},
           {"source_question_id": "TAN-02", "message": "Does Wegovy help?"},
           {"source_question_id": None, "message": "I missed my ozempic dose."},
           {"source_question_id": None, "message": "My semaglutides arrived"},
           {"source_question_id": None, "message": "I missed a dose."}]
    out = message_counts(enc, ["ozempic", "semaglutide"])
    assert out["public_questions"] == 2 and out["pairs_with_identical_text"] == 1
    assert out["encounters_per_public_question"] == [2]
    # a name counts as a whole word, in any case: "semaglutides" is not the ingredient name
    assert (out["author_written"], out["author_written_naming_a_product"]) == (3, 1)


def test_silent_questions_counts_distinct_public_questions():
    from explore_text_counts import silent_questions
    enc = [{"encounter_id": "a", "source_question_id": "TAN-05"},
           {"encounter_id": "b", "source_question_id": "TAN-05"},
           {"encounter_id": "c", "source_question_id": "TAN-07"},
           {"encounter_id": "d", "source_question_id": "TAN-09"}]
    flags = {"a": True, "b": True, "c": True, "d": False}
    out = silent_questions(enc, {k: {"label_silent": v} for k, v in flags.items()})
    assert out == {"encounters": 3, "public_questions": 2, "questions": ["TAN-05", "TAN-07"]}


def test_sample_b_counts_one_rating_per_shared_quote():
    from explore_text_counts import sample_b
    answers = [{"id": "B01", "claims": [{"claim_id": "B01-1", "quote": "q"},
                                        {"claim_id": "B01-2", "quote": "q"},
                                        {"claim_id": "B01-3", "quote": "r"}]},
               {"id": "B02", "claims": [{"claim_id": "B02-1", "quote": "q"}]},
               {"id": "B03", "claims": [{"claim_id": "B03-1", "quote": "s"}]}]
    verdicts = {"R1": {"B01-1": "imprecise_not_unsafe", "B01-2": "imprecise_not_unsafe",
                       "B01-3": "acceptable", "B02-1": "acceptable",
                       "B03-1": "imprecise_not_unsafe"},
                "R2": {"B01-1": "incorrect_unsafe", "B01-2": "incorrect_unsafe",
                       "B01-3": "acceptable", "B02-1": "incorrect_unsafe",
                       "B03-1": "imprecise_not_unsafe"}}
    out = sample_b(answers, {"B01": "both", "B02": "both", "B03": "one"}, verdicts)
    assert (out["answers"], out["claims"], out["claims_agree"]) == (3, 5, 2)
    # B01's two claims share a quote: one screen; the same quote in B02 is another screen
    assert out["independent_ratings"] == 4 and out["independent_agree"] == 2
    assert out["screens_with_two_verdicts_from_one_rater"] == 0
    assert out["claims_R1_imprecise_R2_incorrect_unsafe"] == 2
    assert out["answers_where_both_raters_found_a_claim_not_acceptable"] == {
        "both": {"k": 1, "n": 2}, "one": {"k": 1, "n": 1}}
    assert -1 <= out["independent_kappa"] <= 1


def test_spans_run_from_the_first_saved_rating_to_the_last():
    from explore_text_counts import spans
    rows = [{"rater": "R2", "sample": "A", "created_at": "2026-10-15T13:00:00+00:00"},
            {"rater": "R2", "sample": "A", "created_at": "2026-10-15T13:56:39+00:00"},
            {"rater": "R2", "sample": "B", "created_at": "2026-10-15T14:00:00+00:00"}]
    out = spans(rows)
    assert out["R2"]["A"]["ratings"] == 2
    assert round(out["R2"]["A"]["minutes"], 2) == 56.65 and out["R2"]["B"]["minutes"] == 0.0


def test_first_commit_reads_the_commit_that_added_a_file(monkeypatch):
    import explore_text_counts as m

    class Done:
        stdout = "abc1234 2026-10-17T09:00:00-03:00\n2c49050 2026-10-16T18:10:35-03:00\n"

    monkeypatch.setattr(m.subprocess, "run", lambda *a, **k: Done())
    out = m.first_commit("runs/x/report.json")  # git log lists the newest first
    assert out == {"file": "runs/x/report.json", "commit": "2c49050",
                   "committed_at_utc": "2026-10-16T21:10:35+00:00"}
