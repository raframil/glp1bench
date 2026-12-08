"""RUN-01, RUN-08, RUN-11, OAI-01..06: fixed single-turn requests, failures, labelled mocks."""

from types import SimpleNamespace

import pytest

from glp1rag.config import Generator
from glp1rag.generate import (
    AnthropicGenerator,
    GeneratorConfigError,
    MockGenerator,
    OpenAIGenerator,
    make_generator,
)

CFG = Generator(provider="anthropic", model="claude-opus-5-5", max_tokens=16000, effort="medium")
MSGS = {"system": "SYSTEM TEXT", "user": "USER TEXT"}


class FakeMessages:
    def __init__(self, response=None, exc=None):
        self.calls, self.response, self.exc = [], response, exc

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.exc:
            raise self.exc
        return self.response


def _response():
    return SimpleNamespace(
        id="msg_1", model="claude-opus-5-5", stop_reason="end_turn", stop_details=None,
        _request_id="req_1",
        content=[SimpleNamespace(type="thinking", thinking=""),
                 SimpleNamespace(type="text", text="Part one."),
                 SimpleNamespace(type="text", text=" Part two.")],
        usage=SimpleNamespace(input_tokens=120, output_tokens=45, cache_read_input_tokens=0,
                              cache_creation_input_tokens=0))


def _gen(messages):
    return AnthropicGenerator(CFG, client=SimpleNamespace(messages=messages))


def test_request_is_single_turn_with_fixed_settings_and_no_tools():
    fake = FakeMessages(_response())
    _gen(fake).generate(MSGS)
    [call] = fake.calls
    assert call["model"] == "claude-opus-5-5"
    assert call["max_tokens"] == 16000
    assert call["output_config"] == {"effort": "medium"}
    assert call["system"] == "SYSTEM TEXT"
    assert call["messages"] == [{"role": "user", "content": "USER TEXT"}]
    for absent in ("tools", "tool_choice", "temperature", "top_p", "fallbacks", "container"):
        assert absent not in call


def test_empty_effort_is_not_sent():
    fake = FakeMessages(_response())
    AnthropicGenerator(Generator("anthropic", "m", 100, ""),
                       client=SimpleNamespace(messages=fake)).generate(MSGS)
    assert "output_config" not in fake.calls[0]


def test_response_text_usage_and_ids_are_recorded():
    r = _gen(FakeMessages(_response())).generate(MSGS)
    assert r.text == "Part one. Part two."
    assert r.usage == {"input_tokens": 120, "output_tokens": 45, "cache_read_input_tokens": 0,
                       "cache_creation_input_tokens": 0}
    assert (r.response_id, r.request_id, r.response_model) == ("msg_1", "req_1", "claude-opus-5-5")
    assert r.stop_reason == "end_turn"
    assert r.error is None and r.is_mock is False
    assert r.request["messages"] == [{"role": "user", "content": "USER TEXT"}]


def test_provider_exception_becomes_error_result():
    r = _gen(FakeMessages(exc=RuntimeError("boom"))).generate(MSGS)
    assert r.error == "boom"
    assert r.error_type == "RuntimeError"
    assert r.text is None


def test_missing_credentials_fail_before_any_client_is_built(monkeypatch):
    for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(var, raising=False)
    with pytest.raises(GeneratorConfigError, match="ANTHROPIC_API_KEY"):
        AnthropicGenerator(CFG)


