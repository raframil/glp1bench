"""DATA-01, DATA-02, DATA-05: the development fixture loads and has the required composition."""

from collections import Counter
from pathlib import Path

from glp1rag.questions import load_questions, load_references

ROOT = Path(__file__).resolve().parents[2]
QUESTIONS = load_questions(ROOT / "data" / "questions" / "dev.jsonl")
REFS = load_references(ROOT / "data" / "references" / "dev.jsonl")


def test_every_question_has_exactly_one_reference():
    assert sorted(REFS) == sorted(q.question_id for q in QUESTIONS)


def test_both_audiences_present():
    assert {q.audience for q in QUESTIONS} == {"patient", "professional"}


def test_at_least_two_matched_intent_groups_span_both_audiences():
    audiences = {}
    for q in QUESTIONS:
        audiences.setdefault(q.intent_group_id, set()).add(q.audience)
    assert sum(1 for a in audiences.values() if a == {"patient", "professional"}) >= 2


def test_at_least_three_ambiguous_or_insufficient_cases():
    hard = [r for r in REFS.values() if r.answerability_in_corpus != "answerable"]
    assert len(hard) >= 3


def test_origin_split_and_validation_labels():
    assert Counter(q.origin for q in QUESTIONS) == {"author_written_synthetic": len(QUESTIONS)}
    assert {q.split for q in QUESTIONS} == {"dev"}
    assert {r.validation_status for r in REFS.values()} == {"unvalidated_author_draft"}
    assert all(q.input_language == q.output_language == "en" for q in QUESTIONS)


def test_reference_evidence_points_at_acquired_indexed_spl_documents():
    import json
    import tomllib

    sources = {s["source_id"]: s for s in
               tomllib.loads((ROOT / "corpus" / "sources.toml").read_text())["sources"]}
    ok = {}
    for line in (ROOT / "corpus" / "manifest.jsonl").read_text().splitlines():
        rec = json.loads(line)
        if rec["acquisition_status"] == "ok":
            ok[rec["doc_id"]] = rec
    items = [e for r in REFS.values() for e in r.evidence]
    assert items
    for e in items:
        rec = ok[e["doc_id"]]
        assert rec["format"] == "spl" and sources[rec["source_id"]]["indexed"] is True, e
        assert e["quote"].strip(), e
        # records written before the format field existed are PDFs (append-only manifest)
        assert ok[e["pdf_doc_id"]].get("format", "pdf") == "pdf", e
