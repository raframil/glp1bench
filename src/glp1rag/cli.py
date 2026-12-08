"""Command-line entry point: glp1rag <stage> [options]."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from glp1rag.config import PilotConfig, load_config


def _utcnow() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def cmd_acquire(cfg: PilotConfig, args: argparse.Namespace) -> int:
    from glp1rag.acquire import acquire, load_sources

    sources = load_sources(cfg.path("sources"))["sources"]
    new = acquire(sources, cfg.path("raw_dir"), cfg.path("manifest"), root=cfg.root,
                  refresh=args.refresh)
    for rec in new:
        print(f"{rec['acquisition_status']:9} {rec['source_id']:30} {rec['doc_id'] or '-'} "
              f"{rec['error'] or ''}")
    print(f"{len(new)} new manifest record(s); manifest: {cfg.paths.manifest}")
    return 1 if any(r["acquisition_status"] == "failed" for r in new) else 0


def make_chunker(cfg: PilotConfig):
    from docling_core.transforms.chunker.tokenizer.huggingface import HuggingFaceTokenizer
    from transformers import AutoTokenizer

    from glp1rag import chunking

    tok = HuggingFaceTokenizer(tokenizer=AutoTokenizer.from_pretrained(cfg.chunking.tokenizer),
                               max_tokens=cfg.chunking.max_tokens)
    return chunking.make_chunker(tok)


def cmd_extract(cfg: PilotConfig, args: argparse.Namespace) -> int:
    from docling_core.types.doc import DoclingDocument

    from glp1rag.acquire import current_documents, load_sources
    from glp1rag.chunking import chunk_document, find_patient_boundary, spl_locator
    from glp1rag.extract import (
        all_revision_dates,
        convert,
        docling_versions,
        extraction_settings,
        find_version_date,
    )
    from glp1rag.spl import parse_spl

    sources = load_sources(cfg.path("sources"))
    products = {p["product_id"]: p for p in sources["products"]}
    by_source = {s["source_id"]: s for s in sources["sources"]}
    titles = {sid: src["title"] for sid, src in by_source.items()}
    out_dir = cfg.path("extracted_dir")
    chunker = make_chunker(cfg)
    report_path = cfg.path("extraction_report")
    previous = ({d["doc_id"]: d for d in json.loads(report_path.read_text())["documents"]}
                if report_path.exists() else {})
    report_docs, all_chunks, failed = [], [], 0
    for rec in sorted(current_documents(cfg.path("manifest")), key=lambda r: r["doc_id"]):
        if not by_source.get(rec["source_id"], {}).get("indexed", True):
            report_docs.append({"doc_id": rec["doc_id"], "source_id": rec["source_id"],
                                "format": rec.get("format", "pdf"), "status": "not_indexed"})
            continue
        if rec.get("format") == "spl":
            entry, chunks = _extract_spl(cfg, rec, products, chunker, titles, out_dir,
                                         parse_spl, spl_locator, chunk_document)
            report_docs.append(entry)
            all_chunks.extend(chunks)
            continue
        json_path = out_dir / f"{rec['doc_id']}.json"
        if json_path.exists() and not args.force:
            entry = {**previous.get(rec["doc_id"], {"doc_id": rec["doc_id"], "status": "unknown",
                                                     "errors": []}), "reused_conversion": True}
        else:
            print(f"converting {rec['doc_id']} ...", flush=True)
            entry = convert(cfg.root / rec["raw_path"], out_dir, rec["doc_id"])
            if not json_path.exists():
                failed += 1
                report_docs.append(entry)
                continue
            for key in ("json_path", "md_path"):
                entry[key] = str(Path(entry[key]).resolve().relative_to(cfg.root))
        doc = DoclingDocument.load_from_json(json_path)
        text = doc.export_to_text()
        version_date = find_version_date(text)
        chunks, rule = chunk_document(doc, rec, products, chunker, title=titles[rec["source_id"]],
                                      version_date=version_date)
        page, heading, _ = find_patient_boundary(doc)
        counts = Counter(c["audience"] for c in chunks)
        entry.update(source_id=rec["source_id"], page_count=doc.num_pages(),
                     table_count=len(doc.tables), version_date=version_date,
                     all_revision_dates=all_revision_dates(text), chunk_count=len(chunks),
                     patient_chunks=counts["patient"], professional_chunks=counts["professional"],
                     audience_rule=rule, patient_boundary_page=page,
                     patient_boundary_heading=heading)
        report_docs.append(entry)
        all_chunks.extend(chunks)
    with cfg.path("chunks").open("w") as f:
        for c in all_chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    report = {"created_at": _utcnow(), "docling": docling_versions(),
              "settings": extraction_settings(),
              "chunker": {"type": "HybridChunker", "merge_peers": True,
                          "tokenizer": cfg.chunking.tokenizer,
                          "max_tokens": cfg.chunking.max_tokens},
              "documents": report_docs}
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    for d in report_docs:
        print(json.dumps({k: d.get(k) for k in ("doc_id", "format", "status", "chunk_count",
                                                 "patient_chunks", "version_date",
                                                 "audience_rule") if k in d}))
    print(f"{len(all_chunks)} chunks -> {cfg.paths.chunks}")
    return 1 if failed else 0


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def cmd_index(cfg: PilotConfig, args: argparse.Namespace) -> int:
    from glp1rag.models import make_embedder
    from glp1rag.store import build_index

    chunks = _read_jsonl(cfg.path("chunks"))
    manifest = build_index(chunks, cfg.database, make_embedder(cfg.embedding),
                           cfg.embedding.model, cfg.embedding.dim)
    manifest["embedding_provider"] = cfg.embedding.provider
    manifest["query_instruction"] = cfg.embedding.query_instruction
    cfg.path("index_manifest").write_text(json.dumps(manifest, indent=2))
    print(json.dumps(manifest, indent=2))
    return 0


def retrieval_deps(cfg: PilotConfig):
    """Searcher, scorer, alias table and token counter shared by arms B and C."""
    from glp1rag.acquire import load_sources
    from glp1rag.models import make_embedder, make_scorer, make_token_counter
    from glp1rag.retrieval import build_alias_table
    from glp1rag.store import PgSearcher, open_store

    store = open_store(cfg.database, cfg.embedding.dim)
    searcher = PgSearcher(store, make_embedder(cfg.embedding))
    return (searcher, make_scorer(cfg.reranker),
            build_alias_table(load_sources(cfg.path("sources"))),
            make_token_counter(cfg.chunking.tokenizer))


def cmd_retrieve(cfg: PilotConfig, args: argparse.Namespace) -> int:
    from glp1rag.questions import Question
    from glp1rag.retrieval import retrieve

    q = Question(question_id="adhoc", intent_group_id="adhoc", text=args.question,
                 input_language="en", output_language="en", target_jurisdiction=args.jurisdiction,
                 audience=args.audience, origin="author_written_synthetic", category="adhoc",
                 product_context=args.product_context, split="dev")
    searcher, scorer, table, count_tokens = retrieval_deps(cfg)
    for arm in args.arms.split(","):
        trace = retrieve(q, arm, searcher, scorer, cfg.retrieval, table, count_tokens)
        print(json.dumps(trace, ensure_ascii=False, indent=None if args.compact else 1))
    return 0


def cmd_run(cfg: PilotConfig, args: argparse.Namespace) -> int:
    import dataclasses

    from glp1rag.config import ConfigError, with_generator
    from glp1rag.generate import MockGenerator
    from glp1rag.questions import load_questions
    from glp1rag.retrieval import retrieve
    from glp1rag.runner import ResponseCache, RunDeps, estimate, run

    if args.generator:
        try:
            cfg = with_generator(cfg, args.generator)
        except ConfigError as e:
            print(f"{e}", file=sys.stderr)
            return 2
    questions = load_questions(Path(args.questions) if args.questions else cfg.path("questions"))
    arms = args.arms.split(",")
    mock = args.provider == "mock"
    gen_cfg = dataclasses.replace(cfg.generator, provider="mock") if mock else cfg.generator
    est = estimate(questions, arms, args.repeats, gen_cfg, cfg.retrieval,
                   cfg.path("prompts_dir"))
    est["generator_profile"] = cfg.generator_active
    if args.dry_estimate:
        print(json.dumps(est, indent=2))
        return 0
    if mock:
        generator = MockGenerator()
    else:
        print(json.dumps(est, indent=2))  # always shown before any paid request
        if not args.confirm_spend:
            print("Live generation sends paid API requests (it needs --confirm-spend), but live "
                  "A/B/C runs are retired; use `glp1rag run-2x2`.", file=sys.stderr)
            return 2
        # The static A/B/C pilot is out of the paper (AD-006) and this path does not go through
        # the study spend ledger (EXEC-05 to EXEC-07); live 2x2 generation uses run-2x2.
        print("Live A/B/C runs are retired: they are not covered by the spend ledger. "
              "Use `glp1rag run-2x2` for live generation.", file=sys.stderr)
        return 2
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
    deps = RunDeps(retrieve_fn=retrieve_fn, generator=generator,
                   prompts_dir=cfg.path("prompts_dir"), corpus_hash=index_manifest["corpus_hash"],
                   settings=settings)
    cache = ResponseCache.from_run_dirs([Path(d) for d in args.replay_from]) \
        if args.replay_from else None
    run_id = args.run_id or ("mock-" if mock else f"{cfg.generator_active}-") + \
        datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    summary = run(questions, arms, args.repeats, deps, cfg.path("runs_dir"), run_id=run_id,
                  cache=cache)
    print(json.dumps(summary, indent=2))
    return 0


def _load_run_records(run_dirs: list[str]) -> list[dict]:
    from glp1rag.runner import read_records

    records = [r for d in run_dirs for r in read_records(Path(d))]
    if not records:
        raise SystemExit(f"no run records found in {run_dirs}")
    return records


def cmd_export(cfg: PilotConfig, args: argparse.Namespace) -> int:
    from glp1rag.export import ExportRefused, export_sheets
    from glp1rag.questions import load_questions

    questions = {q.question_id: q for q in load_questions(
        Path(args.questions) if args.questions else cfg.path("questions"))}
    out = Path(args.out) if args.out else cfg.path("exports_dir") / datetime.now(UTC).strftime(
        "%Y%m%dT%H%M%SZ")
    try:
        result = export_sheets(_load_run_records(args.runs), questions, out, seed=args.seed,
                               view=args.view, allow_mock=args.allow_mock)
    except ExportRefused as e:
        print(f"export refused: {e}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    print(f"Give reviewers only {out / 'for_reviewers'}; keep {out / 'key'} withheld.")
    return 0


def cmd_analyze(cfg: PilotConfig, args: argparse.Namespace) -> int:
    from glp1rag.analysis import AnalysisRefused, analyze

    records = _load_run_records(args.runs) if args.runs else []
    try:
        report = analyze([Path(s) for s in args.sheets], Path(args.key), records, seed=args.seed,
                         n_boot=args.resamples, allow_mock=args.allow_mock)
    except AnalysisRefused as e:
        print(f"analysis refused: {e}", file=sys.stderr)
        return 2
    text = json.dumps(report, indent=2)
    if args.out:
        Path(args.out).write_text(text)
    print(text)
    return 0


def cmd_retrieval_metrics(cfg: PilotConfig, args: argparse.Namespace) -> int:
    from glp1rag.analysis import retrieval_metrics
    from glp1rag.questions import load_references

    refs = load_references(Path(args.references) if args.references else cfg.path("references"))
    print(json.dumps(retrieval_metrics(_load_run_records(args.runs), refs), indent=2))
    return 0


def cmd_validate_cases(cfg: PilotConfig, args: argparse.Namespace) -> int:
    from glp1rag.cases import validate

    chunks = _read_jsonl(cfg.root / args.chunks if args.chunks else cfg.path("chunks"))
    tan = json.loads((cfg.root / args.tan).read_text())
    report = validate(cfg.root / args.trajectories, cfg.root / args.references, chunks, tan)
    out = cfg.root / args.out
    out.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    for e in report["errors"]:
        print(f"{e['rule']} {e['where']}: {e['message']}")
    print(f"{len(report['errors'])} error(s); report written to {out}")
    return 1 if report["errors"] else 0


def cmd_freeze(cfg: PilotConfig, args: argparse.Namespace) -> int:
    from glp1rag.freeze import FreezeMismatch, check_frozen, write_freeze

    try:
        path = write_freeze(cfg.root, version=args.version)
    except FreezeMismatch as e:
        print(f"freeze refused: {e}", file=sys.stderr)
        return 2
    print(f"wrote {path.relative_to(cfg.root)} (sha256 {check_frozen(cfg.root, args.version)}); "
          f"tag the commit as freeze-{args.version}")
    return 0


def _extract_spl(cfg, rec, products, chunker, titles, out_dir, parse_spl, spl_locator,
                 chunk_document) -> tuple[dict, list[dict]]:
    from collections import Counter as _Counter

    label = parse_spl((cfg.root / rec["raw_path"]).read_bytes())
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path, md_path = out_dir / f"{rec['doc_id']}.json", out_dir / f"{rec['doc_id']}.md"
    label.doc.save_as_json(json_path)
    md_path.write_text(label.doc.export_to_markdown())
    chunks, rule = chunk_document(label.doc, rec, products, chunker,
                                  title=titles[rec["source_id"]],
                                  version_date=label.effective_date, locator=spl_locator(label))
    counts = _Counter(c["audience"] for c in chunks)
    entry = {"doc_id": rec["doc_id"], "source_id": rec["source_id"], "status": "success",
             "format": "spl", "setid": label.set_id, "spl_version": label.version,
             "spl_document_id": label.document_id, "effective_time": label.effective_time,
             "version_date": label.effective_date, "item_count": len(label.item_sections),
             "table_count": len(label.doc.tables), "layout_tables": label.layout_tables,
             "images": label.images, "skipped_sections": label.skipped_sections,
             "chunk_count": len(chunks), "patient_chunks": counts["patient"],
             "professional_chunks": counts["professional"], "audience_rule": rule,
             "json_path": str(json_path.resolve().relative_to(cfg.root)),
             "md_path": str(md_path.resolve().relative_to(cfg.root))}
    return entry, chunks


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="glp1rag", description=__doc__)
    parser.add_argument("--config", default="config/pilot.toml")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("acquire", help="download declared sources and record provenance")
    p.add_argument("--refresh", action="store_true", help="re-download already acquired sources")
    p.set_defaults(func=cmd_acquire)
    p = sub.add_parser("extract", help="Docling conversion, chunking, extraction report")
    p.add_argument("--force", action="store_true", help="re-run Docling even if JSON exists")
    p.set_defaults(func=cmd_extract)
    p = sub.add_parser("index", help="embed chunks and rebuild the pgvector table")
    p.set_defaults(func=cmd_index)
    p = sub.add_parser("retrieve", help="debug: show B/C retrieval traces for one question")
    p.add_argument("question")
    p.add_argument("--audience", choices=["patient", "professional"], default="patient")
    p.add_argument("--jurisdiction", default="US")
    p.add_argument("--product-context", default=None)
    p.add_argument("--arms", default="B,C")
    p.add_argument("--compact", action="store_true")
    p.set_defaults(func=cmd_retrieve)
    p = sub.add_parser("run", help="answer questions under arms A/B/C and write run records")
    p.add_argument("--generator", default=None,
                   help="generator profile from config/pilot.toml (default: generator.active)")
    p.add_argument("--provider", choices=["mock"], default=None,
                   help="'mock' = labelled placeholder answers for pipeline tests (no API calls)")
    p.add_argument("--questions", default=None, help="question JSONL (default from config)")
    p.add_argument("--arms", default="A,B,C")
    p.add_argument("--repeats", type=int, default=1)
    p.add_argument("--run-id", default=None, help="reuse to resume an existing run")
    p.add_argument("--replay-from", nargs="*", default=None,
                   help="prior run directories whose identical requests are replayed")
    p.add_argument("--dry-estimate", action="store_true", help="print call/cost estimate only")
    p.add_argument("--confirm-spend", action="store_true", help="required for paid live runs")
    p.set_defaults(func=cmd_run)
    p = sub.add_parser("export", help="masked rating sheets and a separate arm key")
    p.add_argument("--runs", nargs="+", required=True, help="run directories")
    p.add_argument("--seed", type=int, required=True, help="row-order and masked-id seed")
    p.add_argument("--view", choices=["clinical", "support", "both"], default="both")
    p.add_argument("--questions", default=None)
    p.add_argument("--out", default=None)
    p.add_argument("--allow-mock", action="store_true", help="pipeline tests only (rows: MOCK)")
    p.set_defaults(func=cmd_export)
    p = sub.add_parser("analyze", help="import completed rating sheets; paired contrasts")
    p.add_argument("--sheets", nargs="+", required=True, help="completed reviewer sheets")
    p.add_argument("--key", required=True, help="key CSV from the same export")
    p.add_argument("--runs", nargs="*", default=None, help="run dirs for failure accounting")
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--resamples", type=int, default=10_000)
    p.add_argument("--out", default=None)
    p.add_argument("--allow-mock", action="store_true")
    p.set_defaults(func=cmd_analyze)
    p = sub.add_parser("retrieval-metrics", help="evidence recall vs. unvalidated references")
    p.add_argument("--runs", nargs="+", required=True)
    p.add_argument("--references", default=None)
    p.set_defaults(func=cmd_retrieval_metrics)
    p = sub.add_parser("validate-cases", help="check the longitudinal case bank; JSON report")
    p.add_argument("--trajectories", default="data/cases/trajectories.jsonl")
    p.add_argument("--references", default="data/cases/references.jsonl")
    p.add_argument("--tan", default="data/cases/sources/tan2025_table1.json")
    p.add_argument("--chunks", default=None, help="chunk JSONL (default from config)")
    p.add_argument("--out", default="data/cases/validation_report.json")
    p.set_defaults(func=cmd_validate_cases)
    from glp1rag.longitudinal import add_run_2x2_args, cmd_run_2x2

    p = sub.add_parser("run-2x2", help="answer encounters under L00/L10/L01/L11; run records")
    add_run_2x2_args(p)
    p.set_defaults(func=cmd_run_2x2)
    from glp1rag.oracle import add_run_oracle_args, cmd_run_oracle

    p = sub.add_parser("run-oracle", help="EXPLORATORY post-freeze oracle arms O10/O11 (AD-018)")
    add_run_oracle_args(p)
    p.set_defaults(func=cmd_run_oracle)
    from glp1rag import instruction_arms, revision_judge, second_executor

    p = sub.add_parser("run-instruction-arms",
                       help="EXPLORATORY post-freeze D11 arms I10/I11 + anchors via OpenRouter")
    instruction_arms.add_args(p)
    p.set_defaults(func=instruction_arms.cmd_run_instruction_arms)
    p = sub.add_parser("run-second-executor",
                       help="EXPLORATORY post-freeze D15 second executor via OpenRouter")
    second_executor.add_args(p)
    p.set_defaults(func=second_executor.cmd_run_second_executor)
    p = sub.add_parser("judge-openrouter",
                       help="EXPLORATORY post-freeze judging via OpenRouter (D10, D11, D14)")
    revision_judge.add_args(p)
    p.set_defaults(func=revision_judge.cmd_judge_openrouter)
    from glp1rag.judge import add_judge_args, cmd_judge

    p = sub.add_parser("judge", help="blinded checklist judge: sync, batch-submit or batch-collect")
    add_judge_args(p)
    p.set_defaults(func=cmd_judge)
    from glp1rag import analysis2x2

    p = sub.add_parser("analyze-2x2",
                       help="paired 2x2 contrasts, strata, agreement (automated evaluation)")
    analysis2x2.add_analyze_arguments(p)
    p.set_defaults(func=analysis2x2.cmd_analyze_2x2)
    p = sub.add_parser("calibration-report",
                       help="judge sensitivity/specificity; CAL-07 effort rule")
    analysis2x2.add_calibration_arguments(p)
    p.set_defaults(func=analysis2x2.cmd_calibration_report)
    p = sub.add_parser("freeze", help="hash every frozen study input into data/freeze/")
    p.add_argument("--version", default="v1")
    p.set_defaults(func=cmd_freeze)
    return parser


def main(argv: list[str] | None = None) -> int:
    from dotenv import load_dotenv

    args = build_parser().parse_args(argv)
    cfg = load_config(Path(args.config))
    load_dotenv(cfg.root / ".env")
    return args.func(cfg, args)


if __name__ == "__main__":
    sys.exit(main())
