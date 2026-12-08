"""2×2 runner: encounters × arms (L00, L10, L01, L11) × repeats, one JSON record per triple.

Layout: runs/<exploratory|frozen>/<run_id>/ with manifest.json, records.jsonl (appended and
flushed per record), retrieval.jsonl (one arm-B retrieval per encounter on the message text,
shared by L10, L11 and every repeat, also across resumed sessions) and summary.json.
Live test-split runs need a passing freeze check and write under runs/frozen/; dev and mock
runs write under runs/exploratory/. Statuses: fresh, failed, cached_replay (as in runner.py).
Resuming skips every triple that already has a record; a retry of failed records uses a new
run id and links each new record to the failed one (retry_of).
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import sys
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from glp1rag.cases import load_trajectories
from glp1rag.config import Generator, PilotConfig, Retrieval, canonical_json, stable_hash
from glp1rag.freeze import FreezeMismatch, check_frozen
from glp1rag.prompts import ARMS_2X2, RETRIEVAL_ARMS, render_encounter, template_hashes
from glp1rag.questions import Question
from glp1rag.runner import (
    ASSUMED_OUTPUT_TOKENS_PER_CALL,
    ResponseCache,
    RunConfigMismatch,
    _git_state,
    cache_key,
    parse_citations,
    read_records,
)
from glp1rag.spend import (
    LEDGER_NAME,
    PRICES_USD_PER_MTOK,
    SpendGuard,
    SpendRefused,
    SpendStop,
    call_cost,
    preflight,
    read_study_cap,
)

COMMAND = "run-2x2"
EXIT_SPEND_STOP = 3
LOCKED_KEYS = ("generator_config_hash", "prompt_hashes", "corpus_hash", "settings_hash",
               "is_mock", "cases_hash", "split", "freeze_hash")


@dataclass
class LongDeps:
    retrieve_fn: Callable[[Question, str], dict]  # retrieval.retrieve bound to the index
    generator: object  # has .cfg (config.Generator) and .generate(messages) -> GenResult
    prompts_dir: Path
    corpus_hash: str | None
    settings: dict  # retrieval/embedding/reranker/chunking config recorded in the manifest
    root: Path  # repository root, for the freeze check
    guard: SpendGuard | None = None  # required for live (non-mock) runs


def _utc() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def retrieval_question(encounter) -> Question:
    """Minimal adapter for retrieval.retrieve: arm B reads only the text (the message) and
    product_context (None), so the query equals the message."""
    return Question(question_id=encounter.encounter_id, intent_group_id=encounter.encounter_id,
                    text=encounter.message, input_language="en", output_language="en",
                    target_jurisdiction="US", audience="patient",
                    origin=encounter.message_origin, category="encounter", product_context=None,
                    split="n/a")


def read_traces(path: Path) -> dict[str, dict]:
    """encounter_id -> stored arm-B retrieval trace from a run directory's retrieval.jsonl."""
    if not path.exists():
        return {}
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    return {r["encounter_id"]: r["trace"] for r in rows}


class SharedRetrieval:
    """One arm-B retrieval per encounter, stored in retrieval.jsonl and reused thereafter."""

    def __init__(self, path: Path, retrieve_fn, seed_from: Path | None = None):
        self.path, self.retrieve_fn = path, retrieve_fn
        self.traces: dict[str, dict] = read_traces(path)
        self.failures: dict[str, Exception] = {}
        for eid, trace in (read_traces(seed_from) if seed_from else {}).items():
            if eid not in self.traces:  # a retry reuses the failed run's passages
                self._store(eid, trace)

    def _store(self, encounter_id: str, trace: dict) -> None:
        self.traces[encounter_id] = trace
        with self.path.open("a") as f:
            f.write(json.dumps({"encounter_id": encounter_id, "trace": trace},
                               ensure_ascii=False) + "\n")

    def get(self, encounter) -> dict:
        eid = encounter.encounter_id
        if eid in self.failures:  # retrieval failed earlier in this session: no second call
            raise self.failures[eid]
        if eid not in self.traces:
            try:
                trace = self.retrieve_fn(retrieval_question(encounter), "B")
            except Exception as e:
                self.failures[eid] = e
                raise
            self._store(eid, json.loads(json.dumps(trace, ensure_ascii=False)))
        return self.traces[eid]


def plan(trajectories, arms, repeats: int) -> list[tuple]:
    """(trajectory, encounter, arm, repeat_id, retry_of) in repeat, encounter, arm order."""
    return [(t, e, arm, rep, None) for rep in range(1, repeats + 1) for t in trajectories
            for e in t.encounters for arm in arms]


