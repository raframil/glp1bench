"""Arms B and C: candidate generation, RRF fusion, reranking and selection.

B (ordinary RAG): no metadata filters.
C (metadata-informed RAG, policy v0): hard filters on jurisdiction (when the question states
one), products resolved from the question text/product_context (document-level), and current
version; then an audience quota over the reranked list. Same query, candidate pool, reranker,
k and token budget as B. No passage outside the filters is ever added.
"""

from __future__ import annotations

import dataclasses
import time
from collections.abc import Callable
from dataclasses import dataclass

from glp1rag.config import Retrieval
from glp1rag.models import TOKEN_RE
from glp1rag.questions import Question
from glp1rag.store import Filters, Hit


@dataclass(frozen=True)
class AliasTable:
    brands: dict[str, tuple[str, ...]]
    ingredients: dict[str, tuple[str, ...]]
    dosage_form: dict[str, str]
    out_of_corpus: frozenset[str]
    oral_terms: frozenset[str]
    injection_terms: frozenset[str]


@dataclass(frozen=True)
class Routing:
    status: str  # resolved | product_unresolved | product_not_in_corpus
    product_ids: tuple[str, ...] | None
    brand_mentions: tuple[str, ...]
    ingredient_mentions: tuple[str, ...]
    out_of_corpus_mentions: tuple[str, ...]
    formulation: str | None
    jurisdiction_filter: str = "none"


def build_alias_table(sources: dict) -> AliasTable:
    brands: dict[str, list[str]] = {}
    ingredients: dict[str, list[str]] = {}
    for p in sources["products"]:
        brands.setdefault(p["brand"].lower(), []).append(p["product_id"])
        ingredients.setdefault(p["ingredient"].lower(), []).append(p["product_id"])
    r = sources["routing"]
    return AliasTable(
        brands={k: tuple(sorted(v)) for k, v in brands.items()},
        ingredients={k: tuple(sorted(v)) for k, v in ingredients.items()},
        dosage_form={p["product_id"]: p["dosage_form"] for p in sources["products"]},
        out_of_corpus=frozenset(r["out_of_corpus_names"]),
        oral_terms=frozenset(r["oral_terms"]), injection_terms=frozenset(r["injection_terms"]))


def resolve_products(text: str, product_context: str | None, table: AliasTable) -> Routing:
    words = set(TOKEN_RE.findall(f"{text} {product_context or ''}".lower()))
    brands = tuple(sorted(b for b in table.brands if b in words))
    ingredients = tuple(sorted(i for i in table.ingredients if i in words))
    outside = tuple(sorted(table.out_of_corpus & words))
    oral, inj = bool(words & table.oral_terms), bool(words & table.injection_terms)
    formulation = "oral" if oral and not inj else "injection" if inj and not oral else None
    source = [table.brands[b] for b in brands] or [table.ingredients[i] for i in ingredients]
    products = sorted({p for group in source for p in group})
    if products and formulation:
        form = "tablets" if formulation == "oral" else "injection"
        narrowed = [p for p in products if table.dosage_form[p] == form]
        products = narrowed or products
    if products:
        status = "resolved"
    elif outside:
        status = "product_not_in_corpus"
    else:
        status = "product_unresolved"
    return Routing(status=status, product_ids=tuple(products) or None, brand_mentions=brands,
                   ingredient_mentions=ingredients, out_of_corpus_mentions=outside,
                   formulation=formulation)


def rrf(dense: list[Hit], lexical: list[Hit], k: int) -> list[dict]:
    """Reciprocal rank fusion; ties broken by chunk_id."""
    cands: dict[str, dict] = {}
    for kind, hits in (("dense", dense), ("lexical", lexical)):
        for h in hits:
            c = cands.setdefault(h.chunk_id, {
                "chunk_id": h.chunk_id, "metadata": h.metadata, "retrieval_text": h.retrieval_text,
                "dense_rank": None, "dense_score": None, "lexical_rank": None,
                "lexical_score": None, "rrf_score": 0.0})
            c[f"{kind}_rank"], c[f"{kind}_score"] = h.rank, h.score
            c["rrf_score"] += 1.0 / (k + h.rank)
    return sorted(cands.values(), key=lambda c: (-c["rrf_score"], c["chunk_id"]))


def audience_quota(ranked: list[dict], audience: str, k: int, matched_slots: int) -> list[dict]:
    """Up to `matched_slots` audience-matched passages first, then the best remaining by rank."""
    matched = [c for c in ranked if c["audience"] == audience][:matched_slots]
    chosen_ids = {c["chunk_id"] for c in matched}
    rest = [c for c in ranked if c["chunk_id"] not in chosen_ids][:max(0, k - len(matched))]
    return matched + rest


