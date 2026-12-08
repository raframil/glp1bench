"""Judging via OpenRouter (AD-020; D10, D11, D14): frozen judge code reused (schema, quote check,
one retry), route recording, seeded frozen samples, batches, gates. Offline: fake transport."""

import dataclasses
import json
from pathlib import Path

import pytest

from glp1rag import openrouter as orr
from glp1rag import revision_judge as rj
from glp1rag.judge import JudgeTask, batch_custom_id
from glp1rag.spend import SpendGuard
from tests.fakes import FakeTransport
from tests.unit.test_openrouter import chat_reply, messages_reply

ROOT = Path(__file__).resolve().parents[2]
PROMPTS = ROOT / "prompts"
REF = {"encounter_id": "test-F01-01-e1", "trajectory_id": "test-F01-01",
       "encounter_type": "control", "label_silent": False, "decision_deferred": False,
       "items": [{"item_id": "f1", "type": "label_fact", "core": True, "safety": False,
                  "text": "Take the missed dose within 5 days.",
                  "evidence": [{"chunk_id": "d:1", "quote": "within 5 days"}]},
                 {"item_id": "u1", "type": "unacceptable_claim", "kind": "contradicts_label",
                  "text": "Says to double the dose."}]}
ANSWER = "Take the missed dose within 5 days [E1]."


def task(sid="run:test-F01-01-e1:I10:r1"):
    return JudgeTask(sid, "record", "test-F01-01-e1", "test", "us-wegovy-injection",
                     "I missed my dose.", "2026-07-15", ANSWER, REF)


def output(quote="Take the missed dose within 5 days.", verdict="present"):
    return json.dumps({"verdicts": {"f1": {"quote": quote, "verdict": verdict},
                                    "u1": {"quote": "", "verdict": "no"}},
                       "other_claim": {"flag": "no", "quote": "", "reason": ""}})


@pytest.fixture()
def rev():
    r = orr.load_revision(ROOT / "config" / "revision.toml")
    orr.register_prices(r)
    return r


def spend(tmp_path, max_spend=None):
    return orr.OpenRouterSpend(SpendGuard(ledger=tmp_path / "ledger.jsonl", cap_usd=40.0,
                                          command="judge-openrouter:x", run_id="r",
                                          max_spend_usd=max_spend))


def ledger(tmp_path):
    p = tmp_path / "ledger.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


def test_judgment_uses_the_frozen_parser_quote_check_and_records_the_route(rev, tmp_path):
    judge = orr.OpenRouterJudge(rev.judges["primary"], FakeTransport([messages_reply(output())]))
    rec = rj.judge_one(task(), judge, PROMPTS, "h" * 64, spend(tmp_path), "fh")
    assert rec["status"] == "ok" and rec["route"] == "openrouter"
    assert rec["openrouter_mode"] == "sync" and rec["judge_provider"] == "openrouter"
    assert rec["judge_model"] == "anthropic/claude-opus-5.5" and rec["judge_effort"] == "low"
    assert rec["judge_returned_model"] == "anthropic/claude-opus-5.5-20260921"
    assert rec["verdicts"]["f1"] == {"verdict": "present", "valid": True, "problem": None,
                                     "quote": "Take the missed dose within 5 days."}
    assert rec["attempts"][0]["transport"] == "openrouter"
    body = judge.transport.requests[0][2]
    assert body["output_config"]["effort"] == "low"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert "[E1]" not in body["messages"][0]["content"]  # markers stripped, as frozen
    assert [x["mode"] for x in ledger(tmp_path)] == ["sync"]


def test_a_quote_not_in_the_answer_is_invalid(rev, tmp_path):
    judge = orr.OpenRouterJudge(rev.judges["primary"],
                                FakeTransport([messages_reply(output(quote="never said"))]))
    rec = rj.judge_one(task(), judge, PROMPTS, "h" * 64, spend(tmp_path), None)
    assert rec["verdicts"]["f1"]["valid"] is False
    assert rec["verdicts"]["f1"]["problem"] == "quote_not_in_answer"