def retry_plan(trajectories, source_records: list[dict]) -> list[tuple]:
    by_eid = {e.encounter_id: (t, e) for t in trajectories for e in t.encounters}
    return [(*by_eid[r["encounter_id"]], r["arm"], r["repeat_id"], r["record_id"])
            for r in source_records if r["status"] == "failed"]


def run_mode(split: str, is_mock: bool) -> str:
    """Live test-split runs are frozen-mode runs; dev and mock runs are exploratory."""
    return "frozen" if split == "test" and not is_mock else "exploratory"


def _done(run_dir: Path) -> set[tuple]:
    """Triples that already have a record of any status (fresh, failed, cached_replay)."""
    return {(r["encounter_id"], r["arm"], r["repeat_id"]) for r in read_records(run_dir)}


def pending(todo: list[tuple], run_dir: Path, gen_hash: str, prompts_dir: Path,
            cache: ResponseCache | None = None, trace_files: list[Path] = ()) -> list[tuple]:
    """The triples of a plan that will send a request: no record in run_dir yet and no known
    cached replay. An L10/L11 triple whose retrieval is not stored yet counts as sent, because
    its exact messages are unknown until retrieval runs."""
    traces: dict[str, dict] = {}
    for f in trace_files:
        for eid, trace in read_traces(Path(f)).items():
            traces.setdefault(eid, trace)
    done, out = _done(run_dir), []
    for x in todo:
        traj, enc, arm, repeat, _ = x
        if (enc.encounter_id, arm, repeat) in done:
            continue
        if cache and (arm not in RETRIEVAL_ARMS or enc.encounter_id in traces):
            passages = traces[enc.encounter_id]["selected"] if arm in RETRIEVAL_ARMS else None
            messages = render_encounter(traj, enc, arm, passages, prompts_dir)
            if cache.lookup(cache_key(gen_hash, messages)):
                continue
        out.append(x)
    return out


def _cases_ref(cases_path: Path, root: Path) -> str:
    try:
        return Path(cases_path).resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return Path(cases_path).name


def _manifest(run_id: str, deps: LongDeps, split: str, arms, repeats: int, trajectories,
              cases_path: Path, freeze_hash: str | None, mode: str) -> dict:
    gen_cfg = deps.generator.cfg
    return {
        "run_id": run_id, "created_at": _utc(), "git": _git_state(), "mode": mode,
        "split": split, "arms": list(arms), "repeats": repeats,
        "generator_config": asdict(gen_cfg), "generator_config_hash": stable_hash(gen_cfg),
        "is_mock": gen_cfg.provider == "mock",
        "prompt_hashes": template_hashes(deps.prompts_dir), "corpus_hash": deps.corpus_hash,
        "settings": deps.settings, "settings_hash": stable_hash(deps.settings),
        "cases_file": _cases_ref(cases_path, deps.root),
        "cases_hash": hashlib.sha256(Path(cases_path).read_bytes()).hexdigest(),
        "freeze_hash": freeze_hash,
        "encounter_ids": [e.encounter_id for t in trajectories for e in t.encounters],
        "retry_of_run": None,
    }


def _check_locked(existing: dict, new: dict, what: str) -> None:
    for key in LOCKED_KEYS:
        if canonical_json(existing.get(key)) != canonical_json(new.get(key)):
            raise RunConfigMismatch(f"cannot {what} run {existing['run_id']}: {key} differs "
                                    f"from its manifest; start a new run id")


