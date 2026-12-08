"""RUN-01/02/07/09..13 and DOC-03: run bookkeeping with fakes (no DB, no network)."""

import ast
import json
from pathlib import Path

import pytest

from glp1rag.acquire import load_sources
from glp1rag.config import Generator, Retrieval
from glp1rag.generate import GenResult, MockGenerator
from glp1rag.models import OverlapScorer
from glp1rag.questions import Question
from glp1rag.retrieval import build_alias_table, retrieve
from glp1rag.runner import (
    ResponseCache,
    RunConfigMismatch,
    RunDeps,
    estimate,
    parse_citations,
    read_records,
    run,
)
from tests.fakes import MemorySearcher

ROOT = Path(__file__).resolve().parents[2]
PROMPTS = ROOT / "prompts"
RCFG = Retrieval(dense_top_k=10, lexical_top_k=10, rrf_k=60, rerank_top_n=8, final_k=3,
                 context_token_budget=10_000, audience_matched_slots=2)
TABLE = build_alias_table(load_sources(ROOT / "corpus" / "sources.toml"))
CHUNKS = [{"chunk_id": f"c{i}", "doc_id": "d", "title": "T", "text": f"placeholder text {i}",
           "retrieval_text": f"placeholder text {i}", "product_ids": ["us-ozempic-injection"],
           "jurisdiction": "US", "audience": "patient", "is_current_version": True,
           "version_date": "05/2026", "section_path": ["S"], "page_start": 1, "page_end": 1}
          for i in range(5)]
SPEC_RECORD_KEYS = ["run_id", "record_id", "question_id", "arm", "repeat_id", "status", "is_mock",
                    "replay_of", "generator_config", "generator_config_hash", "prompt_hashes",
                    "corpus_hash", "retrieval", "messages", "answer", "answer_empty",
                    "citations", "timings_ms", "usage", "provider_response_id", "error",
                    "started_at", "finished_at"]


def _q(qid, text="placeholder question", audience="patient"):
    return Question(question_id=qid, intent_group_id="g-" + qid, text=text, input_language="en",
                    output_language="en", target_jurisdiction="US", audience=audience,
                    origin="author_written_synthetic", category="x", product_context=None,
                    split="dev")


class SpyRetriever:
    def __init__(self):
        self.calls = []

    def __call__(self, question, arm):
        self.calls.append((question.question_id, arm))
        return retrieve(question, arm, MemorySearcher(CHUNKS), OverlapScorer(), RCFG, TABLE,
                        lambda s: len(s.split()))


class FixedGenerator:
    cfg = Generator(provider="anthropic", model="fake-model", max_tokens=100, effort="medium")

    def __init__(self, text="Answer [E2] and [E9].", error=None):
        self.text, self.error, self.calls = text, error, 0

    def generate(self, messages):
        self.calls += 1
        if self.error:
            return GenResult(text=None, is_mock=False, request={}, error=self.error,
                             error_type="RuntimeError")
        return GenResult(text=self.text, is_mock=False, request={}, stop_reason="end_turn",
                         usage={"input_tokens": 10, "output_tokens": 5}, response_id="msg_x")


def _deps(generator=None, retriever=None, corpus_hash="corpus-1"):
    return RunDeps(retrieve_fn=retriever or SpyRetriever(), generator=generator or FixedGenerator(),
                   prompts_dir=PROMPTS, corpus_hash=corpus_hash, settings={"retrieval": "x"})


def _run(tmp_path, questions, deps, repeats=1, run_id="r1", cache=None, arms=("A", "B", "C")):
    return run(questions, list(arms), repeats, deps, tmp_path, run_id=run_id, cache=cache)


def test_arm_a_never_calls_the_retriever(tmp_path):
    spy = SpyRetriever()
    _run(tmp_path, [_q("q1"), _q("q2")], _deps(retriever=spy))
    assert sorted(spy.calls) == [("q1", "B"), ("q1", "C"), ("q2", "B"), ("q2", "C")]
    a = [r for r in read_records(tmp_path / "r1") if r["arm"] == "A"]
    assert all(r["retrieval"] is None for r in a)
    assert all("Evidence passages" not in r["messages"]["user"] for r in a)


