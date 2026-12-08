"""EXEC-01..EXEC-03, EXEC-07..EXEC-10: the 2×2 runner with fakes (no database, no network)."""

import argparse
import ast
import dataclasses
import hashlib
import json
import shutil
from pathlib import Path

import pytest

from glp1rag import longitudinal
from glp1rag.cases import load_trajectories
from glp1rag.config import Generator, Retrieval, load_config, stable_hash
from glp1rag.freeze import FreezeMismatch
from glp1rag.generate import GenResult, MockGenerator
from glp1rag.longitudinal import LongDeps, add_run_2x2_args, cmd_run_2x2, run_2x2
from glp1rag.models import OverlapScorer
from glp1rag.prompts import render_encounter, template_hashes
from glp1rag.retrieval import build_alias_table, retrieve
from glp1rag.runner import ResponseCache, RunConfigMismatch, read_records
from glp1rag.spend import SpendGuard
from tests.fakes import MemorySearcher

ROOT = Path(__file__).resolve().parents[2]
PROMPTS = ROOT / "prompts"
ARMS = ["L00", "L10", "L01", "L11"]
SETTINGS = {"retrieval": {"final_k": 6}, "generator_profile": "fake"}


def _ev(tid, n, day, text):
    return {"event_id": f"{tid}-ev{n:02d}", "date": day, "kind": "other", "text": text}


def _enc(tid, n, day, message):
    return {"encounter_id": f"{tid}-e{n}", "date": day, "message": message,
            "message_origin": "author_written_synthetic", "source_question_id": None,
            "wording": None, "adaptation": []}


def _traj(tid, family, split, product, events, encounters):
    return {"trajectory_id": tid, "split": split, "family": family, "product_id": product,
            "label_doc_id": "doc-x", "origin": "author_written_synthetic", "sex": "female",
            "birth_year": 1975, "events": events, "encounters": encounters}


TRAJECTORIES = [
    _traj("dev-C01-01", "C01", "dev", "us-wegovy-injection",
          [_ev("dev-C01-01", 1, "2026-01-05", "Started Wegovy 0.25 mg once weekly.")],
          [_enc("dev-C01-01", 1, "2026-06-30", "Where on my body do I inject it?"),
           _enc("dev-C01-01", 2, "2026-08-05", "Can my husband share my pen?")]),
    _traj("dev-F02-01", "F02", "dev", "us-ozempic-injection",
          [_ev("dev-F02-01", 1, "2025-12-01", "Started Ozempic 0.25 mg once weekly.")],
          [_enc("dev-F02-01", 1, "2026-07-01", "I forgot my dose three days ago. Take it now?"),
           _enc("dev-F02-01", 2, "2026-09-01", "My pens were left out overnight. Still good?")]),
    _traj("test-F06-01", "F06", "test", "us-rybelsus-tablets",
          [_ev("test-F06-01", 1, "2026-02-02", "Started Rybelsus 3 mg once daily.")],
          [_enc("test-F06-01", 1, "2026-07-20", "Do I take the tablet with water or food?")]),
]
DEV_ENCOUNTERS = ["dev-C01-01-e1", "dev-C01-01-e2", "dev-F02-01-e1", "dev-F02-01-e2"]


@pytest.fixture
def cases(tmp_path):
    path = tmp_path / "trajectories.jsonl"
    path.write_text("".join(json.dumps(t) + "\n" for t in TRAJECTORIES))
    return path


def _passage(label, chunk_id):
    return {"label": label, "chunk_id": chunk_id, "doc_id": "doc-x", "title": "Label",
            "section_path": ["2 DOSAGE"], "page_start": None, "page_end": None,
            "audience": "patient", "jurisdiction": "US", "version_date": "2026-06-01",
            "spl_version": "3", "product_ids": ["p"], "text": f"Passage text {chunk_id}."}


class FakeRetriever:
    """Each call returns new chunk ids, so a second retrieval for an encounter would differ."""

    def __init__(self, empty=False):
        self.calls, self.empty = [], empty

    def __call__(self, question, arm):
        self.calls.append((question.text, arm, question.product_context))
        n = len(self.calls)
        selected = [] if self.empty else [_passage("E1", f"c{n}a"), _passage("E2", f"c{n}b")]
        return {"arm": arm, "query": question.text, "selected": selected,
                "retrieval_empty": not selected, "timing_ms": 12.5}


