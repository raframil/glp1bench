"""IDX-02/IDX-03: the corpus hash is stable for identical chunks and sensitive to content."""

import copy

from glp1rag.store import corpus_hash

CHUNKS = [{"chunk_id": f"d:{i:04d}:x", "text": f"placeholder text {i}", "audience": "patient",
           "page_start": i} for i in range(3)]


def test_same_chunks_same_hash_regardless_of_order():
    assert corpus_hash(CHUNKS) == corpus_hash(list(reversed(copy.deepcopy(CHUNKS))))
    assert len(corpus_hash(CHUNKS)) == 64


def test_changing_text_changes_hash():
    changed = copy.deepcopy(CHUNKS)
    changed[1]["text"] = "placeholder text 1 edited"
    assert corpus_hash(changed) != corpus_hash(CHUNKS)


def test_changing_metadata_changes_hash():
    changed = copy.deepcopy(CHUNKS)
    changed[2]["audience"] = "professional"
    assert corpus_hash(changed) != corpus_hash(CHUNKS)
