"""OpenRouter route (AD-020): config, request building, provider pinning, no fallback, parsing,
cost accounting. Every request goes to a scripted fake transport; nothing reaches a provider."""

import json
from pathlib import Path

import pytest

from glp1rag import openrouter as orr
from glp1rag.judge import JudgeProfile, anthropic_request
from glp1rag.spend import SpendGuard, ledger_total
from tests.fakes import FakeTransport

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def rev():
    r = orr.load_revision(ROOT / "config" / "revision.toml")
    orr.register_prices(r)
    return r


def chat_reply(text="ok", model="openai/gpt-6-luna-20260922", provider="OpenAI", cost=0.0004,
               prompt=1000, completion=600, refusal=None, finish="stop"):
    return orr.HttpResponse(200, {
        "id": "gen-1", "model": model, "provider": provider,
        "choices": [{"index": 0, "finish_reason": finish, "native_finish_reason": finish,
                     "message": {"role": "assistant", "content": text, "refusal": refusal}}],
        "usage": {"prompt_tokens": prompt, "completion_tokens": completion,
                  "completion_tokens_details": {"reasoning_tokens": 400},
                  "prompt_tokens_details": {"cached_tokens": 0}, "cost": cost}},
        {"x-request-id": "req-1"})


def messages_reply(text, model="anthropic/claude-opus-5.5-20260921", provider="Anthropic",
                   stop="end_turn", cost=0.02):
    return orr.HttpResponse(200, {
        "id": "gen-2", "type": "message", "role": "assistant", "model": model,
        "provider": provider, "stop_reason": stop,
        "content": [{"type": "text", "text": text}],
        "usage": {"input_tokens": 3000, "output_tokens": 300, "cache_read_input_tokens": 0,
                  "cache_creation_input_tokens": 0, "cost": cost}})


def test_revision_config_has_the_frozen_models_cap_40_and_the_fixed_third_judge(rev):
    assert rev.study_cap_usd == 40.0
    assert rev.executor.model == "openai/gpt-6-luna"
    assert (rev.executor.effort, rev.executor.max_tokens) == ("medium", 32000)
    assert rev.judges["primary"].model == "anthropic/claude-opus-5.5"
    assert (rev.judges["primary"].effort, rev.judges["primary"].api) == ("low", "messages")
    assert rev.judges["secondary"].model == "openai/gpt-6.1-sol"
    third = orr.judge_profile(rev, "third")  # fixed before any D14 call (plan D14)
    assert (third.model, third.provider_slug, third.effort) == \
        ("google/gemini-3.8-flash", "google-ai-studio", "medium")


def test_unset_third_judge_is_refused(tmp_path):
    with pytest.raises(orr.OpenRouterConfigError, match="D14"):
        orr.judge_profile(orr.load_revision(_write(tmp_path, "")), "third")


def _write(tmp_path, judges_block):
    text = (ROOT / "config" / "revision.toml").read_text().split("[judges.third]")[0] + judges_block
    path = tmp_path / "revision.toml"
    path.write_text(text)
    return path


THIRD = """
[judges.third]
model = "{model}"
api = "chat"
provider_slug = "x"
provider_name = "X"
effort = "high"
max_tokens = 32000
batch = false
price_in_usd_per_mtok = 1.0
price_out_usd_per_mtok = 2.0
price_source = "test"
"""


def test_third_judge_from_a_frozen_family_or_a_batch_slug_is_refused(tmp_path):
    for model in ("anthropic/claude-sonnet-5.5", "openai/gpt-6-astra"):
        with pytest.raises(orr.OpenRouterConfigError, match="neither Anthropic nor OpenAI"):
            orr.load_revision(_write(tmp_path, THIRD.format(model=model)))
    with pytest.raises(orr.OpenRouterConfigError, match="base slug"):
        orr.load_revision(_write(tmp_path, THIRD.format(model="vendor/model:batch")))
    ok = orr.load_revision(_write(tmp_path, THIRD.format(model="vendor/model")))
    assert orr.judge_profile(ok, "third").model == "vendor/model"


