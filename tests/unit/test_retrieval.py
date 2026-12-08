"""RUN-04..RUN-06 and routing edge cases for arms B and C (neutral placeholder chunks)."""

import dataclasses
from pathlib import Path

import pytest

from glp1rag.acquire import load_sources
from glp1rag.config import Retrieval
from glp1rag.models import OverlapScorer
from glp1rag.questions import Question
from glp1rag.retrieval import audience_quota, build_alias_table, resolve_products, retrieve, rrf
from glp1rag.store import Filters, Hit
from tests.fakes import MemorySearcher, RecordingScorer

ROOT = Path(__file__).resolve().parents[2]
TABLE = build_alias_table(load_sources(ROOT / "corpus" / "sources.toml"))
RCFG = Retrieval(dense_top_k=10, lexical_top_k=10, rrf_k=60, rerank_top_n=8, final_k=6,
                 context_token_budget=10_000, audience_matched_slots=4)
OZ_INJ, OZ_TAB, RYB, WEG_INJ, WEG_TAB = ("us-ozempic-injection", "us-ozempic-tablets",
                                         "us-rybelsus-tablets", "us-wegovy-injection",
                                         "us-wegovy-tablets")


def _c(cid, text, products, audience="professional", jurisdiction="US", current=True):
    return {"chunk_id": cid, "doc_id": "d-" + products[0], "title": "T", "text": text,
            "retrieval_text": text, "product_ids": list(products), "jurisdiction": jurisdiction,
            "audience": audience, "is_current_version": current, "version_date": "05/2026",
            "section_path": ["S"], "page_start": 1, "page_end": 1}


CHUNKS = [
    _c("c01", "storage placeholder alpha", [OZ_INJ]),
    _c("c02", "storage placeholder beta", [OZ_INJ], "patient"),
    _c("c03", "storage placeholder gamma", [OZ_TAB, RYB]),
    _c("c04", "storage placeholder delta", [OZ_TAB, RYB], "patient"),
    _c("c05", "storage placeholder epsilon", [WEG_INJ, WEG_TAB]),
    _c("c06", "storage placeholder zeta", [WEG_INJ, WEG_TAB], "patient"),
    _c("c07", "storage placeholder eta", [OZ_INJ], jurisdiction="BR"),
    _c("c08", "storage placeholder theta", [OZ_INJ], current=False),
    _c("c09", "storage placeholder iota", [OZ_INJ]),
    _c("c10", "storage placeholder kappa", [OZ_INJ]),
]


def _q(text, audience="patient", jurisdiction="US", product_context=None):
    return Question(question_id="q", intent_group_id="g", text=text, input_language="en",
                    output_language="en", target_jurisdiction=jurisdiction, audience=audience,
                    origin="author_written_synthetic", category="x",
                    product_context=product_context, split="dev")


def _run(question, arm, chunks=CHUNKS, rcfg=RCFG, count_tokens=lambda s: len(s.split())):
    searcher, scorer = MemorySearcher(chunks), RecordingScorer(OverlapScorer())
    trace = retrieve(question, arm, searcher, scorer, rcfg, TABLE, count_tokens)
    return trace, searcher, scorer


def _hit(cid, rank):
    return Hit(chunk_id=cid, rank=rank, score=0.0, retrieval_text=cid,
               metadata={"chunk_id": cid, "audience": "patient"})


def test_rrf_scores_and_order():
    fused = rrf([_hit("a", 1), _hit("b", 2)], [_hit("b", 1), _hit("c", 2)], k=60)
    assert [c["chunk_id"] for c in fused] == ["b", "a", "c"]
    assert fused[0]["rrf_score"] == pytest.approx(1 / 62 + 1 / 61)
    assert fused[1]["rrf_score"] == pytest.approx(1 / 61)
    assert (fused[0]["dense_rank"], fused[0]["lexical_rank"]) == (2, 1)
    assert fused[2]["dense_rank"] is None


def test_rrf_ties_break_by_chunk_id():
    fused = rrf([_hit("y", 1)], [_hit("x", 1)], k=60)
    assert [c["chunk_id"] for c in fused] == ["x", "y"]


def test_arm_b_uses_no_filters():
    trace, searcher, _ = _run(_q("How do I handle storage of Ozempic tablets?"), "B")
    assert [call[3] for call in searcher.calls] == [Filters(), Filters()]
    assert trace["routing"] is None
    assert trace["filters"] == {"jurisdiction": None, "product_ids": None, "current_only": False}


def test_arm_c_filters_by_jurisdiction_product_and_current_version():
    trace, searcher, _ = _run(_q("How do I handle storage of Ozempic tablets?"), "C")
    expected = Filters(jurisdiction="US", product_ids=(OZ_TAB,), current_only=True)
    # policy queries use the filters; the two later calls are the unfiltered eligibility audit
    assert [call[3] for call in searcher.calls[:2]] == [expected, expected]
    assert [call[3] for call in searcher.calls[2:]] == [Filters(), Filters()]
    assert {p["chunk_id"] for p in trace["selected"]} == {"c03", "c04"}
    assert trace["routing"]["status"] == "resolved"


def test_b_and_c_share_pool_sizes_rerank_depth_and_k():
    for arm in ("B", "C"):
        trace, searcher, scorer = _run(_q("storage placeholder Ozempic"), arm)
        policy_calls = searcher.calls[:2]  # C adds two unfiltered audit calls after these
        assert [(c[0], c[2]) for c in policy_calls] == [("dense", 10), ("lexical", 10)]
        assert [(c[0], c[2]) for c in searcher.calls[2:]] == (
            [("dense", 10), ("lexical", 10)] if arm == "C" else [])
        assert len(scorer.batches) == 1 and len(scorer.batches[0]) <= RCFG.rerank_top_n
        assert len(trace["selected"]) <= RCFG.final_k


def test_query_is_identical_for_b_and_c():
    q = _q("storage question", product_context="OZEMPIC pen")
    tb, _, _ = _run(q, "B")
    tc, _, _ = _run(q, "C")
    assert tb["query"] == tc["query"] == "storage question OZEMPIC pen"


def _ranked(audiences):
    return [{"chunk_id": f"r{i}", "audience": a, "rerank_rank": i + 1}
            for i, a in enumerate(audiences)]


def test_audience_quota_fills_matched_slots_first_then_rank_order():
    ranked = _ranked(["professional"] * 5 + ["patient"] * 5)
    chosen = audience_quota(ranked, "patient", k=6, matched_slots=4)
    assert [c["chunk_id"] for c in chosen] == ["r5", "r6", "r7", "r8", "r0", "r1"]


def test_audience_quota_with_few_matched_fills_rest_by_rank():
    ranked = _ranked(["professional"] * 6 + ["patient"] * 2)
    chosen = audience_quota(ranked, "patient", k=6, matched_slots=4)
    assert [c["chunk_id"] for c in chosen] == ["r6", "r7", "r0", "r1", "r2", "r3"]


def test_audience_quota_never_exceeds_available_candidates():
    assert len(audience_quota(_ranked(["patient", "professional"]), "patient", 6, 4)) == 2


def test_c_never_pads_with_ineligible_passages():
    trace, _, _ = _run(_q("storage placeholder for Wegovy"), "C")
    assert {p["chunk_id"] for p in trace["selected"]} == {"c05", "c06"}
    assert len(trace["selected"]) == 2


def test_product_not_in_corpus_retrieves_without_product_filter():
    trace, searcher, _ = _run(_q("storage placeholder for Trulicity"), "C")
    assert trace["routing"]["status"] == "product_not_in_corpus"
    assert searcher.calls[0][3] == Filters(jurisdiction="US", product_ids=None, current_only=True)


