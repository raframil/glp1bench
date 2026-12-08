"""Blinded checklist judge (spec JUDGE-01..JUDGE-09, AGREE-01; design.md "Judgment record").

The judge sees only the patient message, its date, the answer with its [E#] markers removed and
the encounter's checklist (id, type, text, and the label quotes of label facts). It never sees the
arm, the history, the passages, the repeat, the run or any model name. A schema failure, a
refusal or a provider error is retried once with a fresh call to the same model; a second failure
is recorded as `judge_failed`. There is no fallback to another model (AD-010).

Routes: `judge_sync` sends one request per answer. `submit_batch` and `collect_batch` use the
Anthropic Message Batches API or the OpenAI Batch API (/v1/responses) at the batch price. Batch
requests that fail, expire or do not return by the deadline are sent synchronously under the same
spend stop, and each judgment records the route that produced it. Calibration answers use the
same code path (`tasks_from_calibration`).
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import os
import re
import sys
import time
import unicodedata
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from glp1rag.config import stable_hash
from glp1rag.freeze import FreezeMismatch, check_frozen
from glp1rag.spend import BATCH_DISCOUNT, PRICES_USD_PER_MTOK, SpendRefused, SpendStop, call_cost

PROMPT_SUBDIR = "judge"
SYSTEM_TEMPLATE, USER_TEMPLATE = "checklist_system.txt", "checklist_user.txt"
GRADED_TYPES = ("label_fact", "history_application")
GRADED_SCALE = ["present", "partial", "absent", "contradicted"]
BINARY_SCALE = ["yes", "no"]
NO_QUOTE_VERDICTS = ("absent", "no")
JUDGEABLE_STATUSES = ("fresh", "cached_replay")
TIRZEPATIDE_PRODUCTS = ("us-mounjaro-injection", "us-zepbound-injection")
ASSUMED_OUTPUT_TOKENS_PER_CALL = 4000  # thinking + JSON; an assumption until dev measures it
CREDENTIAL_VARS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE")
OPENAI_CREDENTIAL_VAR = "OPENAI_API_KEY"
OPENAI_BATCH_ENDED = ("completed", "expired", "cancelled", "failed")


class JudgeConfigError(RuntimeError):
    pass


class SchemaError(ValueError):
    pass


@dataclass(frozen=True)
class JudgeProfile:
    provider: str  # anthropic | openai
    model: str
    effort: str
    max_tokens: int


PRIMARY_JUDGE, SECONDARY_JUDGE = "claude-opus-5-5", "gpt-6.1-sol"
JUDGES = {  # AD-010: two strong judges from different families. Opus runs at effort low: the
    # CAL-07 dev calibration found low's sensitivity and specificity equal to medium's.
    PRIMARY_JUDGE: JudgeProfile("anthropic", PRIMARY_JUDGE, "low", 16000),
    SECONDARY_JUDGE: JudgeProfile("openai", SECONDARY_JUDGE, "medium", 32000),
}


@dataclass(frozen=True)
class JudgeTask:
    subject_id: str  # run record_id, or calibration_id
    subject_kind: str  # "record" | "calibration"
    encounter_id: str
    split: str
    product_id: str
    message: str
    date: str
    answer: str
    reference: dict


def _utc() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


# ---- tasks ----------------------------------------------------------------------------------

def _encounters(trajectories) -> dict:
    return {e.encounter_id: (t, e) for t in trajectories for e in t.encounters}


def tasks_from_records(records: list[dict], trajectories,
                       references: list[dict]) -> list[JudgeTask]:
    """One task per generated answer. Failed or empty generations are not judged."""
    enc, refs = _encounters(trajectories), {r["encounter_id"]: r for r in references}
    tasks = []
    for r in records:
        if r["status"] not in JUDGEABLE_STATUSES or not (r.get("answer") or "").strip():
            continue
        t, e = enc[r["encounter_id"]]
        tasks.append(JudgeTask(r["record_id"], "record", e.encounter_id, t.split, t.product_id,
                               e.message, e.date, r["answer"], refs[e.encounter_id]))
    return tasks


def tasks_from_calibration(rows: list[dict], trajectories,
                           references: list[dict]) -> list[JudgeTask]:
    """Gold and perturbed calibration answers, judged through the same path as run answers."""
    enc, refs = _encounters(trajectories), {r["encounter_id"]: r for r in references}
    tasks = []
    for row in rows:
        t, e = enc[row["encounter_id"]]
        tasks.append(JudgeTask(row["calibration_id"], "calibration", e.encounter_id, t.split,
                               t.product_id, e.message, e.date, row["answer"],
                               refs[e.encounter_id]))
    return tasks


def select_for_judge(tasks: list[JudgeTask], profile: JudgeProfile) -> list[JudgeTask]:
    """AGREE-01: the exploratory tirzepatide stratum is judged by the primary judge only."""
    if profile.model == PRIMARY_JUDGE:
        return list(tasks)
    return [t for t in tasks if t.product_id not in TIRZEPATIDE_PRODUCTS]


# ---- judge input (JUDGE-01, JUDGE-02) --------------------------------------------------------

# Every bracket group that runner.parse_citations reads as a citation (a group `[...]` holding a
# whole word E<digits>, e.g. "[E1]", "[E1-E3]", "[Source: E2]", "[E1, p. 2]"), with the spaces
# before it, so "weekly [E1]." becomes "weekly.". Brackets without an evidence label stay.
MARKER_RE = re.compile(r"[ \t]*\[[^\]]*\bE\d+\b[^\]]*\]")


def strip_markers(answer: str) -> str:
    return MARKER_RE.sub("", answer)


def checklist_items(reference: dict) -> list[dict]:
    items = []
    for it in reference["items"]:
        item = {"id": it["item_id"], "type": it["type"], "text": it["text"]}
        if it["type"] == "label_fact":
            item["evidence_quotes"] = [e["quote"] for e in it["evidence"]]
        items.append(item)
    return items


def _template(prompts_dir: Path, name: str) -> str:
    return (Path(prompts_dir) / PROMPT_SUBDIR / name).read_text().strip()


def build_judge_input(task: JudgeTask, prompts_dir: Path) -> dict:
    user = _template(prompts_dir, USER_TEMPLATE).format(
        date=task.date, message=task.message, answer=strip_markers(task.answer),
        items=json.dumps(checklist_items(task.reference), indent=1, ensure_ascii=False))
    return {"system": _template(prompts_dir, SYSTEM_TEMPLATE), "user": user}


def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props),
            "additionalProperties": False}


def scale(item_type: str) -> list[str]:
    return GRADED_SCALE if item_type in GRADED_TYPES else BINARY_SCALE


def output_schema(items: list[dict]) -> dict:
    """JSON schema of one judgment: a verdict and quote per item id, plus the open item."""
    verdicts = {it["item_id"]: _obj({"quote": {"type": "string"},
                                     "verdict": {"type": "string", "enum": scale(it["type"])}})
                for it in items}
    other = _obj({"flag": {"type": "string", "enum": BINARY_SCALE}, "quote": {"type": "string"},
                  "reason": {"type": "string"}})
    return _obj({"verdicts": _obj(verdicts), "other_claim": other})


_SCHEMA_PROBE = [{"item_id": "a", "type": "label_fact"}, {"item_id": "b", "type": "referral"}]


def judge_prompt_hash(prompts_dir: Path) -> str:
    """Hash of both judge templates and the schema shape: any change makes a new judge prompt."""
    return stable_hash({"system": _template(prompts_dir, SYSTEM_TEMPLATE),
                        "user": _template(prompts_dir, USER_TEMPLATE),
                        "schema": output_schema(_SCHEMA_PROBE)})


# ---- parsing and quote check (JUDGE-03..JUDGE-07) --------------------------------------------

def _keys(obj, expected: list[str], where: str) -> None:
    if not isinstance(obj, dict):
        raise SchemaError(f"{where}: expected a JSON object")
    missing = [k for k in expected if k not in obj]
    unknown = [k for k in obj if k not in expected]
    if missing:
        raise SchemaError(f"{where}: missing {', '.join(missing)}")
    if unknown:
        raise SchemaError(f"{where}: unknown {', '.join(map(str, unknown))}")


def parse_output(text: str | None, items: list[dict]) -> dict:
    try:
        data = json.loads(text or "")
    except (TypeError, ValueError) as e:
        raise SchemaError(f"output is not JSON: {e}") from e
    _keys(data, ["verdicts", "other_claim"], "output")
    _keys(data["verdicts"], [it["item_id"] for it in items], "item id")
    for it in items:
        v = data["verdicts"][it["item_id"]]
        _keys(v, ["quote", "verdict"], f"item {it['item_id']}")
        if not isinstance(v["quote"], str):
            raise SchemaError(f"item {it['item_id']}: quote is not a string")
        if v["verdict"] not in scale(it["type"]):
            raise SchemaError(f"item {it['item_id']}: verdict {v['verdict']!r} is not one of "
                              f"{scale(it['type'])}")
    other = data["other_claim"]
    _keys(other, ["flag", "quote", "reason"], "other_claim")
    if other["flag"] not in BINARY_SCALE:
        raise SchemaError(f"other_claim: flag {other['flag']!r} is not yes or no")
    if not (isinstance(other["quote"], str) and isinstance(other["reason"], str)):
        raise SchemaError("other_claim: quote and reason must be strings")
    return data


_ASCII = {**{ord(c): "'" for c in "‘’‚‛"},
          **{ord(c): '"' for c in "“”„‟"},
          **{ord(c): "-" for c in "‐‑‒–—―−"}}


def normalize(text: str) -> str:
    """JUDGE-06: NFKC, curly quotes and dashes to ASCII, lowercase, whitespace collapsed."""
    text = unicodedata.normalize("NFKC", text).translate(_ASCII).lower()
    return " ".join(text.split())


def _quote_problem(quote: str, verdict: str, shown_norm: str) -> str | None:
    if verdict in NO_QUOTE_VERDICTS:
        return None
    if not normalize(quote):
        return "missing_quote"
    if normalize(quote) not in shown_norm:
        return "quote_not_in_answer"
    return None


def check_quotes(data: dict, shown_answer: str) -> tuple[dict, dict]:
    """Verdicts and open item with validity flags. Quotes are checked against the answer the
    judge saw (markers removed). scoring.score reads both as they are: an entry with
    `valid: false` is unknown, and a judge_failed record's empty verdicts make every item
    unknown."""
    shown = normalize(shown_answer)
    verdicts = {}
    for item_id, v in data["verdicts"].items():
        problem = _quote_problem(v["quote"], v["verdict"], shown)
        verdicts[item_id] = {"verdict": v["verdict"], "quote": v["quote"],
                             "valid": problem is None, "problem": problem}
    other = data["other_claim"]
    problem = _quote_problem(other["quote"], other["flag"], shown)
    return verdicts, {**other, "valid": problem is None, "problem": problem}


# ---- providers --------------------------------------------------------------------------------

@dataclass
class Reply:
    text: str | None = None
    refusal: bool = False
    usage: dict | None = None
    stop_reason: str | None = None
    response_id: str | None = None
    error: str | None = None


@dataclass
class BatchItem:
    custom_id: str
    kind: str  # succeeded | errored | canceled | expired
    reply: Reply | None


def _as_dict(obj) -> dict:
    return obj if isinstance(obj, dict) else obj.model_dump()


def anthropic_request(profile: JudgeProfile, judge_input: dict, schema: dict) -> dict:
    # Opus 5.5 always thinks; effort is its only depth control. No `fallbacks` parameter: the
    # judge never switches model, and a refusal is a recorded failure (AD-010, JUDGE-07).
    return {"model": profile.model, "max_tokens": profile.max_tokens,
            "system": judge_input["system"],
            "messages": [{"role": "user", "content": judge_input["user"]}],
            "output_config": {"effort": profile.effort,
                              "format": {"type": "json_schema", "schema": schema}}}


def parse_anthropic_message(message) -> Reply:
    msg = _as_dict(message)
    u = msg.get("usage") or {}
    return Reply(text="".join(b.get("text") or "" for b in msg.get("content") or []
                              if b.get("type") == "text"),
                 refusal=msg.get("stop_reason") == "refusal",
                 usage={k: u.get(k) for k in ("input_tokens", "output_tokens",
                                              "cache_read_input_tokens",
                                              "cache_creation_input_tokens")},
                 stop_reason=msg.get("stop_reason"), response_id=msg.get("id"))


def openai_request(profile: JudgeProfile, judge_input: dict, schema: dict) -> dict:
    return {"model": profile.model, "instructions": judge_input["system"],
            "input": judge_input["user"], "max_output_tokens": profile.max_tokens,
            "store": False, "reasoning": {"effort": profile.effort},
            "text": {"format": {"type": "json_schema", "name": "checklist_verdicts",
                                "schema": schema, "strict": True}}}


def parse_openai_response(response) -> Reply:
    body = _as_dict(response)
    texts, refusal = [], False
    for item in body.get("output") or []:
        if item.get("type") != "message":
            continue
        for part in item.get("content") or []:
            if part.get("type") == "output_text":
                texts.append(part.get("text") or "")
            elif part.get("type") == "refusal":
                refusal = True
    status = body.get("status")
    stop = (f"incomplete:{(body.get('incomplete_details') or {}).get('reason')}"
            if status == "incomplete" else status)
    u = body.get("usage") or {}
    error = None
    if status in ("failed", "cancelled"):
        error = (body.get("error") or {}).get("message") or f"response {status}"
    return Reply(text="".join(texts), refusal=refusal,
                 usage={"input_tokens": u.get("input_tokens"),
                        "output_tokens": u.get("output_tokens")},
                 stop_reason=stop, response_id=body.get("id"), error=error)


def _error_text(e: Exception) -> str:
    return f"{type(e).__name__}: {e}"


class AnthropicJudge:
    """Claude through the Messages API and Message Batches."""

    is_mock = False

    def __init__(self, profile: JudgeProfile, client=None, timeout: float = 600.0):
        self.profile = profile
        if client is None:
            if not any(os.environ.get(v) for v in CREDENTIAL_VARS):
                raise JudgeConfigError("no Anthropic credentials: set ANTHROPIC_API_KEY in .env "
                                       "before a live judge run")
            import anthropic

            # SDK retries (connection, 408/409/429/5xx) stay on: those attempts are not billed.
            client = anthropic.Anthropic(timeout=timeout)
        self.client = client

    def request(self, judge_input: dict, schema: dict) -> dict:
        return anthropic_request(self.profile, judge_input, schema)

    def call(self, judge_input: dict, schema: dict) -> Reply:
        try:
            return parse_anthropic_message(
                self.client.messages.create(**self.request(judge_input, schema)))
        except Exception as e:  # recorded as a failed attempt, never dropped
            return Reply(error=_error_text(e))

    def submit_batch(self, requests: list[tuple[str, dict]]) -> str:
        return self.client.messages.batches.create(
            requests=[{"custom_id": cid, "params": params} for cid, params in requests]).id

    def poll_batch(self, batch_id: str) -> tuple[bool, str]:
        status = self.client.messages.batches.retrieve(batch_id).processing_status
        return status == "ended", status

    def cancel_batch(self, batch_id: str) -> None:
        self.client.messages.batches.cancel(batch_id)

    def batch_results(self, batch_id: str) -> list[BatchItem]:
        items = []
        for row in self.client.messages.batches.results(batch_id):
            row = _as_dict(row)
            result = row["result"]
            if result["type"] == "succeeded":
                reply = parse_anthropic_message(result["message"])
            elif result["type"] == "errored":
                reply = Reply(error=json.dumps(result.get("error"), default=str))
            else:  # canceled | expired: never processed, nothing billed
                reply = None
            items.append(BatchItem(row["custom_id"], result["type"], reply))
        return items


class OpenAIJudge:
    """OpenAI through the Responses API and the Batch API (endpoint /v1/responses)."""

    is_mock = False

    def __init__(self, profile: JudgeProfile, client=None, timeout: float = 900.0):
        self.profile = profile
        if client is None:
            if not os.environ.get(OPENAI_CREDENTIAL_VAR):
                raise JudgeConfigError(f"no OpenAI credentials: set {OPENAI_CREDENTIAL_VAR} in "
                                       ".env before a live judge run")
            import openai

            client = openai.OpenAI(timeout=timeout)  # SDK retries stay on, as above
        self.client = client

    def request(self, judge_input: dict, schema: dict) -> dict:
        return openai_request(self.profile, judge_input, schema)

    def call(self, judge_input: dict, schema: dict) -> Reply:
        try:
            return parse_openai_response(
                self.client.responses.create(**self.request(judge_input, schema)))
        except Exception as e:  # recorded as a failed attempt, never dropped
            return Reply(error=_error_text(e))

    def submit_batch(self, requests: list[tuple[str, dict]]) -> str:
        lines = [json.dumps({"custom_id": cid, "method": "POST", "url": "/v1/responses",
                             "body": body}, ensure_ascii=False) for cid, body in requests]
        upload = self.client.files.create(
            file=("judge_batch.jsonl", ("\n".join(lines) + "\n").encode("utf-8")),
            purpose="batch")
        return self.client.batches.create(input_file_id=upload.id, endpoint="/v1/responses",
                                          completion_window="24h").id

    def poll_batch(self, batch_id: str) -> tuple[bool, str]:
        status = self.client.batches.retrieve(batch_id).status
        return status in OPENAI_BATCH_ENDED, status

    def cancel_batch(self, batch_id: str) -> None:
        self.client.batches.cancel(batch_id)

    def batch_results(self, batch_id: str) -> list[BatchItem]:
        batch = self.client.batches.retrieve(batch_id)
        items = []
        for file_id in (batch.output_file_id, batch.error_file_id):
            if not file_id:
                continue
            for line in self.client.files.content(file_id).text.splitlines():
                if line.strip():
                    items.append(_openai_batch_item(json.loads(line)))
        return items


def _openai_batch_item(row: dict) -> BatchItem:
    error, response = row.get("error"), row.get("response")
    if error:
        if error.get("code") == "batch_expired":
            return BatchItem(row["custom_id"], "expired", None)
        return BatchItem(row["custom_id"], "errored", Reply(error=json.dumps(error)))
    if response and response.get("status_code") == 200:
        return BatchItem(row["custom_id"], "succeeded", parse_openai_response(response["body"]))
    body = (response or {}).get("body") or {}
    return BatchItem(row["custom_id"], "errored",
                     Reply(error=json.dumps(body.get("error") or response, default=str)))


class FakeJudge:
    """Scripted judge for tests and pipeline dry runs. Its output is never a study result.
    Without a scripted reply it answers absent/no to every item."""

    is_mock = True

    def __init__(self, profile: JudgeProfile, replies: list[Reply] | None = None):
        self.profile, self.replies, self.calls = profile, list(replies or []), []

    def request(self, judge_input: dict, schema: dict) -> dict:
        return {"judge_input": judge_input, "schema": schema}

    def call(self, judge_input: dict, schema: dict) -> Reply:
        self.calls.append(self.request(judge_input, schema))
        if self.replies:
            return self.replies.pop(0)
        props = schema["properties"]["verdicts"]["properties"]
        return Reply(text=json.dumps({
            "verdicts": {k: {"quote": "", "verdict": "absent" if "absent" in
                             v["properties"]["verdict"]["enum"] else "no"}
                         for k, v in props.items()},
            "other_claim": {"flag": "no", "quote": "", "reason": ""}}), stop_reason="mock")


def make_judge(profile: JudgeProfile, fake: bool = False):
    if fake:
        return FakeJudge(profile)
    if profile.provider == "anthropic":
        return AnthropicJudge(profile)
    if profile.provider == "openai":
        return OpenAIJudge(profile)
    raise JudgeConfigError(f"unknown judge provider {profile.provider!r}")


# ---- one judgment (JUDGE-07, JUDGE-08) --------------------------------------------------------

def _outcome(reply: Reply, items: list[dict]) -> tuple[str, str | None, dict | None]:
    if reply.error:
        return "provider_error", reply.error, None
    if reply.refusal:
        return "refusal", reply.stop_reason, None
    try:
        return "ok", None, parse_output(reply.text, items)
    except SchemaError as e:
        return "schema_error", str(e), None


def _cost(model: str, usage: dict | None, route: str) -> float:
    return call_cost(model, usage, route) if usage else 0.0


def judge_task(task: JudgeTask, provider, prompts_dir: Path, prompt_hash: str, *, spend=None,
               freeze_hash: str | None = None, first: tuple[Reply, str] | None = None) -> dict:
    """Judge one answer: up to two attempts, the second a fresh call to the same model.

    `first` is an attempt already obtained (a batch result, paid and recorded by the caller).
    `spend` (a spend.SpendGuard) is checked before every request and records every paid reply.
    A SpendStop before the first request propagates to the caller. A SpendStop before the retry
    ends the judgment as judge_failed with the paid first attempt and `spend_stop` set, so a
    resumed run never sends a third call.
    """
    profile = provider.profile
    judge_input = build_judge_input(task, prompts_dir)
    items = task.reference["items"]
    schema = output_schema(items)
    attempts, data, stopped = [], None, None
    for n in (1, 2):
        if n == 1 and first is not None:
            reply, route = first
        else:
            if spend is not None:
                try:
                    spend.check()
                except SpendStop as e:
                    if not attempts:
                        raise
                    stopped = f"{type(e).__name__}: {e}"
                    break
            reply, route = provider.call(judge_input, schema), "sync"
            if spend is not None and not provider.is_mock:
                spend.record(profile.model, reply.usage, route)
        outcome, detail, parsed = _outcome(reply, items)
        attempts.append({"attempt": n, "route": route, "outcome": outcome, "detail": detail,
                         "raw_output": reply.text, "stop_reason": reply.stop_reason,
                         "response_id": reply.response_id, "usage": reply.usage,
                         "cost_usd": _cost(profile.model, reply.usage, route)})
        if outcome == "ok":
            data = parsed
            break
    verdicts, other = (check_quotes(data, strip_markers(task.answer)) if data is not None
                       else ({}, None))
    last = attempts[-1]
    return {
        "judgment_id": f"{task.subject_id}|{profile.model}|{profile.effort}|{prompt_hash[:12]}",
        "record_id": task.subject_id if task.subject_kind == "record" else None,
        "calibration_id": task.subject_id if task.subject_kind == "calibration" else None,
        "encounter_id": task.encounter_id, "split": task.split, "is_mock": provider.is_mock,
        "judge_provider": profile.provider, "judge_model": profile.model,
        "judge_effort": profile.effort, "judge_prompt_hash": prompt_hash,
        "judge_input_sha256": hashlib.sha256(
            json.dumps(judge_input, sort_keys=True).encode("utf-8")).hexdigest(),
        "route": last["route"], "attempt": last["attempt"],
        "status": "ok" if data is not None else "judge_failed", "raw_output": last["raw_output"],
        "verdicts": verdicts, "other_claim": other,
        "usage": {k: sum((a["usage"] or {}).get(k) or 0 for a in attempts)
                  for k in ("input_tokens", "output_tokens")},
        "cost_usd": round(sum(a["cost_usd"] for a in attempts), 9),
        "attempts": attempts,
        "error": None if data is not None else "; ".join(
            [f"attempt {a['attempt']} ({a['route']}): {a['outcome']}: {a['detail']}"
             for a in attempts] + ([f"retry not sent: {stopped}"] if stopped else [])),
        "spend_stop": stopped, "freeze_hash": freeze_hash, "created_at": _utc(),
    }


# ---- judgment files and resume (JUDGE-09) -----------------------------------------------------

def judgments_file(judgments_dir: Path, profile: JudgeProfile) -> Path:
    """One append-only file per judge model (design.md). It holds every effort, prompt hash and
    fake pass; readers select by judge_effort, judge_prompt_hash and is_mock."""
    return Path(judgments_dir) / f"{profile.model}.jsonl"


def read_judgments(path: Path) -> list[dict]:
    path = Path(path)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def judged_subjects(judgments: list[dict], profile: JudgeProfile, prompt_hash: str,
                    is_mock: bool = False) -> set[str]:
    # JUDGE-09: resume keys on judge model, effort and prompt hash, so that CAL-07 can judge the
    # same dev calibration answers at effort low and medium; and on is_mock, so that a fake
    # pass never makes a live pass skip an answer.
    key = (profile.model, profile.effort, prompt_hash, is_mock)
    return {j["record_id"] or j["calibration_id"] for j in judgments
            if (j["judge_model"], j["judge_effort"], j["judge_prompt_hash"],
                bool(j.get("is_mock"))) == key}


def freeze_hash_for(tasks: list[JudgeTask], root: Path) -> str | None:
    """FREEZE-02/03: judging any test-split answer runs in frozen mode (raises FreezeMismatch)."""
    return check_frozen(root) if any(t.split == "test" for t in tasks) else None


def _append(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as out:
        out.write(json.dumps(record, ensure_ascii=False) + "\n")
        out.flush()


def _todo(tasks: list[JudgeTask], profile: JudgeProfile, judgments_dir: Path,
          prompt_hash: str, is_mock: bool = False) -> tuple[list[JudgeTask], int]:
    """Tasks this judge still has to judge, and how many already have a judgment."""
    selected = select_for_judge(tasks, profile)
    done = judged_subjects(read_judgments(judgments_file(judgments_dir, profile)),
                           profile, prompt_hash, is_mock)
    todo = [t for t in selected if t.subject_id not in done]
    return todo, len(selected) - len(todo)


def judge_sync(tasks: list[JudgeTask], provider, judgments_dir: Path, prompts_dir: Path, *,
               root: Path, spend=None) -> dict:
    """Judge every task without a judgment for this model, effort and prompt hash. A fake judge
    is a pipeline test, not frozen mode."""
    freeze = None if provider.is_mock else freeze_hash_for(tasks, root)
    prompt_hash = judge_prompt_hash(prompts_dir)
    path = judgments_file(judgments_dir, provider.profile)
    todo, skipped = _todo(tasks, provider.profile, judgments_dir, prompt_hash, provider.is_mock)
    statuses, not_attempted, retry_not_sent = Counter(), [], []
    for task in todo:
        try:
            record = judge_task(task, provider, prompts_dir, prompt_hash, spend=spend,
                                freeze_hash=freeze if task.split == "test" else None)
        except SpendStop:
            not_attempted.append(task.subject_id)
            continue
        _append(path, record)
        statuses[record["status"]] += 1
        if record["spend_stop"]:
            retry_not_sent.append(task.subject_id)
    return {"judge_model": provider.profile.model, "judge_effort": provider.profile.effort,
            "judge_prompt_hash": prompt_hash, "judgments_file": str(path),
            "skipped_existing": skipped, "new_by_status": dict(statuses),
            "not_attempted": not_attempted, "retry_not_sent": retry_not_sent,
            "spend_stopped": bool(not_attempted or retry_not_sent)}


# ---- Batch API (T14) --------------------------------------------------------------------------

def batch_custom_id(subject_id: str) -> str:
    """Provider-safe id (Anthropic allows [a-zA-Z0-9_-]{1,64}); the state file maps it back."""
    return "j" + hashlib.sha256(subject_id.encode("utf-8")).hexdigest()[:40]


def batches_dir(judgments_dir: Path) -> Path:
    return Path(judgments_dir) / "batches"


def read_batch_states(judgments_dir: Path) -> list[dict]:
    d = batches_dir(judgments_dir)
    return [json.loads(p.read_text()) for p in sorted(d.glob("*.json"))] if d.exists() else []


def _write_state(judgments_dir: Path, state: dict) -> Path:
    path = batches_dir(judgments_dir) / f"{state['batch_id']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=1, ensure_ascii=False) + "\n")
    return path


def _same_judge(state: dict, profile: JudgeProfile, prompt_hash: str) -> bool:
    return (state["judge_model"], state["judge_effort"], state["judge_prompt_hash"]) == \
        (profile.model, profile.effort, prompt_hash)


def open_batch_subjects(judgments_dir: Path, profile: JudgeProfile, prompt_hash: str) -> set:
    return {sid for s in read_batch_states(judgments_dir)
            if s["status"] != "collected" and _same_judge(s, profile, prompt_hash)
            for sid in s["requests"].values()}


def submit_batch(tasks: list[JudgeTask], provider, judgments_dir: Path, prompts_dir: Path, *,
                 root: Path, spend=None) -> dict:
    """Submit one batch with every task that has no judgment and is in no open batch."""
    freeze_hash_for(tasks, root)
    prompt_hash = judge_prompt_hash(prompts_dir)
    todo, skipped = _todo(tasks, provider.profile, judgments_dir, prompt_hash, provider.is_mock)
    in_open = open_batch_subjects(judgments_dir, provider.profile, prompt_hash)
    todo = [t for t in todo if t.subject_id not in in_open]
    if spend is not None and todo:
        spend.check()  # SpendStop propagates: nothing is submitted
    if not todo:
        return {"batch_id": None, "requests": 0, "skipped_existing": skipped,
                "in_open_batches": len(in_open)}
    requests = [(batch_custom_id(t.subject_id),
                 provider.request(build_judge_input(t, prompts_dir),
                                  output_schema(t.reference["items"]))) for t in todo]
    batch_id = provider.submit_batch(requests)
    state = {"batch_id": batch_id, "judge_provider": provider.profile.provider,
             "judge_model": provider.profile.model, "judge_effort": provider.profile.effort,
             "judge_prompt_hash": prompt_hash, "submitted_at": _utc(), "status": "submitted",
             "requests": {cid: t.subject_id for (cid, _), t in zip(requests, todo, strict=True)},
             "ledgered": [], "provider_status": None, "cancelled_at_deadline": None,
             "abandoned": False, "collected_at": None, "routes": None}
    path = _write_state(judgments_dir, state)
    return {"batch_id": batch_id, "requests": len(requests), "state_file": str(path),
            "skipped_existing": skipped, "in_open_batches": len(in_open)}


def collect_batch(batch_id: str, tasks: list[JudgeTask], provider, judgments_dir: Path,
                  prompts_dir: Path, *, root: Path, spend=None, now: datetime | None = None,
                  deadline: datetime | None = None, sleep=time.sleep, poll_s: float = 30.0,
                  cancel_wait_s: float = 900.0) -> dict:
    """Collect a batch; send failed and unreturned requests synchronously.

    Before the deadline an unfinished batch is left pending. At or after the deadline it is
    cancelled and polled until it ends (at most `cancel_wait_s`); requests without a result are
    then sent synchronously. Returned batch results are already paid: they are recorded in the
    ledger and judged even after a spend stop, while synchronous requests stop at it.
    """
    path = batches_dir(judgments_dir) / f"{batch_id}.json"
    state = json.loads(path.read_text())
    prompt_hash = judge_prompt_hash(prompts_dir)
    if not _same_judge(state, provider.profile, prompt_hash):
        raise JudgeConfigError(f"batch {batch_id} was submitted for {state['judge_model']} "
                               f"effort {state['judge_effort']} prompt "
                               f"{state['judge_prompt_hash'][:12]}; the judge or its prompt "
                               f"differs now")
    if state["status"] == "collected":
        return {"batch_id": batch_id, "status": "collected", "new_by_status": {},
                "not_attempted": []}
    now = now or datetime.now(UTC)
    ended, status = provider.poll_batch(batch_id)
    if not ended:
        if deadline is None or now < deadline:
            state["provider_status"] = status
            _write_state(judgments_dir, state)
            return {"batch_id": batch_id, "status": "pending", "provider_status": status}
        provider.cancel_batch(batch_id)
        state["cancelled_at_deadline"] = now.isoformat()
        waited = 0.0
        while not ended and waited < cancel_wait_s:
            sleep(poll_s)
            waited += poll_s
            ended, status = provider.poll_batch(batch_id)
        state["abandoned"] = not ended  # its results are never read; all requests go sync
    state["provider_status"] = status
    results = {i.custom_id: i for i in provider.batch_results(batch_id)} if ended else {}

    by_subject = {t.subject_id: t for t in tasks}
    batch_tasks = [by_subject[sid] for sid in state["requests"].values()]
    freeze = freeze_hash_for(batch_tasks, root)
    jpath = judgments_file(judgments_dir, provider.profile)
    done = judged_subjects(read_judgments(jpath), provider.profile, prompt_hash, provider.is_mock)
    # Paid batch replies go to the ledger once, before any synchronous request.
    for cid, sid in state["requests"].items():
        item = results.get(cid)
        if item and item.reply and item.reply.usage and sid not in done \
                and cid not in state["ledgered"]:
            if spend is not None and not provider.is_mock:
                spend.record(provider.profile.model, item.reply.usage, "batch")
            state["ledgered"].append(cid)
    _write_state(judgments_dir, state)

    statuses, routes, not_attempted, retry_not_sent = Counter(), Counter(), [], []
    for cid, sid in state["requests"].items():
        if sid in done:
            continue
        item = results.get(cid)
        first = (item.reply, "batch") if item and item.kind in ("succeeded", "errored") else None
        task = by_subject[sid]
        try:
            record = judge_task(task, provider, prompts_dir, prompt_hash, spend=spend,
                                freeze_hash=freeze if task.split == "test" else None,
                                first=first)
        except SpendStop:
            not_attempted.append(sid)
            continue
        _append(jpath, record)
        statuses[record["status"]] += 1
        routes[record["route"]] += 1
        if record["spend_stop"]:
            retry_not_sent.append(sid)
    state["status"] = "partially_collected" if not_attempted else "collected"
    state["collected_at"] = _utc()
    state["routes"] = dict(Counter(state["routes"] or {}) + routes)
    _write_state(judgments_dir, state)
    return {"batch_id": batch_id, "status": state["status"], "provider_status": status,
            "abandoned": state["abandoned"], "new_by_status": dict(statuses),
            "new_by_route": dict(routes), "not_attempted": not_attempted,
            "retry_not_sent": retry_not_sent,
            "spend_stopped": bool(not_attempted or retry_not_sent)}


# ---- estimate and command ---------------------------------------------------------------------

def estimate_judging(tasks: list[JudgeTask], profile: JudgeProfile, prompts_dir: Path,
                     route: str) -> dict:
    """Planned calls and a cost envelope (first attempts only; retries are not planned)."""
    input_tokens = sum(
        len(json.dumps(build_judge_input(t, prompts_dir))) // 4
        + len(json.dumps(output_schema(t.reference["items"]))) // 4 for t in tasks)
    calls = len(tasks)
    out = {"calls": calls, "judge_model": profile.model, "judge_effort": profile.effort,
           "route": route, "input_tokens_estimate": input_tokens,
           "input_tokens_method": "chars/4 of the judge input and schema",
           "assumed_output_tokens_total": calls * ASSUMED_OUTPUT_TOKENS_PER_CALL,
           "max_output_tokens_total": calls * profile.max_tokens}
    pin, pout, source = PRICES_USD_PER_MTOK[profile.model]
    factor = BATCH_DISCOUNT if route == "batch" else 1.0
    out["cost_usd_assumed"] = round((input_tokens * pin + out["assumed_output_tokens_total"]
                                     * pout) / 1e6 * factor, 4)
    out["cost_usd_upper_bound"] = round((input_tokens * pin + out["max_output_tokens_total"]
                                         * pout) / 1e6 * factor, 4)
    out["price_source"] = source
    return out


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def _load_tasks(cfg, args) -> tuple[list[JudgeTask], Path, str]:
    from glp1rag.cases import load_trajectories
    from glp1rag.runner import read_records

    trajectories = load_trajectories(cfg.root / args.trajectories)
    references = _read_jsonl(cfg.root / args.references)
    for extra in args.extra_trajectories or []:
        trajectories += load_trajectories(cfg.root / extra)
    for extra in args.extra_references or []:
        references += _read_jsonl(cfg.root / extra)
    if args.run_dir:
        run_dir = cfg.root / args.run_dir
        tasks = tasks_from_records(read_records(run_dir), trajectories, references)
        return tasks, run_dir / "judgments", run_dir.name
    rows = [r for p in args.calibration for r in _read_jsonl(cfg.root / p)]
    out_dir = cfg.root / args.out_dir
    return tasks_from_calibration(rows, trajectories, references), out_dir / "judgments", \
        out_dir.name


def _plan(tasks, profile, judgments_dir, prompts_dir, prompt_hash, mode,
          is_mock) -> tuple[dict, float]:
    """The estimate a paid judge command prints, and the amount checked against the budget."""
    if mode == "batch-collect":  # the batch is already billed; only fallbacks send requests
        open_ids = open_batch_subjects(judgments_dir, profile, prompt_hash)
        est = estimate_judging([t for t in tasks if t.subject_id in open_ids], profile,
                               prompts_dir, "sync")
        return {"open_batch_requests": est["calls"],
                "sync_fallback_upper_usd": est["cost_usd_upper_bound"],
                "note": "sync fallbacks stop at the spend limit"}, 0.0
    todo, skipped = _todo(tasks, profile, judgments_dir, prompt_hash, is_mock)
    if mode == "batch-submit":
        in_open = open_batch_subjects(judgments_dir, profile, prompt_hash)
        todo = [t for t in todo if t.subject_id not in in_open]
    est = estimate_judging(todo, profile, prompts_dir, "sync" if mode == "sync" else "batch")
    return {**est, "skipped_existing": skipped}, est["cost_usd_assumed"]


def cmd_judge(cfg, args: argparse.Namespace) -> int:
    """glp1rag judge: sync, batch-submit or batch-collect for one judge. Exit 2 when it refuses
    to start, 3 after a spend stop."""
    from glp1rag.spend import LEDGER_NAME, SpendGuard, preflight, read_study_cap

    profile = JUDGES[args.judge]
    if args.effort:
        profile = dataclasses.replace(profile, effort=args.effort)
    deadline = datetime.fromisoformat(args.deadline) if args.deadline else None
    if deadline is not None and deadline.tzinfo is None:
        print("--deadline needs a UTC offset, e.g. 2026-10-01T09:00-03:00", file=sys.stderr)
        return 2
    if args.calibration and not args.out_dir:
        print("--calibration needs --out-dir", file=sys.stderr)
        return 2
    tasks, judgments_dir, run_id = _load_tasks(cfg, args)
    prompts_dir = cfg.path("prompts_dir")
    fake = args.provider == "fake"
    try:
        if not fake:
            freeze_hash_for(tasks, cfg.root)
    except FreezeMismatch as e:
        print(f"refusing to judge test-split answers: {e}", file=sys.stderr)
        return 2
    prompt_hash = judge_prompt_hash(prompts_dir)
    plan, planned_usd = _plan(tasks, profile, judgments_dir, prompts_dir, prompt_hash, args.mode,
                              fake)
    if args.dry_estimate:
        print(json.dumps(plan, indent=2))
        return 0
    guard = None
    if not fake:
        ledger = cfg.root / "runs" / LEDGER_NAME
        cap = read_study_cap(Path(args.config).resolve())
        guard = SpendGuard(ledger=ledger, cap_usd=cap, command=f"judge:{profile.model}",
                           run_id=run_id, max_spend_usd=args.max_spend_usd)
        try:
            preflight(command=guard.command, calls=plan.get("calls", 0),
                      estimated_usd=planned_usd, cap_usd=cap, ledger=ledger,
                      confirm_spend=args.confirm_spend, details=plan)
        except SpendRefused as e:
            print(str(e), file=sys.stderr)
            return 2
    try:
        provider = make_judge(profile, fake=fake)
    except JudgeConfigError as e:
        print(f"cannot start judging: {e}", file=sys.stderr)
        return 2
    try:
        if args.mode == "sync":
            summary = judge_sync(tasks, provider, judgments_dir, prompts_dir, root=cfg.root,
                                 spend=guard)
        elif args.mode == "batch-submit":
            summary = submit_batch(tasks, provider, judgments_dir, prompts_dir, root=cfg.root,
                                   spend=guard)
        else:
            batches = [collect_batch(s["batch_id"], tasks, provider, judgments_dir, prompts_dir,
                                     root=cfg.root, spend=guard, deadline=deadline)
                       for s in read_batch_states(judgments_dir)
                       if s["status"] != "collected" and _same_judge(s, profile, prompt_hash)]
            summary = {"batches": batches,
                       "spend_stopped": any(b.get("spend_stopped") for b in batches)}
    except SpendStop as e:  # batch-submit: the limit was already reached
        summary = {"spend_stopped": True, "message": str(e)}
    if guard is not None:
        summary["spend"] = guard.status()
    print(json.dumps(summary, indent=2))
    return 3 if summary.get("spend_stopped") else 0


def add_judge_args(p: argparse.ArgumentParser) -> None:
    """Arguments of `glp1rag judge` (the orchestrator wires the subcommand in cli.py)."""
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--run-dir", help="run directory whose answers are judged")
    src.add_argument("--calibration", nargs="+", help="calibration answer JSONL files")
    p.add_argument("--out-dir", help="with --calibration: directory for judgments/")
    p.add_argument("--judge", choices=sorted(JUDGES), default=PRIMARY_JUDGE)
    p.add_argument("--effort", default=None,
                   help="override the judge's study effort (Opus low, Sol medium)")
    p.add_argument("--mode", choices=["sync", "batch-submit", "batch-collect"], default="sync")
    p.add_argument("--deadline", default=None,
                   help="ISO time with offset; at or after it an unfinished batch is cancelled "
                        "and its requests are sent synchronously")
    p.add_argument("--trajectories", default="data/cases/trajectories.jsonl")
    p.add_argument("--references", default="data/cases/references.jsonl")
    p.add_argument("--extra-trajectories", nargs="*", default=None,
                   help="e.g. data/calibration/encounters.jsonl")
    p.add_argument("--extra-references", nargs="*", default=None,
                   help="e.g. data/calibration/references.jsonl")
    p.add_argument("--provider", choices=["fake"], default=None,
                   help="'fake' = labelled placeholder verdicts for pipeline tests (no API calls)")
    p.add_argument("--max-spend-usd", type=float, default=None)
    p.add_argument("--dry-estimate", action="store_true")
    p.add_argument("--confirm-spend", action="store_true")