def test_chat_request_pins_the_provider_and_sends_no_fallback(rev):
    p = rev.judges["secondary"]
    body = orr.sync_body(p, "SYS", "USER", schema={"type": "object"})
    assert body["provider"] == {"order": ["openai"], "only": ["openai"],
                                "allow_fallbacks": False, "require_parameters": True}
    assert body["messages"] == [{"role": "system", "content": "SYS"},
                                {"role": "user", "content": "USER"}]
    assert (body["model"], body["max_tokens"], body["reasoning"]) == \
        ("openai/gpt-6.1-sol", 32000, {"effort": "medium"})
    assert body["response_format"] == {"type": "json_schema", "json_schema": {
        "name": "checklist_verdicts", "strict": True, "schema": {"type": "object"}}}
    assert not set(orr.FORBIDDEN_KEYS) & set(body)


def test_messages_request_is_the_frozen_judge_body_plus_the_pin(rev):
    p = rev.judges["primary"]
    schema = {"type": "object", "properties": {}}
    body = orr.sync_body(p, "SYS", "USER", schema)
    frozen = anthropic_request(JudgeProfile("anthropic", "claude-opus-5-5", "low", 16000),
                               {"system": "SYS", "user": "USER"}, schema)
    provider = body.pop("provider")
    assert provider["only"] == ["anthropic"] and provider["allow_fallbacks"] is False
    assert {**body, "model": "claude-opus-5-5"} == frozen


@pytest.mark.parametrize("bad", [{"models": ["a", "b"]}, {"fallbacks": [{"model": "a"}]},
                                 {"route": "fallback"},
                                 {"provider": {"only": ["openai"], "allow_fallbacks": True}}])
def test_fallback_parameters_are_refused(bad):
    with pytest.raises(orr.OpenRouterConfigError):
        orr.check_no_fallback({"model": "m", **bad})


def test_call_parses_text_usage_cost_returned_model_and_provider(rev):
    t = FakeTransport([chat_reply("Answer [E1].")])
    res = orr.call(t, rev.executor, "SYS", "USER")
    method, path, payload = t.requests[0]
    assert (method, path) == ("POST", "/chat/completions")
    assert payload["provider"]["allow_fallbacks"] is False
    assert res.reply.text == "Answer [E1]." and res.reply.error is None
    assert res.reply.usage == {"input_tokens": 1000, "output_tokens": 600,
                               "reasoning_tokens": 400, "cached_input_tokens": 0,
                               "cost_reported_usd": 0.0004}
    assert res.meta["returned_model"] == "openai/gpt-6-luna-20260922"
    assert (res.meta["model_check"], res.meta["provider_check"]) == ("ok", "ok")
    assert res.meta["cost_list_usd"] == pytest.approx((1000 * 0.10 + 600 * 0.50) / 1e6)
    assert res.request_id == "req-1" and res.reply.response_id == "gen-1"


@pytest.mark.parametrize("model, provider, problem", [
    ("openai/gpt-6.1-sol", "OpenAI", "model_mismatch"),
    ("openai/gpt-6-luna-mini", "OpenAI", "model_mismatch"),
    ("openai/gpt-6-luna", "Azure", "provider_mismatch")])
def test_another_model_or_provider_is_a_failed_attempt(rev, model, provider, problem):
    res = orr.call(FakeTransport([chat_reply(model=model, provider=provider)]), rev.executor,
                   "S", "U")
    assert res.reply.error.startswith(problem)
    assert res.reply.usage is not None  # still billed and ledgered by the caller


def test_model_match_accepts_dated_and_batch_suffixes():
    assert orr.model_matches("anthropic/claude-opus-5.5", "anthropic/claude-opus-5.5-20260921")
    assert orr.model_matches("anthropic/claude-opus-5.5", "claude-opus-5-5")
    assert orr.model_matches("openai/gpt-6.1-sol", "openai/gpt-6.1-sol:batch")
    assert not orr.model_matches("openai/gpt-6.1-sol", "openai/gpt-6.1-sol-mini")


def test_http_error_and_network_error_are_recorded_without_usage(rev):
    t = FakeTransport([orr.HttpResponse(429, {"error": {"code": 429, "message": "rate"}}),
                       ConnectionError("down")])
    first = orr.call(t, rev.executor, "S", "U")
    second = orr.call(t, rev.executor, "S", "U")
    assert first.reply.error == "HTTP 429: 429 rate" and first.reply.usage is None
    assert second.reply.error.startswith("ConnectionError") and second.reply.usage is None


def test_refusal_is_flagged_never_rerouted(rev):
    t = FakeTransport([chat_reply(text=None, refusal="I can't help with that.")])
    res = orr.call(t, rev.executor, "S", "U")
    assert res.reply.refusal and res.meta["refusal_text"] == "I can't help with that."
    assert len(t.requests) == 1