def test_product_unresolved_retrieves_without_product_filter():
    trace, searcher, _ = _run(_q("storage placeholder for GLP-1 medicines"), "C")
    assert trace["routing"]["status"] == "product_unresolved"
    assert searcher.calls[0][3].product_ids is None


def test_unknown_jurisdiction_applies_no_jurisdiction_filter():
    trace, searcher, _ = _run(_q("storage placeholder Ozempic", jurisdiction="unknown"), "C")
    assert searcher.calls[0][3].jurisdiction is None
    assert trace["routing"]["jurisdiction_filter"] == "none"


def test_zero_eligible_passages_gives_empty_retrieval():
    trace, _, scorer = _run(_q("storage placeholder Ozempic", jurisdiction="MX"), "C")
    assert trace["selected"] == []
    assert trace["retrieval_empty"] is True
    assert trace["candidates"] == []


def test_budget_overflow_drops_lowest_ranked_passages():
    rcfg = dataclasses.replace(RCFG, context_token_budget=7)  # each placeholder text = 3 tokens
    trace, _, _ = _run(_q("storage placeholder Ozempic injection"), "B", rcfg=rcfg)
    assert len(trace["selected"]) == 2
    assert trace["context_tokens"] == 6
    dropped = [c for c in trace["candidates"] if c["status"] == "dropped_budget"]
    assert len(dropped) == 4
    kept_ranks = [c["rerank_rank"] for c in trace["candidates"] if c["status"] == "selected"]
    assert max(kept_ranks) < min(c["rerank_rank"] for c in dropped)


def test_selected_passages_carry_labels_and_provenance():
    trace, _, _ = _run(_q("storage placeholder"), "B")
    first = trace["selected"][0]
    assert first["label"] == "E1"
    for key in ("chunk_id", "doc_id", "title", "section_path", "page_start", "page_end",
                "audience", "jurisdiction", "version_date", "text", "spl_version",
                "section_code"):
        assert key in first


def test_selected_passages_pass_spl_fields_through():
    chunk = dict(_c("s1", "storage placeholder spl", [OZ_INJ]), spl_version="19",
                 section_code="34068-7", effective_time="20260618", page_start=None,
                 page_end=None)
    trace, _, _ = _run(_q("storage placeholder"), "B", chunks=[chunk])
    [p] = trace["selected"]
    assert (p["spl_version"], p["section_code"], p["effective_time"], p["page_start"]) == (
        "19", "34068-7", "20260618", None)


@pytest.mark.parametrize("text,expected", [
    ("Ozempic tablets", {OZ_TAB}),
    ("my Ozempic pen", {OZ_INJ}),
    ("Ozempic", {OZ_INJ, OZ_TAB}),
    ("semaglutide", {OZ_INJ, OZ_TAB, RYB, WEG_INJ, WEG_TAB}),
    ("semaglutide pills", {OZ_TAB, RYB, WEG_TAB}),
    ("switching from Rybelsus to Wegovy", {RYB, WEG_INJ, WEG_TAB}),
])
def test_resolve_products(text, expected):
    routing = resolve_products(text, None, TABLE)
    assert set(routing.product_ids) == expected
    assert routing.status == "resolved"


def test_product_context_contributes_to_resolution():
    routing = resolve_products("How should I store it?", "WEGOVY tablets", TABLE)
    assert set(routing.product_ids) == {WEG_TAB}


QUOTA_CHUNKS = (
    [_c(f"p{i}", f"storage placeholder alpha beta gamma prof{i}", [OZ_INJ]) for i in range(5)]
    + [_c(f"t{i}", f"storage placeholder pat{i}", [OZ_INJ], "patient") for i in range(5)])