def run_2x2(cases_path: Path, split: str, repeats: int, deps: LongDeps, runs_root: Path,
            run_id: str, arms=ARMS_2X2, cache: ResponseCache | None = None,
            retry_of_run: Path | None = None) -> dict:
    if split not in ("dev", "test"):
        raise ValueError(f"split must be 'dev' or 'test', not {split!r}")
    trajectories = [t for t in load_trajectories(cases_path) if t.split == split]
    if not trajectories:
        raise ValueError(f"no {split} trajectories in {cases_path}")
    is_mock = deps.generator.cfg.provider == "mock"
    if not is_mock and deps.guard is None:
        raise ValueError("a live run needs a SpendGuard (EXEC-07)")
    mode = run_mode(split, is_mock)
    freeze_hash = check_frozen(deps.root) if mode == "frozen" else None  # FreezeMismatch
    run_dir = Path(runs_root) / mode / run_id
    manifest = _manifest(run_id, deps, split, arms, repeats, trajectories, cases_path,
                         freeze_hash, mode)

    source_dir = Path(retry_of_run) if retry_of_run else None
    if source_dir:
        if source_dir.resolve() == run_dir.resolve():
            raise ValueError("a retry of failed records needs a new run id")
        source_manifest = json.loads((source_dir / "manifest.json").read_text())
        _check_locked(source_manifest, manifest, "retry the failed records of")
        manifest["retry_of_run"] = source_manifest["run_id"]
        todo = retry_plan(trajectories, read_records(source_dir))
    else:
        todo = plan(trajectories, arms, repeats)

    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    if manifest_path.exists():
        previous = json.loads(manifest_path.read_text())
        _check_locked(previous, manifest, "resume")
        manifest["created_at"] = previous["created_at"]
        manifest["resumed_at"] = previous.get("resumed_at", []) + [_utc()]
    manifest_path.write_text(json.dumps(manifest, indent=2))

    shared = SharedRetrieval(run_dir / "retrieval.jsonl", deps.retrieve_fn,
                             seed_from=source_dir / "retrieval.jsonl" if source_dir else None)
    # Any existing record (fresh, failed or cached_replay) completes its triple.
    done = _done(run_dir)
    todo = [x for x in todo if (x[1].encounter_id, x[2], x[3]) not in done]
    new_statuses: Counter = Counter()
    not_attempted: list[dict] = []
    stop = None
    with (run_dir / "records.jsonl").open("a") as out:
        for i, (traj, enc, arm, repeat, retry_of) in enumerate(todo):
            try:
                record = _one(traj, enc, arm, repeat, retry_of, run_id, manifest, deps, shared,
                              cache)
            except SpendStop as e:
                stop = str(e)
                not_attempted = [{"encounter_id": x[1].encounter_id, "arm": x[2],
                                  "repeat_id": x[3]} for x in todo[i:]]
                break
            new_statuses[record["status"]] += 1
            out.write(json.dumps(record, ensure_ascii=False) + "\n")
            out.flush()
    all_records = read_records(run_dir)
    summary = {
        "run_id": run_id, "run_dir": str(run_dir), "mode": mode, "split": split,
        "new_records": sum(new_statuses.values()), "new_by_status": dict(new_statuses),
        "by_status": dict(Counter(r["status"] for r in all_records)),
        "fresh_generations": sum(1 for r in all_records
                                 if r["status"] == "fresh" and not r["is_mock"]),
        "not_attempted": not_attempted,
        "not_attempted_by_arm": dict(Counter(t["arm"] for t in not_attempted)),
        "spend_stop": stop, "spend": deps.guard.status() if deps.guard else None,
        "exit_status": EXIT_SPEND_STOP if stop else 0,
    }
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2))
    return summary


def _one(traj, enc, arm: str, repeat: int, retry_of: str | None, run_id: str, manifest: dict,
         deps: LongDeps, shared: SharedRetrieval, cache: ResponseCache | None) -> dict:
    started = _utc()
    t0 = time.perf_counter()
    record = {
        "run_id": run_id, "record_id": f"{run_id}:{enc.encounter_id}:{arm}:r{repeat}",
        "encounter_id": enc.encounter_id, "trajectory_id": traj.trajectory_id,
        "split": traj.split, "product_id": traj.product_id, "arm": arm, "repeat_id": repeat,
        "status": None, "retry_of": retry_of, "is_mock": manifest["is_mock"], "replay_of": None,
        "generator_config": manifest["generator_config"],
        "generator_config_hash": manifest["generator_config_hash"],
        "prompt_hashes": manifest["prompt_hashes"], "corpus_hash": manifest["corpus_hash"],
        "cases_hash": manifest["cases_hash"], "freeze_hash": manifest["freeze_hash"],
        "retrieval": None, "retrieval_empty": None, "messages": None, "request": None,
        "answer": None, "answer_empty": None, "citations": [], "stop_reason": None,
        "stop_details": None, "usage": None, "cost_usd": None,
        "timings_ms": {"retrieval": None, "generation": None, "total": None},
        "provider_response_id": None, "provider_request_id": None, "response_model": None,
        "error": None, "started_at": started, "finished_at": None,
    }
    passages = None
    try:
        if arm in RETRIEVAL_ARMS:
            trace = shared.get(enc)
            record.update(retrieval=trace, retrieval_empty=trace["retrieval_empty"])
            record["timings_ms"]["retrieval"] = trace["timing_ms"]
            passages = trace["selected"]
        record["messages"] = render_encounter(traj, enc, arm, passages, deps.prompts_dir)
    except Exception as e:  # e.g. database unavailable: keep the failure in the run
        record.update(status="failed", error={"stage": "retrieval_or_prompt",
                                              "type": type(e).__name__, "message": str(e)})
        return _finish(record, t0)

    gen_hash = manifest["generator_config_hash"]
    hit = cache.lookup(cache_key(gen_hash, record["messages"])) if cache else None
    if hit:
        record.update(status="cached_replay", replay_of=hit["record_id"], answer=hit["answer"],
                      stop_reason=hit["stop_reason"], response_model=hit["response_model"],
                      cost_usd=0.0)
    else:
        if deps.guard:
            deps.guard.check()  # raises SpendStop before the request is sent
        res = deps.generator.generate(record["messages"])
        if deps.guard:
            entry = deps.guard.record(deps.generator.cfg.model, res.usage)
            record["cost_usd"] = entry["cost_usd"] if entry else None
        record.update(request=res.request, stop_reason=res.stop_reason,
                      stop_details=res.stop_details, usage=res.usage,
                      provider_response_id=res.response_id,
                      provider_request_id=res.request_id, response_model=res.response_model)
        record["timings_ms"]["generation"] = res.latency_ms
        if res.error:
            record.update(status="failed", error={"stage": "generation",
                                                  "type": res.error_type, "message": res.error})
        elif not (res.text or "").strip():
            record.update(status="failed", answer=res.text, answer_empty=True,
                          error={"stage": "generation", "type": "empty_answer",
                                 "message": "the provider returned no answer text"})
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


