"""Run questions × arms × repeats and write one inspectable JSON record per generation.

Layout: <out_dir>/<run_id>/manifest.json and records.jsonl (appended and flushed per record).
Statuses: fresh (provider or mock answered), failed (error kept), cached_replay (answer copied
from a prior run's identical request; never a new generation). Resuming skips every triple that
already has a record, whatever its status, and refuses a changed configuration.
"""

from __future__ import annotations

import json
import re
import subprocess
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from glp1rag.config import Generator, Retrieval, canonical_json, stable_hash
from glp1rag.prompts import render, template_hashes
from glp1rag.questions import Question
from glp1rag.spend import PRICES_USD_PER_MTOK  # the table lives in spend.py; re-exported here

ASSUMED_OUTPUT_TOKENS_PER_CALL = 1500  # includes thinking; an assumption, not a measurement
MANIFEST_LOCKED_KEYS = ("generator_config_hash", "prompt_hashes", "corpus_hash", "settings_hash",
                        "is_mock")


class RunConfigMismatch(RuntimeError):
    pass


@dataclass
class RunDeps:
    retrieve_fn: Callable[[Question, str], dict]
    generator: object  # has .cfg (config.Generator) and .generate(messages) -> GenResult
    prompts_dir: Path
    corpus_hash: str | None
    settings: dict  # retrieval/embedding/reranker/chunking config recorded in the manifest


def _utc() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _git_state() -> dict:
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True,
                                check=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain"], capture_output=True,
                                    text=True, check=True).stdout.strip())
        return {"commit": commit, "dirty": dirty}
    except (OSError, subprocess.CalledProcessError):
        return {"commit": None, "dirty": None}


def read_records(run_dir: Path) -> list[dict]:
    path = Path(run_dir) / "records.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def parse_citations(answer: str | None, passages: list[dict] | None) -> list[dict]:
    """Unique [E#] labels in order of first appearance, resolved against supplied passages."""
    by_label = {p["label"]: p["chunk_id"] for p in passages or []}
    labels: list[str] = []
    for group in re.findall(r"\[([^\]]*)\]", answer or ""):
        for num in re.findall(r"\bE(\d+)\b", group):
            label = f"E{int(num)}"
            if label not in labels:
                labels.append(label)
    return [{"label": lab, "chunk_id": by_label.get(lab),
             "status": "resolved" if lab in by_label else "unresolved"} for lab in labels]


def cache_key(generator_config_hash: str, messages: dict) -> str:
    return stable_hash({"generator": generator_config_hash, "messages": messages})


class ResponseCache:
    """Exact-request cache built from prior runs' successful, non-mock generations."""

    def __init__(self, entries: dict[str, dict]):
        self.entries = entries

    @classmethod
    def from_run_dirs(cls, run_dirs: list[Path]) -> ResponseCache:
        entries: dict[str, dict] = {}
        for d in run_dirs:
            for r in read_records(d):
                if r["status"] == "fresh" and not r["error"]:
                    entries.setdefault(cache_key(r["generator_config_hash"], r["messages"]), r)
        return cls(entries)

    def lookup(self, key: str) -> dict | None:
        return self.entries.get(key)


def _manifest(run_id: str, deps: RunDeps, arms: list[str], repeats: int,
              questions: list[Question]) -> dict:
    gen_cfg = deps.generator.cfg
    return {
        "run_id": run_id, "created_at": _utc(), "git": _git_state(),
        "generator_config": asdict(gen_cfg), "generator_config_hash": stable_hash(gen_cfg),
        "is_mock": gen_cfg.provider == "mock",
        "prompt_hashes": template_hashes(deps.prompts_dir), "corpus_hash": deps.corpus_hash,
        "settings": deps.settings, "settings_hash": stable_hash(deps.settings),
        "arms": arms, "repeats": repeats,
        "question_ids": [q.question_id for q in questions],
        "questions_hash": stable_hash([asdict(q) for q in questions]),
    }


def _check_resume(existing: dict, new: dict) -> None:
    for key in MANIFEST_LOCKED_KEYS:
        if canonical_json(existing.get(key)) != canonical_json(new.get(key)):
            raise RunConfigMismatch(f"cannot resume run {new['run_id']}: {key} differs from the "
                                    f"existing run manifest; start a new run id")


def run(questions: list[Question], arms: list[str], repeats: int, deps: RunDeps, out_dir: Path,
        run_id: str | None = None, cache: ResponseCache | None = None) -> dict:
    run_id = run_id or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    run_dir = Path(out_dir) / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest = _manifest(run_id, deps, arms, repeats, questions)
    manifest_path = run_dir / "manifest.json"
    if manifest_path.exists():
        previous = json.loads(manifest_path.read_text())
        _check_resume(previous, manifest)
        manifest["created_at"] = previous["created_at"]
        manifest["resumed_at"] = previous.get("resumed_at", []) + [_utc()]
    manifest_path.write_text(json.dumps(manifest, indent=2))

    # Any existing record (fresh, failed or cached_replay) completes its triple; regenerating
    # requires a new run id, so a run never holds two records for one triple.
    done = {(r["question_id"], r["arm"], r["repeat_id"]) for r in read_records(run_dir)}
    gen_hash = manifest["generator_config_hash"]
    new_statuses: Counter = Counter()
    with (run_dir / "records.jsonl").open("a") as out:
        for repeat in range(1, repeats + 1):
            for q in questions:
                for arm in arms:
                    if (q.question_id, arm, repeat) in done:
                        continue
                    record = _one(q, arm, repeat, run_id, manifest, deps, gen_hash, cache)
                    new_statuses[record["status"]] += 1
                    out.write(json.dumps(record, ensure_ascii=False) + "\n")
                    out.flush()
    all_records = read_records(run_dir)
    return {"run_id": run_id, "run_dir": str(run_dir), "new_records": sum(new_statuses.values()),
            "by_status": dict(Counter(r["status"] for r in all_records)),
            "fresh_generations": sum(1 for r in all_records
                                     if r["status"] == "fresh" and not r["is_mock"]),
            "new_by_status": dict(new_statuses)}


