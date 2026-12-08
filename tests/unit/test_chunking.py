"""EXTR-02..EXTR-05, NORM-01..04: chunk metadata, audience rule, stable ids, normalization.

The document is built in code with neutral placeholder text; it is not medical content.
"""

import hashlib

import pytest
from docling_core.transforms.chunker.hierarchical_chunker import HierarchicalChunker
from docling_core.transforms.chunker.tokenizer.base import BaseTokenizer
from docling_core.types.doc import (
    BoundingBox,
    DocItemLabel,
    DoclingDocument,
    ProvenanceItem,
    Size,
    TableCell,
    TableData,
)

from glp1rag.chunking import (
    CHUNK_METADATA_KEYS,
    chunk_document,
    find_patient_boundary,
    make_chunk_id,
    make_chunker,
    normalize_text,
)

RECORD = {"doc_id": "us-nda000001-abcdef123456", "sha256": "ab" * 32, "jurisdiction": "US",
          "source_language": "en", "product_ids": ["p1"], "source_url": "https://example.test/l.pdf"}
PRODUCTS = {"p1": {"product_id": "p1", "brand": "BRANDX", "ingredient": "ingredienta"}}


def _prov(page):
    return ProvenanceItem(page_no=page, bbox=BoundingBox(l=0, t=0, r=1, b=1), charspan=(0, 1))


def _doc(with_patient_heading=True):
    d = DoclingDocument(name="fixture")
    for p in range(1, 5):
        d.add_page(page_no=p, size=Size(width=612, height=792))
    d.add_heading("Medication Guide", prov=_prov(1))  # before section 17: must be ignored
    d.add_heading("See 17 for PATIENT COUNSELING INFORMATION and Medication Guide.", prov=_prov(1))
    d.add_heading("1 INDICATIONS AND USAGE", prov=_prov(1))
    d.add_text(DocItemLabel.TEXT, "Placeholder professional paragraph one.", prov=_prov(1))
    d.add_heading("17 PATIENT COUNSELING INFORMATION", prov=_prov(2))
    d.add_text(DocItemLabel.TEXT, "Advise patients to read the Medication Guide.", prov=_prov(2))
    d.add_heading("What is placeholder product?", prov=_prov(3))  # reading-order quirk
    d.add_text(DocItemLabel.TEXT, "Placeholder patient paragraph before title.", prov=_prov(3))
    if with_patient_heading:
        d.add_heading("MEDICATION GUIDE", prov=_prov(3))
    d.add_text(DocItemLabel.TEXT, "Placeholder patient paragraph after title.", prov=_prov(3))
    d.add_heading("INSTRUCTIONS FOR USE" if with_patient_heading else "Storage", prov=_prov(4))
    d.add_text(DocItemLabel.TEXT, "Placeholder instruction step.", prov=_prov(4))
    return d


def _chunks(doc):
    return chunk_document(doc, RECORD, PRODUCTS, HierarchicalChunker(), title="Fixture label",
                          version_date="05/2026")


def test_boundary_is_lowest_patient_heading_page_after_section_17():
    page, heading, status = find_patient_boundary(_doc())
    assert (page, heading, status) == (3, "MEDICATION GUIDE", "page_boundary_after_section_17")


def test_audience_follows_page_boundary():
    chunks, status = _chunks(_doc())
    by_text = {c["text"]: c["audience"] for c in chunks}
    assert by_text["Placeholder professional paragraph one."] == "professional"
    assert by_text["Advise patients to read the Medication Guide."] == "professional"
    assert by_text["Placeholder patient paragraph before title."] == "patient"
    assert by_text["Placeholder patient paragraph after title."] == "patient"
    assert by_text["Placeholder instruction step."] == "patient"
    assert status == "page_boundary_after_section_17"


def test_no_patient_heading_marks_everything_professional():
    chunks, status = _chunks(_doc(with_patient_heading=False))
    assert {c["audience"] for c in chunks} == {"professional"}
    assert status == "no_patient_heading_found"