def estimate_2x2(todo: list[tuple], gen_cfg: Generator, rcfg: Retrieval,
                 prompts_dir: Path) -> dict:
    """Planned calls and a rough token/cost envelope for a plan. Sends nothing."""
    calls = len(todo)
    per_rag_overhead = rcfg.context_token_budget + 60 * rcfg.final_k  # passages + headers
    input_tokens = 0
    for traj, enc, arm, _, _ in todo:
        rag = arm in RETRIEVAL_ARMS
        rendered = render_encounter(traj, enc, arm, [] if rag else None, prompts_dir)
        input_tokens += len(json.dumps(rendered)) // 4 + (per_rag_overhead if rag else 0)
    out = {"calls": calls, "calls_by_arm": dict(Counter(x[2] for x in todo)),
           "provider": gen_cfg.provider, "model": gen_cfg.model, "effort": gen_cfg.effort,
           "input_tokens_estimate": input_tokens,
           "input_tokens_method": "chars/4 of rendered prompts + full retrieval budget for "
                                  "L10/L11",
           "max_output_tokens_total": calls * gen_cfg.max_tokens,
           "assumed_output_tokens_total": calls * ASSUMED_OUTPUT_TOKENS_PER_CALL,
           "assumption": f"{ASSUMED_OUTPUT_TOKENS_PER_CALL} output tokens per call "
                         f"(incl. reasoning)",
           "cost_usd_assumed": None, "cost_usd_upper_bound": None}
    if gen_cfg.model in PRICES_USD_PER_MTOK:
        out["cost_usd_assumed"] = round(call_cost(gen_cfg.model, {
            "input_tokens": input_tokens,
            "output_tokens": out["assumed_output_tokens_total"]}), 4)
        out["cost_usd_upper_bound"] = round(call_cost(gen_cfg.model, {
            "input_tokens": input_tokens, "output_tokens": out["max_output_tokens_total"]}), 4)
        out["price_source"] = f"{PRICES_USD_PER_MTOK[gen_cfg.model][2]}; verify before spending"
    return out


def add_run_2x2_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--cases", default="data/cases/trajectories.jsonl")
    p.add_argument("--split", choices=["dev", "test"], required=True)
    p.add_argument("--generator", default=None,
                   help="generator profile from config/pilot.toml (default: generator.active)")
    p.add_argument("--provider", choices=["mock"], default=None,
                   help="'mock' = labelled placeholder answers for pipeline tests (no API calls)")
    p.add_argument("--repeats", type=int, default=2)
    p.add_argument("--run-id", default=None, help="reuse to resume an existing run")
    p.add_argument("--retry-failed", default=None, metavar="RUN_DIR",
                   help="retry the failed records of RUN_DIR under a new --run-id")
    p.add_argument("--replay-from", nargs="*", default=None,
                   help="prior run directories whose identical requests are replayed")
    p.add_argument("--dry-estimate", action="store_true", help="print call/cost estimate only")
    p.add_argument("--confirm-spend", action="store_true", help="required for paid live runs")
    p.add_argument("--max-spend-usd", type=float, default=None,
                   help="stop when the spend ledger total reaches this amount (or the cap)")


