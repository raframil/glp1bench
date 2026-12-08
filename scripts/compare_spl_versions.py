"""Reproduce the SPL-version choice: word alignment of candidate DailyMed SPL versions with the
matching Drugs@FDA PDF (spl-corpus spec, version-match assumption).

Downloads each candidate version from DailyMed (public, no key), extracts the SPL body text and
compares its word sequence with the PDF text layer (page footers removed) using difflib. Also
reports whether candidate versions have identical word sequences.

Usage: .venv/bin/python scripts/compare_spl_versions.py > corpus/spl_version_match.json
"""

import difflib
import io
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

import pypdfium2 as pdfium

WORD = re.compile(r"[A-Za-z0-9]+")
V = "{urn:hl7-org:v3}"
URL = "https://dailymed.nlm.nih.gov/dailymed/getFile.cfm?setid={setid}&type=zip&version={v}"
CANDIDATES = [  # (label, setid, versions, application number of the matching PDF)
    ("Ozempic injection", "adec4fd2-6858-4c99-91d4-531f5f2a2d79", [19, 20], "NDA209637"),
    ("Rybelsus/Ozempic tablets", "27f15fac-7d98-4114-a2ec-92494a91da98", [12, 13, 14],
     "NDA213051"),
    ("Wegovy", "ee06186f-2aa3-4990-a760-757579d8f77b", [18, 19], "NDA215256"),
]


def spl_words(setid: str, version: int) -> tuple[dict, list[str]]:
    req = urllib.request.Request(URL.format(setid=setid, v=version),
                                 headers={"User-Agent": "glp1rag-research-pilot/0.1"})
    data = urllib.request.urlopen(req, timeout=120).read()
    z = zipfile.ZipFile(io.BytesIO(data))
    [name] = [n for n in z.namelist() if n.lower().endswith(".xml")]
    root = ET.fromstring(z.read(name))
    header = {"version": root.find(f"{V}versionNumber").get("value"),
              "document_id": root.find(f"{V}id").get("root"),
              "effective_time": root.find(f"{V}effectiveTime").get("value")}
    body = root.find(f".//{V}structuredBody")
    return header, [w.lower() for w in WORD.findall(" ".join(body.itertext()))]


def pdf_words(raw_path: str) -> list[str]:
    pdf = pdfium.PdfDocument(raw_path)
    raw = " ".join(pdf[i].get_textpage().get_text_range() for i in range(len(pdf)))
    return [w.lower() for w in WORD.findall(re.sub(r"Reference ID:\s*\d+", " ", raw))]


def main() -> int:
    manifest = [json.loads(line) for line in open("corpus/manifest.jsonl")]
    pdfs = {r["application_number"]: r for r in manifest
            if r["acquisition_status"] == "ok" and r.get("format", "pdf") == "pdf"}
    out = []
    for label, setid, versions, app in CANDIDATES:
        ref = pdf_words(pdfs[app]["raw_path"])
        seqs = {}
        for v in versions:
            header, got = spl_words(setid, v)
            seqs[v] = got
            sm = difflib.SequenceMatcher(None, ref, got, autojunk=False)
            aligned = sum(b.size for b in sm.get_matching_blocks())
            out.append({"label": label, "setid": setid, "requested_version": v, **header,
                        "pdf_doc_id": pdfs[app]["doc_id"],
                        "aligned_fraction_of_pdf": round(aligned / len(ref), 4)})
        pairs = zip(versions, versions[1:], strict=False)
        identical = [[a, b] for a, b in pairs if seqs[a] == seqs[b]]
        out.append({"label": label, "identical_word_sequences": identical})
    json.dump(out, sys.stdout, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