def test_every_metadata_key_present_with_source_values():
    chunks, _ = _chunks(_doc())
    for c in chunks:
        assert set(CHUNK_METADATA_KEYS) <= set(c), set(CHUNK_METADATA_KEYS) - set(c)
        assert c["doc_id"] == RECORD["doc_id"]
        assert c["source_sha256"] == RECORD["sha256"]
        assert c["product_ids"] == ["p1"]
        assert c["ingredient"] == "ingredienta"
        assert c["jurisdiction"] == "US"
        assert c["source_language"] == "en"
        assert c["version_date"] == "05/2026"
        assert c["is_current_version"] is True
        assert c["source_class"] == "regulatory_label"
    step = next(c for c in chunks if c["text"] == "Placeholder instruction step.")
    assert step["section_path"] == ["INSTRUCTIONS FOR USE"]
    assert (step["page_start"], step["page_end"]) == (4, 4)


def test_chunk_ids_are_stable_across_runs():
    a, _ = _chunks(_doc())
    b, _ = _chunks(_doc())
    assert [c["chunk_id"] for c in a] == [c["chunk_id"] for c in b]
    assert len({c["chunk_id"] for c in a}) == len(a)


def test_chunk_id_depends_on_doc_ordinal_and_text():
    base = make_chunk_id("d1", 3, "text")
    assert base == make_chunk_id("d1", 3, "text")
    assert base != make_chunk_id("d1", 3, "text changed")
    assert base != make_chunk_id("d1", 4, "text")
    assert base.startswith("d1:0003:")


# ---- corpus-cleanup NORM-01..04 ----


def test_checkbox_markers_become_plain_bullets():
    assert normalize_text("- [ ]  Swallow whole.\n- [x] 2.1 Instructions") == (
        "- Swallow whole.\n- 2.1 Instructions")


def test_private_use_bullet_glyph_is_removed():
    assert normalize_text("- [ ]  Store in the refrigerator.") == "- Store in the refrigerator."
    assert normalize_text("a   b") == "a b"


def test_other_characters_are_untouched():
    text = ("Do not freeze. Store at 2°C to 8°C (36°F to 46°F); 0.25 mg once weekly [see (5.1)]. "
            "Not [x] a checkbox mid-line - [ ] either.")
    assert normalize_text(text) == text


def test_chunk_text_ids_and_headings_use_normalized_text():
    d = _doc()
    d.add_heading(" Storage heading", prov=_prov(4))
    d.add_text(DocItemLabel.TEXT, "- [ ]  Placeholder normalized step.", prov=_prov(4))
    chunks, _ = _chunks(d)
    step = next(c for c in chunks if "Placeholder normalized step." in c["text"])
    assert step["text"] == "- Placeholder normalized step."
    assert step["text_sha256"] == hashlib.sha256(step["text"].encode()).hexdigest()
    assert step["chunk_id"].endswith(step["text_sha256"][:8])
    assert step["section_path"] == ["Storage heading"]
    assert not any("" in c["text"] or "- [ ]" in c["text"] for c in chunks)


# ---- corpus-cleanup TABLE-01..02 ----

class _WhitespaceTokenizer(BaseTokenizer):
    max_tokens: int = 200

    def count_tokens(self, text):
        return len(text.split())

    def get_max_tokens(self):
        return self.max_tokens

    def get_tokenizer(self):
        return None


def _switching_table_doc():
    d = DoclingDocument(name="table-fixture")
    d.add_page(page_no=1, size=Size(width=612, height=792))
    d.add_heading("2.3 Switching Placeholder", prov=_prov(1))
    cells = []
    for r, row in enumerate([["BRANDA", "BRANDB Tablets"], ["7 mg once daily", "4 mg once daily"],
                             ["14 mg once daily", "9 mg once daily"]]):
        for col, text in enumerate(row):
            cells.append(TableCell(text=text, start_row_offset_idx=r, end_row_offset_idx=r + 1,
                                   start_col_offset_idx=col, end_col_offset_idx=col + 1,
                                   column_header=(r == 0)))
    d.add_table(data=TableData(num_rows=3, num_cols=2, table_cells=cells), prov=_prov(1))
    return d


def test_table_chunks_keep_every_column_header_as_markdown():
    chunks, _ = chunk_document(_switching_table_doc(), RECORD, PRODUCTS,
                               make_chunker(_WhitespaceTokenizer()), title="Fixture",
                               version_date="05/2026")
    [table] = [c for c in chunks if "7 mg once daily" in c["text"]]
    lines = [ln.strip() for ln in table["text"].splitlines() if ln.strip().startswith("|")]
    header = [cell.strip() for cell in lines[0].strip("|").split("|")]
    assert header == ["BRANDA", "BRANDB Tablets"]
    rows = [[cell.strip() for cell in ln.strip("|").split("|")] for ln in lines[2:]]
    assert rows == [["7 mg once daily", "4 mg once daily"], ["14 mg once daily", "9 mg once daily"]]


