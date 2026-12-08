"""Exploratory, post-freeze oracle diagnostic (version oracle-v1; not pre-registered; AD-018).

Arms O10 and O11 repeat L10 and L11 on the 48 label-grounded semaglutide test encounters, with
one change: the evidence block holds the encounter's reference evidence chunks (deduplicated,
in reference order) first, padded with the frozen run's top-ranked non-evidence passages up to
`final_k`, under the same context-token budget. O10 is rendered exactly as L10 and O11 exactly
as L11 (same templates, frozen prompts.py and longitudinal.py), so only the passages differ.

Choosing the passages reads the evaluation reference, so these arms are an upper-bound
diagnostic of the retrieval step, not a deployable system. The passage texts are corpus chunks;
no checklist item, quote, label or other evaluation field is rendered. Runs write under
runs/exploratory/ and never under runs/frozen/. Every result is automated evaluation on
synthetic cases.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

from glp1rag.config import PilotConfig, stable_hash
from glp1rag.store import corpus_hash

VERSION = "oracle-v1"
ARMS = {"O10": "L10", "O11": "L11"}  # oracle arm -> the 2x2 arm it is rendered and scored as
FROZEN_RUNS = ("runs/frozen/final-2026-09-30", "runs/frozen/final-2026-09-30-retry1")
TIRZEPATIDE = ("mounjaro", "zepbound")
LABEL = ("EXPLORATORY post-freeze oracle diagnostic (oracle-v1), not pre-registered: passage "
         "selection reads the evaluation reference; automated evaluation on synthetic cases")


def primary_encounters(references: list[dict], trajectories) -> list[str]:
    """The 48 label-grounded semaglutide test encounters (the frozen primary set)."""
    product = {e.encounter_id: t.product_id for t in trajectories for e in t.encounters}
    split = {e.encounter_id: t.split for t in trajectories for e in t.encounters}
    return sorted(r["encounter_id"] for r in references
                  if split.get(r["encounter_id"]) == "test" and not r["label_silent"]
                  and not any(p in product[r["encounter_id"]] for p in TIRZEPATIDE))


def evidence_chunk_ids(reference: dict) -> list[str]:
    """Reference evidence chunk ids, deduplicated, in item order."""
    out: list[str] = []
    for item in reference["items"]:
        for ev in item.get("evidence", []):
            if ev["chunk_id"] not in out:
                out.append(ev["chunk_id"])
    return out


def passage(chunk: dict) -> dict:
    """A corpus chunk in the shape retrieval.retrieve gives a selected passage (label unset)."""
    return {"label": None, "chunk_id": chunk["chunk_id"], "doc_id": chunk["doc_id"],
            "title": chunk["title"], "section_path": chunk["section_path"],
            "page_start": chunk["page_start"], "page_end": chunk["page_end"],
            "audience": chunk["audience"], "jurisdiction": chunk["jurisdiction"],
            "version_date": chunk["version_date"], "spl_version": chunk.get("spl_version"),
            "section_code": chunk.get("section_code"),
            "effective_time": chunk.get("effective_time"),
            "product_ids": chunk["product_ids"], "text": chunk["text"]}


def oracle_selection(reference: dict, frozen_selected: list[dict], chunks: dict[str, dict],
                     count_tokens, final_k: int, budget: int) -> dict:
    """Evidence chunks first, then frozen non-evidence passages in rank order up to final_k.

    Padding passages are dropped from the end while the total exceeds the token budget; an
    evidence chunk is never dropped (the trace records when evidence alone exceeds it)."""
    evidence = evidence_chunk_ids(reference)
    missing = [c for c in evidence if c not in chunks]
    if missing:
        raise KeyError(f"{reference['encounter_id']}: evidence chunks not in the corpus: "
                       f"{missing}")
    chosen = [passage(chunks[c]) for c in evidence]
    padding = [p for p in frozen_selected if p["chunk_id"] not in evidence]
    chosen += [passage(chunks[p["chunk_id"]]) for p in padding[:max(0, final_k - len(chosen))]]
    tokens = {p["chunk_id"]: count_tokens(p["text"]) for p in chosen}
    dropped = []
    while len(chosen) > len(evidence) and sum(tokens[p["chunk_id"]] for p in chosen) > budget:
        dropped.append(chosen.pop()["chunk_id"])
    for i, p in enumerate(chosen, 1):
        p["label"] = f"E{i}"
    return {"arm": VERSION, "oracle": True, "evidence_chunk_ids": evidence,
            "padding_chunk_ids": [p["chunk_id"] for p in chosen[len(evidence):]],
            "dropped_budget": dropped, "selected": chosen, "retrieval_empty": not chosen,
            "context_tokens": sum(tokens[p["chunk_id"]] for p in chosen),
            "evidence_over_budget": sum(tokens[c] for c in evidence) > budget,
            "timing_ms": 0.0}


class OracleRetrieval:
    """Stands in for longitudinal.SharedRetrieval: fixed oracle traces, no search."""

    def __init__(self, traces: dict[str, dict]):
        self.traces = traces

    def get(self, encounter) -> dict:
        return self.traces[encounter.encounter_id]


def frozen_selected(root: Path) -> dict[str, list[dict]]:
    """encounter_id -> the frozen run's arm-B passages (shared by L10 and L11)."""
    from glp1rag.longitudinal import read_traces

    out: dict[str, list[dict]] = {}
    for run in FROZEN_RUNS:
        for eid, trace in read_traces(Path(root) / run / "retrieval.jsonl").items():
            out.setdefault(eid, trace["selected"])
    return out