def test_real_client_is_built_without_sdk_retries(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-used")
    gen = AnthropicGenerator(CFG)
    assert gen.client.max_retries == 0


def test_mock_is_labelled_and_deterministic():
    m = MockGenerator()
    a, b = m.generate(MSGS), m.generate(MSGS)
    assert a.text.startswith("MOCK ANSWER")
    assert a.is_mock is True
    assert a.text == b.text
    assert a.usage is None


def test_mock_cites_first_passage_only_when_evidence_present():
    with_evidence = MockGenerator().generate({"system": "s", "user": "Q\n\n[E1] Source: x"})
    without = MockGenerator().generate(MSGS)
    assert "[E1]" in with_evidence.text
    assert "[E" not in without.text


# ---- OpenAI Responses generator (OAI-01..OAI-06) ----

LUNA = Generator(provider="openai", model="gpt-6-luna", max_tokens=32000, effort="max")


class FakeResponses:
    def __init__(self, response=None, exc=None):
        self.calls, self.response, self.exc = [], response, exc

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.exc:
            raise self.exc
        return self.response


def _oai_response(status="completed", reason=None, text="Luna answer."):
    return SimpleNamespace(
        id="resp_1", model="gpt-6-luna-2026-09-22", status=status, error=None,
        incomplete_details=SimpleNamespace(reason=reason) if reason else None,
        output=[SimpleNamespace(type="reasoning"), SimpleNamespace(type="message")],
        output_text=text, _request_id="req_o1",
        usage=SimpleNamespace(input_tokens=1200, output_tokens=900,
                              output_tokens_details=SimpleNamespace(reasoning_tokens=800),
                              input_tokens_details=SimpleNamespace(cached_tokens=0)))


def _oai(fake):
    return OpenAIGenerator(LUNA, client=SimpleNamespace(responses=fake))


def test_openai_request_is_single_stateless_turn_with_fixed_settings():
    fake = FakeResponses(_oai_response())
    _oai(fake).generate(MSGS)
    [call] = fake.calls
    assert call == {"model": "gpt-6-luna", "instructions": "SYSTEM TEXT", "input": "USER TEXT",
                    "reasoning": {"effort": "max"}, "max_output_tokens": 32000, "store": False}


def test_openai_usage_ids_and_text_are_recorded():
    r = _oai(FakeResponses(_oai_response())).generate(MSGS)
    assert r.text == "Luna answer."
    assert r.usage == {"input_tokens": 1200, "output_tokens": 900, "reasoning_tokens": 800,
                       "cached_input_tokens": 0}
    assert (r.response_id, r.request_id, r.response_model) == (
        "resp_1", "req_o1", "gpt-6-luna-2026-09-22")
    assert r.stop_reason == "completed" and r.error is None


def test_openai_incomplete_response_is_kept_with_reason():
    r = _oai(FakeResponses(_oai_response("incomplete", "max_output_tokens", ""))).generate(MSGS)
    assert r.stop_reason == "incomplete:max_output_tokens"
    assert r.error is None
    assert r.text == ""


def test_openai_incomplete_response_keeps_partial_text():
    fake = FakeResponses(_oai_response("incomplete", "max_output_tokens", "Partial answer so"))
    r = _oai(fake).generate(MSGS)
    assert (r.text, r.stop_reason, r.error) == (
        "Partial answer so", "incomplete:max_output_tokens", None)


def test_openai_request_uses_the_profile_values_not_defaults():
    other = Generator(provider="openai", model="gpt-5.6-luna", max_tokens=12345, effort="xhigh")
    fake = FakeResponses(_oai_response())
    OpenAIGenerator(other, client=SimpleNamespace(responses=fake)).generate(MSGS)
    assert fake.calls == [{"model": "gpt-5.6-luna", "instructions": "SYSTEM TEXT",
                           "input": "USER TEXT", "reasoning": {"effort": "xhigh"},
                           "max_output_tokens": 12345, "store": False}]


@pytest.mark.parametrize("status", ["failed", "cancelled"])
def test_openai_failed_or_cancelled_response_is_an_error(status):
    resp = _oai_response(status)
    resp.error = SimpleNamespace(message=f"server says {status}")
    r = _oai(FakeResponses(resp)).generate(MSGS)
    assert (r.text, r.error, r.error_type) == (None, f"server says {status}",
                                               f"response_{status}")


def test_openai_exception_becomes_error_result():
    r = _oai(FakeResponses(exc=RuntimeError("rate limited"))).generate(MSGS)
    assert (r.error, r.error_type, r.text) == ("rate limited", "RuntimeError", None)


def test_openai_missing_key_fails_before_client(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(GeneratorConfigError, match="OPENAI_API_KEY"):
        OpenAIGenerator(LUNA)


def test_openai_client_is_built_without_sdk_retries(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-used")
    assert OpenAIGenerator(LUNA).client.max_retries == 0


def test_make_generator_dispatches_on_provider(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-used")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-used")
    assert isinstance(make_generator(LUNA), OpenAIGenerator)
    assert isinstance(make_generator(CFG), AnthropicGenerator)
    assert isinstance(make_generator(Generator("mock", "mock", 0, "")), MockGenerator)
    with pytest.raises(GeneratorConfigError, match="bogus"):
        make_generator(Generator("bogus", "m", 1, ""))


@pytest.mark.parametrize("status", ["failed", "cancelled"])
def test_openai_failed_response_without_error_object_still_errors(status):
    resp = _oai_response(status)
    resp.error = None
    r = _oai(FakeResponses(resp)).generate(MSGS)
    assert (r.text, r.error, r.error_type) == (None, f"response {status}", f"response_{status}")
