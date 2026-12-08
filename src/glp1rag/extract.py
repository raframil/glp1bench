"""Structure-aware PDF extraction with Docling (OCR disabled) and version-date detection."""

from __future__ import annotations

import re
from importlib.metadata import version
from pathlib import Path

REVISED_RE = re.compile(r"Revised:?\s*(\d{1,2})/(\d{4})")


def all_revision_dates(text: str) -> list[str]:
    """Every printed 'Revised: M/YYYY' statement, in document order, as MM/YYYY."""
    return [f"{int(m):02d}/{y}" for m, y in REVISED_RE.findall(text) if 1 <= int(m) <= 12]


def find_version_date(text: str) -> str:
    """The first printed revision date (the Highlights date on FDA labels), else 'unknown'."""
    dates = all_revision_dates(text)
    return dates[0] if dates else "unknown"


def docling_versions() -> dict[str, str]:
    return {p: version(p) for p in ("docling", "docling-core", "docling-parse",
                                    "docling-ibm-models")}


def pipeline_options():
    from docling.datamodel.pipeline_options import PdfPipelineOptions

    # OCR stays off: a missing text layer must surface as a gap, not be silently OCR'd.
    # Table structure keeps Docling's defaults (accurate mode, cell matching on); cell matching
    # off was tested on 2026-09-28 and did not fix Wegovy Table 1 (docs/extraction_inspection.md).
    return PdfPipelineOptions(do_ocr=False, do_table_structure=True)


def extraction_settings() -> dict:
    """Everything that shapes chunk text, recorded in the extraction report."""
    from glp1rag.chunking import NORMALIZATION_RULE, TABLE_SERIALIZATION

    opts = pipeline_options()
    return {"ocr": opts.do_ocr, "table_structure": {
                "enabled": opts.do_table_structure,
                "mode": opts.table_structure_options.mode.value,
                "do_cell_matching": opts.table_structure_options.do_cell_matching},
            "chunk_table_serialization": TABLE_SERIALIZATION,
            "text_normalization": NORMALIZATION_RULE}


def make_converter():
    from docling.datamodel.base_models import InputFormat
    from docling.document_converter import DocumentConverter, PdfFormatOption

    return DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options())})


def convert(pdf_path: Path, out_dir: Path, doc_id: str, converter=None) -> dict:
    """Convert one PDF; write <doc_id>.json and <doc_id>.md; return a report entry."""
    converter = converter or make_converter()
    result = converter.convert(str(pdf_path), raises_on_error=False)
    entry = {"doc_id": doc_id, "status": result.status.value,
             "errors": [str(e.error_message) for e in result.errors]}
    if result.status.value not in ("success", "partial_success"):
        return entry
    doc = result.document
    out_dir.mkdir(parents=True, exist_ok=True)
    doc.save_as_json(out_dir / f"{doc_id}.json")
    markdown = doc.export_to_markdown()
    (out_dir / f"{doc_id}.md").write_text(markdown)
    text = doc.export_to_text()
    entry.update(page_count=doc.num_pages(), table_count=len(doc.tables),
                 version_date=find_version_date(text), all_revision_dates=all_revision_dates(text),
                 json_path=str(out_dir / f"{doc_id}.json"), md_path=str(out_dir / f"{doc_id}.md"))
    return entry
