"""OpenRouter route for the post-freeze exploratory runs (AD-020; plan D10, D11, D14, D15).

Outside the freeze: it imports the frozen judge and prompt code and never changes it. The route
is documented, with the documentation URLs and what they leave unverified, in
docs/openrouter_route.md. In short:

- Chat-shaped models (OpenAI, third family) use POST /chat/completions with a system and a user
  message, `max_tokens`, `reasoning.effort` and, for judges, a strict `json_schema`
  response_format. Claude uses the Anthropic-shaped POST /messages, which carries the frozen
  judge request body (`output_config.effort`, `output_config.format`) unchanged.
- Every synchronous request pins the provider (`only` and `order` = the profile's slug,
  `allow_fallbacks: false`, `require_parameters: true`). No `models`, `fallbacks` or `route`
  parameter is ever sent, so there is no model fallback: a refusal is a recorded failure.
- A reply whose returned model or provider differs from the profile is a failed attempt, never
  used. The returned model string, provider, generation id and reported cost are recorded.
- The ledger line of a call costs the higher of OpenRouter's reported cost and the list price of
  its tokens (route "openrouter", mode sync or batch).
- The Batch API (POST /batches, GET /batches/{id}) is asynchronous. Its results carry no
  per-request cost for these shapes, so each result is ledgered at the batch list price, and the
  batch-level cost, once reported, tops the ledger up if it is higher.

No HTTP retries are hidden in the transport: every attempt is visible to the caller.
"""

from __future__ import annotations

import json
import os
import re
import time
import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path

from glp1rag.judge import JudgeProfile, Reply, anthropic_request, parse_anthropic_message
from glp1rag.spend import (
    BATCH_DISCOUNT,
    PRICES_USD_PER_MTOK,
    SpendGuard,
    append_priced_entry,
    call_cost,
)

ROUTE = "openrouter"
API_KEY_ENV = "OPENROUTER_API_KEY"
BASE_URL_ENV = "OPENROUTER_BASE_URL"
API_PATHS = {"chat": "/chat/completions", "messages": "/messages"}
BATCH_ENDPOINTS = {"chat": "/v1/chat/completions", "messages": "/v1/messages"}
BATCH_TERMINAL = ("completed", "failed", "expired", "cancelled")
FORBIDDEN_KEYS = ("models", "fallbacks", "route")  # model fallback parameters, never sent
FROZEN_FAMILIES = ("anthropic/", "openai/")  # D14: the third judge is from neither
PRIMARY_EXECUTOR = "luna"  # the name of the [executor] block
SCHEMA_NAME = "checklist_verdicts"  # as in the frozen OpenAI judge request
PRICE_TOLERANCE = 1.05  # reported cost above 1.05 x list price is flagged in the record


class OpenRouterConfigError(RuntimeError):
    pass


# ---- configuration (config/revision.toml) -----------------------------------------------------

@dataclass(frozen=True)
class RouteProfile:
    role: str  # executor | executor.<name> (D15) | primary | secondary | third
    model: str  # OpenRouter slug, never a ':batch' slug
    api: str  # chat | messages
    provider_slug: str
    provider_name: str
    effort: str
    max_tokens: int
    batch: bool
    price_in_usd_per_mtok: float
    price_out_usd_per_mtok: float
    price_source: str
    estimate_ledger_model: str | None = None
    estimate_ledger_command: str | None = None


@dataclass(frozen=True)
class Revision:
    path: Path
    study_cap_usd: float
    base_url: str
    api_key_env: str
    timeout_s: float
    executor: RouteProfile  # [executor]: GPT-6 Luna, the D11 route (named "luna")
    judges: dict[str, RouteProfile]
    executors: dict[str, RouteProfile] = field(default_factory=dict)  # [executors.<name>] (D15)


_PROFILE_KEYS = [f for f in RouteProfile.__dataclass_fields__ if f != "role"]
_OPTIONAL = ("estimate_ledger_model", "estimate_ledger_command")