def retrieve(question: Question, arm: str, searcher, scorer, rcfg: Retrieval, table: AliasTable,
             count_tokens: Callable[[str], int]) -> dict:
    start = time.perf_counter()
    query = f"{question.text} {question.product_context}" if question.product_context \
        else question.text
    routing = None
    filters = Filters()
    if arm == "C":
        routing = resolve_products(question.text, question.product_context, table)
        jurisdiction = None if question.target_jurisdiction == "unknown" \
            else question.target_jurisdiction
        routing = dataclasses.replace(routing, jurisdiction_filter=jurisdiction or "none")
        filters = Filters(jurisdiction=jurisdiction, product_ids=routing.product_ids,
                          current_only=True)
    elif arm != "B":
        raise ValueError(f"retrieval is only defined for arms B and C, not {arm!r}")

    fused = rrf(searcher.dense(query, rcfg.dense_top_k, filters),
                searcher.lexical(query, rcfg.lexical_top_k, filters), rcfg.rrf_k)
    for c in fused:
        c["audience"] = c["metadata"]["audience"]
        c["rerank_score"] = c["rerank_rank"] = c["duplicate_of"] = None
        c["status"] = "not_reranked"
    pool = fused[:rcfg.rerank_top_n]
    scores = scorer.score(query, [c["retrieval_text"] for c in pool]) if pool else []
    for c, s in zip(pool, scores, strict=True):
        c["rerank_score"] = float(s)
    reranked = sorted(pool, key=lambda c: (-c["rerank_score"], c["chunk_id"]))
    unique = []
    kept_by_text: dict[str, str] = {}
    for i, c in enumerate(reranked, 1):
        c["rerank_rank"] = i
        text_hash = c["metadata"].get("text_sha256")
        if text_hash and text_hash in kept_by_text:  # identical passage text: one slot only
            c["status"], c["duplicate_of"] = "duplicate", kept_by_text[text_hash]
            continue
        if text_hash:
            kept_by_text[text_hash] = c["chunk_id"]
        c["status"] = "rank_below_k"
        unique.append(c)
    chosen = (audience_quota(unique, question.audience, rcfg.final_k,
                             rcfg.audience_matched_slots)
              if arm == "C" else unique[:rcfg.final_k])
    chosen = sorted(chosen, key=lambda c: c["rerank_rank"])
    tokens = {c["chunk_id"]: count_tokens(c["metadata"]["text"]) for c in chosen}
    while chosen and sum(tokens[c["chunk_id"]] for c in chosen) > rcfg.context_token_budget:
        chosen.pop()["status"] = "dropped_budget"
    for c in chosen:
        c["status"] = "selected"

    selected = []
    for i, c in enumerate(chosen, 1):
        m = c["metadata"]
        selected.append({"label": f"E{i}", "chunk_id": c["chunk_id"], "doc_id": m["doc_id"],
                         "title": m["title"], "section_path": m["section_path"],
                         "page_start": m["page_start"], "page_end": m["page_end"],
                         "audience": m["audience"], "jurisdiction": m["jurisdiction"],
                         "version_date": m["version_date"], "spl_version": m.get("spl_version"),
                         "section_code": m.get("section_code"),
                         "effective_time": m.get("effective_time"),
                         "product_ids": m["product_ids"], "text": m["text"]})
    candidates = [{**{k: c[k] for k in ("chunk_id", "audience", "dense_rank", "dense_score",
                                        "lexical_rank", "lexical_score", "rrf_score",
                                        "rerank_score", "rerank_rank", "status",
                                        "duplicate_of")},
                   "eligible": True} for c in fused]
    timing_ms = round((time.perf_counter() - start) * 1000, 2)
    audit_start = time.perf_counter()
    kept_ids = {c["chunk_id"] for c in fused}
    filtered_out = _eligibility_audit(query, searcher, rcfg, filters, kept_ids)
    return {"arm": arm, "query": query,
            "routing": dataclasses.asdict(routing) if routing else None,
            "filters": dataclasses.asdict(filters), "candidates": candidates,
            "filtered_out": filtered_out, "selected": selected, "retrieval_empty": not selected,
            "context_tokens": sum(tokens[c["chunk_id"]] for c in chosen),
            "timing_ms": timing_ms,
            "audit_timing_ms": round((time.perf_counter() - audit_start) * 1000, 2)}


def exclusion_reasons(filters: Filters, meta: dict) -> list[str]:
    reasons = []
    if filters.jurisdiction is not None and meta["jurisdiction"] != filters.jurisdiction:
        reasons.append("jurisdiction")
    if filters.product_ids is not None and not set(filters.product_ids) & set(meta["product_ids"]):
        reasons.append("product")
    if filters.current_only and not meta["is_current_version"]:
        reasons.append("not_current_version")
    return reasons


def _eligibility_audit(query: str, searcher, rcfg: Retrieval, filters: Filters,
                       kept: set[str]) -> list[dict]:
    """Candidates the unfiltered pool would have offered but the filters excluded.

    Audit only: it never changes selection, and its time is reported separately.
    """
    if filters.is_empty():
        return []
    pool: dict[str, dict] = {}
    for kind, hits in (("dense", searcher.dense(query, rcfg.dense_top_k, Filters())),
                       ("lexical", searcher.lexical(query, rcfg.lexical_top_k, Filters()))):
        for h in hits:
            if h.chunk_id in kept:
                continue
            entry = pool.setdefault(h.chunk_id, {"chunk_id": h.chunk_id, "dense_rank": None,
                                                 "lexical_rank": None,
                                                 "reasons": exclusion_reasons(filters, h.metadata)})
            entry[f"{kind}_rank"] = h.rank
    return sorted(pool.values(), key=lambda e: (min(r for r in (e["dense_rank"], e["lexical_rank"])
                                                    if r is not None), e["chunk_id"]))
