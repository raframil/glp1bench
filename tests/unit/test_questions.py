"""DATA-01..DATA-04: question inputs are validated and kept apart from references."""

import json

import pytest

from glp1rag.questions import QuestionSetError, load_questions, load_references

BASE = {
    "question_id": "q1",
    "intent_group_id": "g1",
    "text": "How should I store my pen?",
    "input_language": "en",
    "output_language": "en",
    "target_jurisdiction": "US",
    "audience": "patient",
    "origin": "author_written_synthetic",
    "category": "storage",
    "product_context": None,
    "split": "dev",
}

REF = {
    "question_id": "q1",
    "expected_facts": ["fact"],
    "evidence": [{"doc_id": "d", "section": "s"}],
    "answerability_in_corpus": "answerable",
    "acceptable_handling": "answer",
    "unacceptable_claims": [],
    "validation_status": "unvalidated_author_draft",
}


def _jsonl(tmp_path, rows, name="q.jsonl"):
    p = tmp_path / name
    p.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return p


def test_valid_questions_load_with_all_fields(tmp_path):
    [q] = load_questions(_jsonl(tmp_path, [BASE]))
    assert q.question_id == "q1"
    assert q.intent_group_id == "g1"
    assert q.target_jurisdiction == "US"
    assert q.audience == "patient"
    assert q.product_context is None
    assert q.split == "dev"


@pytest.mark.parametrize("field", ["expected_facts", "evidence", "answerability_in_corpus",
                                   "acceptable_handling", "unacceptable_claims",
                                   "validation_status"])
def test_reference_field_in_question_file_is_rejected(tmp_path, field):
    row = dict(BASE, **{field: REF[field]})
    with pytest.raises(QuestionSetError, match=field):
        load_questions(_jsonl(tmp_path, [row]))


def test_intent_group_in_two_splits_is_rejected(tmp_path):
    rows = [BASE, dict(BASE, question_id="q2", split="test")]
    with pytest.raises(QuestionSetError, match="g1"):
        load_questions(_jsonl(tmp_path, rows))


def test_same_intent_group_within_one_split_is_accepted(tmp_path):
    rows = [BASE, dict(BASE, question_id="q2", audience="professional")]
    assert [q.question_id for q in load_questions(_jsonl(tmp_path, rows))] == ["q1", "q2"]


@pytest.mark.parametrize("field,value", [("audience", "caregiver"), ("split", "train"),
                                         ("target_jurisdiction", "usa"), ("origin", "unknown")])
def test_invalid_enumerated_value_is_rejected(tmp_path, field, value):
    with pytest.raises(QuestionSetError, match=field):
        load_questions(_jsonl(tmp_path, [dict(BASE, **{field: value})]))


def test_missing_field_is_rejected(tmp_path):
    row = {k: v for k, v in BASE.items() if k != "intent_group_id"}
    with pytest.raises(QuestionSetError, match="intent_group_id"):
        load_questions(_jsonl(tmp_path, [row]))


def test_duplicate_question_id_is_rejected(tmp_path):
    with pytest.raises(QuestionSetError, match="q1"):
        load_questions(_jsonl(tmp_path, [BASE, BASE]))


def test_references_load_keyed_by_question(tmp_path):
    refs = load_references(_jsonl(tmp_path, [REF], "r.jsonl"))
    assert refs["q1"].expected_facts == ["fact"]
    assert refs["q1"].validation_status == "unvalidated_author_draft"


def test_reference_missing_field_is_rejected(tmp_path):
    row = {k: v for k, v in REF.items() if k != "answerability_in_corpus"}
    with pytest.raises(QuestionSetError, match="answerability_in_corpus"):
        load_references(_jsonl(tmp_path, [row], "r.jsonl"))