def _profile(role: str, raw) -> RouteProfile:
    if not isinstance(raw, dict):
        raise OpenRouterConfigError(f"missing profile for {role}")
    missing = [k for k in _PROFILE_KEYS if k not in raw and k not in _OPTIONAL]
    unknown = [k for k in raw if k not in _PROFILE_KEYS]
    if missing or unknown:
        raise OpenRouterConfigError(f"profile {role}: missing {missing}, unknown {unknown}")
    p = RouteProfile(role=role, **{k: raw.get(k) for k in _PROFILE_KEYS})
    if p.api not in API_PATHS:
        raise OpenRouterConfigError(f"profile {role}: api must be one of {sorted(API_PATHS)}")
    if ":" in p.model:
        raise OpenRouterConfigError(f"profile {role}: use the base slug, not {p.model!r} (batch "
                                    f"is a mode, not a model)")
    if not (p.effort and p.max_tokens and p.provider_slug and p.provider_name):
        raise OpenRouterConfigError(f"profile {role}: effort, max_tokens and the provider pin "
                                    f"must be set")
    if role == "third" and p.model.startswith(FROZEN_FAMILIES):
        raise OpenRouterConfigError(f"the D14 judge must come from neither Anthropic nor "
                                    f"OpenAI, not {p.model}")
    return p


def load_revision(path: str | Path) -> Revision:
    path = Path(path)
    raw = tomllib.loads(path.read_text())
    try:
        cap = float(raw["budget"]["study_cap_usd"])
        orr = raw["openrouter"]
    except (KeyError, TypeError) as e:
        raise OpenRouterConfigError(f"{path}: missing [budget] or [openrouter]") from e
    judges = {role: _profile(role, data) for role, data in (raw.get("judges") or {}).items()}
    executors = {name: _profile(f"executor.{name}", data)
                 for name, data in (raw.get("executors") or {}).items()}
    if PRIMARY_EXECUTOR in executors:
        raise OpenRouterConfigError(f"[executors.{PRIMARY_EXECUTOR}] is reserved for [executor]")
    return Revision(path=path, study_cap_usd=cap, base_url=orr["base_url"],
                    api_key_env=orr.get("api_key_env", API_KEY_ENV),
                    timeout_s=float(orr.get("timeout_s", 900)),
                    executor=_profile("executor", raw.get("executor")), judges=judges,
                    executors=executors)


def executor_profile(rev: Revision, name: str) -> RouteProfile:
    """"luna" is the [executor] block (D11); any other name is an [executors.<name>] block."""
    if name == PRIMARY_EXECUTOR:
        return rev.executor
    if name not in rev.executors:
        raise OpenRouterConfigError(f"executor {name!r} is not configured in {rev.path} "
                                    f"(known: {sorted([PRIMARY_EXECUTOR, *rev.executors])})")
    return rev.executors[name]


def judge_profile(rev: Revision, role: str) -> RouteProfile:
    if role not in rev.judges:
        raise OpenRouterConfigError(
            f"judge {role!r} is not configured in {rev.path}"
            + (" (D14: the owner has not chosen the third-family judge; fill in [judges.third]"
               " and record the choice first)" if role == "third" else ""))
    return rev.judges[role]


def register_prices(rev: Revision) -> None:
    """Make the profiles' prices known to spend.call_cost (and so to judge.judge_task)."""
    for p in [rev.executor, *rev.executors.values(), *rev.judges.values()]:
        row = (float(p.price_in_usd_per_mtok), float(p.price_out_usd_per_mtok), p.price_source)
        old = PRICES_USD_PER_MTOK.setdefault(p.model, row)
        if old[:2] != row[:2]:
            raise OpenRouterConfigError(f"price of {p.model} differs: {old[:2]} vs {row[:2]}")


def profile_dict(p: RouteProfile) -> dict:
    return asdict(p)


# ---- request building -------------------------------------------------------------------------

def provider_pin(p: RouteProfile) -> dict:
    return {"order": [p.provider_slug], "only": [p.provider_slug], "allow_fallbacks": False,
            "require_parameters": True}


def batch_provider_pin(p: RouteProfile) -> dict:
    # The Batch API accepts only `only` and `allow_fallbacks` (batch quickstart).
    return {"only": [p.provider_slug], "allow_fallbacks": False}


def chat_body(p: RouteProfile, system: str, user: str, schema: dict | None = None) -> dict:
    body = {"model": p.model,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
            "max_tokens": p.max_tokens, "reasoning": {"effort": p.effort}}
    if schema is not None:
        body["response_format"] = {"type": "json_schema", "json_schema": {
            "name": SCHEMA_NAME, "strict": True, "schema": schema}}
    return body


