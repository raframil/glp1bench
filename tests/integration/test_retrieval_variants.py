"""D8 against the frozen index: the frozen retrieval reproduces, and the product filter holds.

Needs the local Postgres container with the frozen index and the local BGE models.
"""

import json
from pathlib import Path

import pytest

from glp1rag.acquire import load_sources
from glp1rag.cases import load_trajectories
from glp1rag.longitudinal import read_traces
from glp1rag.retrieval_variants import retrieve_frozen, retrieve_variant

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]
FROZEN = ROOT / "runs/frozen/final-2026-09-30"
ENCOUNTERS = ("test-F05-01-e2", "test-F06-01-e1")  # a frozen hit and a frozen miss


@pytest.fixture(scope="module")
def deps(cfg):
    from glp1rag.cli import retrieval_deps

    index = json.loads(cfg.path("index_manifest").read_text())
    manifest = json.loads((FROZEN / "manifest.json").read_text())
    if index["corpus_hash"] != manifest["corpus_hash"] or not (FROZEN / "retrieval.jsonl").exists():
        pytest.skip("the frozen index or the frozen traces are not available")
    by_eid = {e.encounter_id: (t, e) for t in load_trajectories(ROOT / manifest["cases_file"])
              for e in t.encounters}
    return retrieval_deps(cfg), by_eid, read_traces(FROZEN / "retrieval.jsonl")


def test_frozen_configuration_reproduces_the_frozen_top_6(cfg, deps):
    (searcher, scorer, table, count_tokens), by_eid, frozen = deps
    for eid in ENCOUNTERS:
        trace = retrieve_frozen(by_eid[eid][1], searcher, scorer, cfg.retrieval, table,
                                count_tokens)
        assert [p["chunk_id"] for p in trace["selected"]] == \
            [p["chunk_id"] for p in frozen[eid]["selected"]]


def test_product_filter_variant_keeps_only_resolved_products(cfg, deps):
    (searcher, scorer, table, count_tokens), by_eid, _ = deps
    products = load_sources(cfg.path("sources"))["products"]
    for eid in ENCOUNTERS:
        trace = retrieve_variant("product_filter", *by_eid[eid], searcher, scorer, cfg.retrieval,
                                 table, products, count_tokens)
        allowed = set(trace["filters"]["product_ids"])
        assert allowed and trace["selected"]
        assert all(allowed & set(p["product_ids"]) for p in trace["selected"])
