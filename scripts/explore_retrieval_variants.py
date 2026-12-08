"""Post-freeze diagnostic D8 (pre-specified as plan entry D8,
"Reviewer revision (2026-10-13)"): anatomy of the retrieval misses, and two retrieval-only
variants that use the patient's context, on the 48 label-grounded semaglutide test encounters.

(a) Miss anatomy from the frozen traces: where the first reference evidence chunk ranked among
    the reranked candidates, the share of the selected passages from the patient's own label,
    and whether a passage from another label carries the SPL section code of a reference chunk.
(b) Re-runs the frozen retrieval on the frozen index (it must reproduce the frozen top 6 before
    anything else runs), then the variants "product_filter" and "product_query"
    (glp1rag.retrieval_variants), and applies the D12 gate.

Retrieval only, on the local index (the `db` service of docker-compose.yml). Nothing is generated
or judged and no provider is called. Usage:

    PYTHONPATH=src .venv/bin/python scripts/explore_retrieval_variants.py \
        --out-dir runs/exploratory/retrieval-variants-2026-10-13
"""
import argparse
import dataclasses
import json
import os
import sys
from pathlib import Path

from explore_retrieval_hit import evidence_recall, primary_encounters, read_jsonl

ROOT = Path(__file__).resolve().parents[1]
FROZEN_RUN = ROOT / "runs/frozen/final-2026-09-30"
RECORD_RUNS = [FROZEN_RUN, ROOT / "runs/frozen/final-2026-09-30-retry1"]
K = 6
GATE_MIN_HITS = 34  # D12 gate, fixed in the plan before this script ran
TOP, MID, OUT = "top_6", "ranks_7_20", "not_in_20_reranked"


def evidence_ids(ref: dict) -> set[str]:
    return {x["chunk_id"] for i in ref["items"] for x in i.get("evidence", [])}


def selected_ids(trace: dict) -> list[str]:
    return [p["chunk_id"] for p in trace["selected"][:K]]


def recall_at_k(trace: dict, evidence: set[str]) -> float:
    return len(evidence & set(selected_ids(trace))) / len(evidence) if evidence else 0.0


def evidence_rank_class(trace: dict, evidence: set[str]) -> dict:
    """Where the best-ranked reference evidence chunk sits.

    top_6: one is among the selected passages (the frozen hit rule). ranks_7_20: none is
    selected, but one was among the reranked candidates. not_in_20_reranked: none was reranked.
    """
    reranked = [c for c in trace["candidates"]
                if c["chunk_id"] in evidence and c["rerank_rank"] is not None]
    best = min(reranked, key=lambda c: c["rerank_rank"], default=None)
    if evidence & set(selected_ids(trace)):
        cls = TOP
    elif best is not None:
        cls = MID
    else:
        cls = OUT
    return {"class": cls, "best_rerank_rank": best["rerank_rank"] if best else None,
            "best_status": best["status"] if best else None}


def own_label_share(trace: dict, label_doc_id: str) -> float | None:
    passages = trace["selected"][:K]
    return (sum(p["doc_id"] == label_doc_id for p in passages) / len(passages)
            if passages else None)


def other_label_same_section(trace: dict, label_doc_id: str, codes: set[str]) -> list[str]:
    """Selected passages from another label whose SPL section code is a reference chunk's."""
    return [p["chunk_id"] for p in trace["selected"][:K]
            if p["doc_id"] != label_doc_id and p.get("section_code") in codes]


def anatomy(trace: dict, ref: dict, label_doc_id: str, section_code: dict[str, str]) -> dict:
    evidence = evidence_ids(ref)
    codes = {section_code[c] for c in evidence if section_code.get(c)}
    same = other_label_same_section(trace, label_doc_id, codes)
    return {**evidence_rank_class(trace, evidence), "recall_at_6": recall_at_k(trace, evidence),
            "own_label_share": own_label_share(trace, label_doc_id),
            "n_selected": len(trace["selected"][:K]), "reference_section_codes": sorted(codes),
            "other_label_same_section": bool(same), "other_label_same_section_chunks": same}


def summarize_group(rows: list[dict]) -> dict:
    shares = [r["own_label_share"] for r in rows if r["own_label_share"] is not None]
    return {"n": len(rows),
            "rank_class": {c: sum(r["class"] == c for r in rows) for c in (TOP, MID, OUT)},
            "mean_own_label_share": sum(shares) / len(shares) if shares else None,
            "n_any_own_label_passage": sum(bool(r["own_label_share"]) for r in rows),
            "n_other_label_same_section": sum(r["other_label_same_section"] for r in rows)}


