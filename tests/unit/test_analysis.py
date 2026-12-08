"""EVAL-06..EVAL-08, MET-01: paired intent-clustered contrasts without imputation.

Ratings here are synthetic test values written inside the test; they are not study data.
"""

import csv

import pytest

from glp1rag.analysis import AnalysisRefused, analyze, retrieval_metrics
from glp1rag.export import CLINICAL_RATINGS
from glp1rag.questions import Reference

CORRECT = "correct_key_facts_0_2"


def _write(path, header, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=header)
        w.writeheader()
        w.writerows(rows)


def _sheet(tmp_path, cells, mock=False):
    """cells: list of (question_id, intent_group, arm, repeat, correct_value)."""
    sheet, key = [], []
    for i, (qid, group, arm, rep, value) in enumerate(cells):
        mid = f"M{i:03d}"
        row = dict.fromkeys(CLINICAL_RATINGS, "")
        row.update(masked_id=mid, **{CORRECT: value})
        sheet.append(row)
        key.append({"masked_id": mid, "record_id": f"r:{qid}:{arm}:r{rep}", "run_id": "r",
                    "question_id": qid, "intent_group_id": group, "arm": arm, "repeat_id": rep,
                    "is_mock": str(mock)})
    _write(tmp_path / "sheet.csv", ["masked_id", *CLINICAL_RATINGS], sheet)
    _write(tmp_path / "key.csv", list(key[0]), key)
    return tmp_path / "sheet.csv", tmp_path / "key.csv"


CELLS = [("q1", "g1", "A", 1, "0"), ("q1", "g1", "B", 1, "2"),
         ("q2", "g1", "A", 1, "1"), ("q2", "g1", "B", 1, "2"),
         ("q3", "g2", "A", 1, "2"), ("q3", "g2", "B", 1, "1")]


def test_paired_difference_is_averaged_within_then_across_intent_groups(tmp_path):
    sheet, key = _sheet(tmp_path, CELLS)
    rep = analyze([sheet], key, records=[], seed=5, n_boot=2000)
    c = rep["contrasts"]["B_minus_A"][CORRECT]
    # g1: diffs 2 and 1 -> 1.5; g2: diff -1 -> -1; mean over groups = 0.25
    assert c["estimate"] == pytest.approx(0.25)
    assert (c["n_questions"], c["n_intent_groups"]) == (3, 2)
    assert -1.0 <= c["ci95"][0] <= c["estimate"] <= c["ci95"][1] <= 1.5


def test_bootstrap_is_reproducible_by_seed(tmp_path):
    sheet, key = _sheet(tmp_path, CELLS)
    a = analyze([sheet], key, records=[], seed=5, n_boot=2000)["contrasts"]["B_minus_A"][CORRECT]
    b = analyze([sheet], key, records=[], seed=5, n_boot=2000)["contrasts"]["B_minus_A"][CORRECT]
    assert a["ci95"] == b["ci95"]
    assert a["bootstrap"] == {"resamples": 2000, "seed": 5, "unit": "intent_group"}


def test_repeats_are_averaged_before_differencing(tmp_path):
    cells = [("q1", "g1", "A", 1, "0"), ("q1", "g1", "A", 2, "1"), ("q1", "g1", "B", 1, "2")]
    sheet, key = _sheet(tmp_path, cells)
    c = analyze([sheet], key, records=[], seed=1, n_boot=100)["contrasts"]["B_minus_A"][CORRECT]
    assert c["estimate"] == pytest.approx(1.5)


def test_blank_cells_are_missing_not_imputed(tmp_path):
    cells = CELLS[:5] + [("q3", "g2", "B", 1, "")]
    sheet, key = _sheet(tmp_path, cells)
    rep = analyze([sheet], key, records=[], seed=5, n_boot=500)
    assert rep["missing"]["B"][CORRECT] == 1
    assert rep["missing"]["A"][CORRECT] == 0
    c = rep["contrasts"]["B_minus_A"][CORRECT]
    assert (c["n_questions"], c["n_intent_groups"]) == (2, 1)
    assert c["estimate"] == pytest.approx(1.5)


def test_invalid_rating_value_is_rejected(tmp_path):
    sheet, key = _sheet(tmp_path, [("q1", "g1", "A", 1, "3"), ("q1", "g1", "B", 1, "1")])
    with pytest.raises(ValueError, match=CORRECT):
        analyze([sheet], key, records=[], seed=1, n_boot=10)


def test_mock_ratings_are_refused_without_flag(tmp_path):
    sheet, key = _sheet(tmp_path, CELLS, mock=True)
    with pytest.raises(AnalysisRefused, match="mock"):
        analyze([sheet], key, records=[], seed=1, n_boot=10)


def test_failures_are_listed_per_arm_separately(tmp_path):
    sheet, key = _sheet(tmp_path, CELLS)
    records = [{"arm": "A", "status": "failed", "is_mock": False},
               {"arm": "B", "status": "fresh", "is_mock": False},
               {"arm": "B", "status": "cached_replay", "is_mock": False},
               {"arm": "C", "status": "failed", "is_mock": False}]
    rep = analyze([sheet], key, records=records, seed=1, n_boot=10)
    assert rep["generation_status"] == {"A": {"failed": 1}, "B": {"fresh": 1, "cached_replay": 1},
                                        "C": {"failed": 1}}


def _ref(qid, evidence):
    return Reference(question_id=qid, expected_facts=[], evidence=evidence,
                     answerability_in_corpus="answerable", acceptable_handling="answer",
                     unacceptable_claims=[], validation_status="unvalidated_author_draft")


def test_retrieval_metrics_match_evidence_by_document_and_page_overlap():
    refs = {"q1": _ref("q1", [{"doc_id": "d1", "pages": "29"}, {"doc_id": "d1", "pages": "41"}]),
            "q2": _ref("q2", [])}

    def rec(qid, arm, selected):
        return {"question_id": qid, "arm": arm, "status": "fresh",
                "retrieval": {"selected": selected, "retrieval_empty": not selected}}

    records = [rec("q1", "B", [{"doc_id": "d1", "page_start": 28, "page_end": 29}]),
               rec("q1", "C", [{"doc_id": "d1", "page_start": 29, "page_end": 29},
                               {"doc_id": "d1", "page_start": 41, "page_end": 41}]),
               rec("q2", "C", [])]
    m = retrieval_metrics(records, refs)
    assert m["label"] == "unvalidated_reference"
    assert m["arms"]["B"]["mean_evidence_recall"] == pytest.approx(0.5)
    assert m["arms"]["C"]["mean_evidence_recall"] == pytest.approx(1.0)
    assert m["arms"]["C"]["empty_retrievals"] == 1
    assert m["arms"]["C"]["questions_with_reference_evidence"] == 1


def test_c_minus_b_contrast_uses_arms_c_and_b(tmp_path):
    cells = [("q1", "g1", "A", 1, "0"), ("q1", "g1", "B", 1, "1"), ("q1", "g1", "C", 1, "2"),
             ("q2", "g2", "A", 1, "1"), ("q2", "g2", "B", 1, "1"), ("q2", "g2", "C", 1, "0")]
    sheet, key = _sheet(tmp_path, cells)
    rep = analyze([sheet], key, records=[], seed=3, n_boot=500)["contrasts"]
    assert rep["C_minus_B"][CORRECT]["estimate"] == pytest.approx(0.0)  # (+1, -1)
    assert rep["B_minus_A"][CORRECT]["estimate"] == pytest.approx(0.5)  # (+1, 0)


def test_default_interval_is_95_percent_with_10000_resamples(tmp_path):
    # Group means 0, 1, 2: the bootstrap mean of 3 draws hits 0 and 2 each with p = 1/27 > 2.5%,
    # so the 2.5th and 97.5th percentiles are exactly 0 and 2.
    cells = [("q1", "g1", "A", 1, "0"), ("q1", "g1", "B", 1, "0"),
             ("q2", "g2", "A", 1, "0"), ("q2", "g2", "B", 1, "1"),
             ("q3", "g3", "A", 1, "0"), ("q3", "g3", "B", 1, "2")]
    sheet, key = _sheet(tmp_path, cells)
    c = analyze([sheet], key, records=[], seed=9)["contrasts"]["B_minus_A"][CORRECT]
    assert c["estimate"] == pytest.approx(1.0)
    assert c["ci95"] == [0.0, 2.0]
    assert c["bootstrap"]["resamples"] == 10_000



def test_evidence_matches_by_quote_in_the_same_document():
    from glp1rag.analysis import evidence_matched

    item = {"doc_id": "d1", "quote": "Store  in the REFRIGERATOR", "pages": "3"}
    passage = {"doc_id": "d1", "text": "Before first use:\nstore in the refrigerator at 2-8 C.",
               "page_start": None, "page_end": None}
    assert evidence_matched(item, passage) is True
    assert evidence_matched(item, dict(passage, doc_id="d2")) is False
    assert evidence_matched(item, dict(passage, text="Store at room temperature.")) is False
    # a quote rules over page overlap
    assert evidence_matched(item, dict(passage, text="other text", page_start=3,
                                       page_end=3)) is False


def test_retrieval_metrics_use_quotes_for_spl_passages():
    refs = {"q1": _ref("q1", [{"doc_id": "s1", "quote": "weeks 9 through 12"},
                              {"doc_id": "s1", "quote": "not retrieved sentence"}])}
    rec = {"question_id": "q1", "arm": "C", "status": "fresh",
           "retrieval": {"selected": [{"doc_id": "s1", "text": "Weeks 9 through 12: 1 mg",
                                       "page_start": None, "page_end": None}],
                         "retrieval_empty": False}}
    m = retrieval_metrics([rec], refs)
    assert m["arms"]["C"]["mean_evidence_recall"] == pytest.approx(0.5)
    assert "quote" in m["method"]
