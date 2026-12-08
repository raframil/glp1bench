"""Generators: one provider call per record (Anthropic Messages or OpenAI Responses), or a
labelled mock.

Each call is an independent single-turn conversation (system + one user message), with no
tools and the same fixed settings. SDK retries are disabled so every billed attempt appears
in the run records. No fallback to another model is enabled: it would switch models mid-study.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field

from glp1rag.config import Generator

CREDENTIAL_VARS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE")
OPENAI_CREDENTIAL_VAR = "OPENAI_API_KEY"


class GeneratorConfigError(RuntimeError):
    pass


@dataclass
class GenResult:
    text: str | None
    is_mock: bool
    request: dict
    stop_reason: str | None = None
    stop_details: dict | None = None
    usage: dict | None = None
    response_id: str | None = None
    request_id: str | None = None
    response_model: str | None = None
    latency_ms: float | None = None
    error: str | None = None
    error_type: str | None = None
    content_types: list = field(default_factory=list)


def build_request(cfg: Generator, messages: dict) -> dict:
    request = {"model": cfg.model, "max_tokens": cfg.max_tokens, "system": messages["system"],
               "messages": [{"role": "user", "content": messages["user"]}]}
    if cfg.effort:
        request["output_config"] = {"effort": cfg.effort}
    return request


class AnthropicGenerator:
    def __init__(self, cfg: Generator, client=None, timeout: float = 300.0):
        self.cfg = cfg
        if client is None:
            if not any(os.environ.get(v) for v in CREDENTIAL_VARS):
                raise GeneratorConfigError(
                    "no Anthropic credentials: set ANTHROPIC_API_KEY (or ANTHROPIC_AUTH_TOKEN / "
                    "ANTHROPIC_PROFILE) in .env before a live run")
            import anthropic

            client = anthropic.Anthropic(max_retries=0, timeout=timeout)
        self.client = client

    def generate(self, messages: dict) -> GenResult:
        request = build_request(self.cfg, messages)
        start = time.perf_counter()
        try:
            resp = self.client.messages.create(**request)
        except Exception as e:  # recorded as a failed generation, never dropped
            return GenResult(text=None, is_mock=False, request=request, error=str(e),
                             error_type=type(e).__name__,
                             latency_ms=round((time.perf_counter() - start) * 1000, 1))
        u = resp.usage
        details = getattr(resp, "stop_details", None)
        return GenResult(
            text="".join(b.text for b in resp.content if b.type == "text"),
            is_mock=False, request=request, stop_reason=resp.stop_reason,
            stop_details=(details.model_dump() if hasattr(details, "model_dump") else details),
            usage={k: getattr(u, k, None) for k in ("input_tokens", "output_tokens",
                                                     "cache_read_input_tokens",
                                                     "cache_creation_input_tokens")},
            response_id=resp.id, request_id=getattr(resp, "_request_id", None),
            response_model=resp.model, content_types=[b.type for b in resp.content],
            latency_ms=round((time.perf_counter() - start) * 1000, 1))


def build_openai_request(cfg: Generator, messages: dict) -> dict:
    request = {"model": cfg.model, "instructions": messages["system"],
               "input": messages["user"], "max_output_tokens": cfg.max_tokens,
               "store": False}  # no server-side conversation state
    if cfg.effort:
        request["reasoning"] = {"effort": cfg.effort}
    return request


class OpenAIGenerator:
    """OpenAI Responses API, one stateless request per record."""

    def __init__(self, cfg: Generator, client=None, timeout: float = 600.0):
        self.cfg = cfg
        if client is None:
            if not os.environ.get(OPENAI_CREDENTIAL_VAR):
                raise GeneratorConfigError(
                    f"no OpenAI credentials: set {OPENAI_CREDENTIAL_VAR} in .env before a live run")
            import openai

            client = openai.OpenAI(max_retries=0, timeout=timeout)
        self.client = client

    def generate(self, messages: dict) -> GenResult:
        request = build_openai_request(self.cfg, messages)
        start = time.perf_counter()
        try:
            resp = self.client.responses.create(**request)
        except Exception as e:  # recorded as a failed generation, never dropped
            return GenResult(text=None, is_mock=False, request=request, error=str(e),
                             error_type=type(e).__name__,
                             latency_ms=round((time.perf_counter() - start) * 1000, 1))
        latency = round((time.perf_counter() - start) * 1000, 1)
        details = resp.incomplete_details
        stop = (f"incomplete:{getattr(details, 'reason', None)}" if resp.status == "incomplete"
                else resp.status)
        u = resp.usage
        out_details = getattr(u, "output_tokens_details", None)
        in_details = getattr(u, "input_tokens_details", None)
        result = GenResult(
            text=resp.output_text, is_mock=False, request=request, stop_reason=stop,
            usage={"input_tokens": u.input_tokens, "output_tokens": u.output_tokens,
                   "reasoning_tokens": getattr(out_details, "reasoning_tokens", None),
                   "cached_input_tokens": getattr(in_details, "cached_tokens", None)},
            response_id=resp.id, request_id=getattr(resp, "_request_id", None),
            response_model=resp.model, content_types=[o.type for o in resp.output],
            latency_ms=latency)
        if resp.status in ("failed", "cancelled"):
            result.text = None
            result.error = getattr(resp.error, "message", None) or f"response {resp.status}"
            result.error_type = f"response_{resp.status}"
        return result


def make_generator(cfg: Generator):
    """The generator for a profile's provider."""
    if cfg.provider == "anthropic":
        return AnthropicGenerator(cfg)
    if cfg.provider == "openai":
        return OpenAIGenerator(cfg)
    if cfg.provider == "mock":
        return MockGenerator()
    raise GeneratorConfigError(f"unknown generator provider {cfg.provider!r}")


class MockGenerator:
    """Deterministic placeholder for pipeline tests. Its output is never a study result."""

    cfg = Generator(provider="mock", model="mock", max_tokens=0, effort="")

    def generate(self, messages: dict) -> GenResult:
        cite = " [E1]" if "\n[E1] " in messages["user"] else ""
        text = ("MOCK ANSWER (pipeline test, not model output). This placeholder sentence "
                f"stands in for an answer{cite}.")
        return GenResult(text=text, is_mock=True, request=build_request(self.cfg, messages),
                         stop_reason="mock", latency_ms=0.0, content_types=["text"])