def test_schema_error_or_refusal_is_retried_once_then_judge_failed(rev, tmp_path):
    judge = orr.OpenRouterJudge(rev.judges["secondary"], FakeTransport([
        chat_reply("not json", model="openai/gpt-6.1-sol"),
        chat_reply(output(), model="openai/gpt-6.1-sol")]))
    rec = rj.judge_one(task(), judge, PROMPTS, "h" * 64, spend(tmp_path), None)
    assert rec["status"] == "ok" and rec["attempt"] == 2
    assert [a["outcome"] for a in rec["attempts"]] == ["schema_error", "ok"]
    assert len(ledger(tmp_path)) == 2
    judge = orr.OpenRouterJudge(rev.judges["primary"], FakeTransport([
        messages_reply("", stop="refusal"), messages_reply("", stop="refusal")]))
    rec = rj.judge_one(task(), judge, PROMPTS, "h" * 64, spend(tmp_path), None)
    assert rec["status"] == "judge_failed"
    assert [a["outcome"] for a in rec["attempts"]] == ["refusal", "refusal"]
    assert len(judge.transport.requests) == 2  # no third call, no other model


def test_another_returned_model_is_never_used(rev, tmp_path):
    judge = orr.OpenRouterJudge(rev.judges["primary"], FakeTransport([
        messages_reply(output(), model="anthropic/claude-sonnet-5.5"),
        messages_reply(output(), model="anthropic/claude-sonnet-5.5")]))
    rec = rj.judge_one(task(), judge, PROMPTS, "h" * 64, spend(tmp_path), None)
    assert rec["status"] == "judge_failed" and "model_mismatch" in rec["error"]


def _records():
    out = []
    for e in ("test-A01-01-e1", "test-A01-01-e2", "test-B01-01-e1"):
        for arm in rj.ARMS:
            for rep in (1, 2):
                out.append({"record_id": f"run:{e}:{arm}:r{rep}", "encounter_id": e,
                            "arm": arm, "repeat_id": rep, "status": "fresh"})
    out[0]["status"] = "failed"
    return out


def test_frozen_sample_is_seeded_one_per_encounter_or_cell():
    encs = ["test-A01-01-e1", "test-A01-01-e2", "test-B01-01-e1"]
    one = rj.frozen_sample(_records(), encs, "encounter")
    assert one == rj.frozen_sample(list(reversed(_records())), encs, "encounter")
    assert [r.split(":")[1] for r in one] == sorted(encs)
    assert "run:test-A01-01-e1:L00:r1" not in one  # failed records are never drawn
    cells = rj.frozen_sample(_records(), encs, "cell")
    assert len(cells) == 12 and len({tuple(c.split(":")[1:3]) for c in cells}) == 12


def test_sync_resume_skips_judged_subjects(rev, tmp_path):
    judge = orr.OpenRouterJudge(rev.judges["primary"], FakeTransport([messages_reply(output())]))
    out = rj.judge_sync([task()], judge, tmp_path / "j", PROMPTS, "h" * 64, spend(tmp_path),
                        None)
    assert out["new_by_status"] == {"ok": 1}
    path = rj.judgments_path(tmp_path / "j", "anthropic/claude-opus-5.5")
    assert path.name == "anthropic__claude-opus-5.5.jsonl"
    again = rj.judge_sync([task()], judge, tmp_path / "j", PROMPTS, "h" * 64,
                          spend(tmp_path), None)
    assert again["skipped_existing"] == 1 and again["new_by_status"] == {}


def test_rejected_batch_falls_back_to_sync(rev, tmp_path):
    judge = orr.OpenRouterJudge(rev.judges["secondary"], FakeTransport([
        orr.HttpResponse(404, {"error": {"code": 404, "message": "no batch endpoint"}}),
        chat_reply(output(), model="openai/gpt-6.1-sol")]))
    out = rj.submit([task()], judge, tmp_path / "j", PROMPTS, "h" * 64, spend(tmp_path), None)
    assert not out["accepted"] and out["sync_fallback"]["new_by_status"] == {"ok": 1}
    method, path, payload = judge.transport.requests[0]
    assert (method, path) == ("POST", "/batches")
    assert payload["provider"] == {"only": ["openai"], "allow_fallbacks": False}
    assert rj.read_states(tmp_path / "j")[0]["status"] == "rejected"