class FakeGenerator:
    cfg = Generator(provider="openai", model="gpt-6-luna", max_tokens=900, effort="medium")

    def __init__(self, text="Inject weekly [E1]. See also [E3].", fail_if=None, cfg=None):
        self.text, self.fail_if, self.received = text, fail_if, []
        if cfg:
            self.cfg = cfg

    def generate(self, messages):
        self.received.append(messages)
        n = len(self.received)
        if self.fail_if and self.fail_if(messages):
            return GenResult(text=None, is_mock=False, request={"n": n}, error="server error",
                             error_type="InternalServerError", latency_ms=5.0)
        return GenResult(text=self.text, is_mock=False, request={"n": n, "sent": messages},
                         stop_reason="completed",
                         usage={"input_tokens": 2000, "output_tokens": 1000,
                                "reasoning_tokens": 700, "cached_input_tokens": None},
                         response_id=f"resp_{n}", request_id=f"req_{n}",
                         response_model="gpt-6-luna-2026-09-22", latency_ms=321.0)


def _history_arm(messages):
    return "Patient record (dated events before today):" in messages["user"]


def _guard(tmp_path, run_id="r1", cap=30.0, max_spend=None):
    return SpendGuard(ledger=tmp_path / "runs" / "spend_ledger.jsonl", cap_usd=cap,
                      command="run-2x2", run_id=run_id, max_spend_usd=max_spend)


def _deps(tmp_path, generator=None, retriever=None, guard="auto", corpus_hash="corpus-x"):
    generator = generator or FakeGenerator()
    if guard == "auto":
        guard = None if generator.cfg.provider == "mock" else _guard(tmp_path)
    return LongDeps(retrieve_fn=retriever or FakeRetriever(), generator=generator,
                    prompts_dir=PROMPTS, corpus_hash=corpus_hash, settings=SETTINGS,
                    root=tmp_path, guard=guard)


def _run(tmp_path, cases, deps, split="dev", repeats=1, run_id="r1", **kw):
    return run_2x2(cases, split, repeats, deps, tmp_path / "runs", run_id, **kw)


def _dir(tmp_path, run_id="r1", mode="exploratory"):
    return tmp_path / "runs" / mode / run_id


def _by_triple(records):
    return {(r["encounter_id"], r["arm"], r["repeat_id"]): r for r in records}


def test_records_hold_exact_messages_trace_answer_usage_cost_and_manifest(tmp_path, cases):
    """EXEC-01, with representative field values (not only key presence)."""
    gen, ret = FakeGenerator(), FakeRetriever()
    summary = _run(tmp_path, cases, _deps(tmp_path, gen, ret), repeats=2)
    records = read_records(_dir(tmp_path))
    assert len(records) == 4 * 4 * 2 and summary["exit_status"] == 0
    for key in ("run_id", "record_id", "encounter_id", "trajectory_id", "arm", "repeat_id",
                "status", "messages", "retrieval", "answer", "citations", "usage", "cost_usd",
                "timings_ms", "error", "retry_of", "is_mock", "freeze_hash"):
        assert all(key in r for r in records), key
    r = _by_triple(records)[("dev-F02-01-e2", "L11", 2)]
    traj = load_trajectories(cases)[1]
    trace = r["retrieval"]
    assert (r["run_id"], r["record_id"]) == ("r1", "r1:dev-F02-01-e2:L11:r2")
    assert (r["trajectory_id"], r["split"], r["product_id"]) == \
        ("dev-F02-01", "dev", "us-ozempic-injection")
    assert (r["status"], r["retry_of"], r["is_mock"], r["error"]) == ("fresh", None, False, None)
    assert r["messages"] == render_encounter(traj, traj.encounters[1], "L11", trace["selected"],
                                             PROMPTS)
    assert r["messages"] in gen.received  # the exact messages sent
    assert r["request"]["sent"] == r["messages"]
    assert trace["selected"][0]["chunk_id"] == "c4a"  # 4th encounter's shared retrieval
    assert r["answer"] == "Inject weekly [E1]. See also [E3]."
    assert r["citations"] == [{"label": "E1", "chunk_id": "c4a", "status": "resolved"},
                              {"label": "E3", "chunk_id": None, "status": "unresolved"}]
    assert r["usage"]["input_tokens"] == 2000 and r["usage"]["output_tokens"] == 1000
    assert r["cost_usd"] == pytest.approx(0.0007, abs=1e-12)
    assert r["timings_ms"]["retrieval"] == 12.5 and r["timings_ms"]["generation"] == 321.0
    assert r["timings_ms"]["total"] >= 0
    # 32nd call: the last triple of repeat 2 (repeat-major, then encounter, then arm order)
    assert (r["provider_response_id"], r["provider_request_id"], r["response_model"]) == \
        ("resp_32", "req_32", "gpt-6-luna-2026-09-22")
    l00 = _by_triple(records)[("dev-F02-01-e2", "L00", 2)]
    assert l00["retrieval"] is None and l00["timings_ms"]["retrieval"] is None
    assert [c["status"] for c in l00["citations"]] == ["unresolved", "unresolved"]
    manifest = json.loads((_dir(tmp_path) / "manifest.json").read_text())
    assert manifest["generator_config"] == dataclasses.asdict(FakeGenerator.cfg)
    assert manifest["generator_config_hash"] == stable_hash(FakeGenerator.cfg)
    assert manifest["prompt_hashes"] == template_hashes(PROMPTS)
    assert {"l_user.txt", "instructions_history.txt"} <= set(manifest["prompt_hashes"])
    assert manifest["corpus_hash"] == "corpus-x"
    assert manifest["cases_hash"] == hashlib.sha256(cases.read_bytes()).hexdigest()
    assert manifest["settings"] == SETTINGS and manifest["settings_hash"] == stable_hash(SETTINGS)
    assert manifest["encounter_ids"] == DEV_ENCOUNTERS
    ledger = [json.loads(x) for x in
              (tmp_path / "runs" / "spend_ledger.jsonl").read_text().splitlines()]
    assert len(ledger) == 32
    assert {(e["command"], e["run_id"], e["model"], e["route"]) for e in ledger} == \
        {("run-2x2", "r1", "gpt-6-luna", "sync")}


def test_retrieval_runs_once_per_encounter_and_l10_l11_share_it_in_every_repeat(tmp_path, cases):
    """EXEC-02 and ARM-06: query = message, arm B, one call per encounter, shared passages."""
    ret = FakeRetriever()
    _run(tmp_path, cases, _deps(tmp_path, retriever=ret), repeats=2)
    messages = [t["encounters"][i]["message"] for t in TRAJECTORIES[:2] for i in (0, 1)]
    assert ret.calls == [(m, "B", None) for m in messages]
    records = _by_triple(read_records(_dir(tmp_path)))
    for i, eid in enumerate(DEV_ENCOUNTERS, 1):
        shared = [records[(eid, arm, rep)]["retrieval"] for arm in ("L10", "L11")
                  for rep in (1, 2)]
        assert all(s == shared[0] for s in shared)
        assert [p["chunk_id"] for p in shared[0]["selected"]] == [f"c{i}a", f"c{i}b"]
        assert [p["text"] for p in shared[0]["selected"]] == \
            [f"Passage text c{i}a.", f"Passage text c{i}b."]
        for arm in ("L00", "L01"):
            for rep in (1, 2):
                rec = records[(eid, arm, rep)]
                assert rec["retrieval"] is None
                assert "Evidence passages" not in rec["messages"]["user"]


def test_resumed_run_reuses_the_stored_retrieval(tmp_path, cases):
    """EXEC-02 across sessions: repeat 2 added later gets the same passage list."""
    _run(tmp_path, cases, _deps(tmp_path, retriever=FakeRetriever()), repeats=1)
    later = FakeRetriever()
    _run(tmp_path, cases, _deps(tmp_path, retriever=later), repeats=2)
    assert later.calls == []
    records = _by_triple(read_records(_dir(tmp_path)))
    for eid in DEV_ENCOUNTERS:
        assert records[(eid, "L11", 2)]["retrieval"] == records[(eid, "L10", 1)]["retrieval"]


