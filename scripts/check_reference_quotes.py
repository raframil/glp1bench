"""Check that every reference evidence quote occurs in a chunk of its document (spec SLOC-04).

Matching is case- and whitespace-insensitive, the same rule as retrieval metrics.
Usage: .venv/bin/python scripts/check_reference_quotes.py   (exit 1 if any quote is missing)
"""

import json
import sys


def norm(text: str) -> str:
    return " ".join(text.split()).lower()


def main() -> int:
    chunks = [json.loads(line) for line in open("corpus/chunks.jsonl")]
    by_doc: dict[str, list[str]] = {}
    for c in chunks:
        by_doc.setdefault(c["doc_id"], []).append(norm(c["text"]))
    missing, total = [], 0
    for line in open("data/references/dev.jsonl"):
        ref = json.loads(line)
        for item in ref["evidence"]:
            total += 1
            if not any(norm(item["quote"]) in t for t in by_doc.get(item["doc_id"], [])):
                missing.append((ref["question_id"], item["doc_id"], item["quote"]))
    print(json.dumps({"evidence_items": total, "found": total - len(missing),
                      "missing": missing}, indent=1))
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