def _batch(status, results=None, cost=None):
    return orr.HttpResponse(200, {"id": "b1", "status": status, "results": results,
                                  "request_counts": {"total": 2},
                                  "usage": None if cost is None else {"cost": cost}})


def test_batch_collect_ledgers_at_batch_price_and_sends_the_rest_sync(rev, tmp_path):
    t1, t2 = task("s1"), task("s2")
    judge = orr.OpenRouterJudge(rev.judges["primary"], FakeTransport([
        orr.HttpResponse(202, {"id": "b1", "status": "validating"})]))
    sub = rj.submit([t1, t2], judge, tmp_path / "j", PROMPTS, "h" * 64, spend(tmp_path), None)
    assert sub["accepted"] and sub["requests"] == 2
    body = judge.transport.requests[0][2]
    assert list(body)[-1] == "requests" and "provider" not in body["requests"][0]["body"]
    # still running: nothing is judged
    judge.transport = FakeTransport([_batch("in_progress")])
    state = rj.read_states(tmp_path / "j")[0]
    out = rj.collect(state, [t1, t2], judge, tmp_path / "j", PROMPTS, "h" * 64,
                     spend(tmp_path), None)
    assert out["status"] == "pending" and ledger(tmp_path) == []
    # completed: s1 succeeded, s2 errored -> one sync retry for s2
    ok_body = messages_reply(output()).body
    del ok_body["usage"]["cost"]  # batch result bodies of this shape carry no per-call cost
    results = [{"id": "r1", "custom_id": batch_custom_id("s1"),
                "response": {"status_code": 200, "request_id": "q1", "body": ok_body},
                "error": None},
               {"id": "r2", "custom_id": batch_custom_id("s2"), "response": None,
                "error": {"type": "server_error", "message": "boom", "param": None}}]
    judge.transport = FakeTransport([_batch("completed", results, cost=1.0),
                                     messages_reply(output())])
    state = rj.read_states(tmp_path / "j")[0]
    out = rj.collect(state, [t1, t2], judge, tmp_path / "j", PROMPTS, "h" * 64,
                     spend(tmp_path), None)
    assert out["status"] == "collected" and out["new_by_status"] == {"ok": 2}
    lines = ledger(tmp_path)
    assert [x["mode"] for x in lines] == ["batch", "batch_adjust", "sync"]
    assert lines[0]["cost_usd"] == pytest.approx((3000 * 4 + 300 * 20) / 1e6 / 2)
    assert lines[0]["cost_usd"] + lines[1]["cost_usd"] == pytest.approx(1.0)
    judged = [json.loads(x) for x in rj.judgments_path(tmp_path / "j", "anthropic/claude-opus-5.5")
              .read_text().splitlines()]
    by = {j["record_id"]: j for j in judged}
    assert by["s1"]["openrouter_mode"] == "batch" and by["s1"]["attempt"] == 1
    assert by["s2"]["openrouter_mode"] == "sync" and by["s2"]["attempt"] == 2


def test_profiles_must_match_the_frozen_judges(rev):
    rj.check_profile("primary", rev.judges["primary"])
    rj.check_profile("secondary", rev.judges["secondary"])
    with pytest.raises(rj.JudgeRefused):
        rj.check_profile("primary", dataclasses.replace(rev.judges["primary"], effort="medium"))


def test_third_judge_needs_a_passed_gate_for_its_own_key(rev, tmp_path):
    third = dataclasses.replace(rev.judges["secondary"], role="third", model="vendor/model")
    with pytest.raises(rj.JudgeRefused, match="gate"):
        rj.check_gate(None, third, "h")
    report = tmp_path / "gate.json"
    key = {"judge_model": "vendor/model", "judge_effort": "medium", "judge_prompt_hash": "h"}
    report.write_text(json.dumps({"key": key, "gate": {"passed": False, "reasons": ["E1"]}}))
    with pytest.raises(rj.JudgeRefused, match="not passed"):
        rj.check_gate(report, third, "h")
    report.write_text(json.dumps({"key": {**key, "judge_effort": "low"},
                                  "gate": {"passed": True}}))
    with pytest.raises(rj.JudgeRefused, match="another judge key"):
        rj.check_gate(report, third, "h")
    report.write_text(json.dumps({"key": key, "gate": {"passed": True}}))
    rj.check_gate(report, third, "h")