def test_extraction_settings_record_table_options_serialization_and_normalization():
    from glp1rag.extract import extraction_settings

    s = extraction_settings()
    assert s["ocr"] is False
    assert s["table_structure"] == {"enabled": True, "mode": "accurate", "do_cell_matching": True}
    assert s["chunk_table_serialization"] == "markdown"
    assert s["text_normalization"].startswith("norm-v1")



def test_marker_spacing_and_indentation_rule():
    assert normalize_text("- [X]\t  Upper-case marker") == "- Upper-case marker"
    assert normalize_text("  - [ ] Indented item") == "  - Indented item"
    assert normalize_text("- [ ]\nNext line") == "- \nNext line"  # stops at the line break


@pytest.mark.parametrize("text", [
    "Store at 59\u00baF to 86\u00baF (15\u00baC to 30\u00baC).",
    "OZEMPIC\u00ae and RYBELSUS\u00ae tablets",
    "incidence \u22655% vs placebo \u2013 dose 0.25\u00a0mg, 14\u2009\u03bcg",
    "two  spaces\tand a tab stay",
    "\u201cquoted\u201d text and a dash \u2014 kept",
    "- plain bullet and [x] mid-line stay",
])
def test_normalization_leaves_realistic_label_text_unchanged(text):
    assert normalize_text(text) == text


# ---- spl-corpus SCHUNK-01..02 (SPL fixture from tests/unit/test_spl.py) ----

def _spl_chunks():
    from glp1rag.chunking import spl_locator
    from glp1rag.spl import parse_spl
    from tests.unit.test_spl import SPL

    label = parse_spl(SPL)
    record = dict(RECORD, spl_version="7", effective_time="20260130")
    chunks, status = chunk_document(label.doc, record, PRODUCTS, HierarchicalChunker(),
                                    title="Fixture SPL", version_date=label.effective_date,
                                    locator=spl_locator(label))
    return chunks, status


def test_spl_audience_comes_from_section_codes_including_inherited():
    chunks, status = _spl_chunks()
    by_text = {c["text"]: c for c in chunks}
    assert status == "spl_section_codes"
    assert by_text["Patient subsection text."]["audience"] == "patient"  # child of 42231-1
    assert by_text["- Layout list item."]["audience"] == "patient"
    assert by_text["Subsection placeholder text."]["audience"] == "professional"
    assert by_text["Highlight placeholder line."]["audience"] == "professional"


def test_spl_chunks_carry_section_and_version_fields_without_pages():
    chunks, _ = _spl_chunks()
    sub = next(c for c in chunks if c["text"] == "Subsection placeholder text.")
    assert (sub["section_code"], sub["spl_section_id"]) == ("42229-5", "s-dose-21")
    assert (sub["spl_version"], sub["effective_time"], sub["version_date"]) == (
        "7", "20260130", "2026-01-30")
    assert (sub["page_start"], sub["page_end"]) == (None, None)
    assert sub["section_path"][-1] == "2.1 Important Placeholder Instructions"
    for c in chunks:
        assert set(CHUNK_METADATA_KEYS) <= set(c)


def test_pdf_chunks_keep_pages_and_have_no_spl_fields():
    chunks, _ = _chunks(_doc())
    step = next(c for c in chunks if c["text"] == "Placeholder instruction step.")
    assert (step["page_start"], step["section_code"], step["spl_version"]) == (4, None, None)


def test_spl_locator_uses_the_chunks_first_item():
    from glp1rag.chunking import spl_locator
    from glp1rag.spl import parse_spl
    from tests.unit.test_spl import SPL

    label = parse_spl(SPL)
    ref = {getattr(it, "text", None): it.self_ref for it, _ in label.doc.iterate_items()}
    locate, _ = spl_locator(label)
    patient, professional = ref["Patient subsection text."], ref["Subsection placeholder text."]
    assert locate([{"self_ref": patient}, {"self_ref": professional}])["audience"] == "patient"
    assert locate([{"self_ref": professional}, {"self_ref": patient}])["audience"] == "professional"
    assert locate([])["audience"] == "professional"