def load_chunks(path: Path, expected_hash: str) -> dict[str, dict]:
    chunks = [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]
    got = corpus_hash(chunks)
    if got != expected_hash:
        raise ValueError(f"corpus hash {got} differs from the index manifest {expected_hash}")
    return {c["chunk_id"]: c for c in chunks}


def plan(trajectories, encounter_ids: list[str], repeats: int) -> list[tuple]:
    """(trajectory, encounter, oracle arm, repeat) in repeat, encounter, arm order."""
    keep = set(encounter_ids)
    return [(t, e, arm, rep) for rep in range(1, repeats + 1) for t in trajectories
            for e in t.encounters if e.encounter_id in keep for arm in ARMS]


def rename(record: dict, arm: str, run_id: str) -> dict:
    """A record made by longitudinal._one under the 2x2 arm, relabelled as its oracle arm."""
    return {**record, "arm": arm, "rendered_as": ARMS[arm], "oracle_version": VERSION,
            "record_id": f"{run_id}:{record['encounter_id']}:{arm}:r{record['repeat_id']}"}


def add_run_oracle_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--cases", default="data/cases/trajectories.jsonl")
    p.add_argument("--references", default="data/cases/references.jsonl")
    p.add_argument("--repeats", type=int, default=2)
    p.add_argument("--run-id", default=f"{VERSION}-2026-10-01")
    p.add_argument("--dry-estimate", action="store_true", help="print call/cost estimate only")
    p.add_argument("--confirm-spend", action="store_true", help="required for the paid run")
    p.add_argument("--max-spend-usd", type=float, default=None)