def messages_body(p: RouteProfile, system: str, user: str, schema: dict | None = None) -> dict:
    if schema is not None:  # the frozen judge request (judge.anthropic_request), model slug only
        return anthropic_request(JudgeProfile("anthropic", p.model, p.effort, p.max_tokens),
                                 {"system": system, "user": user}, schema)
    return {"model": p.model, "max_tokens": p.max_tokens, "system": system,
            "messages": [{"role": "user", "content": user}],
            "output_config": {"effort": p.effort}}  # as generate.build_request


def request_body(p: RouteProfile, system: str, user: str, schema: dict | None = None) -> dict:
    """The body of one request, without provider preferences (a batch adds them per batch)."""
    body = (chat_body if p.api == "chat" else messages_body)(p, system, user, schema)
    check_no_fallback(body)
    return body


def sync_body(p: RouteProfile, system: str, user: str, schema: dict | None = None) -> dict:
    body = {**request_body(p, system, user, schema), "provider": provider_pin(p)}
    check_no_fallback(body)
    return body


def sent_parameters(body: dict) -> set[str]:
    """The request parameters a provider must support (`require_parameters: true` routes only to
    endpoints listing all of them): everything but the model, the messages/system and routing."""
    return set(body) - {"model", "messages", "system", "provider"}


def check_no_fallback(body: dict) -> None:
    bad = [k for k in FORBIDDEN_KEYS if k in body]
    if bad:
        raise OpenRouterConfigError(f"model fallback parameters are never sent: {bad}")
    pin = body.get("provider")
    if pin is not None and pin.get("allow_fallbacks") is not False:
        raise OpenRouterConfigError("provider fallbacks must be disabled")


# ---- response parsing -------------------------------------------------------------------------

def _norm_model(name: str) -> str:
    return name.split("/")[-1].split(":")[0].replace(".", "-").lower()


def model_matches(requested: str, returned: str) -> bool:
    """The returned model is the requested one, possibly with a ':batch' or dated suffix."""
    want, got = _norm_model(requested), _norm_model(returned)
    return got == want or re.fullmatch(re.escape(want) + r"-\d{8}", got) is not None


def _error_text(body: dict | None, status: int) -> str:
    err = (body or {}).get("error") if isinstance(body, dict) else None
    if isinstance(err, dict):
        return f"HTTP {status}: {err.get('code')} {err.get('message')}"
    return f"HTTP {status}: {json.dumps(body)[:500] if body is not None else 'no JSON body'}"


def parse_chat(body: dict) -> tuple[Reply, dict]:
    choices = body.get("choices") or []
    choice = choices[0] if choices else {}
    msg = choice.get("message") or {}
    u = body.get("usage") or {}
    usage = None
    if u:
        usage = {"input_tokens": u.get("prompt_tokens"),
                 "output_tokens": u.get("completion_tokens"),
                 "reasoning_tokens": (u.get("completion_tokens_details") or {})
                 .get("reasoning_tokens"),
                 "cached_input_tokens": (u.get("prompt_tokens_details") or {}).get("cached_tokens"),
                 "cost_reported_usd": u.get("cost")}
    error = None
    if body.get("error"):
        error = _error_text(body, 200)
    elif not choices:
        error = "no choices in the response"
    elif choice.get("error"):
        error = f"choice error: {json.dumps(choice['error'])[:500]}"
    elif choice.get("finish_reason") == "error":
        error = "finish_reason error"
    reply = Reply(text=msg.get("content"), refusal=bool(msg.get("refusal")), usage=usage,
                  stop_reason=choice.get("finish_reason"), response_id=body.get("id"),
                  error=error)
    meta = {"returned_model": body.get("model"), "returned_provider": body.get("provider"),
            "generation_id": body.get("id"),
            "native_finish_reason": choice.get("native_finish_reason"),
            "refusal_text": msg.get("refusal"),
            "cost_reported_usd": u.get("cost"), "is_byok": u.get("is_byok"),
            "openrouter_metadata": body.get("openrouter_metadata")}
    return reply, meta