def test_arm_b_retrieval_uses_the_message_as_query_and_no_metadata_filters(tmp_path, cases):
    """EXEC-02 with the real retrieval.retrieve over an in-memory index."""
    chunks = [{"chunk_id": f"k{i}", "doc_id": "d", "title": "T", "text": f"inject pen {i}",
               "retrieval_text": f"inject pen {i}", "product_ids": ["us-wegovy-injection"],
               "jurisdiction": "US", "audience": "patient", "is_current_version": True,
               "version_date": "2026-06-01", "section_path": ["S"], "page_start": None,
               "page_end": None} for i in range(4)]
    rcfg = Retrieval(dense_top_k=5, lexical_top_k=5, rrf_k=60, rerank_top_n=4, final_k=2,
                     context_token_budget=1000, audience_matched_slots=1)
    table = build_alias_table({"products": [], "routing": {
        "out_of_corpus_names": [], "oral_terms": [], "injection_terms": []}})

    def real(question, arm):
        return retrieve(question, arm, MemorySearcher(chunks), OverlapScorer(), rcfg, table,
                        lambda s: len(s.split()))

    _run(tmp_path, cases, _deps(tmp_path, retriever=real))
    r = _by_triple(read_records(_dir(tmp_path)))[("dev-C01-01-e1", "L10", 1)]
    assert r["retrieval"]["arm"] == "B"
    assert r["retrieval"]["query"] == "Where on my body do I inject it?"
    assert r["retrieval"]["filters"] == {"jurisdiction": None, "product_ids": None,
                                         "current_only": False}
    assert len(r["retrieval"]["selected"]) == 2


def test_no_retrieval_arms_alone_never_call_the_retriever(tmp_path, cases):
    """ARM-06 at the runner."""
    ret = FakeRetriever()
    _run(tmp_path, cases, _deps(tmp_path, retriever=ret), arms=("L00", "L01"))
    assert ret.calls == []
    assert len(read_records(_dir(tmp_path))) == 8


def test_empty_retrieval_gives_l10_and_l11_the_empty_evidence_block(tmp_path, cases):
    """Edge case: zero passages -> fixed empty block and retrieval_empty true."""
    _run(tmp_path, cases, _deps(tmp_path, retriever=FakeRetriever(empty=True)))
    empty = (PROMPTS / "evidence_empty.txt").read_text().strip()
    for r in read_records(_dir(tmp_path)):
        if r["arm"] in ("L10", "L11"):
            assert r["retrieval_empty"] is True
            assert r["messages"]["user"].endswith(f"Evidence passages:\n{empty}")
        else:
            assert r["retrieval_empty"] is None


def test_one_generator_profile_per_run_and_resume_refuses_another(tmp_path, cases):
    """EXEC-03."""
    _run(tmp_path, cases, _deps(tmp_path))
    manifest = json.loads((_dir(tmp_path) / "manifest.json").read_text())
    assert {r["generator_config_hash"] for r in read_records(_dir(tmp_path))} == \
        {manifest["generator_config_hash"]}
    assert {json.dumps(r["generator_config"], sort_keys=True)
            for r in read_records(_dir(tmp_path))} == \
        {json.dumps(manifest["generator_config"], sort_keys=True)}
    other = FakeGenerator(cfg=dataclasses.replace(FakeGenerator.cfg, effort="high"))
    with pytest.raises(RunConfigMismatch, match="generator_config_hash"):
        _run(tmp_path, cases, _deps(tmp_path, generator=other), repeats=2)
    assert other.received == [] and len(read_records(_dir(tmp_path))) == 16


def test_resume_skips_fresh_failed_and_cached_replay_triples(tmp_path, cases):
    """EXEC-08: a record of any status completes its triple."""
    _run(tmp_path, cases, _deps(tmp_path), run_id="prior", arms=("L00",))
    cache = ResponseCache.from_run_dirs([_dir(tmp_path, "prior")])
    _run(tmp_path, cases, _deps(tmp_path, generator=FakeGenerator(fail_if=_history_arm)),
         run_id="mixed", cache=cache)
    statuses = {(r["arm"], r["status"]) for r in read_records(_dir(tmp_path, "mixed"))}
    assert statuses == {("L00", "cached_replay"), ("L10", "fresh"), ("L01", "failed"),
                        ("L11", "failed")}
    gen = FakeGenerator()
    summary = _run(tmp_path, cases, _deps(tmp_path, generator=gen), run_id="mixed")
    assert gen.received == [] and summary["new_records"] == 0
    assert len(read_records(_dir(tmp_path, "mixed"))) == 16
    _run(tmp_path, cases, _deps(tmp_path, generator=gen), run_id="mixed", repeats=2)
    assert len(gen.received) == 16
    assert {r["repeat_id"] for r in read_records(_dir(tmp_path, "mixed"))
            if r["status"] == "fresh" and r["arm"] != "L10"} == {2}