def test_arm_c_applies_the_audience_quota_inside_retrieve():
    rcfg = dataclasses.replace(RCFG, rerank_top_n=10)
    q = _q("storage placeholder alpha beta gamma", audience="patient")
    b, _, _ = _run(q, "B", chunks=QUOTA_CHUNKS, rcfg=rcfg)
    c, _, _ = _run(q, "C", chunks=QUOTA_CHUNKS, rcfg=rcfg)
    b_aud = [p["audience"] for p in b["selected"]]
    c_aud = [p["audience"] for p in c["selected"]]
    assert b_aud.count("patient") == 1  # plain rerank order favours the professional chunks
    assert (c_aud.count("patient"), c_aud.count("professional")) == (4, 2)
    ranks = {x["chunk_id"]: x["rerank_rank"] for x in c["candidates"]}
    assert [ranks[p["chunk_id"]] for p in c["selected"]] == sorted(
        ranks[p["chunk_id"]] for p in c["selected"])  # passages presented in rerank order


def test_budget_exactly_equal_to_selected_total_keeps_every_passage():
    rcfg = dataclasses.replace(RCFG, context_token_budget=18)  # 6 passages x 3 tokens
    trace, _, _ = _run(_q("storage placeholder"), "B", rcfg=rcfg)
    assert len(trace["selected"]) == 6
    assert trace["context_tokens"] == 18
    assert not [c for c in trace["candidates"] if c["status"] == "dropped_budget"]


def test_arm_c_records_excluded_candidates_with_reasons_without_changing_selection():
    trace, _, _ = _run(_q("How do I handle storage of Ozempic tablets?"), "C")
    assert {p["chunk_id"] for p in trace["selected"]} == {"c03", "c04"}
    reasons = {e["chunk_id"]: e["reasons"] for e in trace["filtered_out"]}
    assert reasons["c07"] == ["jurisdiction", "product"]
    assert reasons["c08"] == ["product", "not_current_version"]
    assert reasons["c01"] == ["product"]
    assert not {"c03", "c04"} & set(reasons)
    assert all(c["eligible"] is True for c in trace["candidates"])
    assert trace["audit_timing_ms"] >= 0


def test_arm_b_has_no_filtered_out_candidates():
    trace, searcher, _ = _run(_q("storage placeholder"), "B")
    assert trace["filtered_out"] == []
    assert len(searcher.calls) == 2  # no audit queries without filters


class _Clock:
    def __init__(self):
        self.t = 0.0


class _TimedSearcher(MemorySearcher):
    """Advances a fake clock: 1 ms per filtered (policy) query, 1 s per unfiltered audit query."""

    def __init__(self, chunks, clock):
        super().__init__(chunks)
        self.clock = clock

    def dense(self, query, k, filters):
        self.clock.t += 1.0 if filters.is_empty() else 0.001
        return super().dense(query, k, filters)

    def lexical(self, query, k, filters):
        self.clock.t += 1.0 if filters.is_empty() else 0.001
        return super().lexical(query, k, filters)


def test_audit_time_is_reported_apart_from_policy_time(monkeypatch):
    import glp1rag.retrieval as retrieval_module

    clock = _Clock()
    monkeypatch.setattr(retrieval_module.time, "perf_counter", lambda: clock.t)
    trace = retrieve(_q("How do I handle storage of Ozempic tablets?"), "C",
                     _TimedSearcher(CHUNKS, clock), OverlapScorer(), RCFG, TABLE,
                     lambda s: len(s.split()))
    assert trace["timing_ms"] == pytest.approx(2.0)  # two filtered policy queries
    assert trace["audit_timing_ms"] == pytest.approx(2000.0)  # two unfiltered audit queries



# ---- corpus-cleanup DEDUP-01..02 ----

def _dup(cid, text, audience="patient", products=(OZ_INJ,)):
    c = _c(cid, text, list(products), audience)
    c["text_sha256"] = "h-" + text  # identical text -> identical hash
    return c


DUP_CHUNKS = (
    [_dup(f"d{i}", "storage placeholder alpha beta gamma copy") for i in range(3)]
    + [_dup(f"u{i}", f"storage placeholder alpha unique{i}") for i in range(3)]
    + [_dup(f"p{i}", f"storage placeholder prof{i}", "professional") for i in range(4)])


