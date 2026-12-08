"""Judging through OpenRouter for the post-freeze runs (AD-020; plan D10, D11, D14).

EXPLORATORY, post-freeze. The judge prompt, schema, parsing, schema validation, literal-quote
check and one-retry policy are the frozen ones: every judgment is made by `judge.judge_task`
with an `openrouter.OpenRouterJudge` provider. Only the transport differs, and each judgment
records it (route `openrouter`, the mode, and per attempt the returned model and provider).

Targets (exactly one):
- `--run-dir runs/exploratory/<run>`: every answered record of an exploratory run (D11, D15).
- `--frozen-sample encounter|cell --out-dir ...`: frozen final answers, seed 20261013, one per
  primary encounter (48; the Opus and Sol drift anchors) or one per encounter-arm cell (192;
  D14). The frozen run directories are read, never written.
- `--calibration --out-dir ...`: the 173 semaglutide test-calibration answers (D10, D14 gate).

Judges are the `[judges.<role>]` profiles of config/revision.toml. `third` (D14) refuses until
it is configured, and on frozen answers until `--gate-report` shows a passed calibration gate.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from glp1rag.judge import (
    JUDGES,
    PRIMARY_JUDGE,
    SECONDARY_JUDGE,
    JudgeTask,
    batch_custom_id,
    build_judge_input,
    judge_prompt_hash,
    judge_task,
    judged_subjects,
    output_schema,
    read_judgments,
    tasks_from_calibration,
    tasks_from_records,
)

SAMPLE_SEED = 20261013
FROZEN_RUNS = ("runs/frozen/final-2026-09-30", "runs/frozen/final-2026-09-30-retry1")
FROZEN_JUDGMENTS = "runs/frozen/final-2026-09-30/judgments/claude-opus-5-5.jsonl"
ARMS = ("L00", "L10", "L01", "L11")
TIRZEPATIDE = ("us-mounjaro-injection", "us-zepbound-injection")
FROZEN_PROFILES = {"primary": JUDGES[PRIMARY_JUDGE], "secondary": JUDGES[SECONDARY_JUDGE]}
LABEL = ("EXPLORATORY post-freeze judging via OpenRouter (AD-020), not pre-registered with "
         "freeze-v1; automated evaluation on synthetic cases")
EXIT_SPEND_STOP = 3


class JudgeRefused(RuntimeError):
    pass


def _utc() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def judgments_path(judgments_dir: Path, model: str) -> Path:
    return Path(judgments_dir) / f"{model.replace('/', '__')}.jsonl"


# ---- subjects ---------------------------------------------------------------------------------

def frozen_sample(records: list[dict], encounters: list[str], unit: str,
                  seed: int = SAMPLE_SEED) -> list[str]:
    """Seeded record ids of answered frozen records: one per encounter, or one per
    encounter-arm cell (repeat chosen at random). Encounters and candidates are sorted first."""
    by_cell: dict[tuple[str, str], list[str]] = {}
    keep = set(encounters)
    for r in records:
        if r["status"] == "fresh" and r["encounter_id"] in keep and r["arm"] in ARMS:
            by_cell.setdefault((r["encounter_id"], r["arm"]), []).append(r["record_id"])
    rng, out = random.Random(seed), []
    for eid in sorted(keep):
        if unit == "encounter":
            pool = sorted(rid for a in ARMS for rid in by_cell.get((eid, a), []))
            out.append(rng.choice(pool))
        elif unit == "cell":
            out += [rng.choice(sorted(by_cell[(eid, a)])) for a in ARMS]
        else:
            raise ValueError(f"unknown sample unit {unit!r}")
    return out


def semaglutide_test(rows: list[dict], products: dict[str, str]) -> list[dict]:
    return [r for r in rows if r["encounter_id"].startswith("test-")
            and products[r["encounter_id"]] not in TIRZEPATIDE]


def frozen_judge_prompt_hash(root: Path) -> str:
    with (Path(root) / FROZEN_JUDGMENTS).open() as f:
        return json.loads(f.readline())["judge_prompt_hash"]


def check_profile(role: str, profile) -> None:
    """Primary and secondary judges run at their frozen effort and token limit."""
    from glp1rag.openrouter import model_matches

    frozen = FROZEN_PROFILES.get(role)
    if frozen is None:
        return
    if not model_matches(profile.model, frozen.model) or \
            (profile.effort, profile.max_tokens) != (frozen.effort, frozen.max_tokens):
        raise JudgeRefused(f"{role} judge {profile.model} {profile.effort} {profile.max_tokens} "
                           f"differs from the frozen {frozen.model} {frozen.effort} "
                           f"{frozen.max_tokens}")


def check_gate(report_path: Path | None, profile, prompt_hash: str) -> None:
    """D14: a third-family judge goes on to frozen answers only after it passed its gate."""
    if report_path is None or not Path(report_path).exists():
        raise JudgeRefused("D14: the third judge judges frozen answers only after its "
                           "calibration gate passed; pass --gate-report")
    report = json.loads(Path(report_path).read_text())
    key = report.get("key") or {}
    gate = report.get("gate") or {}
    if (key.get("judge_model"), key.get("judge_effort"), key.get("judge_prompt_hash")) != \
            (profile.model, profile.effort, prompt_hash):
        raise JudgeRefused(f"gate report {report_path} is for another judge key: {key}")
    if gate.get("passed") is not True:
        raise JudgeRefused(f"D14 gate not passed in {report_path}: {gate.get('reasons')}")


# ---- one judgment -----------------------------------------------------------------------------

def judge_one(task: JudgeTask, judge, prompts_dir: Path, prompt_hash: str, spend,
              freeze_hash: str | None, first=None, first_meta: dict | None = None) -> dict:
    """judge.judge_task with an OpenRouter provider, plus the route of every attempt."""
    from glp1rag.openrouter import ROUTE

    n0 = len(judge.meta_log)
    rec = judge_task(task, judge, prompts_dir, prompt_hash, spend=spend,
                     freeze_hash=freeze_hash, first=first)
    metas = ([first_meta or {"mode": "batch"}] if first is not None else []) + \
        judge.meta_log[n0:]
    for attempt, meta in zip(rec["attempts"], metas, strict=False):
        attempt["transport"] = ROUTE
        attempt["openrouter"] = meta
    last = rec["attempts"][-1].get("openrouter") or {}
    rec.update(route=ROUTE, openrouter_mode=rec["attempts"][-1]["route"],
               judge_returned_model=last.get("returned_model"),
               judge_returned_provider=last.get("returned_provider"),
               judge_profile=judge.route_profile.role, label=LABEL)
    return rec


def _append(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as out:
        out.write(json.dumps(record, ensure_ascii=False) + "\n")
        out.flush()


def todo_tasks(tasks: list[JudgeTask], judge, judgments_dir: Path, prompt_hash: str,
               skip_open_batches: bool = True) -> tuple[list[JudgeTask], int, int]:
    """Tasks without a judgment for this judge key, minus those in an open batch."""
    path = judgments_path(judgments_dir, judge.profile.model)
    done = judged_subjects(read_judgments(path), judge.profile, prompt_hash, False)
    todo = [t for t in tasks if t.subject_id not in done]
    in_open = open_batch_subjects(judgments_dir, judge.profile, prompt_hash) \
        if skip_open_batches else set()
    return [t for t in todo if t.subject_id not in in_open], len(tasks) - len(todo), \
        len(in_open)


def judge_sync(tasks: list[JudgeTask], judge, judgments_dir: Path, prompts_dir: Path,
               prompt_hash: str, spend, freeze_hash: str | None,
               skip_open_batches: bool = True) -> dict:
    from glp1rag.spend import SpendStop

    path = judgments_path(judgments_dir, judge.profile.model)
    todo, skipped, in_open = todo_tasks(tasks, judge, judgments_dir, prompt_hash,
                                        skip_open_batches)
    statuses, not_attempted, retry_not_sent = Counter(), [], []
    for task in todo:
        try:
            rec = judge_one(task, judge, prompts_dir, prompt_hash, spend, freeze_hash)
        except SpendStop:
            not_attempted.append(task.subject_id)
            continue
        _append(path, rec)
        statuses[rec["status"]] += 1
        if rec["spend_stop"]:
            retry_not_sent.append(task.subject_id)
    return {"mode": "sync", "judgments_file": str(path), "skipped_existing": skipped,
            "skipped_in_open_batches": in_open, "new_by_status": dict(statuses),
            "not_attempted": not_attempted, "retry_not_sent": retry_not_sent,
            "spend_stopped": bool(not_attempted or retry_not_sent)}


# ---- batches ----------------------------------------------------------------------------------

def batches_dir(judgments_dir: Path) -> Path:
    return Path(judgments_dir) / "batches"


def read_states(judgments_dir: Path) -> list[dict]:
    d = batches_dir(judgments_dir)
    return [json.loads(p.read_text()) for p in sorted(d.glob("*.json"))] if d.exists() else []


def write_state(judgments_dir: Path, state: dict) -> Path:
    name = state["batch_id"] or f"rejected-{state['submitted_at'].replace(':', '')}"
    path = batches_dir(judgments_dir) / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=1, ensure_ascii=False) + "\n")
    return path


def _same_key(state: dict, profile, prompt_hash: str) -> bool:
    return (state["judge_model"], state["judge_effort"], state["judge_prompt_hash"]) == \
        (profile.model, profile.effort, prompt_hash)


def open_batch_subjects(judgments_dir: Path, profile, prompt_hash: str) -> set[str]:
    return {sid for s in read_states(judgments_dir)
            if s["status"] in ("submitted", "partially_collected")
            and _same_key(s, profile, prompt_hash) for sid in s["requests"].values()}


def submit(tasks: list[JudgeTask], judge, judgments_dir: Path, prompts_dir: Path,
           prompt_hash: str, spend, freeze_hash: str | None) -> dict:
    """Submit one OpenRouter batch; if OpenRouter rejects it, judge the same tasks
    synchronously (plan D10: the batch variant is used if it accepts the request)."""
    from glp1rag.openrouter import submit_batch

    todo, skipped, in_open = todo_tasks(tasks, judge, judgments_dir, prompt_hash)
    if not todo:
        return {"mode": "batch-submit", "batch_id": None, "requests": 0,
                "skipped_existing": skipped, "skipped_in_open_batches": in_open}
    spend.check()  # SpendStop propagates: nothing is submitted
    requests = [(batch_custom_id(t.subject_id),
                 judge.request(build_judge_input(t, prompts_dir),
                               output_schema(t.reference["items"]))) for t in todo]
    result = submit_batch(judge.transport, judge.route_profile, requests)
    state = {"batch_id": result["batch_id"], "route": "openrouter",
             "judge_model": judge.profile.model, "judge_effort": judge.profile.effort,
             "judge_prompt_hash": prompt_hash, "submitted_at": _utc(),
             "status": "submitted" if result["accepted"] else "rejected",
             "submit_result": result,
             "requests": {cid: t.subject_id for (cid, _), t in zip(requests, todo, strict=True)},
             "ledgered": [], "ledgered_cost_usd": 0.0, "reconciled": False,
             "provider_status": result["status"], "collected_at": None, "routes": None}
    path = write_state(judgments_dir, state)
    out = {"mode": "batch-submit", "accepted": result["accepted"], "batch_id": result["batch_id"],
           "requests": len(requests), "state_file": str(path), "skipped_existing": skipped,
           "skipped_in_open_batches": in_open}
    if not result["accepted"]:
        out["rejection"] = result["error"]
        out["sync_fallback"] = judge_sync(todo, judge, judgments_dir, prompts_dir, prompt_hash,
                                          spend, freeze_hash)
        out["spend_stopped"] = out["sync_fallback"]["spend_stopped"]
    return out


def collect(state: dict, tasks: list[JudgeTask], judge, judgments_dir: Path, prompts_dir: Path,
            prompt_hash: str, spend, freeze_hash: str | None) -> dict:
    """Collect one batch once it is terminal. Paid results are ledgered once at the batch price
    (topped up to the batch-level reported cost); missing or failed requests go synchronously
    under the spend stop, with the frozen one-retry policy."""
    from glp1rag.openrouter import BATCH_TERMINAL, batch_result, get_batch
    from glp1rag.spend import SpendStop

    batch_id = state["batch_id"]
    resp = get_batch(judge.transport, batch_id)
    body = resp.body if isinstance(resp.body, dict) else {}
    if resp.status != 200:
        state["provider_status"] = f"HTTP {resp.status}"
        write_state(judgments_dir, state)
        return {"batch_id": batch_id, "status": "pending", "http_status": resp.status,
                "error": json.dumps(resp.body)[:500] if resp.body is not None else None}
    status = body.get("status")
    state["provider_status"] = status
    if status not in BATCH_TERMINAL:
        write_state(judgments_dir, state)
        return {"batch_id": batch_id, "status": "pending", "provider_status": status,
                "request_counts": body.get("request_counts")}
    results = {}
    for item in body.get("results") or []:
        results[item.get("custom_id")] = batch_result(judge.route_profile, item)
    model = judge.profile.model
    path = judgments_path(judgments_dir, model)
    done = judged_subjects(read_judgments(path), judge.profile, prompt_hash, False)
    for cid, sid in state["requests"].items():
        kind, reply, _ = results.get(cid, (None, None, None))
        if kind == "succeeded" and reply.usage and cid not in state["ledgered"] \
                and sid not in done:
            entry = spend.record(model, reply.usage, "batch", extra={"batch_id": batch_id})
            state["ledgered"].append(cid)
            state["ledgered_cost_usd"] = round(state["ledgered_cost_usd"]
                                               + (entry["cost_usd"] if entry else 0.0), 9)
    reported = (body.get("usage") or {}).get("cost")
    if reported is not None and not state["reconciled"]:
        spend.adjust(model, round(reported - state["ledgered_cost_usd"], 9),
                     f"batch {batch_id}: reported {reported}, ledgered "
                     f"{state['ledgered_cost_usd']}")
        state.update(reconciled=True, reported_cost_usd=reported)
    write_state(judgments_dir, state)

    by_subject = {t.subject_id: t for t in tasks}
    statuses, routes, not_attempted = Counter(), Counter(), []
    for cid, sid in state["requests"].items():
        if sid in done:
            continue
        kind, reply, meta = results.get(cid, (None, None, None))
        first = (reply, "batch") if kind in ("succeeded", "errored") else None
        try:
            rec = judge_one(by_subject[sid], judge, prompts_dir, prompt_hash, spend,
                            freeze_hash, first=first, first_meta=meta)
        except SpendStop:
            not_attempted.append(sid)
            continue
        _append(path, rec)
        statuses[rec["status"]] += 1
        routes[rec["openrouter_mode"]] += 1
    state.update(status="partially_collected" if not_attempted else "collected",
                 collected_at=_utc(), routes=dict(Counter(state["routes"] or {}) + routes))
    write_state(judgments_dir, state)
    return {"batch_id": batch_id, "status": state["status"], "provider_status": status,
            "request_counts": body.get("request_counts"), "new_by_status": dict(statuses),
            "new_by_mode": dict(routes), "not_attempted": not_attempted,
            "spend_stopped": bool(not_attempted)}


# ---- command ----------------------------------------------------------------------------------

def add_args(p: argparse.ArgumentParser) -> None:
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--run-dir", help="exploratory run whose answered records are judged")
    src.add_argument("--frozen-sample", choices=["encounter", "cell"],
                     help="seeded frozen answers: 48 (one per encounter) or 192 (one per cell)")
    src.add_argument("--calibration", action="store_true",
                     help="the 173 semaglutide test-calibration answers")
    p.add_argument("--out-dir", help="with --frozen-sample or --calibration: an exploratory "
                                     "directory for judgments/")
    p.add_argument("--judge", choices=["primary", "secondary", "third"], required=True)
    p.add_argument("--mode", choices=["sync", "batch-submit", "batch-collect"], default="sync")
    p.add_argument("--revision-config", default="config/revision.toml")
    p.add_argument("--gate-report", default=None,
                   help="D14: the third judge's calibration report with a passed gate")
    p.add_argument("--abandon-open-batches", action="store_true",
                   help="sync mode: also judge subjects of open batches (may pay twice)")
    p.add_argument("--limit", type=int, default=None, help="at most this many tasks (smoke)")
    p.add_argument("--trajectories", default="data/cases/trajectories.jsonl")
    p.add_argument("--references", default="data/cases/references.jsonl")
    p.add_argument("--max-spend-usd", type=float, default=None)
    p.add_argument("--dry-estimate", action="store_true")
    p.add_argument("--confirm-spend", action="store_true")


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def load_tasks(root: Path, args, write: bool = True) -> tuple[list[JudgeTask], Path, str, dict]:
    """(tasks, judgments_dir, run_id, extra summary fields). With `write`, a frozen sample is
    saved (and checked against an earlier save) as sample-<unit>.json in the output directory."""
    from glp1rag.cases import load_trajectories
    from glp1rag.instruction_arms import exploratory_dir
    from glp1rag.oracle import primary_encounters
    from glp1rag.runner import read_records

    trajectories = load_trajectories(root / args.trajectories)
    references = _read_jsonl(root / args.references)
    if args.run_dir:
        run_dir = exploratory_dir(root, Path(args.run_dir).name)
        if run_dir != (root / args.run_dir).resolve():
            raise JudgeRefused(f"{args.run_dir} is not directly under runs/exploratory/")
        tasks = tasks_from_records(read_records(run_dir), trajectories, references)
        return tasks, run_dir / "judgments", run_dir.name, {}
    if not args.out_dir:
        raise JudgeRefused("--frozen-sample and --calibration need --out-dir")
    out_dir = exploratory_dir(root, Path(args.out_dir).name)
    if out_dir != (root / args.out_dir).resolve():
        raise JudgeRefused(f"{args.out_dir} is not directly under runs/exploratory/")
    if args.frozen_sample:
        test = [t for t in trajectories if t.split == "test"]
        records = [r for run in FROZEN_RUNS for r in read_records(root / run)]
        encounters = primary_encounters(references, test)
        ids = frozen_sample(records, encounters, args.frozen_sample)
        sample = {"label": LABEL, "seed": SAMPLE_SEED, "unit": args.frozen_sample,
                  "frozen_runs": list(FROZEN_RUNS), "record_ids": ids}
        path = out_dir / f"sample-{args.frozen_sample}.json"
        if path.exists() and json.loads(path.read_text())["record_ids"] != ids:
            raise JudgeRefused(f"{path} holds another sample")
        if write:
            out_dir.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(sample, indent=1) + "\n")
        keep = set(ids)
        tasks = tasks_from_records([r for r in records if r["record_id"] in keep],
                                   trajectories, references)
        return tasks, out_dir / "judgments", out_dir.name, {"sample_file": str(path)}
    cal = root / "data" / "calibration"
    trajectories += load_trajectories(cal / "trajectories.jsonl")
    references += _read_jsonl(cal / "references.jsonl")
    products = {e.encounter_id: t.product_id for t in trajectories for e in t.encounters}
    rows = semaglutide_test(_read_jsonl(cal / "golds.jsonl")
                            + _read_jsonl(cal / "perturbations.jsonl"), products)
    tasks = tasks_from_calibration(rows, trajectories, references)
    return tasks, out_dir / "judgments", out_dir.name, {}


def cmd_judge_openrouter(cfg, args: argparse.Namespace) -> int:
    from glp1rag.freeze import FreezeMismatch, check_frozen
    from glp1rag.openrouter import (
        OpenRouterConfigError,
        OpenRouterJudge,
        OpenRouterSpend,
        estimate,
        judge_profile,
        load_revision,
        make_transport,
        register_prices,
    )
    from glp1rag.spend import LEDGER_NAME, SpendGuard, SpendRefused, SpendStop, preflight

    root = Path(cfg.root)
    prompts_dir = cfg.path("prompts_dir")
    try:
        freeze_hash = check_frozen(root)
        rev = load_revision(root / args.revision_config)
        register_prices(rev)
        profile = judge_profile(rev, args.judge)
        check_profile(args.judge, profile)
        prompt_hash = judge_prompt_hash(prompts_dir)
        if prompt_hash != frozen_judge_prompt_hash(root):
            raise JudgeRefused("the judge prompt hash differs from the frozen judgments'")
        if args.judge == "third" and args.frozen_sample:
            check_gate(Path(args.gate_report) if args.gate_report else None, profile,
                       prompt_hash)
        tasks, judgments_dir, run_id, extra = load_tasks(root, args, not args.dry_estimate)
    except (FreezeMismatch, OpenRouterConfigError, JudgeRefused, ValueError) as e:
        print(f"judging refused: {e}", file=sys.stderr)
        return 2
    if args.limit is not None:
        tasks = tasks[:args.limit]
    judge = OpenRouterJudge(profile, transport=None)
    ledger = root / "runs" / LEDGER_NAME
    if args.mode == "batch-collect":
        open_ids = open_batch_subjects(judgments_dir, judge.profile, prompt_hash)
        est = estimate(profile, len(open_ids), "sync", ledger)
        plan = {"open_batch_requests": len(open_ids),
                "sync_fallback_upper_usd": est["cost_usd_sync"],
                "note": "batch results are already billed; sync fallbacks stop at the limit"}
        planned = 0.0
    else:
        todo, skipped, in_open = todo_tasks(tasks, judge, judgments_dir, prompt_hash,
                                            not args.abandon_open_batches)
        if args.mode == "batch-submit" and not profile.batch:
            print(f"judging refused: profile {args.judge} has batch = false", file=sys.stderr)
            return 2
        plan = estimate(profile, len(todo), "batch" if args.mode == "batch-submit" else "sync",
                        ledger)
        plan.update(skipped_existing=skipped, skipped_in_open_batches=in_open)
        # A rejected batch falls back to sync calls, so the budget check uses the sync price.
        planned = plan["cost_usd_sync"]
    plan.update(label=LABEL, judge=args.judge, judgments_dir=str(judgments_dir),
                subjects=len(tasks), judge_prompt_hash=prompt_hash, **extra)
    if args.dry_estimate:
        print(json.dumps(plan, indent=2))
        return 0
    command = f"judge-openrouter:{profile.model}"
    try:
        preflight(command=command, calls=plan.get("calls", 0), estimated_usd=planned,
                  cap_usd=rev.study_cap_usd, ledger=ledger, confirm_spend=args.confirm_spend,
                  details=plan)
        judge.transport = make_transport(rev)
    except (SpendRefused, OpenRouterConfigError) as e:
        print(str(e), file=sys.stderr)
        return 2
    spend = OpenRouterSpend(SpendGuard(ledger=ledger, cap_usd=rev.study_cap_usd,
                                       command=command, run_id=run_id,
                                       max_spend_usd=args.max_spend_usd))
    try:
        if args.mode == "sync":
            summary = judge_sync(tasks, judge, judgments_dir, prompts_dir, prompt_hash, spend,
                                 freeze_hash, not args.abandon_open_batches)
            if args.abandon_open_batches:
                for state in read_states(judgments_dir):
                    if state["status"] == "submitted" and \
                            _same_key(state, judge.profile, prompt_hash):
                        state["status"] = "abandoned"
                        write_state(judgments_dir, state)
        elif args.mode == "batch-submit":
            summary = submit(tasks, judge, judgments_dir, prompts_dir, prompt_hash, spend,
                             freeze_hash)
        else:
            batches = [collect(s, tasks, judge, judgments_dir, prompts_dir, prompt_hash, spend,
                               freeze_hash) for s in read_states(judgments_dir)
                       if s["status"] in ("submitted", "partially_collected")
                       and _same_key(s, judge.profile, prompt_hash)]
            summary = {"mode": "batch-collect", "batches": batches,
                       "spend_stopped": any(b.get("spend_stopped") for b in batches)}
    except SpendStop as e:
        summary = {"spend_stopped": True, "message": str(e)}
    summary.update(label=LABEL, judge=args.judge, judge_model=profile.model,
                   judge_effort=profile.effort, spend=spend.status())
    print(json.dumps(summary, indent=2))
    return EXIT_SPEND_STOP if summary.get("spend_stopped") else 0
