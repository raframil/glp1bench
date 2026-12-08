"""Offline test doubles (no database, no model downloads)."""

from glp1rag.models import TOKEN_RE, HashEmbedder
from glp1rag.store import Filters, Hit


class MemorySearcher:
    """Filters, dense (hash-embedding cosine) and lexical (token overlap) over chunk dicts."""

    def __init__(self, chunks, dim=64):
        self.chunks = chunks
        self.embedder = HashEmbedder(dim)
        self.calls = []

    def _eligible(self, filters):
        return [c for c in self.chunks if filters.matches(c)]

    def _hits(self, scored, k):
        ranked = sorted(scored, key=lambda x: (-x[0], x[1]["chunk_id"]))[:k]
        return [Hit(chunk_id=c["chunk_id"], rank=i + 1, score=s, retrieval_text=c["retrieval_text"],
                    metadata={key: v for key, v in c.items() if key != "retrieval_text"})
                for i, (s, c) in enumerate(ranked)]

    def dense(self, query, k, filters: Filters):
        self.calls.append(("dense", query, k, filters))
        q = self.embedder.get_query_embedding(query)
        scored = []
        for c in self._eligible(filters):
            v = self.embedder.get_text_embedding_batch([c["retrieval_text"]])[0]
            scored.append((sum(a * b for a, b in zip(q, v, strict=True)), c))
        return self._hits(scored, k)

    def lexical(self, query, k, filters: Filters):
        self.calls.append(("lexical", query, k, filters))
        q = set(TOKEN_RE.findall(query.lower()))
        scored = [(len(q & set(TOKEN_RE.findall(c["retrieval_text"].lower()))), c)
                  for c in self._eligible(filters)]
        return self._hits([x for x in scored if x[0] > 0], k)


class RecordingScorer:
    def __init__(self, scorer):
        self.scorer = scorer
        self.batches = []

    def score(self, query, texts):
        self.batches.append(list(texts))
        return self.scorer.score(query, texts)


class FakeTransport:
    """Scripted OpenRouter transport: returns the queued HttpResponse objects in order and
    records every request. Running out of replies is a test failure, never a network call."""

    def __init__(self, replies=None):
        self.replies = list(replies or [])
        self.requests = []

    def request(self, method, path, payload=None):
        self.requests.append((method, path, payload))
        if not self.replies:
            raise AssertionError(f"unexpected request {method} {path}")
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply
