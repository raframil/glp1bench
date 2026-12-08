"""Word-level audit of Docling output against the PDF text layer (pypdfium2).

Evidence tool for docs/extraction_inspection.md. It compares the Docling full-document text
export with the PDF's embedded text layer (page footers 'Reference ID: N' removed, because
Docling classifies them as furniture). The text layer is itself an imperfect reference: it has
no table structure and its reading order can differ. Agreement here is not a correctness proof.

Usage: .venv/bin/python scripts/audit_extraction.py > corpus/extraction_audit.json
"""

import difflib
import json
import re
import sys

import pypdfium2 as pdfium
from docling_core.types.doc import DoclingDocument

WORD = re.compile(r"[A-Za-z0-9]+")


def main() -> int:
    manifest = [json.loads(line) for line in open("corpus/manifest.jsonl")]
    out = {}
    for rec in manifest:
        if rec["acquisition_status"] != "ok":
            continue
        pdf = pdfium.PdfDocument(rec["raw_path"])
        raw = " ".join(pdf[i].get_textpage().get_text_range() for i in range(len(pdf)))
        raw = re.sub(r"Reference ID:\s*\d+", " ", raw)
        ref = [w.lower() for w in WORD.findall(raw)]
        doc = DoclingDocument.load_from_json(f"corpus/extracted/{rec['doc_id']}.json")
        got = [w.lower() for w in WORD.findall(doc.export_to_text())]
        sm = difflib.SequenceMatcher(None, ref, got, autojunk=False)
        aligned = sum(b.size for b in sm.get_matching_blocks())
        small = []
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag in ("delete", "replace") and i2 - i1 <= 3:
                small.append({"before": " ".join(ref[max(0, i1 - 6):i1]),
                              "pdf": " ".join(ref[i1:i2]), "docling": " ".join(got[j1:j2]),
                              "after": " ".join(ref[i2:i2 + 6])})
        out[rec["doc_id"]] = {
            "pdf_words_excluding_footers": len(ref), "docling_words": len(got),
            "aligned_words": aligned, "aligned_fraction_of_pdf": round(aligned / len(ref), 4),
            "small_deletions_or_replacements": len(small), "examples": small}
    json.dump(out, sys.stdout, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
