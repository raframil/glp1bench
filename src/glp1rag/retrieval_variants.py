"""Retrieval-only variants that use the patient's context (post-freeze diagnostic D8).

Both variants run the frozen arm-B pipeline of `retrieval.retrieve` unchanged (same candidate
pool sizes, RRF, reranker top n, k and token budget); only the query or the eligibility filter
differs:

- "product_filter": products resolved by the frozen alias table from the message plus the
  history block rendered for L11, used as a hard product filter; the query is the message.
- "product_query": no filter; the query is the message plus the resolved product names.

When no product resolves, a variant falls back to the frozen arm-B retrieval (no filter, the
message as the query). Nothing here is generated or judged, and `retrieval.py` is not changed.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable

from glp1rag.config import Retrieval
from glp1rag.longitudinal import retrieval_question
from glp1rag.prompts import history_block
from glp1rag.retrieval import AliasTable, Routing, resolve_products, retrieve
from glp1rag.store import Filters

VARIANTS = ("product_filter", "product_query")


class FilteredSearcher:
    """Searcher proxy that applies fixed filters to every dense and lexical search."""

    def __init__(self, searcher, filters: Filters):
        self.searcher, self.filters = searcher, filters

    def dense(self, query: str, k: int, filters: Filters):
        return self.searcher.dense(query, k, self.filters)

    def lexical(self, query: str, k: int, filters: Filters):
        return self.searcher.lexical(query, k, self.filters)


def context_routing(trajectory, encounter, table: AliasTable) -> Routing:
    """Products the frozen alias table resolves from the L11 history block plus the message."""
    text = f"{history_block(trajectory, encounter.date)}\n{encounter.message}"
    return resolve_products(text, None, table)


def product_filter(routing: Routing) -> Filters:
    """A product-only filter; empty (no filtering) when nothing resolved."""
    return Filters(product_ids=routing.product_ids) if routing.product_ids else Filters()


def product_names(product_ids: tuple[str, ...] | None, products: list[dict]) -> list[str]:
    """Label-style names, e.g. 'OZEMPIC (semaglutide) injection', in product-id order."""
    by_id = {p["product_id"]: p for p in products}
    return [f"{by_id[p]['brand']} ({by_id[p]['ingredient']}) {by_id[p]['dosage_form']}"
            for p in (product_ids or ())]


def product_query(message: str, names: list[str]) -> str:
    return f"{message} {'; '.join(names)}" if names else message


def variant_inputs(variant: str, trajectory, encounter, table: AliasTable,
                   products: list[dict]) -> tuple[str, Filters, Routing]:
    """(query, filters, routing) for one encounter under one variant."""
    routing = context_routing(trajectory, encounter, table)
    if variant == "product_filter":
        return encounter.message, product_filter(routing), routing
    if variant == "product_query":
        return product_query(encounter.message, product_names(routing.product_ids, products)), \
            Filters(), routing
    raise ValueError(f"unknown variant {variant!r}; expected one of {VARIANTS}")


def retrieve_frozen(encounter, searcher, scorer, rcfg: Retrieval,
                    table: AliasTable, count_tokens: Callable[[str], int]) -> dict:
    """The frozen L10/L11 retrieval: arm B on the message, as in longitudinal.SharedRetrieval."""
    return retrieve(retrieval_question(encounter), "B", searcher, scorer, rcfg, table,
                    count_tokens)


def retrieve_variant(variant: str, trajectory, encounter, searcher, scorer, rcfg: Retrieval,
                     table: AliasTable, products: list[dict],
                     count_tokens: Callable[[str], int]) -> dict:
    """Arm-B trace for the variant's query and filter, plus the variant's inputs."""
    query, filters, routing = variant_inputs(variant, trajectory, encounter, table, products)
    question = dataclasses.replace(retrieval_question(encounter), text=query)
    proxy = FilteredSearcher(searcher, filters) if not filters.is_empty() else searcher
    trace = retrieve(question, "B", proxy, scorer, rcfg, table, count_tokens)
    trace.update(variant=variant, filters=dataclasses.asdict(filters),
                 routing=dataclasses.asdict(routing))
    return trace