def test_cached_replay_copies_the_prior_answer_without_a_request_or_cost(tmp_path, cases):
    _run(tmp_path, cases, _deps(tmp_path), run_id="prior", arms=("L00",))
    cache = ResponseCache.from_run_dirs([_dir(tmp_path, "prior")])
    gen = FakeGenerator(text="different")
    _run(tmp_path, cases, _deps(tmp_path, generator=gen), run_id="again", arms=("L00",),
         cache=cache)
    assert gen.received == []
    for r in read_records(_dir(tmp_path, "again")):
        assert r["status"] == "cached_replay" and r["cost_usd"] == 0.0
        assert r["replay_of"] == f"prior:{r['encounter_id']}:L00:r1"
        assert r["answer"] == "Inject weekly [E1]. See also [E3]."


def test_retry_uses_a_new_run_id_links_the_failed_record_and_keeps_both(tmp_path, cases):
    """EXEC-09 (and shared passages for a retried L11)."""
    ret = FakeRetriever()
    _run(tmp_path, cases, _deps(tmp_path, generator=FakeGenerator(fail_if=_history_arm),
                                retriever=ret))
    source = read_records(_dir(tmp_path))
    failed = {r["record_id"]: r for r in source if r["status"] == "failed"}
    assert len(failed) == 8
    with pytest.raises(ValueError, match="new run id"):
        _run(tmp_path, cases, _deps(tmp_path), run_id="r1", retry_of_run=_dir(tmp_path))
    gen = FakeGenerator()
    summary = _run(tmp_path, cases, _deps(tmp_path, generator=gen, retriever=ret),
                   run_id="r1-retry", retry_of_run=_dir(tmp_path))
    retried = read_records(_dir(tmp_path, "r1-retry"))
    assert len(gen.received) == 8 and len(ret.calls) == 4
    assert sorted(r["retry_of"] for r in retried) == sorted(failed)
    for r in retried:
        original = failed[r["retry_of"]]
        assert (r["encounter_id"], r["arm"], r["repeat_id"]) == \
            (original["encounter_id"], original["arm"], original["repeat_id"])
        assert r["run_id"] == "r1-retry" and r["status"] == "fresh"
        assert r["retrieval"] == original["retrieval"]
    assert read_records(_dir(tmp_path)) == source  # the failed records stay
    assert summary["by_status"] == {"fresh": 8}
    manifest = json.loads((_dir(tmp_path, "r1-retry") / "manifest.json").read_text())
    assert manifest["retry_of_run"] == "r1"


def test_live_test_split_run_requires_the_freeze_check(tmp_path, cases, monkeypatch):
    """EXEC-10: refused without a passing freeze check; otherwise written under runs/frozen."""
    def mismatch(root):
        raise FreezeMismatch("prompts/l_user.txt changed after freeze-v1")

    monkeypatch.setattr(longitudinal, "check_frozen", mismatch)
    gen = FakeGenerator()
    with pytest.raises(FreezeMismatch, match="l_user.txt"):
        _run(tmp_path, cases, _deps(tmp_path, generator=gen), split="test")
    assert gen.received == [] and not (tmp_path / "runs" / "frozen").exists()
    assert not (tmp_path / "runs" / "exploratory").exists()
    seen = []
    monkeypatch.setattr(longitudinal, "check_frozen", lambda root: seen.append(root) or "f" * 64)
    _run(tmp_path, cases, _deps(tmp_path, generator=gen), split="test")
    assert seen == [tmp_path]
    records = read_records(_dir(tmp_path, mode="frozen"))
    assert len(records) == 4 and {r["freeze_hash"] for r in records} == {"f" * 64}
    manifest = json.loads((_dir(tmp_path, mode="frozen") / "manifest.json").read_text())
    assert manifest["freeze_hash"] == "f" * 64 and manifest["split"] == "test"