def cmd_run_2x2(cfg: PilotConfig, args: argparse.Namespace) -> int:
    from glp1rag.config import ConfigError, with_generator
    from glp1rag.generate import GeneratorConfigError, MockGenerator, make_generator

    if args.generator:
        try:
            cfg = with_generator(cfg, args.generator)
        except ConfigError as e:
            print(f"{e}", file=sys.stderr)
            return 2
    mock = args.provider == "mock"
    gen_cfg = dataclasses.replace(cfg.generator, provider="mock") if mock else cfg.generator
    cases_path = cfg.root / args.cases
    trajectories = [t for t in load_trajectories(cases_path) if t.split == args.split]
    retry_dir = Path(args.retry_failed) if args.retry_failed else None
    todo = (retry_plan(trajectories, read_records(retry_dir)) if retry_dir
            else plan(trajectories, ARMS_2X2, args.repeats))
    run_id = args.run_id or ("mock-" if mock else f"{cfg.generator_active}-") + \
        f"2x2-{args.split}-" + datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    run_dir = cfg.root / "runs" / run_mode(args.split, mock) / run_id
    cache = ResponseCache.from_run_dirs([Path(d) for d in args.replay_from]) \
        if args.replay_from else None
    # Estimate only what will be sent: resumed triples and known cached replays cost nothing.
    to_send = pending(todo, run_dir, stable_hash(gen_cfg), cfg.path("prompts_dir"), cache,
                      [run_dir / "retrieval.jsonl"]
                      + ([retry_dir / "retrieval.jsonl"] if retry_dir else []))
    est = estimate_2x2(to_send, gen_cfg, cfg.retrieval, cfg.path("prompts_dir"))
    est.update(generator_profile=cfg.generator_active, triples_in_plan=len(todo),
               triples_skipped=len(todo) - len(to_send))
    if args.dry_estimate:
        print(json.dumps(est, indent=2))
        return 0
    guard = None
    if mock:
        generator = MockGenerator()
    else:
        ledger = cfg.root / "runs" / LEDGER_NAME
        cap = read_study_cap(Path(args.config))
        if est["cost_usd_assumed"] is None:
            print(f"no price recorded for {gen_cfg.model}; cannot check the budget",
                  file=sys.stderr)
            return 2
        try:  # prints the plan before any request, on every path
            preflight(command=COMMAND, calls=est["calls"], estimated_usd=est["cost_usd_assumed"],
                      cap_usd=cap, ledger=ledger, confirm_spend=args.confirm_spend, details=est)
        except SpendRefused as e:
            print(f"{e}", file=sys.stderr)
            return 2
        try:
            generator = make_generator(gen_cfg)
        except GeneratorConfigError as e:
            print(f"cannot start live run: {e}", file=sys.stderr)
            return 2
        guard = SpendGuard(ledger=ledger, cap_usd=cap, command=COMMAND, run_id=run_id,
                           max_spend_usd=args.max_spend_usd)
    from glp1rag.cli import retrieval_deps
    from glp1rag.retrieval import retrieve

    index_manifest = json.loads(cfg.path("index_manifest").read_text())
    searcher, scorer, table, count_tokens = retrieval_deps(cfg)

    def retrieve_fn(question, arm):
        return retrieve(question, arm, searcher, scorer, cfg.retrieval, table, count_tokens)

    settings = {"retrieval": dataclasses.asdict(cfg.retrieval),
                "embedding": dataclasses.asdict(cfg.embedding),
                "reranker": dataclasses.asdict(cfg.reranker),
                "chunking": dataclasses.asdict(cfg.chunking),
                "index_manifest": index_manifest, "jurisdiction": cfg.study.jurisdiction,
                "generator_profile": cfg.generator_active}
    deps = LongDeps(retrieve_fn=retrieve_fn, generator=generator,
                    prompts_dir=cfg.path("prompts_dir"), corpus_hash=index_manifest["corpus_hash"],
                    settings=settings, root=cfg.root, guard=guard)
    try:
        summary = run_2x2(cases_path, args.split, args.repeats, deps, cfg.root / "runs", run_id,
                          cache=cache, retry_of_run=retry_dir)
    except (FreezeMismatch, RunConfigMismatch, ValueError) as e:
        print(f"run refused: {e}", file=sys.stderr)
        return 2
    print(json.dumps(summary, indent=2))
    return summary["exit_status"]