def test_every_record_has_all_spec_fields(tmp_path):
    _run(tmp_path, [_q("q1")], _deps())
    records = read_records(tmp_path / "r1")
    assert len(records) == 3
    for r in records:
        assert set(SPEC_RECORD_KEYS) <= set(r), set(SPEC_RECORD_KEYS) - set(r)
        assert r["corpus_hash"] == "corpus-1"
        assert set(r["timings_ms"]) == {"retrieval", "generation", "total"}
    b = next(r for r in records if r["arm"] == "B")
    assert b["retrieval"]["candidates"] and b["retrieval"]["selected"]
    assert b["timings_ms"]["retrieval"] == b["retrieval"]["timing_ms"]
    assert b["messages"]["system"] and b["messages"]["user"]


def test_one_generator_config_for_all_arms_and_in_manifest(tmp_path):
    _run(tmp_path, [_q("q1")], _deps())
    manifest = json.loads((tmp_path / "r1" / "manifest.json").read_text())
    hashes = {r["generator_config_hash"] for r in read_records(tmp_path / "r1")}
    assert hashes == {manifest["generator_config_hash"]}
    assert manifest["generator_config"]["model"] == "fake-model"
    assert manifest["prompt_hashes"] and manifest["corpus_hash"] == "corpus-1"


def test_citations_resolve_to_supplied_passages():
    passages = [{"label": "E1", "chunk_id": "c1"}, {"label": "E2", "chunk_id": "c2"}]
    cits = parse_citations("See [E2]. Also [E1, E9] and [E2].", passages)
    assert cits == [{"label": "E2", "chunk_id": "c2", "status": "resolved"},
                    {"label": "E1", "chunk_id": "c1", "status": "resolved"},
                    {"label": "E9", "chunk_id": None, "status": "unresolved"}]


def test_citations_in_arm_a_are_unresolved_and_empty_is_fine():
    assert parse_citations("Claim [E1].", None) == [
        {"label": "E1", "chunk_id": None, "status": "unresolved"}]
    assert parse_citations("No citations here.", []) == []


def test_run_records_resolved_and_unresolved_citations(tmp_path):
    _run(tmp_path, [_q("q1")], _deps(), arms=("B",))
    [r] = read_records(tmp_path / "r1")
    by_label = {c["label"]: c for c in r["citations"]}
    assert by_label["E2"]["chunk_id"] == r["retrieval"]["selected"][1]["chunk_id"]
    assert by_label["E9"]["status"] == "unresolved"


def test_failed_generation_is_kept_with_error(tmp_path):
    summary = _run(tmp_path, [_q("q1")], _deps(generator=FixedGenerator(error="timeout")))
    records = read_records(tmp_path / "r1")
    assert [r["status"] for r in records] == ["failed"] * 3
    assert all(r["error"]["message"] == "timeout" for r in records)
    assert summary["by_status"] == {"failed": 3}


def test_empty_answer_is_flagged(tmp_path):
    _run(tmp_path, [_q("q1")], _deps(generator=FixedGenerator(text="")), arms=("A",))
    [r] = read_records(tmp_path / "r1")
    assert r["status"] == "fresh" and r["answer_empty"] is True


def test_cached_replay_is_marked_and_not_counted_fresh(tmp_path):
    _run(tmp_path, [_q("q1")], _deps(), run_id="first")
    originals = {r["record_id"]: r for r in read_records(tmp_path / "first")}
    gen = FixedGenerator()
    cache = ResponseCache.from_run_dirs([tmp_path / "first"])
    summary = _run(tmp_path, [_q("q1")], _deps(generator=gen), run_id="second", cache=cache)
    records = read_records(tmp_path / "second")
    assert gen.calls == 0
    assert [r["status"] for r in records] == ["cached_replay"] * 3
    for r in records:  # replay_of names a prior record with the identical exact request
        original = originals[r["replay_of"]]
        assert original["messages"] == r["messages"]
        assert original["generator_config_hash"] == r["generator_config_hash"]
        assert r["answer"] == original["answer"]
    assert next(r for r in records if r["arm"] == "A")["replay_of"] == "first:q1:A:r1"
    assert all(r["usage"] is None for r in records)
    assert summary["by_status"] == {"cached_replay": 3}
    assert summary["fresh_generations"] == 0


def test_resume_skips_existing_triples_and_adds_new_repeats(tmp_path):
    gen = FixedGenerator()
    _run(tmp_path, [_q("q1")], _deps(generator=gen))
    _run(tmp_path, [_q("q1")], _deps(generator=gen))
    assert len(read_records(tmp_path / "r1")) == 3
    _run(tmp_path, [_q("q1")], _deps(generator=gen), repeats=2)
    records = read_records(tmp_path / "r1")
    assert len(records) == 6
    assert sorted((r["arm"], r["repeat_id"]) for r in records) == [
        ("A", 1), ("A", 2), ("B", 1), ("B", 2), ("C", 1), ("C", 2)]
    assert gen.calls == 6


