"""Chunk Docling documents with LlamaIndex and attach study metadata.

Audience rule (documented preprocessing, identical for all arms): FDA labels place patient
labeling (Medication Guide, Instructions for Use) after section 17 of the prescribing
information. The boundary page is the lowest page of a patient-labeling heading that follows
the section 17 heading in reading order. Chunks starting on or after that page are `patient`.
The rule is page-based because Docling can order the Medication Guide title after its own
subsections on the same page.
"""

from __future__ import annotations

import hashlib
import re

from docling_core.transforms.chunker.hierarchical_chunker import (
    ChunkingDocSerializer,
    ChunkingSerializerProvider,
)
from docling_core.transforms.chunker.hybrid_chunker import HybridChunker
from docling_core.transforms.serializer.markdown import MarkdownTableSerializer
from docling_core.types.doc import DoclingDocument, SectionHeaderItem, TitleItem
from llama_index.core import Document as LIDocument
from llama_index.node_parser.docling import DoclingNodeParser

# Documented preprocessing (identical for all arms): Docling serializes some PDF bullets as
# Markdown checkboxes and keeps the PDF's private-use bullet glyph U+F0B7.
NORMALIZATION_RULE = ("norm-v1: line-start '- [ ]'/'- [x]'/'- [X]' plus following spaces/tabs "
                      "-> '- '; remove U+F0B7 and the spaces after it")
CHECKBOX_RE = re.compile(r"(?m)^([ \t]*)- \[[ xX]\][ \t]*")
PUA_BULLET_RE = re.compile("\uf0b7 *")

# Tables are serialized as Markdown tables inside chunks (docling-core's default triplet
# serializer drops the first column's header, e.g. "RYBELSUS" in the switching table).
TABLE_SERIALIZATION = "markdown"


class MarkdownTableSerializerProvider(ChunkingSerializerProvider):
    def get_serializer(self, doc: DoclingDocument) -> ChunkingDocSerializer:
        return ChunkingDocSerializer(doc=doc, table_serializer=MarkdownTableSerializer())


def make_chunker(tokenizer) -> HybridChunker:
    """Token-bounded, heading-aware chunker; long tables repeat their header row."""
    return HybridChunker(tokenizer=tokenizer, merge_peers=True,
                         serializer_provider=MarkdownTableSerializerProvider())


PATIENT_HEADING_RE = re.compile(
    r"^(MEDICATION GUIDE|INSTRUCTIONS FOR USE|PATIENT INFORMATION)\b", re.IGNORECASE)
SECTION_17_RE = re.compile(r"^17\s+PATIENT COUNSELING INFORMATION\b", re.IGNORECASE)

CHUNK_METADATA_KEYS = [
    "chunk_id", "doc_id", "ordinal", "title", "text", "retrieval_text", "text_sha256",
    "product_ids", "ingredient", "jurisdiction", "source_language", "audience",
    "version_date", "is_current_version", "section_path", "page_start", "page_end",
    "section_code", "spl_section_id", "spl_version", "effective_time",
    "source_sha256", "source_url", "source_class",
]


def normalize_text(text: str) -> str:
    """Remove Docling list artifacts; every other character is left unchanged."""
    return PUA_BULLET_RE.sub("", CHECKBOX_RE.sub(r"\1- ", text))


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("®", "")).strip()


def find_patient_boundary(doc: DoclingDocument) -> tuple[int | None, str | None, str]:
    seen_17 = False
    candidates: list[tuple[int, str]] = []
    for item, _ in doc.iterate_items():
        if not isinstance(item, SectionHeaderItem | TitleItem):
            continue
        text = _norm(item.text)
        if SECTION_17_RE.match(text):
            seen_17 = True
        elif seen_17 and PATIENT_HEADING_RE.match(text) and item.prov:
            candidates.append((item.prov[0].page_no, text))
    if not candidates:
        return None, None, "no_patient_heading_found"
    page, heading = min(candidates)
    return page, heading, "page_boundary_after_section_17"


def page_locator(doc: DoclingDocument):
    """PDF rule: audience from the patient-labeling boundary page; locators are pages."""
    boundary, _, status = find_patient_boundary(doc)

    def locate(doc_items: list[dict]) -> dict:
        pages = sorted({p["page_no"] for item in doc_items for p in item.get("prov", [])})
        start = pages[0] if pages else None
        patient = boundary is not None and start is not None and start >= boundary
        return {"audience": "patient" if patient else "professional", "page_start": start,
                "page_end": pages[-1] if pages else None, "section_code": None,
                "spl_section_id": None}

    return locate, status


def spl_locator(label):
    """SPL rule: audience and locators from the section of the chunk's first item."""

    def locate(doc_items: list[dict]) -> dict:
        info = label.item_sections.get(doc_items[0]["self_ref"]) if doc_items else None
        return {"audience": "patient" if info and info["patient"] else "professional",
                "page_start": None, "page_end": None,
                "section_code": info["section_code"] if info else None,
                "spl_section_id": info["section_id"] if info else None}

    return locate, "spl_section_codes"


def make_chunk_id(doc_id: str, ordinal: int, text: str) -> str:
    return f"{doc_id}:{ordinal:04d}:{hashlib.sha256(text.encode()).hexdigest()[:8]}"


def chunk_document(doc: DoclingDocument, record: dict, products: dict[str, dict], chunker,
                   title: str, version_date: str, is_current_version: bool = True,
                   locator=None) -> tuple[list[dict], str]:
    """Return (chunk records in document order, audience rule status).

    `locator` is `(locate, status)` from `page_locator` (PDF, the default) or `spl_locator`.
    """
    locate, status = locator or page_locator(doc)
    parser = DoclingNodeParser(chunker=chunker)
    nodes = parser.get_nodes_from_documents([LIDocument(text=doc.model_dump_json())])
    ingredients = sorted({products[p]["ingredient"] for p in record["product_ids"]})
    chunks: list[dict] = []
    for node in nodes:
        text = normalize_text(node.text).strip()
        if not text:
            continue
        headings = [normalize_text(_norm(h)).strip() for h in (node.metadata.get("headings") or [])]
        where = locate(node.metadata.get("doc_items", []))
        ordinal = len(chunks)
        chunks.append({
            "chunk_id": make_chunk_id(record["doc_id"], ordinal, text),
            "doc_id": record["doc_id"], "ordinal": ordinal, "title": title, "text": text,
            "retrieval_text": "\n".join([*headings, text]),
            "text_sha256": hashlib.sha256(text.encode()).hexdigest(),
            "product_ids": list(record["product_ids"]), "ingredient": ", ".join(ingredients),
            "jurisdiction": record["jurisdiction"], "source_language": record["source_language"],
            "audience": where["audience"], "version_date": version_date,
            "is_current_version": is_current_version, "section_path": headings,
            "page_start": where["page_start"], "page_end": where["page_end"],
            "section_code": where["section_code"], "spl_section_id": where["spl_section_id"],
            "spl_version": record.get("spl_version"),
            "effective_time": record.get("effective_time"),
            "source_sha256": record["sha256"], "source_url": record["source_url"],
            "source_class": "regulatory_label",
        })
    return chunks, status
