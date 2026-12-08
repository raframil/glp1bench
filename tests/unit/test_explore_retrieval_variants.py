"""Offline tests of the D8 miss anatomy and gate in scripts/explore_retrieval_variants.py."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from explore_retrieval_variants import (  # noqa: E402
    MID,
    OUT,
    TOP,
    anatomy,
    choose_variant,
    evidence_rank_class,
    other_label_same_section,
    own_label_share,
    recall_at_k,
)


def _cand(cid, rerank_rank, status):
    return {"chunk_id": cid, "rerank_rank": rerank_rank, "status": status}


def _sel(cid, doc, code=None):
    return {"chunk_id": cid, "doc_id": doc, "section_code": code}


def _trace(selected, candidates):
    return {"selected": selected, "candidates": candidates}


TRACE = _trace([_sel("a", "own", "34068-7"), _sel("b", "other", "34068-7"),
                _sel("c", "other", "43685-7"), _sel("d", "own")],
               [_cand("a", 1, "selected"), _cand("b", 2, "selected"), _cand("c", 3, "selected"),
                _cand("d", 4, "selected"), _cand("e", 9, "rank_below_k"),
                _cand("f", 15, "duplicate"), _cand("g", None, "not_reranked")])


def test_rank_class_top_6_when_an_evidence_chunk_is_selected():
    r = evidence_rank_class(TRACE, {"c", "e"})
    assert r == {"class": TOP, "best_rerank_rank": 3, "best_status": "selected"}


def test_rank_class_7_20_when_only_reranked_below_k():
    assert evidence_rank_class(TRACE, {"e", "f", "g"})["class"] == MID
    assert evidence_rank_class(TRACE, {"e", "f"})["best_rerank_rank"] == 9
    assert evidence_rank_class(TRACE, {"f"})["best_status"] == "duplicate"


def test_rank_class_not_reranked():
    assert evidence_rank_class(TRACE, {"g", "zz"}) == {"class": OUT, "best_rerank_rank": None,
                                                       "best_status": None}


def test_recall_and_own_label_share():
    assert recall_at_k(TRACE, {"a", "e"}) == 0.5
    assert recall_at_k(TRACE, set()) == 0.0
    assert own_label_share(TRACE, "own") == 0.5
    assert own_label_share(_trace([], []), "own") is None


def test_other_label_same_section_ignores_own_label_and_other_codes():
    assert other_label_same_section(TRACE, "own", {"34068-7"}) == ["b"]
    assert other_label_same_section(TRACE, "own", {"99999-9"}) == []


def test_anatomy_reads_section_codes_of_the_reference_chunks():
    ref = {"items": [{"evidence": [{"chunk_id": "e"}]}, {"item_id": "u1"}]}
    a = anatomy(TRACE, ref, "own", {"e": "43685-7"})
    assert a["class"] == MID and a["recall_at_6"] == 0.0
    assert a["reference_section_codes"] == ["43685-7"]
    assert a["other_label_same_section_chunks"] == ["c"]


def test_gate_picks_more_hits_and_needs_34():
    s = {"product_filter": {"hits": 29, "evidence_recall_at_6": 0.3},
         "product_query": {"hits": 21, "evidence_recall_at_6": 0.2}}
    g = choose_variant(s)
    assert (g["chosen_variant"], g["gate_passed"], g["tie_on_hits"]) == \
        ("product_filter", False, False)
    s["product_query"]["hits"] = 34
    g = choose_variant(s)
    assert (g["chosen_variant"], g["gate_passed"]) == ("product_query", True)


def test_gate_tie_breaks_on_recall_then_order():
    s = {"product_filter": {"hits": 34, "evidence_recall_at_6": 0.3},
         "product_query": {"hits": 34, "evidence_recall_at_6": 0.4}}
    assert choose_variant(s)["chosen_variant"] == "product_query"
    assert choose_variant(s)["tie_on_hits"]
    s["product_query"]["evidence_recall_at_6"] = 0.3
    assert choose_variant(s)["chosen_variant"] == "product_filter"