def parse_messages(body: dict) -> tuple[Reply, dict]:
    reply = parse_anthropic_message(body)  # the frozen parser (text, refusal, usage, stop)
    u = body.get("usage") or {}
    if reply.usage is not None:
        reply.usage = {**reply.usage, "cost_reported_usd": u.get("cost")}
    if body.get("error"):
        reply.error = _error_text(body, 200)
    meta = {"returned_model": body.get("model"), "returned_provider": body.get("provider"),
            "generation_id": body.get("id"), "native_finish_reason": body.get("stop_reason"),
            "stop_details": body.get("stop_details"),
            "cost_reported_usd": u.get("cost"), "is_byok": u.get("is_byok"),
            "openrouter_metadata": body.get("openrouter_metadata")}
    return reply, meta


def parse_body(p: RouteProfile, body: dict) -> tuple[Reply, dict]:
    return (parse_chat if p.api == "chat" else parse_messages)(body)


def verify(p: RouteProfile, reply: Reply, meta: dict, mode: str) -> Reply:
    """Mark a reply from another model or provider as a failed attempt (no fallback ever)."""
    returned = meta.get("returned_model")
    meta["model_check"] = ("absent" if not returned
                           else "ok" if model_matches(p.model, returned) else "mismatch")
    provider = meta.get("returned_provider")
    names = (p.provider_name.lower(), p.provider_slug.lower(),
             p.provider_slug.split("/")[0].lower())  # an endpoint slug 'z-ai/fp8' names z-ai
    meta["provider_check"] = ("absent" if not provider
                              else "ok" if str(provider).lower() in names else "mismatch")
    if reply.error is None and meta["model_check"] == "mismatch":
        reply.error = f"model_mismatch: requested {p.model}, returned {returned}"
    elif reply.error is None and meta["provider_check"] == "mismatch":
        reply.error = f"provider_mismatch: pinned {p.provider_name}, returned {provider}"
    list_cost = list_price(p, reply.usage, mode)
    reported = meta.get("cost_reported_usd")
    meta.update(mode=mode, cost_list_usd=list_cost,
                price_above_list=(reported is not None and list_cost is not None
                                  and reported > list_cost * PRICE_TOLERANCE + 1e-9))
    return reply


def list_price(p: RouteProfile, usage: dict | None, mode: str) -> float | None:
    if not usage:
        return None
    return call_cost(p.model, usage, "batch" if mode == "batch" else "sync")


# ---- transport --------------------------------------------------------------------------------

@dataclass
class HttpResponse:
    status: int
    body: dict | None
    headers: dict = field(default_factory=dict)