def variant_summary(recalls: dict[str, float]) -> dict:
    return {"n": len(recalls), "hits": sum(v > 0 for v in recalls.values()),
            "evidence_recall_at_6": sum(recalls.values()) / len(recalls)}


def choose_variant(summaries: dict[str, dict], min_hits: int = GATE_MIN_HITS) -> dict:
    """D12 gate: the variant with more hits; it passes only with at least `min_hits` hits.

    Tie-break (not in the plan, fixed here before the run): higher evidence recall at 6, then
    the order of VARIANTS.
    """
    order = list(summaries)
    chosen = max(order, key=lambda v: (summaries[v]["hits"], summaries[v]["evidence_recall_at_6"],
                                       -order.index(v)))
    tied = [v for v in order if summaries[v]["hits"] == summaries[chosen]["hits"]]
    return {"chosen_variant": chosen, "chosen_hits": summaries[chosen]["hits"],
            "min_hits": min_hits, "gate_passed": summaries[chosen]["hits"] >= min_hits,
            "tie_on_hits": len(tied) > 1}


def _write_traces(path: Path, traces: dict[str, dict]) -> None:
    """Same row format as a run's retrieval.jsonl (longitudinal.read_traces reads it)."""
    path.write_text("".join(json.dumps({"encounter_id": e, "trace": t}, ensure_ascii=False) + "\n"
                            for e, t in traces.items()))


