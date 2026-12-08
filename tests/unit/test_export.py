"""EVAL-01..EVAL-05: masked rating sheets, separate key, seeded order, views, mock refusal."""

import csv
from pathlib import Path

import pytest

from glp1rag.export import ExportRefused, export_sheets, strip_citations
from glp1rag.questions import Question

FORBIDDEN_COLUMNS = {"arm", "run_id", "record_id", "model", "repeat_id", "generator_config",
                     "response_model", "provider_response_id"}


def _q(qid):
    return Question(question_id=qid, intent_group_id="g-" + qid, text=f"Question {qid}?",
                    input_language="en", output_language="en", target_jurisdiction="US",
                    audience="patient", origin="author_written_synthetic", category="x",
                    product_context=None, split="dev")


def _rec(qid, arm, status="fresh", mock=False, answer="Keep it cold [E1]. Cap on [E1, E2]."):
    passages = None if arm == "A" else [
        {"label": "E1", "chunk_id": "c1", "title": "Label", "section_path": ["16"],
         "page_start": 29, "page_end": 29, "text": "Passage one text."},
        {"label": "E2", "chunk_id": "c2", "title": "Label", "section_path": ["17"],
         "page_start": 30, "page_end": 30, "text": "Passage two text."}]
    return {"record_id": f"run7:{qid}:{arm}:r1", "run_id": "run7", "question_id": qid,
            "intent_group_id": "g-" + qid, "arm": arm, "repeat_id": 1, "status": status,
            "is_mock": mock, "answer": None if status == "failed" else answer,
            "retrieval": None if arm == "A" else {"selected": passages},
            "response_model": "some-model"}


QUESTIONS = {q.question_id: q for q in (_q(f"q{i}") for i in range(6))}
RECORDS = [_rec(f"q{i}", arm) for i in range(6) for arm in ("A", "B", "C")]