class HttpxTransport:
    """One HTTP request per call, no retries (httpx defaults: none)."""

    def __init__(self, base_url: str, api_key: str, timeout_s: float):
        import httpx

        self.client = httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout_s, headers={
            "Authorization": f"Bearer {api_key}", "Content-Type": "application/json",
            "X-OpenRouter-Metadata": "enabled"})

    def request(self, method: str, path: str, payload: dict | None = None) -> HttpResponse:
        resp = self.client.request(method, path, content=None if payload is None
                                   else json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        try:
            body = resp.json()
        except ValueError:
            body = None
        keep = {k: v for k, v in resp.headers.items()
                if "request-id" in k.lower() or "generation" in k.lower()}
        return HttpResponse(resp.status_code, body, keep)


def make_transport(rev: Revision):
    key = os.environ.get(rev.api_key_env)
    if not key:
        raise OpenRouterConfigError(f"no OpenRouter credentials: set {rev.api_key_env} in .env "
                                    f"before a paid run")
    return HttpxTransport(os.environ.get(BASE_URL_ENV) or rev.base_url, key, rev.timeout_s)


# ---- one synchronous call ---------------------------------------------------------------------

@dataclass
class CallResult:
    reply: Reply
    meta: dict
    request: dict
    latency_ms: float
    status_code: int | None = None
    request_id: str | None = None


def call(transport, p: RouteProfile, system: str, user: str,
         schema: dict | None = None) -> CallResult:
    body = sync_body(p, system, user, schema)
    start = time.perf_counter()
    try:
        resp = transport.request("POST", API_PATHS[p.api], body)
    except Exception as e:  # network error: a recorded failed attempt with no usage
        return CallResult(Reply(error=f"{type(e).__name__}: {e}"), {"mode": "sync"}, body,
                          round((time.perf_counter() - start) * 1000, 1))
    latency = round((time.perf_counter() - start) * 1000, 1)
    request_id = next(iter(resp.headers.values()), None) if resp.headers else None
    if resp.status != 200 or not isinstance(resp.body, dict):
        return CallResult(Reply(error=_error_text(resp.body, resp.status)),
                          {"mode": "sync", "http_status": resp.status}, body, latency,
                          resp.status, request_id)
    reply, meta = parse_body(p, resp.body)
    meta.update(http_status=resp.status, request_id=request_id)
    return CallResult(verify(p, reply, meta, "sync"), meta, body, latency, resp.status,
                      request_id)


# ---- ledger -----------------------------------------------------------------------------------

@dataclass
class OpenRouterSpend:
    """The spend interface judge.judge_task expects (check, record), writing route openrouter.

    A line costs max(reported cost, list price of its tokens); `route` passed by the caller is
    the mode (sync or batch)."""

    guard: SpendGuard

    def check(self) -> None:
        self.guard.check()

    def record(self, model: str, usage: dict | None, route: str = "sync",
               extra: dict | None = None) -> dict | None:
        if usage is None:
            return None
        listed = call_cost(model, usage, "batch" if route == "batch" else "sync")
        reported = usage.get("cost_reported_usd")
        cost = max(listed, reported or 0.0)
        return append_priced_entry(
            self.guard.ledger, command=self.guard.command, run_id=self.guard.run_id,
            model=model, route=ROUTE, usage=usage, cost_usd=cost,
            price_source=PRICES_USD_PER_MTOK[model][2],
            extra={"mode": route, "cost_reported_usd": reported, "cost_list_usd": listed,
                   **(extra or {})})

    def adjust(self, model: str, amount_usd: float, note: str) -> dict | None:
        """A top-up line (no tokens) when a batch's reported cost exceeds its ledgered sum."""
        if amount_usd <= 0:
            return None
        return append_priced_entry(
            self.guard.ledger, command=self.guard.command, run_id=self.guard.run_id,
            model=model, route=ROUTE, usage={}, cost_usd=amount_usd,
            price_source="OpenRouter batch-level usage.cost", extra={"mode": "batch_adjust",
                                                                     "note": note})

    def status(self) -> dict:
        return self.guard.status()


# ---- judge provider (the interface judge.judge_task calls) -----------------------------------

class OpenRouterJudge:
    """A judge.judge_task provider: `profile`, `is_mock`, `call(judge_input, schema)`.

    `profile` is a judge.JudgeProfile named by the OpenRouter slug, so judgment ids, resume keys
    and costs are distinct from the frozen judges'. Each call's routing record is appended to
    `meta_log`, which the caller attaches to the judgment's attempts."""

    is_mock = False

    def __init__(self, route_profile: RouteProfile, transport):
        self.route_profile = route_profile
        self.profile = JudgeProfile(ROUTE, route_profile.model, route_profile.effort,
                                    route_profile.max_tokens)
        self.transport = transport
        self.meta_log: list[dict] = []

    def request(self, judge_input: dict, schema: dict) -> dict:
        return request_body(self.route_profile, judge_input["system"], judge_input["user"],
                            schema)

    def call(self, judge_input: dict, schema: dict) -> Reply:
        res = call(self.transport, self.route_profile, judge_input["system"],
                   judge_input["user"], schema)
        self.meta_log.append({**res.meta, "latency_ms": res.latency_ms})
        return res.reply


# ---- Batch API --------------------------------------------------------------------------------

def batch_payload(p: RouteProfile, requests: list[tuple[str, dict]]) -> dict:
    """POST /batches body; `requests` serialized last (the quickstart returns 400 otherwise)."""
    for _, body in requests:
        check_no_fallback(body)
        if body.get("model") != p.model:
            raise OpenRouterConfigError("every batch request must name the batch model")
    return {"endpoint": BATCH_ENDPOINTS[p.api], "model": p.model,
            "provider": batch_provider_pin(p), "completion_window": "24h",
            "requests": [{"custom_id": cid, "body": body} for cid, body in requests]}


def submit_batch(transport, p: RouteProfile, requests: list[tuple[str, dict]]) -> dict:
    """{'accepted': bool, 'batch_id', 'status', 'http_status', 'error'}; never raises on a
    rejection, so the caller can fall back to synchronous calls."""
    payload = batch_payload(p, requests)
    try:
        resp = transport.request("POST", "/batches", payload)
    except Exception as e:
        return {"accepted": False, "batch_id": None, "status": None, "http_status": None,
                "error": f"{type(e).__name__}: {e}"}
    body = resp.body if isinstance(resp.body, dict) else {}
    if resp.status in (200, 201, 202) and body.get("id"):
        return {"accepted": True, "batch_id": body["id"], "status": body.get("status"),
                "http_status": resp.status, "error": None}
    return {"accepted": False, "batch_id": None, "status": None, "http_status": resp.status,
            "error": _error_text(resp.body, resp.status)}


def get_batch(transport, batch_id: str) -> HttpResponse:
    return transport.request("GET", f"/batches/{batch_id}")


def batch_result(p: RouteProfile, item: dict) -> tuple[str, Reply | None, dict]:
    """(kind, reply, meta) for one result: succeeded (a parsed body, checked like a sync reply)
    or errored (a reply with the error, nothing billed known)."""
    response, error = item.get("response"), item.get("error")
    if error or not response:
        return "errored", Reply(error=json.dumps(error or {"message": "no response"})[:1000]), \
            {"mode": "batch", "batch_result_id": item.get("id")}
    meta_base = {"mode": "batch", "batch_result_id": item.get("id"),
                 "http_status": response.get("status_code"),
                 "request_id": response.get("request_id")}
    body = response.get("body")
    if response.get("status_code") != 200 or not isinstance(body, dict):
        return "errored", Reply(error=_error_text(body, response.get("status_code") or 0)), \
            meta_base
    reply, meta = parse_body(p, body)
    meta.update(meta_base)
    return "succeeded", verify(p, reply, meta, "batch"), meta


# ---- estimates from measured usage in the ledger ----------------------------------------------

def unit_usage(ledger: Path, p: RouteProfile) -> dict:
    """Mean tokens per call over the ledger rows of this model (its OpenRouter rows, and the
    frozen model's rows named by estimate_ledger_model), optionally limited by command prefix."""
    ledger = Path(ledger)
    rows = [json.loads(line) for line in ledger.read_text().splitlines() if line.strip()] \
        if ledger.exists() else []
    models = {p.model, p.estimate_ledger_model} - {None}
    prefix = p.estimate_ledger_command or ""
    rows = [r for r in rows if r["model"] in models and r["command"].startswith(prefix)
            and r.get("input_tokens")]
    n = len(rows)
    return {"n_calls": n, "models": sorted(models), "command_prefix": prefix,
            "mean_input_tokens": sum(r["input_tokens"] for r in rows) / n if n else None,
            "mean_output_tokens": sum(r["output_tokens"] for r in rows) / n if n else None}


def estimate(p: RouteProfile, calls: int, mode: str, ledger: Path) -> dict:
    """Cost of `calls` first attempts from measured mean usage; sends nothing. `mode` sync or
    batch picks `estimated_cost_usd`; both prices are shown."""
    u = unit_usage(ledger, p)
    if not u["n_calls"]:
        raise OpenRouterConfigError(f"no measured usage in the ledger for {sorted(u['models'])};"
                                    f" set estimate_ledger_model for {p.role}")
    mean = {"input_tokens": u["mean_input_tokens"], "output_tokens": u["mean_output_tokens"]}
    per_call = call_cost(p.model, mean, "sync")
    upper = call_cost(p.model, {"input_tokens": u["mean_input_tokens"],
                                "output_tokens": p.max_tokens}, "sync")
    out = {"calls": calls, "model": p.model, "effort": p.effort, "provider": p.provider_slug,
           "mode": mode, "unit_usage": u,
           "cost_usd_sync": round(calls * per_call, 4),
           "cost_usd_batch": round(calls * per_call * BATCH_DISCOUNT, 4),
           "cost_usd_upper_bound_sync": round(calls * upper, 4),
           "price_usd_per_mtok": [p.price_in_usd_per_mtok, p.price_out_usd_per_mtok],
           "price_source": p.price_source,
           "method": "calls x ledger mean tokens per call x list price; first attempts only "
                     "(retries not planned); upper bound = max_tokens output per call"}
    out["estimated_cost_usd"] = out["cost_usd_batch" if mode == "batch" else "cost_usd_sync"]
    return out