def test_messages_reply_reuses_the_frozen_parser(rev):
    res = orr.call(FakeTransport([messages_reply('{"a": 1}', stop="refusal")]),
                   rev.judges["primary"], "S", "U", schema={"type": "object"})
    assert res.reply.refusal and res.reply.text == '{"a": 1}'
    assert res.reply.usage["cost_reported_usd"] == 0.02
    assert res.meta["model_check"] == "ok" and res.meta["provider_check"] == "ok"


def _spend(tmp_path, cap=40.0, max_spend=None):
    guard = SpendGuard(ledger=tmp_path / "ledger.jsonl", cap_usd=cap, command="t",
                       run_id="r", max_spend_usd=max_spend)
    return orr.OpenRouterSpend(guard)


def test_ledger_line_costs_the_higher_of_reported_and_list_price(rev, tmp_path):
    spend = _spend(tmp_path)
    usage = {"input_tokens": 1_000_000, "output_tokens": 0, "cost_reported_usd": 0.05}
    low = spend.record("openai/gpt-6-luna", usage, "sync")
    assert low["cost_usd"] == pytest.approx(0.10) and low["route"] == "openrouter"
    high = spend.record("openai/gpt-6-luna", {**usage, "cost_reported_usd": 0.2}, "sync")
    assert high["cost_usd"] == pytest.approx(0.2)
    batch = spend.record("openai/gpt-6-luna", {"input_tokens": 1_000_000, "output_tokens": 0},
                         "batch")
    assert batch["cost_usd"] == pytest.approx(0.05) and batch["mode"] == "batch"
    assert spend.adjust("openai/gpt-6-luna", -1.0, "lower") is None
    spend.adjust("openai/gpt-6-luna", 0.01, "top-up")
    lines = [json.loads(x) for x in (tmp_path / "ledger.jsonl").read_text().splitlines()]
    assert len(lines) == 4 and all(x["route"] == "openrouter" for x in lines)
    assert ledger_total(tmp_path / "ledger.jsonl") == pytest.approx(0.36)


def test_estimate_uses_measured_ledger_usage(rev, tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    rows = [{"model": "gpt-6-luna", "command": "run-2x2", "input_tokens": 1000,
             "output_tokens": 500, "cost_usd": 0.0},
            {"model": "gpt-6-luna", "command": "run-2x2", "input_tokens": 3000,
             "output_tokens": 1500, "cost_usd": 0.0},
            {"model": "claude-opus-5-5", "command": "judge:x", "input_tokens": 9,
             "output_tokens": 9, "cost_usd": 0.0}]
    ledger.write_text("".join(json.dumps(r) + "\n" for r in rows))
    est = orr.estimate(rev.executor, 100, "sync", ledger)
    assert est["unit_usage"]["n_calls"] == 2
    assert est["cost_usd_sync"] == pytest.approx(100 * (2000 * 0.10 + 1000 * 0.50) / 1e6,
                                                 abs=1e-4)
    assert est["cost_usd_batch"] == pytest.approx(est["cost_usd_sync"] / 2, abs=1e-4)
    with pytest.raises(orr.OpenRouterConfigError):
        orr.estimate(rev.judges["secondary"], 1, "sync", ledger)


def test_batch_payload_pins_the_provider_and_lists_requests_last(rev):
    p = rev.judges["primary"]
    body = orr.request_body(p, "S", "U", {"type": "object"})
    assert "provider" not in body
    payload = orr.batch_payload(p, [("c1", body)])
    assert list(payload)[-1] == "requests"
    assert payload["endpoint"] == "/v1/messages" and payload["model"] == p.model
    assert payload["provider"] == {"only": ["anthropic"], "allow_fallbacks": False}
    with pytest.raises(orr.OpenRouterConfigError):
        orr.batch_payload(p, [("c1", {**body, "model": "other/model"})])


def test_rejected_batch_is_reported_not_raised(rev):
    t = FakeTransport([orr.HttpResponse(400, {"error": {"code": 400,
                                                        "message": "no batch endpoint"}})])
    out = orr.submit_batch(t, rev.judges["secondary"], [
        ("c1", orr.request_body(rev.judges["secondary"], "S", "U"))])
    assert not out["accepted"] and "no batch endpoint" in out["error"]