def cmd_run_oracle(cfg: PilotConfig, args: argparse.Namespace) -> int:
    from glp1rag.cases import load_trajectories
    from glp1rag.freeze import FreezeMismatch, check_frozen
    from glp1rag.generate import GeneratorConfigError, make_generator
    from glp1rag.longitudinal import LongDeps, _manifest, _one, estimate_2x2
    from glp1rag.models import make_token_counter
    from glp1rag.runner import read_records
    from glp1rag.spend import (
        LEDGER_NAME,
        SpendGuard,
        SpendRefused,
        SpendStop,
        preflight,
        read_study_cap,
    )

    root = cfg.root
    try:
        freeze_hash = check_frozen(root)  # the frozen templates and modules are unchanged
    except FreezeMismatch as e:
        print(f"run refused: {e}", file=sys.stderr)
        return 2
    frozen_manifest = json.loads((root / FROZEN_RUNS[0] / "manifest.json").read_text())
    gen_cfg = cfg.generator
    if stable_hash(gen_cfg) != frozen_manifest["generator_config_hash"]:
        print("run refused: the active generator differs from the frozen run's",
              file=sys.stderr)
        return 2
    index_manifest = json.loads(cfg.path("index_manifest").read_text())
    chunks = load_chunks(cfg.path("chunks"), index_manifest["corpus_hash"])
    cases_path = root / args.cases
    trajectories = [t for t in load_trajectories(cases_path) if t.split == "test"]
    references = [json.loads(line) for line in (root / args.references).read_text().splitlines()
                  if line.strip()]
    refs = {r["encounter_id"]: r for r in references}
    encounters = primary_encounters(references, trajectories)
    count_tokens = make_token_counter(cfg.chunking.tokenizer)
    selected = frozen_selected(root)
    traces = {e: oracle_selection(refs[e], selected[e], chunks, count_tokens,
                                  cfg.retrieval.final_k, cfg.retrieval.context_token_budget)
              for e in encounters}

    run_id = args.run_id
    run_dir = root / "runs" / "exploratory" / run_id
    todo = plan(trajectories, encounters, args.repeats)
    done = {(r["encounter_id"], r["arm"], r["repeat_id"]) for r in read_records(run_dir)} \
        if (run_dir / "records.jsonl").exists() else set()
    todo = [x for x in todo if (x[1].encounter_id, x[2], x[3]) not in done]
    est = estimate_2x2([(t, e, ARMS[a], r, None) for t, e, a, r in todo], gen_cfg,
                       cfg.retrieval, cfg.path("prompts_dir"))
    est.update(label=LABEL, encounters=len(encounters), triples_skipped=len(done),
               calls_by_arm=dict(Counter(x[2] for x in todo)))
    if args.dry_estimate:
        print(json.dumps(est, indent=2))
        return 0
    ledger = root / "runs" / LEDGER_NAME
    cap = read_study_cap(Path(args.config))
    try:
        preflight(command="run-oracle", calls=est["calls"], estimated_usd=est["cost_usd_assumed"],
                  cap_usd=cap, ledger=ledger, confirm_spend=args.confirm_spend, details=est)
    except SpendRefused as e:
        print(f"{e}", file=sys.stderr)
        return 2
    try:
        generator = make_generator(gen_cfg)
    except GeneratorConfigError as e:
        print(f"cannot start live run: {e}", file=sys.stderr)
        return 2
    guard = SpendGuard(ledger=ledger, cap_usd=cap, command="run-oracle", run_id=run_id,
                       max_spend_usd=args.max_spend_usd)
    settings = {"oracle_version": VERSION, "label": LABEL,
                "retrieval": dataclasses.asdict(cfg.retrieval),
                "chunking_tokenizer": cfg.chunking.tokenizer,
                "index_manifest": index_manifest, "frozen_runs": list(FROZEN_RUNS),
                "generator_profile": cfg.generator_active}

    def no_search(question, arm):
        raise RuntimeError("the oracle arms never search")

    deps = LongDeps(retrieve_fn=no_search, generator=generator,
                    prompts_dir=cfg.path("prompts_dir"),
                    corpus_hash=index_manifest["corpus_hash"], settings=settings, root=root,
                    guard=guard)
    manifest = _manifest(run_id, deps, "test", list(ARMS), args.repeats, trajectories,
                         cases_path, freeze_hash, "exploratory")
    manifest.update(label=LABEL, oracle_version=VERSION, arms_rendered_as=ARMS,
                    encounter_ids=encounters,
                    traces_hash=hashlib.sha256(json.dumps(traces, sort_keys=True).encode())
                    .hexdigest())
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
    with (run_dir / "oracle_traces.jsonl").open("w") as f:
        for eid in encounters:
            f.write(json.dumps({"encounter_id": eid, "trace": traces[eid]},
                               ensure_ascii=False) + "\n")
    shared, statuses, stop = OracleRetrieval(traces), Counter(), None
    with (run_dir / "records.jsonl").open("a") as out:
        for i, (traj, enc, arm, rep) in enumerate(todo):
            try:
                record = _one(traj, enc, ARMS[arm], rep, None, run_id, manifest, deps, shared,
                              None)
            except SpendStop as e:
                stop = f"{e}; {len(todo) - i} triples not attempted"
                break
            record = rename(record, arm, run_id)
            statuses[record["status"]] += 1
            out.write(json.dumps(record, ensure_ascii=False) + "\n")
            out.flush()
    summary = {"run_id": run_id, "run_dir": str(run_dir), "label": LABEL,
               "new_by_status": dict(statuses),
               "by_status": dict(Counter(r["status"] for r in read_records(run_dir))),
               "spend_stop": stop, "spend": guard.status()}
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))
    return 3 if stop else 0
