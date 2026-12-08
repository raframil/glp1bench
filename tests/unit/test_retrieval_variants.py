"""D8 retrieval variants: filter and query construction on the frozen arm-B path (offline)."""

from pathlib import Path

import pytest

from glp1rag.acquire import load_sources
from glp1rag.cases import Encounter, Event, Trajectory
from glp1rag.config import Retrieval
from glp1rag.models import OverlapScorer
from glp1rag.retrieval import build_alias_table
from glp1rag.retrieval_variants import (
    FilteredSearcher,
    context_routing,
    product_filter,
    product_names,
    product_query,
    retrieve_frozen,
    retrieve_variant,
    variant_inputs,
)
from glp1rag.store import Filters
from tests.fakes import MemorySearcher, RecordingScorer

ROOT = Path(__file__).resolve().parents[2]
SOURCES = load_sources(ROOT / "corpus" / "sources.toml")
TABLE = build_alias_table(SOURCES)
PRODUCTS = SOURCES["products"]
RCFG = Retrieval(dense_top_k=10, lexical_top_k=10, rrf_k=60, rerank_top_n=8, final_k=6,
                 context_token_budget=10_000, audience_matched_slots=4)
OZ_INJ, OZ_TAB, RYB, WEG_INJ = ("us-ozempic-injection", "us-ozempic-tablets",
                                "us-rybelsus-tablets", "us-wegovy-injection")


def _traj(events, message, date="2026-07-15"):
    enc = Encounter(encounter_id="t-e1", date=date, message=message,
                    message_origin="author_written_synthetic", source_question_id=None,
                    wording=None, adaptation=[])
    evs = [Event(event_id=f"ev{i}", date=d, kind="note", text=t)
           for i, (d, t) in enumerate(events)]
    traj = Trajectory(trajectory_id="t", split="test", family="F00", product_id=OZ_INJ,
                      label_doc_id="d-oz", origin="author_written_synthetic", sex="female",
                      birth_year=1970, events=evs, encounters=[enc])
    return traj, enc


def _c(cid, text, products):
    return {"chunk_id": cid, "doc_id": "d-" + products[0], "title": "T", "text": text,
            "retrieval_text": text, "product_ids": list(products), "jurisdiction": "US",
            "audience": "patient", "is_current_version": True, "version_date": "05/2026",
            "section_path": ["S"], "page_start": None, "page_end": None}


CHUNKS = [_c("c1", "missed dose placeholder alpha", [OZ_INJ]),
          _c("c2", "missed dose placeholder beta", [OZ_TAB, RYB]),
          _c("c3", "missed dose placeholder gamma", [WEG_INJ]),
          _c("c4", "missed dose placeholder ozempic injection", [WEG_INJ])]


def test_history_resolves_the_product_the_message_does_not_name():
    traj, enc = _traj([("2026-01-05", "Started Ozempic 0.25 mg weekly injection.")],
                      "I missed my dose yesterday. What should I do?")
    routing = context_routing(traj, enc, TABLE)
    assert routing.product_ids == (OZ_INJ,)
    assert product_filter(routing) == Filters(product_ids=(OZ_INJ,))


def test_events_on_or_after_the_encounter_date_are_not_used():
    traj, enc = _traj([("2026-07-15", "Switched to Wegovy.")], "I missed my dose.")
    assert context_routing(traj, enc, TABLE).product_ids is None


def test_unresolved_products_give_no_filter_and_the_bare_message():
    traj, enc = _traj([], "I missed my dose.")
    routing = context_routing(traj, enc, TABLE)
    assert product_filter(routing) == Filters()
    assert product_filter(routing).is_empty()
    for variant in ("product_filter", "product_query"):
        query, filters, _ = variant_inputs(variant, traj, enc, TABLE, PRODUCTS)
        assert (query, filters) == ("I missed my dose.", Filters())


def test_product_names_and_query():
    names = product_names((OZ_INJ, OZ_TAB), PRODUCTS)
    assert names == ["OZEMPIC (semaglutide) injection", "OZEMPIC (semaglutide) tablets"]
    assert product_query("Missed dose?", names) == \
        "Missed dose? OZEMPIC (semaglutide) injection; OZEMPIC (semaglutide) tablets"
    assert product_query("Missed dose?", []) == "Missed dose?"
    assert product_names(None, PRODUCTS) == []


def test_variant_inputs_split_query_and_filter():
    traj, enc = _traj([("2026-01-05", "Started Ozempic injection.")], "I missed my dose.")
    q, f, _ = variant_inputs("product_filter", traj, enc, TABLE, PRODUCTS)
    assert (q, f) == ("I missed my dose.", Filters(product_ids=(OZ_INJ,)))
    q, f, _ = variant_inputs("product_query", traj, enc, TABLE, PRODUCTS)
    assert (q, f) == ("I missed my dose. OZEMPIC (semaglutide) injection", Filters())
    with pytest.raises(ValueError):
        variant_inputs("other", traj, enc, TABLE, PRODUCTS)


def test_filtered_searcher_overrides_the_filters_it_is_given():
    inner = MemorySearcher(CHUNKS)
    proxy = FilteredSearcher(inner, Filters(product_ids=(OZ_INJ,)))
    assert [h.chunk_id for h in proxy.lexical("missed dose", 10, Filters())] == ["c1"]
    assert [h.chunk_id for h in proxy.dense("missed dose", 10, Filters())] == ["c1"]


def test_product_filter_variant_selects_only_resolved_products():
    traj, enc = _traj([("2026-01-05", "Started Ozempic injection.")], "I missed my dose.")
    trace = retrieve_variant("product_filter", traj, enc, MemorySearcher(CHUNKS),
                             RecordingScorer(OverlapScorer()), RCFG, TABLE, PRODUCTS,
                             lambda s: len(s.split()))
    assert [p["chunk_id"] for p in trace["selected"]] == ["c1"]
    assert trace["query"] == "I missed my dose."
    assert trace["filters"]["product_ids"] == (OZ_INJ,)
    assert trace["variant"] == "product_filter"


def test_product_query_variant_searches_unfiltered_with_names():
    traj, enc = _traj([("2026-01-05", "Started Ozempic injection.")], "I missed my dose.")
    searcher = MemorySearcher(CHUNKS)
    trace = retrieve_variant("product_query", traj, enc, searcher,
                             RecordingScorer(OverlapScorer()), RCFG, TABLE, PRODUCTS,
                             lambda s: len(s.split()))
    assert all(call[3] == Filters() for call in searcher.calls)
    assert trace["query"] == "I missed my dose. OZEMPIC (semaglutide) injection"
    assert {p["chunk_id"] for p in trace["selected"]} == {"c1", "c2", "c3", "c4"}


def test_unresolved_variant_equals_the_frozen_retrieval():
    traj, enc = _traj([], "I missed my dose.")
    args = (RCFG, TABLE)
    frozen = retrieve_frozen(enc, MemorySearcher(CHUNKS), OverlapScorer(), *args,
                             lambda s: len(s.split()))
    for variant in ("product_filter", "product_query"):
        trace = retrieve_variant(variant, traj, enc, MemorySearcher(CHUNKS), OverlapScorer(),
                                 *args, PRODUCTS, lambda s: len(s.split()))
        assert trace["selected"] == frozen["selected"]
        assert trace["query"] == frozen["query"] == "I missed my dose."