def test_dev_and_mock_runs_are_exploratory_without_the_freeze_check(tmp_path, cases,
                                                                    monkeypatch):
    """EXEC-10."""
    def forbidden(root):
        raise AssertionError("dev and mock runs must not need the freeze check")

    monkeypatch.setattr(longitudinal, "check_frozen", forbidden)
    _run(tmp_path, cases, _deps(tmp_path), run_id="dev-live")
    _run(tmp_path, cases, _deps(tmp_path, generator=MockGenerator()), split="test",
         run_id="test-mock")
    assert len(read_records(_dir(tmp_path, "dev-live"))) == 16
    mock = read_records(_dir(tmp_path, "test-mock"))
    assert len(mock) == 4 and all(r["is_mock"] and r["freeze_hash"] is None for r in mock)
    assert not (tmp_path / "runs" / "frozen").exists()


def test_live_run_without_a_spend_guard_is_refused(tmp_path, cases):
    gen = FakeGenerator()
    with pytest.raises(ValueError, match="SpendGuard"):
        _run(tmp_path, cases, _deps(tmp_path, generator=gen, guard=None))
    assert gen.received == []


@pytest.mark.parametrize("max_spend, sent", [(0.0021, 3), (0.00211, 4)])
def test_spend_stop_at_exactly_the_limit_lists_unsent_triples(tmp_path, cases, max_spend, sent):
    """EXEC-07: each call costs US$ 0.0007; the stop fires when the ledger reaches the limit."""
    gen = FakeGenerator()
    summary = _run(tmp_path, cases, _deps(tmp_path, generator=gen,
                                          guard=_guard(tmp_path, max_spend=max_spend)))
    assert len(gen.received) == sent and len(read_records(_dir(tmp_path))) == sent
    assert summary["exit_status"] == 3
    planned = [(eid, arm, 1) for eid in DEV_ENCOUNTERS for arm in ARMS]
    assert [(t["encounter_id"], t["arm"], t["repeat_id"]) for t in summary["not_attempted"]] \
        == planned[sent:]
    assert json.loads((_dir(tmp_path) / "summary.json").read_text())["not_attempted"] == \
        summary["not_attempted"]
    assert len((tmp_path / "runs" / "spend_ledger.jsonl").read_text().splitlines()) == sent


def test_spend_stop_before_the_first_request_sends_nothing(tmp_path, cases):
    ledger = tmp_path / "runs" / "spend_ledger.jsonl"
    ledger.parent.mkdir(parents=True)
    ledger.write_text(json.dumps({"cost_usd": 30.0}) + "\n")
    gen = FakeGenerator()
    summary = _run(tmp_path, cases, _deps(tmp_path, generator=gen))
    assert gen.received == [] and summary["exit_status"] == 3
    assert len(summary["not_attempted"]) == 16
    assert summary["spend"]["ledger_total_usd"] == 30.0


def test_empty_or_missing_answer_is_recorded_failed(tmp_path, cases):
    """Edge case: an empty answer or no text is a failed generation."""
    _run(tmp_path, cases, _deps(tmp_path, generator=FakeGenerator(text="  \n")), arms=("L00",))
    for r in read_records(_dir(tmp_path)):
        assert r["status"] == "failed" and r["answer_empty"] is True
        assert r["error"]["type"] == "empty_answer"
    _run(tmp_path, cases, _deps(tmp_path, generator=FakeGenerator(text=None)), arms=("L00",),
         run_id="r2")
    assert {r["status"] for r in read_records(_dir(tmp_path, "r2"))} == {"failed"}


def test_messages_never_carry_answers_ids_or_product_and_the_adapter_only_the_message(
        tmp_path, cases):
    """ARM-07 at the runner: no generated answer, product_id, family or split reaches a prompt."""
    ret = FakeRetriever()
    gen = FakeGenerator(text="SENTINEL-ANSWER-7731 [E1]")
    _run(tmp_path, cases, _deps(tmp_path, generator=gen, retriever=ret), repeats=2)
    for r in read_records(_dir(tmp_path)):
        both = r["messages"]["system"] + r["messages"]["user"]
        for value in ("SENTINEL-ANSWER", r["product_id"], r["trajectory_id"], "C01", "F02",
                      "dev-"):
            assert value not in both, value
    assert all(pc is None for _, _, pc in ret.calls)


def test_runner_reads_only_the_trajectory_file():
    """ARM-07: the generation path never imports reference-reading code."""
    tree = ast.parse((ROOT / "src" / "glp1rag" / "longitudinal.py").read_text())
    from_cases = {a.name for n in ast.walk(tree)
                  if isinstance(n, ast.ImportFrom) and n.module == "glp1rag.cases"
                  for a in n.names}
    assert from_cases == {"load_trajectories"}


