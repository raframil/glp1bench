"""IDX-01..IDX-04 against the local Postgres container (neutral placeholder chunks)."""

import dataclasses

import pytest

from glp1rag.models import HashEmbedder
from glp1rag.store import Filters, PgSearcher, StoreError, build_index, open_store

pytestmark = pytest.mark.integration
DIM = 64


def _chunk(cid, text, jurisdiction="US", products=("p1",), audience="professional", current=True):
    return {"chunk_id": cid, "doc_id": "d1", "ordinal": 0, "title": "T", "text": text,
            "retrieval_text": text, "text_sha256": "x", "product_ids": list(products),
            "ingredient": "ingredienta", "jurisdiction": jurisdiction, "source_language": "en",
            "audience": audience, "version_date": "05/2026", "is_current_version": current,
            "section_path": ["S"], "page_start": 1, "page_end": 1, "source_sha256": "y",
            "source_url": "https://example.test", "source_class": "regulatory_label"}


CHUNKS = [
    _chunk("c1", "storage refrigerator temperature pen placeholder"),
    _chunk("c2", "dose escalation weekly placeholder", products=("p2",)),
    _chunk("c3", "storage room temperature tablets placeholder", jurisdiction="BR"),
    _chunk("c4", "storage superseded placeholder", current=False),
]


def _index(cfg, table):
    return build_index(CHUNKS, cfg.database, HashEmbedder(DIM), "test-hash", DIM, table=table)


def _searcher(cfg, table):
    return PgSearcher(open_store(cfg.database, DIM, table), HashEmbedder(DIM))


def test_index_stores_all_chunks_with_metadata(cfg, table_name):
    manifest = _index(cfg, table_name)
    assert manifest["chunk_count"] == 4
    assert manifest["embedding_model"] == "test-hash"
    assert manifest["embedding_dim"] == DIM
    hits = _searcher(cfg, table_name).dense("storage", 10, Filters())
    assert {h.chunk_id for h in hits} == {"c1", "c2", "c3", "c4"}
    c3 = next(h for h in hits if h.chunk_id == "c3")
    assert c3.metadata["jurisdiction"] == "BR"
    assert c3.metadata["product_ids"] == ["p1"]
    assert c3.metadata["text"] == "storage room temperature tablets placeholder"


def test_lexical_query_matches_terms(cfg, table_name):
    _index(cfg, table_name)
    hits = _searcher(cfg, table_name).lexical("refrigerator", 10, Filters())
    assert [h.chunk_id for h in hits] == ["c1"]
    assert hits[0].rank == 1


@pytest.mark.parametrize("filters,expected", [
    (Filters(jurisdiction="BR"), {"c3"}),
    (Filters(product_ids=("p2",)), {"c2"}),
    (Filters(current_only=True), {"c1", "c2", "c3"}),
    (Filters(jurisdiction="US", product_ids=("p1",), current_only=True), {"c1"}),
    (Filters(jurisdiction="MX"), set()),
])
def test_filters_restrict_dense_and_lexical(cfg, table_name, filters, expected):
    _index(cfg, table_name)
    s = _searcher(cfg, table_name)
    assert {h.chunk_id for h in s.dense("storage placeholder", 10, filters)} == expected
    assert {h.chunk_id for h in s.lexical("placeholder", 10, filters)} == expected
    assert {c["chunk_id"] for c in CHUNKS if filters.matches(c)} == expected


def test_reindex_gives_same_corpus_hash_and_count(cfg, table_name):
    a = _index(cfg, table_name)
    b = _index(cfg, table_name)
    assert (a["corpus_hash"], a["chunk_count"]) == (b["corpus_hash"], b["chunk_count"])


def test_unreachable_database_names_host_port_without_password(cfg, monkeypatch):
    monkeypatch.setenv(cfg.database.password_env, "s3cret-value")
    bad = dataclasses.replace(cfg.database, port=1)
    with pytest.raises(StoreError) as e:
        open_store(bad, DIM, "unused")
    assert "127.0.0.1:1" in str(e.value)
    assert "s3cret-value" not in str(e.value)


def test_stored_row_metadata_carries_the_real_document_id(cfg, table_name):
    """LlamaIndex writes doc_id/ref_doc_id from the node's source; they must be ours, not 'None'."""
    import os

    import psycopg
    from psycopg import sql

    _index(cfg, table_name)
    db = cfg.database
    with psycopg.connect(host=db.host, port=db.port, dbname=db.dbname, user=db.user,
                         password=os.environ[db.password_env]) as conn:
        rows = conn.execute(sql.SQL(
            "select metadata_->>'chunk_id', metadata_->>'doc_id', metadata_->>'ref_doc_id' "
            "from {}").format(sql.Identifier(f"data_{table_name}"))).fetchall()
    assert len(rows) == 4
    assert {(doc, ref) for _, doc, ref in rows} == {("d1", "d1")}


def test_stored_row_metadata_carries_text_sha256(cfg, table_name):
    import os

    import psycopg
    from psycopg import sql

    _index(cfg, table_name)
    db = cfg.database
    with psycopg.connect(host=db.host, port=db.port, dbname=db.dbname, user=db.user,
                         password=os.environ[db.password_env]) as conn:
        hashes = conn.execute(sql.SQL("select metadata_->>'text_sha256' from {}").format(
            sql.Identifier(f"data_{table_name}"))).fetchall()
    assert [h for (h,) in hashes] == ["x"] * 4


def test_spl_fields_are_stored_and_returned(cfg, table_name):
    spl_chunk = dict(_chunk("s1", "storage placeholder spl"), section_code="34068-7",
                     spl_section_id="sec-9", spl_version="19", effective_time="20260618")
    build_index([spl_chunk], cfg.database, HashEmbedder(DIM), "test-hash", DIM, table=table_name)
    [hit] = _searcher(cfg, table_name).dense("storage", 5, Filters())
    assert (hit.metadata["section_code"], hit.metadata["spl_version"],
            hit.metadata["effective_time"], hit.metadata["spl_section_id"]) == (
        "34068-7", "19", "20260618", "sec-9")