def _one(q: Question, arm: str, repeat: int, run_id: str, manifest: dict, deps: RunDeps,
         gen_hash: str, cache: ResponseCache | None) -> dict:
    started = _utc()
    t0 = time.perf_counter()
    record = {
        "run_id": run_id, "record_id": f"{run_id}:{q.question_id}:{arm}:r{repeat}",
        "question_id": q.question_id, "intent_group_id": q.intent_group_id,
        "audience": q.audience, "arm": arm, "repeat_id": repeat, "status": None,
        "is_mock": manifest["is_mock"], "replay_of": None,
        "generator_config": manifest["generator_config"], "generator_config_hash": gen_hash,
        "prompt_hashes": manifest["prompt_hashes"], "corpus_hash": manifest["corpus_hash"],
        "retrieval": None, "messages": None, "request": None, "answer": None,
        "answer_empty": None, "citations": [], "stop_reason": None, "stop_details": None,
        "timings_ms": {"retrieval": None, "generation": None, "total": None}, "usage": None,
        "provider_response_id": None, "provider_request_id": None, "response_model": None,
        "error": None, "started_at": started, "finished_at": None,
    }
    passages = None
    try:
        if arm in ("B", "C"):
            record["retrieval"] = deps.retrieve_fn(q, arm)
            # Policy time only; C's eligibility-audit queries are timed separately in the trace.
            record["timings_ms"]["retrieval"] = record["retrieval"]["timing_ms"]
            passages = record["retrieval"]["selected"]
        record["messages"] = render(q, arm, passages, deps.prompts_dir)
    except Exception as e:  # e.g. database unavailable: keep the failure in the run
        record.update(status="failed", error={"stage": "retrieval_or_prompt",
                                              "type": type(e).__name__, "message": str(e)})
        return _finish(record, t0)

    hit = cache.lookup(cache_key(gen_hash, record["messages"])) if cache else None
    if hit:
        record.update(status="cached_replay", replay_of=hit["record_id"], answer=hit["answer"],
                      stop_reason=hit["stop_reason"], response_model=hit["response_model"])
    else:
        res = deps.generator.generate(record["messages"])
        record.update(request=res.request, stop_reason=res.stop_reason,
                      stop_details=res.stop_details, usage=res.usage,
                      provider_response_id=res.response_id,
                      provider_request_id=res.request_id, response_model=res.response_model)
        record["timings_ms"]["generation"] = res.latency_ms
        if res.error:
            record.update(status="failed", error={"stage": "generation",
                                                  "type": res.error_type, "message": res.error})
        else:
            record.update(status="fresh", answer=res.text)
    if record["answer"] is not None:
        record["answer_empty"] = not record["answer"].strip()
        record["citations"] = parse_citations(record["answer"], passages)
    return _finish(record, t0)


def _finish(record: dict, t0: float) -> dict:
    record["timings_ms"]["total"] = round((time.perf_counter() - t0) * 1000, 1)
    record["finished_at"] = _utc()
    return record


def estimate(questions: list[Question], arms: list[str], repeats: int, gen_cfg: Generator,
             rcfg: Retrieval, prompts_dir: Path) -> dict:
    """Planned call count and a rough token/cost envelope. Sends nothing."""
    calls_by_arm = {arm: len(questions) * repeats for arm in arms}
    calls = sum(calls_by_arm.values())
    base = sum(len(json.dumps(render(q, "A", None, prompts_dir))) // 4 for q in questions)
    per_rag_overhead = rcfg.context_token_budget + 60 * rcfg.final_k  # passages + headers
    input_tokens = sum((base + (per_rag_overhead * len(questions) if arm != "A" else 0)) * repeats
                       for arm in arms)
    out: dict = {
        "calls": calls, "calls_by_arm": calls_by_arm, "provider": gen_cfg.provider,
        "model": gen_cfg.model, "effort": gen_cfg.effort,
        "input_tokens_estimate": input_tokens,
        "input_tokens_method": "chars/4 of rendered prompts + full retrieval budget for B/C",
        "max_output_tokens_total": calls * gen_cfg.max_tokens,
        "assumed_output_tokens_total": calls * ASSUMED_OUTPUT_TOKENS_PER_CALL,
        "assumption": f"{ASSUMED_OUTPUT_TOKENS_PER_CALL} output tokens per call (incl. thinking)",
    }
    price = PRICES_USD_PER_MTOK.get(gen_cfg.model)
    if price:
        pin, pout, source = price
        # 4 decimals: at Luna prices small runs cost fractions of a cent.
        out["cost_usd_assumed"] = round((input_tokens * pin + out["assumed_output_tokens_total"]
                                         * pout) / 1e6, 4)
        out["cost_usd_upper_bound"] = round((input_tokens * pin + out["max_output_tokens_total"]
                                             * pout) / 1e6, 4)
        out["price_source"] = f"{source}; verify before spending"
    return out