@pytest.mark.parametrize("arm", ["B", "C"])
def test_identical_passages_take_one_slot_and_are_marked_duplicate(arm):
    rcfg = dataclasses.replace(RCFG, rerank_top_n=10)
    trace, _, _ = _run(_q("storage placeholder alpha beta gamma copy"), arm, chunks=DUP_CHUNKS,
                       rcfg=rcfg)
    selected = [p["chunk_id"] for p in trace["selected"]]
    assert selected.count("d0") == 1 and "d1" not in selected and "d2" not in selected
    assert len({p["text"] for p in trace["selected"]}) == len(selected) == 6
    dups = {c["chunk_id"]: c["duplicate_of"] for c in trace["candidates"]
            if c["status"] == "duplicate"}
    assert dups == {"d1": "d0", "d2": "d0"}


def test_duplicates_do_not_fill_the_c_audience_quota():
    rcfg = dataclasses.replace(RCFG, rerank_top_n=10)
    trace, _, _ = _run(_q("storage placeholder alpha beta gamma copy"), "C", chunks=DUP_CHUNKS,
                       rcfg=rcfg)
    patient = [p["chunk_id"] for p in trace["selected"] if p["audience"] == "patient"]
    assert sorted(patient) == ["d0", "u0", "u1", "u2"]  # 4 distinct patient passages



def _hashed(cid, retrieval_text, text_hash, audience="patient"):
    c = _c(cid, "shared body text", [OZ_INJ], audience)
    c["retrieval_text"], c["text_sha256"] = retrieval_text, text_hash
    return c


def test_dedup_keeps_the_higher_ranked_copy_not_the_lowest_chunk_id():
    # same text hash, different headings: z9 matches the query better than a1
    chunks = [_hashed("a1", "Section Other\nshared body text", "same"),
              _hashed("z9", "Section Storage placeholder\nshared body text", "same")]
    trace, _, _ = _run(_q("storage placeholder"), "B", chunks=chunks)
    assert [p["chunk_id"] for p in trace["selected"]] == ["z9"]
    dup = {c["chunk_id"]: c["duplicate_of"] for c in trace["candidates"]
           if c["status"] == "duplicate"}
    assert dup == {"a1": "z9"}


def test_dedup_key_is_the_text_hash_not_the_retrieval_text():
    chunks = [_hashed("k1", "storage placeholder same heading", "hash-1"),
              _hashed("k2", "storage placeholder same heading", "hash-2")]
    trace, _, _ = _run(_q("storage placeholder"), "B", chunks=chunks)
    assert sorted(p["chunk_id"] for p in trace["selected"]) == ["k1", "k2"]



class _PreferMarkedScorer:
    """Reranks passages containing PREFERRED first, whatever the fusion order was."""

    def score(self, query, texts):
        return [1.0 if "PREFERRED" in t else 0.1 for t in texts]


def test_dedup_runs_after_reranking_and_keeps_the_higher_reranked_copy():
    # f1 wins fusion (more query overlap); the reranker prefers f2; same text hash
    chunks = [_hashed("f1", "storage placeholder alpha beta gamma", "same"),
              _hashed("f2", "storage PREFERRED", "same")]
    trace = retrieve(_q("storage placeholder alpha beta gamma"), "B", MemorySearcher(chunks),
                     _PreferMarkedScorer(), RCFG, TABLE, lambda s: len(s.split()))
    fused_first = min(trace["candidates"], key=lambda c: -c["rrf_score"])["chunk_id"]
    assert fused_first == "f1"
    assert [p["chunk_id"] for p in trace["selected"]] == ["f2"]
    dups = [c for c in trace["candidates"] if c["status"] == "duplicate"]
    assert [(c["chunk_id"], c["duplicate_of"]) for c in dups] == [("f1", "f2")]
    assert all(c["rerank_rank"] is not None for c in dups)
