"""Embedding and reranking models behind small interfaces.

`test-hash` and `test-overlap` are deterministic stand-ins for offline tests only. They are
never valid study configurations and are recorded as such in run manifests.
"""

from __future__ import annotations

import hashlib
import math
import re
from typing import Protocol

from glp1rag.config import Embedding, Reranker

TOKEN_RE = re.compile(r"[a-z0-9]+")


class Embedder(Protocol):
    def get_query_embedding(self, query: str) -> list[float]: ...
    def get_text_embedding_batch(self, texts: list[str]) -> list[list[float]]: ...


class Scorer(Protocol):
    def score(self, query: str, texts: list[str]) -> list[float]: ...


class HashEmbedder:
    """Bag-of-words feature hashing (test only)."""

    def __init__(self, dim: int):
        self.dim = dim

    def _embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for tok in TOKEN_RE.findall(text.lower()):
            vec[int(hashlib.sha1(tok.encode()).hexdigest(), 16) % self.dim] += 1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def get_query_embedding(self, query: str) -> list[float]:
        return self._embed(query)

    def get_text_embedding_batch(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(t) for t in texts]


class OverlapScorer:
    """Query-token overlap fraction (test only)."""

    def score(self, query: str, texts: list[str]) -> list[float]:
        q = set(TOKEN_RE.findall(query.lower()))
        return [len(q & set(TOKEN_RE.findall(t.lower()))) / (len(q) or 1) for t in texts]


class CrossEncoderScorer:
    """LlamaIndex SentenceTransformerRerank used as a scorer over all candidates."""

    def __init__(self, model: str):
        from llama_index.core.postprocessor import SentenceTransformerRerank

        self._rerank = SentenceTransformerRerank(model=model, top_n=10_000)

    def score(self, query: str, texts: list[str]) -> list[float]:
        from llama_index.core.schema import NodeWithScore, TextNode

        nodes = [NodeWithScore(node=TextNode(text=t, id_=str(i))) for i, t in enumerate(texts)]
        out = self._rerank.postprocess_nodes(nodes, query_str=query)
        by_id = {n.node.node_id: float(n.score) for n in out}
        return [by_id[str(i)] for i in range(len(texts))]


def make_embedder(cfg: Embedding) -> Embedder:
    if cfg.provider == "test-hash":
        return HashEmbedder(cfg.dim)
    if cfg.provider == "huggingface":
        from llama_index.embeddings.huggingface import HuggingFaceEmbedding

        return HuggingFaceEmbedding(model_name=cfg.model, query_instruction=cfg.query_instruction,
                                    normalize=True)
    raise ValueError(f"unknown embedding provider {cfg.provider!r}")


def make_scorer(cfg: Reranker) -> Scorer:
    if cfg.provider == "test-overlap":
        return OverlapScorer()
    if cfg.provider == "sentence-transformers":
        return CrossEncoderScorer(cfg.model)
    raise ValueError(f"unknown reranker provider {cfg.provider!r}")


def make_token_counter(tokenizer_name: str):
    """Token count of passage text with the chunking tokenizer (context-budget proxy)."""
    if tokenizer_name == "test-whitespace":  # offline tests only
        return lambda text: len(text.split())
    from transformers import AutoTokenizer

    tok = AutoTokenizer.from_pretrained(tokenizer_name)
    return lambda text: len(tok.encode(text, add_special_tokens=False))
