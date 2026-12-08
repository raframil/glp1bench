"""Order-independent coverage of each reference PDF's text by its SPL chunks (8-word shingles).

Evidence tool for docs/extraction_inspection.md: for each indexed SPL document, the share of the
matching PDF's words (page footers removed) covered by 8-word sequences that also occur in the
SPL chunk text plus headings, and the longest uncovered PDF runs. Uncovered text is expected for
carton/package labels (skipped), the PDF table of contents and text that SPL keeps only in images.

Usage: .venv/bin/python scripts/audit_spl_coverage.py > corpus/spl_coverage_audit.json
"""

import json
import re
import sys

import pypdfium2 as pdfium

WORD = re.compile(r"[A-Za-z0-9]+")
N = 8


def main() -> int:
    manifest = [json.loads(line) for line in open("corpus/manifest.jsonl")]
    ok = [r for r in manifest if r["acquisition_status"] == "ok"]
    pdf_by_app = {r["application_number"]: r for r in ok if r.get("format", "pdf") == "pdf"}
    chunks = [json.loads(line) for line in open("corpus/chunks.jsonl")]
    out = {}
    for spl in (r for r in ok if r.get("format") == "spl"):
        pdf_rec = pdf_by_app[spl["application_number"]]
        body = " ".join("\n".join([*c["section_path"], c["text"]])
                        for c in chunks if c["doc_id"] == spl["doc_id"])
        got = [w.lower() for w in WORD.findall(body)]
        grams = {tuple(got[i:i + N]) for i in range(len(got) - N + 1)}
        pdf = pdfium.PdfDocument(pdf_rec["raw_path"])
        raw = " ".join(pdf[i].get_textpage().get_text_range() for i in range(len(pdf)))
        ref = [w.lower() for w in WORD.findall(re.sub(r"Reference ID:\s*\d+", " ", raw))]
        cov = [False] * len(ref)
        for i in range(len(ref) - N + 1):
            if tuple(ref[i:i + N]) in grams:
                cov[i:i + N] = [True] * N
        runs, i = [], 0
        while i < len(ref):
            if cov[i]:
                i += 1
                continue
            j = i
            while j < len(ref) and not cov[j]:
                j += 1
            runs.append({"words": j - i, "start": " ".join(ref[i:i + 20])})
            i = j
        runs.sort(key=lambda r: -r["words"])
        out[spl["doc_id"]] = {"pdf_doc_id": pdf_rec["doc_id"], "pdf_words": len(ref),
                              "covered_fraction": round(sum(cov) / len(ref), 4),
                              "longest_uncovered_runs": runs[:12]}
    json.dump(out, sys.stdout, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
