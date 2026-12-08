"""D11: same instruction, no passages. Arms I10 and I11 and the anchors, via OpenRouter.

EXPLORATORY, post-freeze (AD-020; plan entry D11).
- I10 is L10 rendered with the frozen RAG instruction and the frozen empty-evidence block
  (prompts/evidence_empty.txt), that is `render_encounter(..., "L10", [], ...)`; I11 is L11
  rendered the same way. 48 primary encounters x `--repeats` (2).
- Anchors: L00, L10, L01 and L11 regenerated through the same route, `--anchor-repeats` (1),
  with the frozen passage lists (runs/frozen/final-2026-09-30/retrieval.jsonl).
- Before any request, every planned prompt is checked against the frozen records: an anchor must
  be byte-identical to the frozen record's messages for the same encounter and arm, and an I arm
  must differ from its L arm only in the evidence block. A mismatch refuses the run.
- Executor: the `[executor]` profile of config/revision.toml (GPT-6 Luna, effort medium,
  32,000 tokens), checked against the frozen generator profile. One retry of a failed
  generation; both attempts are kept and counted. Outputs go to runs/exploratory/<run_id>/ only.
Every result is automated evaluation on synthetic cases.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from glp1rag.config import PilotConfig, stable_hash
from glp1rag.prompts import render_encounter, template_hashes

VERSION = "instruction-arms-v1"
LABEL = ("EXPLORATORY post-freeze diagnostic (D11, AD-020), not pre-registered with freeze-v1: "
         "same instruction without passages, via OpenRouter; automated evaluation on synthetic "
         "cases")
INSTRUCTION_ARMS = {"I10": "L10", "I11": "L11"}  # arm -> the 2x2 arm it is rendered/scored as
ANCHOR_ARMS = ("L00", "L10", "L01", "L11")
FROZEN_RUNS = ("runs/frozen/final-2026-09-30", "runs/frozen/final-2026-09-30-retry1")
FROZEN_GENERATOR_PROFILE = "openai-luna"
EVIDENCE_MARKER = "\nEvidence passages:\n"  # prompts.render_encounter's evidence header
MAX_ATTEMPTS = 2  # one retry of a failed generation
COMMAND = "run-instruction-arms"
EXIT_SPEND_STOP = 3


class PromptCheckError(RuntimeError):
    pass


def _utc() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def rendered_as(arm: str) -> str:
    return INSTRUCTION_ARMS.get(arm, arm)


def plan(trajectories, encounter_ids: list[str], repeats: int,
         anchor_repeats: int) -> list[tuple]:
    """(trajectory, encounter, arm, repeat) in repeat, encounter, arm order."""
    keep = set(encounter_ids)
    out = []
    for rep in range(1, max(repeats, anchor_repeats) + 1):
        arms = ([*INSTRUCTION_ARMS] if rep <= repeats else []) + \
            ([*ANCHOR_ARMS] if rep <= anchor_repeats else [])
        out += [(t, e, arm, rep) for t in trajectories for e in t.encounters
                if e.encounter_id in keep for arm in arms]
    return out


def passages_for(arm: str, trace: dict | None) -> list[dict] | None:
    """I arms: the empty list (frozen empty-evidence block); L10/L11: the frozen passages."""
    if arm in INSTRUCTION_ARMS:
        return []
    if arm in ("L10", "L11"):
        if trace is None:
            raise PromptCheckError(f"no frozen passage list for an {arm} anchor")
        return trace["selected"]
    return None


def render(traj, enc, arm: str, trace: dict | None, prompts_dir: Path) -> dict:
    return render_encounter(traj, enc, rendered_as(arm), passages_for(arm, trace), prompts_dir)


def frozen_messages(records: list[dict]) -> dict[tuple[str, str], dict]:
    """(encounter, arm) -> the frozen messages; refuses if two repeats disagree."""
    out: dict[tuple[str, str], dict] = {}
    for r in records:
        if not r.get("messages"):
            continue
        key = (r["encounter_id"], r["arm"])
        if key in out and out[key] != r["messages"]:
            raise PromptCheckError(f"frozen repeats of {key} hold different messages")
        out[key] = r["messages"]
    return out


def _split_evidence(user: str, what: str) -> tuple[str, str]:
    if user.count(EVIDENCE_MARKER) != 1:
        raise PromptCheckError(f"{what}: expected one evidence block")
    head, evidence = user.split(EVIDENCE_MARKER)
    return head, evidence


def check_prompts(todo: list[tuple], traces: dict[str, dict], frozen: dict, prompts_dir: Path,
                  empty_block: str) -> dict:
    """Refuse unless anchors equal the frozen prompts byte for byte and each I arm differs from
    its frozen L arm only in the evidence block (which must be the frozen empty block)."""
    checked = Counter()
    for traj, enc, arm, _ in todo:
        eid = enc.encounter_id
        msgs = render(traj, enc, arm, traces.get(eid), prompts_dir)
        ref = frozen.get((eid, rendered_as(arm)))
        if ref is None:
            raise PromptCheckError(f"no frozen record for {eid} {rendered_as(arm)}")
        what = f"{eid} {arm}"
        if arm in ANCHOR_ARMS:
            if msgs != ref:
                raise PromptCheckError(f"{what}: anchor prompt differs from the frozen record")
            checked["anchor_identical"] += 1
            continue
        if msgs["system"] != ref["system"]:
            raise PromptCheckError(f"{what}: system message differs from {rendered_as(arm)}")
        head, evidence = _split_evidence(msgs["user"], what)
        ref_head, ref_evidence = _split_evidence(ref["user"], f"frozen {eid} {rendered_as(arm)}")
        if head != ref_head:
            raise PromptCheckError(f"{what}: user message differs outside the evidence block")
        if evidence != empty_block:
            raise PromptCheckError(f"{what}: evidence block is not the frozen empty block")
        if evidence == ref_evidence:
            raise PromptCheckError(f"{what}: the frozen {rendered_as(arm)} had no passages")
        checked["instruction_evidence_only_diff"] += 1
    return dict(checked)


# ---- records ----------------------------------------------------------------------------------

def record_id(run_id: str, eid: str, arm: str, repeat: int, attempt: int) -> str:
    base = f"{run_id}:{eid}:{arm}:r{repeat}"
    return base if attempt == 1 else f"{base}:a{attempt}"


def attempts_so_far(records: list[dict]) -> dict[tuple, list[dict]]:
    out: dict[tuple, list[dict]] = {}
    for r in records:
        out.setdefault((r["encounter_id"], r["arm"], r["repeat_id"]), []).append(r)
    return out


def pending(todo: list[tuple], records: list[dict]) -> list[tuple]:
    """Triples without a fresh record and with fewer than MAX_ATTEMPTS attempts."""
    done = attempts_so_far(records)
    out = []
    for x in todo:
        prior = done.get((x[1].encounter_id, x[2], x[3]), [])
        if any(r["status"] == "fresh" for r in prior) or len(prior) >= MAX_ATTEMPTS:
            continue
        out.append(x)
    return out


def generate_one(traj, enc, arm: str, repeat: int, attempt: int, retry_of: str | None,
                 manifest: dict, trace: dict | None, prompts_dir: Path, transport, profile,
                 spend) -> dict:
    """One generation through OpenRouter. spend.check() runs before the request (SpendStop
    propagates); the paid reply is ledgered whatever its outcome. The manifest may override the
    label, version and anchor arms (D15 reuses this with its own); D11 manifests use the
    defaults."""
    from glp1rag.openrouter import ROUTE, call
    from glp1rag.runner import parse_citations

    started, t0 = _utc(), time.perf_counter()
    run_id = manifest["run_id"]
    passages = passages_for(arm, trace)
    messages = render(traj, enc, arm, trace, prompts_dir)
    record = {
        "run_id": run_id, "record_id": record_id(run_id, enc.encounter_id, arm, repeat, attempt),
        "encounter_id": enc.encounter_id, "trajectory_id": traj.trajectory_id,
        "split": traj.split, "product_id": traj.product_id, "arm": arm,
        "rendered_as": rendered_as(arm),
        "anchor": arm in manifest.get("anchor_arms", ANCHOR_ARMS), "repeat_id": repeat,
        "attempt": attempt, "status": None, "retry_of": retry_of, "is_mock": False,
        "replay_of": None, "label": manifest.get("label", LABEL),
        "version": manifest.get("version", VERSION), "route": ROUTE,
        "generator_config": manifest["generator_config"],
        "generator_config_hash": manifest["generator_config_hash"],
        "prompt_hashes": manifest["prompt_hashes"], "corpus_hash": manifest["corpus_hash"],
        "cases_hash": manifest["cases_hash"], "freeze_hash": manifest["freeze_hash"],
        "retrieval": (trace if arm in ("L10", "L11") else
                      {"selected": [], "retrieval_empty": True, "instruction_arm": True}
                      if arm in INSTRUCTION_ARMS else None),
        "retrieval_empty": None if passages is None else not passages,
        "messages": messages, "request": None, "answer": None, "answer_empty": None,
        "citations": [], "stop_reason": None, "stop_details": None, "usage": None,
        "cost_usd": None, "timings_ms": {"retrieval": 0.0 if passages is not None else None,
                                         "generation": None, "total": None},
        "provider_response_id": None, "provider_request_id": None, "response_model": None,
        "response_provider": None, "openrouter": None, "error": None,
        "started_at": started, "finished_at": None,
    }
    spend.check()
    res = call(transport, profile, messages["system"], messages["user"])
    entry = spend.record(profile.model, res.reply.usage, "sync",
                         extra={"generation_id": res.meta.get("generation_id")})
    reply = res.reply
    record.update(request=res.request, stop_reason=reply.stop_reason, usage=reply.usage,
                  cost_usd=entry["cost_usd"] if entry else None,
                  provider_response_id=reply.response_id, provider_request_id=res.request_id,
                  response_model=res.meta.get("returned_model"),
                  response_provider=res.meta.get("returned_provider"), openrouter=res.meta)
    record["timings_ms"]["generation"] = res.latency_ms
    if reply.error:
        record.update(status="failed", error={"stage": "generation", "type": "provider_error",
                                              "message": reply.error})
    elif reply.refusal:
        record.update(status="failed", answer=reply.text, error={
            "stage": "generation", "type": "refusal",
            "message": res.meta.get("refusal_text") or "refusal"})
    elif not (reply.text or "").strip():
        record.update(status="failed", answer=reply.text, answer_empty=True,
                      error={"stage": "generation", "type": "empty_answer",
                             "message": "the provider returned no answer text"})
    else:
        record.update(status="fresh", answer=reply.text)
    if record["answer"] is not None:
        record["answer_empty"] = not record["answer"].strip()
        record["citations"] = parse_citations(record["answer"], passages)
    record["timings_ms"]["total"] = round((time.perf_counter() - t0) * 1000, 1)
    record["finished_at"] = _utc()
    return record


def run_arms(todo: list[tuple], run_dir: Path, manifest: dict, traces: dict[str, dict],
             prompts_dir: Path, transport, profile, spend) -> dict:
    """Generate every pending triple, retrying a failure once. Appends to records.jsonl."""
    from glp1rag.runner import read_records
    from glp1rag.spend import SpendStop

    run_dir.mkdir(parents=True, exist_ok=True)
    path = run_dir / "records.jsonl"
    existing = read_records(run_dir) if path.exists() else []
    prior = attempts_so_far(existing)
    todo = pending(todo, existing)
    statuses, stop, not_attempted = Counter(), None, []
    with path.open("a") as out:
        for i, (traj, enc, arm, rep) in enumerate(todo):
            earlier = prior.get((enc.encounter_id, arm, rep), [])
            attempt = len(earlier) + 1
            retry_of = earlier[-1]["record_id"] if earlier else None
            try:
                while attempt <= MAX_ATTEMPTS:
                    rec = generate_one(traj, enc, arm, rep, attempt, retry_of, manifest,
                                       traces.get(enc.encounter_id), prompts_dir, transport,
                                       profile, spend)
                    out.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    out.flush()
                    statuses[rec["status"]] += 1
                    if rec["status"] == "fresh":
                        break
                    attempt, retry_of = attempt + 1, rec["record_id"]
            except SpendStop as e:
                stop = str(e)
                not_attempted = [{"encounter_id": x[1].encounter_id, "arm": x[2],
                                  "repeat_id": x[3]} for x in todo[i:]]
                break
    records = read_records(run_dir)
    latest = {}
    for r in records:
        key = (r["encounter_id"], r["arm"], r["repeat_id"])
        if latest.get(key, {}).get("status") != "fresh":
            latest[key] = r
    return {"run_dir": str(run_dir), "label": manifest.get("label", LABEL),
            "new_attempts_by_status": dict(statuses),
            "attempts_by_status": dict(Counter(r["status"] for r in records)),
            "triples_by_final_status": dict(Counter(r["status"] for r in latest.values())),
            "failed_after_retry": sorted(r["record_id"] for r in latest.values()
                                         if r["status"] != "fresh"),
            "model_mismatch": sum(1 for r in records
                                  if (r.get("openrouter") or {}).get("model_check")
                                  == "mismatch"),
            "provider_mismatch": sum(1 for r in records
                                     if (r.get("openrouter") or {}).get("provider_check")
                                     == "mismatch"),
            "price_above_list": sum(1 for r in records
                                    if (r.get("openrouter") or {}).get("price_above_list")),
            "not_attempted": not_attempted, "spend_stop": stop, "spend": spend.status(),
            "exit_status": EXIT_SPEND_STOP if stop else 0}


# ---- command ----------------------------------------------------------------------------------

def add_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--revision-config", default="config/revision.toml")
    p.add_argument("--cases", default="data/cases/trajectories.jsonl")
    p.add_argument("--references", default="data/cases/references.jsonl")
    p.add_argument("--repeats", type=int, default=2, help="repeats of I10 and I11")
    p.add_argument("--anchor-repeats", type=int, default=1, help="repeats of each anchor arm")
    p.add_argument("--run-id", default=None,
                   help="default instruction-arms-<UTC date>; reuse to resume")
    p.add_argument("--limit", type=int, default=None,
                   help="send at most this many pending triples (smoke test)")
    p.add_argument("--dry-estimate", action="store_true", help="checks and estimate only")
    p.add_argument("--confirm-spend", action="store_true", help="required for the paid run")
    p.add_argument("--max-spend-usd", type=float, default=None,
                   help="stop when the ledger total reaches this amount (or the cap)")


def check_executor(cfg: PilotConfig, profile, frozen_manifest: dict) -> None:
    """The executor profile must be the frozen generator's model, effort and token limit."""
    from glp1rag.openrouter import OpenRouterConfigError, model_matches

    frozen = cfg.generator_profiles[FROZEN_GENERATOR_PROFILE]
    if frozen_manifest["generator_config_hash"] != stable_hash(frozen):
        raise OpenRouterConfigError("the frozen generator profile differs from the frozen run's")
    if not model_matches(profile.model, frozen.model) or \
            (profile.effort, profile.max_tokens) != (frozen.effort, frozen.max_tokens):
        raise OpenRouterConfigError(f"executor {profile.model} {profile.effort} "
                                    f"{profile.max_tokens} differs from the frozen "
                                    f"{frozen.model} {frozen.effort} {frozen.max_tokens}")