def _args(argv, config):
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=str(config))
    add_run_2x2_args(parser)
    return parser.parse_args(argv)


@pytest.fixture
def project(tmp_path):
    """A throwaway project root: the committed config and prompts, a fake index manifest, the
    fixture cases at the default path, and its own runs/spend_ledger.jsonl."""
    root = tmp_path / "proj"
    (root / "config").mkdir(parents=True)
    shutil.copy(ROOT / "config" / "pilot.toml", root / "config" / "pilot.toml")
    shutil.copytree(PROMPTS, root / "prompts")
    (root / "corpus").mkdir()
    (root / "corpus" / "index_manifest.json").write_text(json.dumps({"corpus_hash": "c-proj"}))
    cases = root / "data" / "cases" / "trajectories.jsonl"
    cases.parent.mkdir(parents=True)
    cases.write_text("".join(json.dumps(t) + "\n" for t in TRAJECTORIES))
    return root


def _cfg(root):
    return load_config(root / "config" / "pilot.toml")


def _cli(root, argv):
    return cmd_run_2x2(_cfg(root), _args(argv, root / "config" / "pilot.toml"))


def _seed_ledger(root, cost):
    ledger = root / "runs" / "spend_ledger.jsonl"
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with ledger.open("a") as f:
        f.write(json.dumps({"command": "earlier", "cost_usd": cost}) + "\n")
    return ledger


CLI_CHUNKS = [{"chunk_id": f"k{i}", "doc_id": "d", "title": "T", "text": f"inject pen dose {i}",
               "retrieval_text": f"inject pen dose {i}", "product_ids": ["us-wegovy-injection"],
               "jurisdiction": "US", "audience": "patient", "is_current_version": True,
               "version_date": "2026-06-01", "section_path": ["S"], "page_start": None,
               "page_end": None} for i in range(4)]
EMPTY_TABLE = build_alias_table({"products": [], "routing": {
    "out_of_corpus_names": [], "oral_terms": [], "injection_terms": []}})


@pytest.fixture
def fake_factories(monkeypatch):
    """Replace the command's live generator and database factories; returns the generators."""
    import glp1rag.cli
    import glp1rag.generate

    made = []

    def make_generator(cfg):
        made.append(FakeGenerator(cfg=cfg))
        return made[-1]

    monkeypatch.setattr(glp1rag.generate, "make_generator", make_generator)
    monkeypatch.setattr(glp1rag.cli, "retrieval_deps", lambda cfg: (
        MemorySearcher(CLI_CHUNKS), OverlapScorer(), EMPTY_TABLE, lambda s: len(s.split())))
    return made


def test_cli_prints_the_plan_and_sends_nothing_without_confirm_spend(project, capsys):
    """EXEC-04 at the command: estimate first; no --confirm-spend -> status 2, no run dir."""
    assert _cli(project, ["--split", "dev", "--run-id", "no-confirm"]) == 2
    out = capsys.readouterr()
    plan = json.loads(out.out[out.out.index("{"):])
    assert plan["planned_calls"] == 4 * 4 * 2 and plan["estimated_cost_usd"] > 0
    assert "--confirm-spend" in out.err
    assert not (project / "runs" / "exploratory" / "no-confirm").exists()


def test_cli_refuses_when_the_estimate_exceeds_the_remaining_budget(project, capsys):
    """EXEC-06 at the command, with the committed cap: both amounts are printed."""
    _seed_ledger(project, 29.9999)
    assert _cli(project, ["--split", "dev", "--confirm-spend", "--run-id", "over"]) == 2
    out = capsys.readouterr()
    plan = json.loads(out.out[out.out.index("{"):])
    assert plan["study_cap_usd"] == 30.0 and plan["remaining_usd"] == pytest.approx(0.0001)
    assert "exceeds the remaining budget US$ 0.0001" in out.err
    assert f"estimated cost US$ {plan['estimated_cost_usd']:.4f}" in out.err
    assert not (project / "runs" / "exploratory" / "over").exists()