def _csv(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def test_clinical_sheet_hides_arm_run_model_and_record(tmp_path):
    paths = export_sheets(RECORDS, QUESTIONS, tmp_path, seed=11, view="clinical")
    rows = _csv(paths["clinical"]["sheet"])
    assert len(rows) == 18
    assert not FORBIDDEN_COLUMNS & set(rows[0])
    assert {"masked_id", "question_text", "audience", "answer_text"} <= set(rows[0])
    blob = Path(paths["clinical"]["sheet"]).read_text()
    assert "run7" not in blob and "some-model" not in blob


def test_key_is_separate_and_maps_masked_ids_to_records(tmp_path):
    paths = export_sheets(RECORDS, QUESTIONS, tmp_path, seed=11, view="clinical")
    sheet, key = paths["clinical"]["sheet"], paths["clinical"]["key"]
    assert Path(sheet).parent != Path(key).parent
    key_rows = {r["masked_id"]: r for r in _csv(key)}
    sheet_rows = _csv(sheet)
    assert set(key_rows) == {r["masked_id"] for r in sheet_rows}
    assert {(r["record_id"], r["arm"]) for r in key_rows.values()} == {
        (r["record_id"], r["arm"]) for r in RECORDS}


def test_row_order_is_a_seeded_permutation_recorded_in_the_key(tmp_path):
    a = export_sheets(RECORDS, QUESTIONS, tmp_path / "a", seed=11, view="clinical")
    b = export_sheets(RECORDS, QUESTIONS, tmp_path / "b", seed=11, view="clinical")
    c = export_sheets(RECORDS, QUESTIONS, tmp_path / "c", seed=12, view="clinical")

    def order(p):
        key = {r["masked_id"]: r["record_id"] for r in _csv(p["clinical"]["key"])}
        return [key[r["masked_id"]] for r in _csv(p["clinical"]["sheet"])]

    assert order(a) == order(b)
    assert order(a) != order(c)
    key = _csv(a["clinical"]["key"])
    assert {r["seed"] for r in key} == {"11"}
    positions = {r["masked_id"]: int(r["sheet_position"]) for r in key}
    assert [positions[r["masked_id"]] for r in _csv(a["clinical"]["sheet"])] == list(range(1, 19))


def test_clinical_view_strips_citation_markers():
    assert strip_citations("Keep it cold [E1]. Cap on [E1, E2].") == "Keep it cold. Cap on."
    assert strip_citations("See [E3][E4] and [note].") == "See and [note]."


def test_support_view_has_only_retrieval_arms_with_passages(tmp_path):
    paths = export_sheets(RECORDS, QUESTIONS, tmp_path, seed=11, view="support")
    rows = _csv(paths["support"]["sheet"])
    assert len(rows) == 12
    arms = {r["arm"] for r in _csv(paths["support"]["key"])}
    assert arms == {"B", "C"}
    assert all("[E1]" in r["answer_text"] for r in rows)
    assert all("Passage one text." in r["evidence"] for r in rows)


def test_views_use_disjoint_masked_ids(tmp_path):
    paths = export_sheets(RECORDS, QUESTIONS, tmp_path, seed=11, view="both")
    clinical = {r["masked_id"] for r in _csv(paths["clinical"]["sheet"])}
    support = {r["masked_id"] for r in _csv(paths["support"]["sheet"])}
    assert not clinical & support


def test_mock_records_are_refused_without_flag(tmp_path):
    mock = [dict(r, is_mock=True) for r in RECORDS]
    with pytest.raises(ExportRefused, match="mock"):
        export_sheets(mock, QUESTIONS, tmp_path, seed=1, view="clinical")


def test_mock_records_are_marked_when_allowed(tmp_path):
    mock = [dict(r, is_mock=True) for r in RECORDS]
    paths = export_sheets(mock, QUESTIONS, tmp_path, seed=1, view="clinical", allow_mock=True)
    assert {r["mock_flag"] for r in _csv(paths["clinical"]["sheet"])} == {"MOCK"}


def test_failed_and_replayed_records_are_not_rated_but_counted(tmp_path):
    recs = RECORDS + [_rec("q9", "A", status="failed"), _rec("q8", "B", status="cached_replay")]
    qs = dict(QUESTIONS, q9=_q("q9"), q8=_q("q8"))
    paths = export_sheets(recs, qs, tmp_path, seed=1, view="clinical")
    assert len(_csv(paths["clinical"]["sheet"])) == 18
    assert paths["excluded"] == {"failed": 1, "cached_replay": 1}


def test_clinical_sheet_answers_carry_no_citation_markers(tmp_path):
    paths = export_sheets(RECORDS, QUESTIONS, tmp_path, seed=11, view="clinical")
    rows = _csv(paths["clinical"]["sheet"])
    assert {r["answer_text"] for r in rows} == {"Keep it cold. Cap on."}
    assert not any("[E" in r["answer_text"] for r in rows)



def test_support_evidence_for_spl_passages_has_sections_but_no_pages(tmp_path):
    rec = _rec("q0", "B")
    rec["retrieval"]["selected"] = [
        {"label": "E1", "chunk_id": "s1", "title": "SPL label",
         "section_path": ["2 DOSAGE", "2.2 Placeholder"], "page_start": None, "page_end": None,
         "text": "SPL passage text."}]
    paths = export_sheets([rec], QUESTIONS, tmp_path, seed=3, view="support")
    [row] = _csv(paths["support"]["sheet"])
    assert row["evidence"] == "[E1] SPL label | 2 DOSAGE / 2.2 Placeholder\nSPL passage text."


def test_support_evidence_for_pdf_passages_keeps_pages(tmp_path):
    paths = export_sheets([_rec("q0", "B")], QUESTIONS, tmp_path, seed=3, view="support")
    [row] = _csv(paths["support"]["sheet"])
    assert "[E1] Label | 16 | pp. 29\nPassage one text." in row["evidence"]