def _check_frozen_settings(cfg, manifest: dict) -> None:
    s = manifest["settings"]
    current = {"retrieval": dataclasses.asdict(cfg.retrieval),
               "embedding": dataclasses.asdict(cfg.embedding),
               "reranker": dataclasses.asdict(cfg.reranker),
               "chunking": dataclasses.asdict(cfg.chunking)}
    for key, value in current.items():
        if value != s[key]:
            raise SystemExit(f"config {key} differs from the frozen manifest: {value} != {s[key]}")
    index = json.loads(cfg.path("index_manifest").read_text())
    if index["corpus_hash"] != manifest["corpus_hash"]:
        raise SystemExit("the index manifest's corpus hash differs from the frozen run's")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--out-dir", required=True)
    args = p.parse_args()

    from dotenv import dotenv_values

    from glp1rag.acquire import load_sources
    from glp1rag.cases import load_trajectories
    from glp1rag.cli import retrieval_deps
    from glp1rag.config import load_config
    from glp1rag.longitudinal import read_traces
    from glp1rag.retrieval_variants import VARIANTS, retrieve_frozen, retrieve_variant

    cfg = load_config(ROOT / "config/pilot.toml")
    manifest = json.loads((FROZEN_RUN / "manifest.json").read_text())
    _check_frozen_settings(cfg, manifest)
    password = dotenv_values(ROOT / ".env").get(cfg.database.password_env)  # DB password only
    if password:
        os.environ.setdefault(cfg.database.password_env, password)

    refs = {r["encounter_id"]: r for r in read_jsonl(ROOT / "data/cases/references.jsonl")}
    traj_rows = {e["encounter_id"]: t for t in read_jsonl(ROOT / "data/cases/trajectories.jsonl")
                 for e in t["encounters"]}
    encounters = primary_encounters(refs, traj_rows)
    by_eid = {e.encounter_id: (t, e) for t in load_trajectories(ROOT / manifest["cases_file"])
              for e in t.encounters}
    section_code = {c["chunk_id"]: c.get("section_code")
                    for c in read_jsonl(cfg.path("chunks"))}
    frozen = read_traces(FROZEN_RUN / "retrieval.jsonl")

    # The frozen hit rule, cross-checked against the frozen L10 records.
    records = [r for run in RECORD_RUNS for r in read_jsonl(run / "records.jsonl")
               if r["status"] == "fresh"]
    record_recall = evidence_recall(records, refs, encounters)
    frozen_recall = {e: recall_at_k(frozen[e], evidence_ids(refs[e])) for e in encounters}
    if record_recall != frozen_recall:
        raise SystemExit("retrieval.jsonl and the frozen L10 records disagree on recall at 6")

    # (a) Miss anatomy.
    rows = {}
    for e in encounters:
        traj = traj_rows[e]
        rows[e] = {"encounter_id": e, "product_id": traj["product_id"],
                   "label_doc_id": traj["label_doc_id"],
                   "frozen_hit": frozen_recall[e] > 0, "frozen_selected": selected_ids(frozen[e]),
                   "frozen_anatomy": anatomy(frozen[e], refs[e], traj["label_doc_id"],
                                             section_code)}
    groups = {g: summarize_group([r["frozen_anatomy"] for r in rows.values()
                                  if r["frozen_hit"] == (g == "hit")]) for g in ("hit", "miss")}

    # (b) Reproduction of the frozen configuration, then the two variants.
    searcher, scorer, table, count_tokens = retrieval_deps(cfg)
    products = load_sources(cfg.path("sources"))["products"]
    out = ROOT / args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    rerun = {e: retrieve_frozen(by_eid[e][1], searcher, scorer, cfg.retrieval, table,
                                count_tokens) for e in encounters}
    _write_traces(out / "traces-frozen-rerun.jsonl", rerun)
    matches = {e: selected_ids(rerun[e]) == rows[e]["frozen_selected"] for e in encounters}
    for e in encounters:
        rows[e]["rerun_matches_frozen_top6"] = matches[e]
    reproduction = {"n": len(matches), "matched": sum(matches.values()),
                    "match_rate": sum(matches.values()) / len(matches),
                    "rule": "identical ordered chunk ids of the selected passages (top 6)",
                    "mismatched": sorted(e for e, ok in matches.items() if not ok)}
    report = {
        "label": "EXPLORATORY post-freeze diagnostic D8 (pre-specified 2026-10-13); retrieval "
                 "only, synthetic cases, nothing generated or judged",
        "frozen_run": manifest["run_id"], "corpus_hash": manifest["corpus_hash"],
        "settings": {k: manifest["settings"][k]
                     for k in ("retrieval", "embedding", "reranker", "chunking")},
        "n_encounters": len(encounters),
        "hit_rule": f"hit = any reference evidence chunk among the top {K} selected passages",
        "frozen": variant_summary(frozen_recall),
        "miss_anatomy": {"rank_classes": {TOP: "a reference evidence chunk is selected",
                                          MID: "none selected; one among the 20 reranked",
                                          OUT: "none among the 20 reranked"},
                         "hits_vs_misses": groups},
        "reproduction": reproduction,
    }
    if reproduction["matched"] != reproduction["n"]:
        report["stopped"] = "the frozen configuration did not reproduce; variants not run"
        _finish(out, report, rows)
        print(json.dumps(report["reproduction"], indent=1))
        return 1

    summaries = {}
    for v in VARIANTS:
        traces = {e: retrieve_variant(v, *by_eid[e], searcher, scorer, cfg.retrieval, table,
                                      products, count_tokens) for e in encounters}
        _write_traces(out / f"traces-{v}.jsonl", traces)
        recalls = {e: recall_at_k(traces[e], evidence_ids(refs[e])) for e in encounters}
        summaries[v] = variant_summary(recalls)
        for e in encounters:
            t = traces[e]
            rows[e][v] = {"query": t["query"], "product_ids": t["routing"]["product_ids"],
                          "filters": t["filters"], "selected": selected_ids(t),
                          "recall_at_6": recalls[e], "hit": recalls[e] > 0,
                          "anatomy": anatomy(t, refs[e], rows[e]["label_doc_id"], section_code)}
    gate = choose_variant(summaries)
    gate["chosen_passages"] = f"traces-{gate['chosen_variant']}.jsonl"
    report.update(variants=summaries, variant_definitions={
        "product_filter": "products resolved by the frozen alias table from the L11 history "
                          "block plus the message, as a product-only filter; query = message",
        "product_query": "no filter; query = message + '; '-joined label-style names "
                         "('BRAND (ingredient) dosage_form') of the same resolved products",
        "fallback": "no product resolved: frozen arm-B retrieval (no filter, message as query)"},
        d12_gate=gate)
    _finish(out, report, rows)
    print(json.dumps({k: report[k] for k in ("frozen", "reproduction", "variants", "d12_gate")},
                     indent=1))
    return 0


def _finish(out: Path, report: dict, rows: dict[str, dict]) -> None:
    (out / "report.json").write_text(json.dumps(report, indent=1) + "\n")
    (out / "encounters.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows.values()))


if __name__ == "__main__":
    sys.exit(main())