def exploratory_dir(root: Path, run_id: str) -> Path:
    base = (Path(root) / "runs" / "exploratory").resolve()
    run_dir = (base / run_id).resolve()
    if run_dir.parent != base:
        raise ValueError(f"run id {run_id!r} must name a directory directly under {base}")
    return run_dir


def cmd_run_instruction_arms(cfg: PilotConfig, args: argparse.Namespace) -> int:
    from glp1rag.cases import load_trajectories
    from glp1rag.freeze import FreezeMismatch, check_frozen
    from glp1rag.longitudinal import read_traces
    from glp1rag.openrouter import (
        OpenRouterConfigError,
        OpenRouterSpend,
        estimate,
        load_revision,
        make_transport,
        profile_dict,
        register_prices,
    )
    from glp1rag.oracle import primary_encounters
    from glp1rag.runner import _git_state, read_records
    from glp1rag.spend import LEDGER_NAME, SpendGuard, SpendRefused, preflight

    root = cfg.root
    try:
        freeze_hash = check_frozen(root)
        rev = load_revision(root / args.revision_config)
        register_prices(rev)
        profile = rev.executor
        frozen_manifest = json.loads((root / FROZEN_RUNS[0] / "manifest.json").read_text())
        check_executor(cfg, profile, frozen_manifest)
        run_id = args.run_id or f"instruction-arms-{datetime.now(UTC).date().isoformat()}"
        run_dir = exploratory_dir(root, run_id)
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
    frozen = frozen_messages([r for run in FROZEN_RUNS for r in read_records(root / run)])
    full = plan(trajectories, encounters, args.repeats, args.anchor_repeats)
    try:
        checks = check_prompts(full, traces, frozen, prompts_dir,
                               (prompts_dir / "evidence_empty.txt").read_text().strip())
    except PromptCheckError as e:
        print(f"run refused: prompt check failed: {e}", file=sys.stderr)
        return 2
    existing = read_records(run_dir) if (run_dir / "records.jsonl").exists() else []
    todo = pending(full, existing)
    if args.limit is not None:
        todo = todo[:args.limit]
    ledger = root / "runs" / LEDGER_NAME
    est = estimate(profile, len(todo), "sync", ledger)
    est.update(label=LABEL, run_id=run_id, run_dir=str(run_dir), encounters=len(encounters),
               triples_in_plan=len(full), triples_pending=len(todo),
               calls_by_arm=dict(Counter(x[2] for x in todo)), prompt_checks=checks,
               retry_allowance="one retry per failed generation (not in the estimate)")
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
        "arms": [*INSTRUCTION_ARMS, *ANCHOR_ARMS], "arms_rendered_as": INSTRUCTION_ARMS,
        "repeats": args.repeats, "anchor_repeats": args.anchor_repeats,
        "generator_config": profile_dict(profile),
        "generator_config_hash": stable_hash(profile_dict(profile)),
        "frozen_generator_config_hash": frozen_manifest["generator_config_hash"],
        "revision_config": args.revision_config, "study_cap_usd": rev.study_cap_usd,
        "prompt_hashes": template_hashes(prompts_dir),
        "corpus_hash": frozen_manifest["corpus_hash"],
        "cases_hash": hashlib.sha256(cases_path.read_bytes()).hexdigest(),
        "freeze_hash": freeze_hash, "frozen_runs": list(FROZEN_RUNS),
        "frozen_passages": f"{FROZEN_RUNS[0]}/retrieval.jsonl", "encounter_ids": encounters,
        "prompt_checks": checks,
    }
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    if manifest_path.exists():
        previous = json.loads(manifest_path.read_text())
        for key in ("generator_config_hash", "prompt_hashes", "cases_hash", "freeze_hash",
                    "repeats", "anchor_repeats"):
            if previous.get(key) != manifest.get(key):
                print(f"run refused: cannot resume {run_id}: {key} differs from its manifest",
                      file=sys.stderr)
                return 2
        manifest["created_at"] = previous["created_at"]
        manifest["resumed_at"] = previous.get("resumed_at", []) + [_utc()]
    manifest_path.write_text(json.dumps(manifest, indent=2))
    summary = run_arms(todo, run_dir, manifest, traces, prompts_dir, transport, profile,
                       OpenRouterSpend(guard))
    summary["run_id"] = run_id
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))
    return summary["exit_status"]
