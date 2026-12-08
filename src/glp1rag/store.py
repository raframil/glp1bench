"""PostgreSQL + pgvector index through LlamaIndex PGVectorStore, and the candidate searcher.

Dense and lexical candidates are fetched with two separate PGVectorStore queries (DEFAULT and
TEXT_SEARCH modes) and fused later by `retrieval.rrf` (AD-002).
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field
from datetime import UTC, datetime

from glp1rag.config import Database, canonical_json

# Chunk fields stored as node metadata (text columns hold retrieval_text).
INDEX_METADATA_KEYS = [
    "chunk_id", "doc_id", "ordinal", "title", "text", "text_sha256", "product_ids", "ingredient",
    "jurisdiction",
    "source_language", "audience", "version_date", "is_current_version", "section_path",
    "page_start", "page_end", "source_sha256", "source_url", "source_class",
]
# Present on SPL chunks only; stored as null for PDF chunks.
OPTIONAL_INDEX_METADATA_KEYS = ["section_code", "spl_section_id", "spl_version", "effective_time"]


class StoreError(RuntimeError):
    pass


@dataclass(frozen=True)
class Filters:
    """Eligibility filters; None means 'do not filter on this field'."""

    jurisdiction: str | None = None
    product_ids: tuple[str, ...] | None = None
    current_only: bool = False

    def is_empty(self) -> bool:
        return self.jurisdiction is None and self.product_ids is None and not self.current_only

    def matches(self, meta: dict) -> bool:
        if self.jurisdiction is not None and meta["jurisdiction"] != self.jurisdiction:
            return False
        if self.product_ids is not None and not set(self.product_ids) & set(meta["product_ids"]):
            return False
        return not (self.current_only and not meta["is_current_version"])


@dataclass(frozen=True)
class Hit:
    chunk_id: str
    rank: int
    score: float
    retrieval_text: str = field(repr=False)
    metadata: dict = field(repr=False)


def corpus_hash(chunks: list[dict]) -> str:
    lines = sorted(f"{c['chunk_id']}:{hashlib.sha256(canonical_json(c).encode()).hexdigest()}"
                   for c in chunks)
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def _password(db: Database) -> str:
    pw = os.environ.get(db.password_env)
    if not pw:
        raise StoreError(f"{db.password_env} is not set (see .env.example)")
    return pw


def check_connection(db: Database) -> None:
    import psycopg

    pw = _password(db)
    try:
        with psycopg.connect(host=db.host, port=db.port, dbname=db.dbname, user=db.user,
                             password=pw, connect_timeout=5):
            pass
    except psycopg.Error as e:
        msg = str(e).replace(pw, "***").splitlines()[0] if str(e) else type(e).__name__
        raise StoreError(f"cannot connect to Postgres at {db.host}:{db.port} "
                         f"(database {db.dbname!r}, user {db.user!r}): {msg}") from None


def open_store(db: Database, embed_dim: int, table: str | None = None):
    from llama_index.vector_stores.postgres import PGVectorStore

    check_connection(db)
    return PGVectorStore.from_params(
        host=db.host, port=str(db.port), database=db.dbname, user=db.user,
        password=_password(db), table_name=table or db.table, embed_dim=embed_dim,
        hybrid_search=True, text_search_config="english", use_jsonb=True)


def drop_table(db: Database, table: str) -> None:
    import psycopg
    from psycopg import sql

    with psycopg.connect(host=db.host, port=db.port, dbname=db.dbname, user=db.user,
                         password=_password(db), connect_timeout=5) as conn:
        conn.execute(sql.SQL("DROP TABLE IF EXISTS {}").format(sql.Identifier(f"data_{table}")))


def build_index(chunks: list[dict], db: Database, embedder, embedding_model: str, embed_dim: int,
                table: str | None = None, batch_size: int = 32) -> dict:
    """Rebuild the table from scratch with every chunk; return the index manifest."""
    from llama_index.core.schema import NodeRelationship, RelatedNodeInfo, TextNode

    table = table or db.table
    check_connection(db)
    drop_table(db, table)
    store = open_store(db, embed_dim, table)
    ordered = sorted(chunks, key=lambda c: c["chunk_id"])
    for i in range(0, len(ordered), batch_size):
        batch = ordered[i:i + batch_size]
        vectors = embedder.get_text_embedding_batch([c["retrieval_text"] for c in batch])
        # The SOURCE relationship sets ref_doc_id; LlamaIndex copies it into the stored
        # doc_id/ref_doc_id/document_id keys, which would otherwise read "None".
        nodes = [TextNode(id_=c["chunk_id"], text=c["retrieval_text"], embedding=v,
                          metadata={**{k: c[k] for k in INDEX_METADATA_KEYS},
                                    **{k: c.get(k) for k in OPTIONAL_INDEX_METADATA_KEYS}},
                          relationships={NodeRelationship.SOURCE:
                                         RelatedNodeInfo(node_id=c["doc_id"])})
                 for c, v in zip(batch, vectors, strict=True)]
        store.add(nodes)
    return {"corpus_hash": corpus_hash(chunks), "chunk_count": len(chunks),
            "embedding_model": embedding_model, "embedding_dim": embed_dim,
            "table": f"data_{table}", "text_search_config": "english",
            "vector_search": "exact (no ANN index)",
            "created_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")}


def _metadata_filters(filters: Filters):
    from llama_index.core.vector_stores.types import (
        FilterOperator,
        MetadataFilter,
        MetadataFilters,
    )

    items = []
    if filters.jurisdiction is not None:
        items.append(MetadataFilter(key="jurisdiction", value=filters.jurisdiction,
                                    operator=FilterOperator.EQ))
    if filters.product_ids is not None:
        items.append(MetadataFilter(key="product_ids", value=list(filters.product_ids),
                                    operator=FilterOperator.ANY))
    if filters.current_only:
        # JSON true renders as the text 'true' under ->> ; a bool value would be cast to float.
        items.append(MetadataFilter(key="is_current_version", value="true",
                                    operator=FilterOperator.EQ))
    return MetadataFilters(filters=items, condition="and") if items else None


class PgSearcher:
    def __init__(self, store, embedder):
        self.store = store
        self.embedder = embedder

    def _hits(self, result) -> list[Hit]:
        ids = result.ids or []
        sims = result.similarities or [0.0] * len(ids)
        return [Hit(chunk_id=node.metadata["chunk_id"], rank=i + 1, score=float(s),
                    retrieval_text=node.get_content(), metadata=dict(node.metadata))
                for i, (node, s) in enumerate(zip(result.nodes, sims, strict=True))]

    def dense(self, query: str, k: int, filters: Filters) -> list[Hit]:
        from llama_index.core.vector_stores.types import VectorStoreQuery, VectorStoreQueryMode

        q = VectorStoreQuery(query_embedding=self.embedder.get_query_embedding(query),
                             similarity_top_k=k, filters=_metadata_filters(filters),
                             mode=VectorStoreQueryMode.DEFAULT)
        return self._hits(self.store.query(q))

    def lexical(self, query: str, k: int, filters: Filters) -> list[Hit]:
        from llama_index.core.vector_stores.types import VectorStoreQuery, VectorStoreQueryMode

        q = VectorStoreQuery(query_str=query, similarity_top_k=k, sparse_top_k=k,
                             filters=_metadata_filters(filters),
                             mode=VectorStoreQueryMode.TEXT_SEARCH)
        return self._hits(self.store.query(q))