def test_cli_shows_the_plan_on_the_confirmed_path_too(project, capsys):
    """EXEC-04: the plan is printed before the (here impossible) live request."""
    assert _cli(project, ["--split", "dev", "--confirm-spend", "--run-id", "confirmed"]) == 2
    out = capsys.readouterr()  # no provider key in tests: the real generator cannot start
    assert json.loads(out.out[out.out.index("{"):])["planned_calls"] == 32
    assert "cannot start live run" in out.err


def test_cli_spend_stop_at_max_spend_exits_3_and_lists_unsent_triples(project, fake_factories,
                                                                     capsys):
    """EXEC-07 end to end: the ledger already holds US$ 29 from another command; each call
    costs US$ 0.0007; --max-spend-usd 29.0021 (below the US$ 30 cap) allows exactly 3."""
    ledger = _seed_ledger(project, 29.0)
    status = _cli(project, ["--split", "dev", "--confirm-spend", "--max-spend-usd", "29.0021",
                            "--run-id", "cli-stop"])
    assert status == 3
    [gen] = fake_factories
    assert len(gen.received) == 3
    summary = json.loads((project / "runs" / "exploratory" / "cli-stop" / "summary.json")
                         .read_text())
    out = capsys.readouterr().out
    assert json.loads(out[out.rindex("\n{") + 1:]) == summary
    planned = [(eid, arm, rep) for rep in (1, 2) for eid in DEV_ENCOUNTERS for arm in ARMS]
    assert [(t["encounter_id"], t["arm"], t["repeat_id"]) for t in summary["not_attempted"]] \
        == planned[3:]
    assert summary["spend"]["limit_usd"] == 29.0021 and summary["exit_status"] == 3
    assert len(ledger.read_text().splitlines()) == 1 + 3
    records = read_records(project / "runs" / "exploratory" / "cli-stop")
    assert len(records) == 3 and {r["generator_config"]["effort"] for r in records} == {"medium"}


def test_cli_without_a_stop_completes_with_status_0(project, fake_factories):
    """EXEC-07 counterpart: the same run under the cap alone sends every request."""
    _seed_ledger(project, 29.0)
    assert _cli(project, ["--split", "dev", "--confirm-spend", "--run-id", "cli-full"]) == 0
    assert len(fake_factories[0].received) == 32


def _dry(root, capsys, argv):
    assert _cli(root, ["--split", "dev", "--dry-estimate", *argv]) == 0
    return json.loads(capsys.readouterr().out)


def test_estimate_counts_only_triples_that_will_be_sent(project, capsys):
    """EXEC-04 on resume and replay: recorded triples and known cached replays are not counted,
    and the estimate matches the requests the run then sends."""
    runs, cases_path = project / "runs", project / "data" / "cases" / "trajectories.jsonl"
    luna = _cfg(project).generator

    def deps(gen):
        return LongDeps(retrieve_fn=FakeRetriever(), generator=gen,
                        prompts_dir=project / "prompts", corpus_hash="c-proj", settings=SETTINGS,
                        root=project, guard=SpendGuard(ledger=runs / "spend_ledger.jsonl",
                                                       cap_usd=30.0, command="run-2x2"))

    run_2x2(cases_path, "dev", 1, deps(FakeGenerator(cfg=luna)), runs, "prior")
    prior = str(runs / "exploratory" / "prior")

    # Resume with a second repeat: the 16 recorded triples are skipped.
    est = _dry(project, capsys, ["--run-id", "prior"])
    assert (est["calls"], est["triples_in_plan"], est["triples_skipped"]) == (16, 32, 16)
    assert est["calls_by_arm"] == {"L00": 4, "L10": 4, "L01": 4, "L11": 4}

    # Resume with its own records as the replay source: every repeat-2 request is a known
    # cached replay (the stored retrieval gives L10/L11 their exact messages).
    est = _dry(project, capsys, ["--run-id", "prior", "--replay-from", prior])
    gen = FakeGenerator(cfg=luna)
    run_2x2(cases_path, "dev", 2, deps(gen), runs, "prior",
            cache=ResponseCache.from_run_dirs([Path(prior)]))
    assert est["calls"] == len(gen.received) == 0

    # A new run replaying the prior one: L00/L01 are known replays; L10/L11 count as sent
    # because their passages are not known before retrieval.
    est = _dry(project, capsys, ["--run-id", "next", "--replay-from", prior])
    assert est["calls_by_arm"] == {"L10": 8, "L11": 8} and est["calls"] == 16
