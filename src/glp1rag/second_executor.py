"""D15: a second executor from another model family, via OpenRouter (`run-second-executor`).

EXPLORATORY, post-freeze (AD-020; plan entry D15).
- Executor: an `[executors.<name>]` profile of config/revision.toml (D15: `glm`, GLM 5.3 Flash,
  provider pinned to Z.AI, effort medium, 32,000 tokens). It must come from a family other than
  the generator's and every judge's, and use the frozen generator's effort and token limit.
- Arms: L00, L10, L01, L11, I10 and I11 (`--arms`), on the 48 primary encounters, `--repeats` 1.
  L arms are rendered with the frozen renderers and passage lists, I10/I11 as in D11 (the frozen
  RAG instruction with the frozen empty-evidence block).
- Before any request, every planned prompt is checked: an L arm must be byte-identical to the
  frozen Luna record for the same encounter and arm, an I arm must differ from its frozen L arm
  only in the evidence block (instruction_arms.check_prompts), and every arm must be
  byte-identical to the D11 record (runs/exploratory/instruction-arms-2026-10-13) for the same
  encounter and arm. A mismatch refuses the run.
- Generation, records, the model/provider check, the one retry and the ledger are D11's
  (instruction_arms.run_arms): a reply naming another model or provider is a failed attempt.
Outputs go to runs/exploratory/<run_id>/ only. It never pools with, or replaces, the frozen
results. Every result is automated evaluation on synthetic cases.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from glp1rag.config import PilotConfig, stable_hash
from glp1rag.instruction_arms import (
    ANCHOR_ARMS,
    FROZEN_GENERATOR_PROFILE,
    FROZEN_RUNS,
    INSTRUCTION_ARMS,
    PromptCheckError,
    _utc,
    check_prompts,
    exploratory_dir,
    frozen_messages,
    pending,
    render,
    run_arms,
)
from glp1rag.prompts import template_hashes

VERSION = "second-executor-v1"
LABEL = ("EXPLORATORY post-freeze generalization check (D15, AD-020), not pre-registered with "
         "freeze-v1: a second executor from another model family, via OpenRouter; never pooled "
         "with the frozen results; automated evaluation on synthetic cases")
ARMS = (*ANCHOR_ARMS, *INSTRUCTION_ARMS)  # L00 L10 L01 L11 I10 I11
D11_RUN = "runs/exploratory/instruction-arms-2026-10-13"
COMMAND = "run-second-executor"
CHECK_NAMES = {"anchor_identical": "l_arm_identical_to_frozen",
               "instruction_evidence_only_diff": "i_arm_evidence_only_diff_from_frozen_l"}
RESUME_KEYS = ("generator_config_hash", "prompt_hashes", "cases_hash", "freeze_hash", "arms",
               "repeats")


def parse_arms(text: str) -> list[str]:
    arms = [a.strip() for a in text.split(",") if a.strip()]
    bad = [a for a in arms if a not in ARMS]
    if bad or not arms or len(set(arms)) != len(arms):
        raise ValueError(f"--arms must be distinct arms among {','.join(ARMS)}, not {text!r}")
    return arms


def plan_arms(trajectories, encounter_ids: list[str], arms: list[str],
              repeats: int) -> list[tuple]:
    """(trajectory, encounter, arm, repeat) in repeat, encounter, arm order."""
    keep = set(encounter_ids)
    return [(t, e, arm, rep) for rep in range(1, repeats + 1) for t in trajectories
            for e in t.encounters if e.encounter_id in keep for arm in arms]


def check_against_run(todo: list[tuple], traces: dict[str, dict], reference: dict,
                      prompts_dir: Path, what: str = "D11") -> dict:
    """Every planned prompt equals the reference run's prompt for the same encounter and arm
    (D15: the D11 Luna records, I10/I11 and the L anchors), byte for byte."""
    checked = Counter()
    for traj, enc, arm, _ in todo:
        ref = reference.get((enc.encounter_id, arm))
        if ref is None:
            raise PromptCheckError(f"no {what} record for {enc.encounter_id} {arm}")
        if render(traj, enc, arm, traces.get(enc.encounter_id), prompts_dir) != ref:
            raise PromptCheckError(f"{enc.encounter_id} {arm}: prompt differs from the {what} "
                                   f"record")
        checked[f"{what.lower()}_identical"] += 1
    return dict(checked)


def check_second_executor(cfg: PilotConfig, rev, profile) -> None:
    """Another family than the generator and every judge; the frozen effort and token limit."""
    from glp1rag.openrouter import OpenRouterConfigError

    family = profile.model.split("/")[0]
    used = {p.model.split("/")[0] for p in [rev.executor, *rev.judges.values()]}
    if family in used:
        raise OpenRouterConfigError(f"the second executor {profile.model} must come from a "
                                    f"family other than {sorted(used)}")
    frozen = cfg.generator_profiles[FROZEN_GENERATOR_PROFILE]
    if (profile.effort, profile.max_tokens) != (frozen.effort, frozen.max_tokens):
        raise OpenRouterConfigError(f"executor {profile.model}: effort/max_tokens "
                                    f"{profile.effort}/{profile.max_tokens} differ from the "
                                    f"frozen generator's {frozen.effort}/{frozen.max_tokens}")
    if profile.api != "chat":
        raise OpenRouterConfigError(f"executor {profile.model}: api must be chat")


def run_accounting(run_dir: Path) -> dict:
    """Returned models and providers and the route checks over every attempt of the run."""
    from glp1rag.runner import read_records

    records = read_records(run_dir) if (run_dir / "records.jsonl").exists() else []
    meta = [r.get("openrouter") or {} for r in records]
    return {"returned_models": dict(Counter(r.get("response_model") for r in records)),
            "returned_providers": dict(Counter(r.get("response_provider") for r in records)),
            "routes": dict(Counter(r.get("route") for r in records)),
            "model_checks": dict(Counter(m.get("model_check") for m in meta)),
            "provider_checks": dict(Counter(m.get("provider_check") for m in meta))}


# ---- command ----------------------------------------------------------------------------------

def add_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--executor", required=True,
                   help="an [executors.<name>] profile of the revision config (D15: glm)")
    p.add_argument("--arms", default=",".join(ARMS), help="comma-separated arms")
    p.add_argument("--repeats", type=int, default=1, help="repeats of every arm")
    p.add_argument("--revision-config", default="config/revision.toml")
    p.add_argument("--cases", default="data/cases/trajectories.jsonl")
    p.add_argument("--references", default="data/cases/references.jsonl")
    p.add_argument("--d11-run", default=D11_RUN,
                   help="the D11 run whose prompts every planned prompt must equal")
    p.add_argument("--run-id", default=None,
                   help="default second-executor-<executor>-<UTC date>; reuse to resume")
    p.add_argument("--limit", type=int, default=None,
                   help="send at most this many pending triples (smoke test)")
    p.add_argument("--dry-estimate", action="store_true", help="checks and estimate only")
    p.add_argument("--confirm-spend", action="store_true", help="required for the paid run")
    p.add_argument("--max-spend-usd", type=float, default=None,
                   help="stop when the ledger total reaches this amount (or the cap)")


def cmd_run_second_executor(cfg: PilotConfig, args: argparse.Namespace) -> int:
    from glp1rag.cases import load_trajectories
    from glp1rag.freeze import FreezeMismatch, check_frozen
    from glp1rag.longitudinal import read_traces
    from glp1rag.openrouter import (
        PRIMARY_EXECUTOR,
        OpenRouterConfigError,
        OpenRouterSpend,
        estimate,
        executor_profile,
        judge_profile,
        load_revision,
        make_transport,
        profile_dict,
        provider_pin,
        register_prices,
    )
    from glp1rag.oracle import primary_encounters
    from glp1rag.runner import _git_state, read_records
    from glp1rag.spend import LEDGER_NAME, SpendGuard, SpendRefused, ledger_total, preflight

    root = cfg.root
    try:
        freeze_hash = check_frozen(root)
        rev = load_revision(root / args.revision_config)
        register_prices(rev)
        if args.executor == PRIMARY_EXECUTOR:
            raise OpenRouterConfigError("luna is the D11 executor (run-instruction-arms); name "
                                        "an [executors.<name>] profile")
        profile = executor_profile(rev, args.executor)
        check_second_executor(cfg, rev, profile)
        arms = parse_arms(args.arms)
        if args.repeats < 1:
            raise ValueError("--repeats must be at least 1")
        frozen_manifest = json.loads((root / FROZEN_RUNS[0] / "manifest.json").read_text())
        run_id = args.run_id or \
            f"second-executor-{args.executor}-{datetime.now(UTC).date().isoformat()}"
        run_dir = exploratory_dir(root, run_id)
        d11_dir = exploratory_dir(root, Path(args.d11_run).name)
        if d11_dir == run_dir or not (d11_dir / "records.jsonl").exists():
            raise ValueError(f"{args.d11_run} holds no D11 records")
    except (FreezeMismatch, OpenRouterConfigError, ValueError) as e:
        print(f"run refused: {e}", file=sys.stderr)
        return 2
    prompts_dir = cfg.path("prompts_dir")
    cases_path = root / args.cases
    trajectories = [t for t in load_trajectories(cases_path) if t.split == "test"]
    references = [json.loads(line) for line in (root / args.references).read_text().splitlines()
                  if line.strip()]
    encounters = primary_encounters(references, trajectories)
    traces = read_traces(root / FROZEN_RUNS[0] / "retrieval.jsonl")
    full = plan_arms(trajectories, encounters, arms, args.repeats)
    try:
        frozen = frozen_messages([r for run in FROZEN_RUNS for r in read_records(root / run)])
        checks = check_prompts(full, traces, frozen, prompts_dir,
                               (prompts_dir / "evidence_empty.txt").read_text().strip())
        # D11 named the L arms "anchors"; here they are byte-identical to the frozen L records.
        checks = {CHECK_NAMES.get(k, k): v for k, v in checks.items()}
        checks.update(check_against_run(full, traces, frozen_messages(read_records(d11_dir)),
                                        prompts_dir))
    except PromptCheckError as e:
        print(f"run refused: prompt check failed: {e}", file=sys.stderr)
        return 2
    existing = read_records(run_dir) if (run_dir / "records.jsonl").exists() else []
    todo = pending(full, existing)
    if args.limit is not None:
        todo = todo[:args.limit]
    ledger = root / "runs" / LEDGER_NAME
    est = estimate(profile, len(todo), "sync", ledger)
    judge = estimate(judge_profile(rev, "primary"), len(full), "sync", ledger)
    total = ledger_total(ledger)
    est.update(label=LABEL, run_id=run_id, run_dir=str(run_dir), executor=args.executor,
               provider_pin={**provider_pin(profile), "provider_name": profile.provider_name},
               encounters=len(encounters), arms=arms, repeats=args.repeats,
               triples_in_plan=len(full), triples_pending=len(todo),
               calls_by_arm=dict(Counter(x[2] for x in todo)), prompt_checks=checks,
               retry_allowance="one retry per failed generation (not in the estimate)",
               ledger_total_usd=total, study_cap_usd=rev.study_cap_usd,
               judging_estimate_not_sent_here={
                   "command": f"judge-openrouter --run-dir runs/exploratory/{run_id} "
                              f"--judge primary",
                   "judgments": len(full), "model": judge["model"],
                   "cost_usd_sync": judge["cost_usd_sync"],
                   "cost_usd_upper_bound_sync": judge["cost_usd_upper_bound_sync"],
                   "unit_usage": judge["unit_usage"]})
    if args.dry_estimate:
        print(json.dumps(est, indent=2))
        return 0
    try:
        preflight(command=COMMAND, calls=est["calls"], estimated_usd=est["estimated_cost_usd"],
                  cap_usd=rev.study_cap_usd, ledger=ledger, confirm_spend=args.confirm_spend,
                  details=est)
        transport = make_transport(rev)
    except (SpendRefused, OpenRouterConfigError) as e:
        print(f"{e}", file=sys.stderr)
        return 2
    guard = SpendGuard(ledger=ledger, cap_usd=rev.study_cap_usd, command=COMMAND, run_id=run_id,
                       max_spend_usd=args.max_spend_usd)
    manifest = {
        "run_id": run_id, "created_at": _utc(), "git": _git_state(), "mode": "exploratory",
        "label": LABEL, "version": VERSION, "route": "openrouter", "split": "test",
        "executor": args.executor, "arms": arms, "arms_rendered_as": INSTRUCTION_ARMS,
        "anchor_arms": [], "repeats": args.repeats,
        "generator_config": profile_dict(profile),
        "generator_config_hash": stable_hash(profile_dict(profile)),
        "frozen_generator_config_hash": frozen_manifest["generator_config_hash"],
        "luna_route_config_hash": stable_hash(profile_dict(rev.executor)),
        "revision_config": args.revision_config, "study_cap_usd": rev.study_cap_usd,
        "prompt_hashes": template_hashes(prompts_dir),
        "corpus_hash": frozen_manifest["corpus_hash"],
        "cases_hash": hashlib.sha256(cases_path.read_bytes()).hexdigest(),
        "freeze_hash": freeze_hash, "frozen_runs": list(FROZEN_RUNS),
        "d11_run": args.d11_run, "frozen_passages": f"{FROZEN_RUNS[0]}/retrieval.jsonl",
        "encounter_ids": encounters, "prompt_checks": checks,
    }
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    if manifest_path.exists():
        previous = json.loads(manifest_path.read_text())
        for key in RESUME_KEYS:
            if previous.get(key) != manifest.get(key):
                print(f"run refused: cannot resume {run_id}: {key} differs from its manifest",
                      file=sys.stderr)
                return 2
        manifest["created_at"] = previous["created_at"]
        manifest["resumed_at"] = previous.get("resumed_at", []) + [_utc()]
    manifest_path.write_text(json.dumps(manifest, indent=2))
    summary = run_arms(todo, run_dir, manifest, traces, prompts_dir, transport, profile,
                       OpenRouterSpend(guard))
    summary.update(run_id=run_id, executor=args.executor, **run_accounting(run_dir))
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))
    return summary["exit_status"]