def test_resume_skips_failed_triples_too(tmp_path):
    _run(tmp_path, [_q("q1")], _deps(generator=FixedGenerator(error="x")))
    gen = FixedGenerator()
    _run(tmp_path, [_q("q1")], _deps(generator=gen))
    assert gen.calls == 0


def test_resume_with_different_configuration_is_refused(tmp_path):
    _run(tmp_path, [_q("q1")], _deps())
    with pytest.raises(RunConfigMismatch, match="corpus_hash"):
        _run(tmp_path, [_q("q1")], _deps(corpus_hash="corpus-2"))


def test_mock_run_is_flagged_in_records_and_manifest(tmp_path):
    _run(tmp_path, [_q("q1")], _deps(generator=MockGenerator()))
    assert all(r["is_mock"] for r in read_records(tmp_path / "r1"))
    assert json.loads((tmp_path / "r1" / "manifest.json").read_text())["is_mock"] is True


def test_reference_fields_never_reach_retrieval_or_prompts(tmp_path, monkeypatch):
    import glp1rag.questions

    def forbidden(*args, **kwargs):
        raise AssertionError("the run path must not read evaluation-only references")

    monkeypatch.setattr(glp1rag.questions, "load_references", forbidden)
    _run(tmp_path, [_q("q1")], _deps())
    assert len(read_records(tmp_path / "r1")) == 3
    for module in ("runner", "retrieval", "prompts", "generate"):
        tree = ast.parse((ROOT / "src" / "glp1rag" / f"{module}.py").read_text())
        names = {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)
                 for a in n.names}
        assert "load_references" not in names and "Reference" not in names, module


def test_estimate_counts_calls_without_generating():
    gen = FixedGenerator()
    est = estimate([_q("q1"), _q("q2")], ["A", "B", "C"], 3, gen.cfg, RCFG, PROMPTS)
    assert est["calls"] == 18
    assert est["calls_by_arm"] == {"A": 6, "B": 6, "C": 6}
    assert est["max_output_tokens_total"] == 18 * 100
    assert gen.calls == 0


def test_fresh_record_carries_provider_answer_usage_and_ids(tmp_path):
    _run(tmp_path, [_q("q1")], _deps(), arms=("A",))
    [r] = read_records(tmp_path / "r1")
    assert r["status"] == "fresh"
    assert r["answer"] == "Answer [E2] and [E9]."
    assert r["usage"] == {"input_tokens": 10, "output_tokens": 5}
    assert r["provider_response_id"] == "msg_x"
    assert r["stop_reason"] == "end_turn"
    assert r["messages"]["user"].endswith("Question: placeholder question")


def test_resume_does_not_duplicate_cached_replay_triples(tmp_path):
    _run(tmp_path, [_q("q1")], _deps(), run_id="first")
    cache = ResponseCache.from_run_dirs([tmp_path / "first"])
    _run(tmp_path, [_q("q1")], _deps(), run_id="second", cache=cache)
    gen = FixedGenerator()
    _run(tmp_path, [_q("q1")], _deps(generator=gen), run_id="second", cache=cache)
    _run(tmp_path, [_q("q1")], _deps(generator=gen), run_id="second")
    records = read_records(tmp_path / "second")
    assert len(records) == 3
    assert {r["status"] for r in records} == {"cached_replay"}
    assert gen.calls == 0


def test_estimate_uses_luna_prices_and_profile_ceiling():
    luna = Generator(provider="openai", model="gpt-6-luna", max_tokens=32000, effort="max")
    est = estimate([_q("q1")], ["A", "B", "C"], 1, luna, RCFG, PROMPTS)
    assert est["max_output_tokens_total"] == 3 * 32000
    assert est["cost_usd_upper_bound"] == round(
        (est["input_tokens_estimate"] * 0.10 + 3 * 32000 * 0.50) / 1e6, 4)
    # input price is visible at 4 decimals: 0.10 vs 0.20 per 1M must give different totals
    assert est["cost_usd_assumed"] == round(
        (est["input_tokens_estimate"] * 0.10 + 3 * 1500 * 0.50) / 1e6, 4)
    assert est["cost_usd_assumed"] != round(
        (est["input_tokens_estimate"] * 0.20 + 3 * 1500 * 0.50) / 1e6, 4)
    assert "OpenAI" in est["price_source"]
