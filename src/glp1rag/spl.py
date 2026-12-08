"""Parse FDA Structured Product Labeling (SPL, HL7 v3) XML into a DoclingDocument.

Structure-preserving and text-faithful: section titles become headings at their nesting
depth, paragraphs become text items, list items become list items (bullet captions dropped),
tables keep row and column spans, and <br/> becomes a space. Sections holding product data
(48780-1) or package-label panels (51945-4) are skipped, and images are counted, not described.
Every emitted item is mapped to its section (LOINC code, section id, patient-labeling flag).
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from docling_core.types.doc import DocItemLabel, DoclingDocument, TableCell, TableData

V = "{urn:hl7-org:v3}"
PATIENT_SECTION_CODES = {"42231-1": "Medication Guide", "59845-8": "Instructions for Use",
                         "42230-3": "Patient Package Insert"}
SKIPPED_SECTION_CODES = {"48780-1": "SPL product data elements",
                         "51945-4": "Package label / principal display panel"}
INLINE_SKIP = {"caption", "list", "table", "renderMultiMedia"}
WS = re.compile(r"\s+")
# A table with any cell longer than this is a page-layout table (Medication Guides and
# Instructions for Use are laid out this way); its cells are read row by row as prose.
LAYOUT_TABLE_CELL_CHARS = 400
OPEN_SPACE = re.compile(r"([(\[])\s+")
SPACE_CLOSE = re.compile(r"\s+([)\].,;:])")
LEADING_BULLET = re.compile("^[\u2022\uf0b7\u25aa\u25e6]\\s*")


class SplError(ValueError):
    pass


@dataclass
class SplLabel:
    doc: DoclingDocument
    set_id: str
    version: str
    document_id: str
    effective_time: str  # YYYYMMDD as in the SPL
    item_sections: dict[str, dict] = field(default_factory=dict)
    skipped_sections: list[dict] = field(default_factory=list)
    images: int = 0
    layout_tables: int = 0

    @property
    def effective_date(self) -> str:
        t = self.effective_time
        return f"{t[:4]}-{t[4:6]}-{t[6:8]}"


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _text(el: ET.Element | None, skip: set[str] = INLINE_SKIP) -> str:
    """Visible text of an element; <br/> and paragraph boundaries become spaces."""
    if el is None:
        return ""
    parts: list[str] = []

    def walk(node: ET.Element) -> None:
        if node.text:
            parts.append(node.text)
        for child in node:
            tag = _local(child.tag)
            if tag == "br":
                parts.append(" ")
            elif tag not in skip:
                if tag == "paragraph":
                    parts.append(" ")
                walk(child)
                if tag == "paragraph":
                    parts.append(" ")
            if child.tail:
                parts.append(child.tail)

    walk(el)
    return tidy(WS.sub(" ", "".join(parts)).strip())


def tidy(text: str) -> str:
    """spl-tidy-v1: drop XML-indentation spaces just inside brackets and before punctuation."""
    text = OPEN_SPACE.sub(r"\1", text)
    return SPACE_CLOSE.sub(r"\1", text)


def spl_header(root: ET.Element) -> dict:
    def attr(path: str, name: str) -> str | None:
        el = root.find(path)
        return el.get(name) if el is not None else None

    return {"set_id": attr(f"{V}setId", "root"), "version": attr(f"{V}versionNumber", "value"),
            "document_id": attr(f"{V}id", "root"),
            "effective_time": attr(f"{V}effectiveTime", "value")}


class _Builder:
    def __init__(self, name: str):
        self.doc = DoclingDocument(name=name)
        self.item_sections: dict[str, dict] = {}
        self.skipped: list[dict] = []
        self.images = 0
        self.layout_tables = 0

    def _map(self, item, info: dict) -> None:
        self.item_sections[item.self_ref] = info

    def section(self, sec: ET.Element, depth: int, patient: bool) -> None:
        code_el = sec.find(f"{V}code")
        code = code_el.get("code") if code_el is not None else None
        title = _text(sec.find(f"{V}title"))
        if code in SKIPPED_SECTION_CODES:
            self.skipped.append({"code": code, "title": title,
                                 "reason": SKIPPED_SECTION_CODES[code]})
            return
        patient = patient or code in PATIENT_SECTION_CODES
        id_el = sec.find(f"{V}id")
        info = {"section_code": code,
                "section_id": id_el.get("root") if id_el is not None else None,
                "section_title": title, "patient": patient, "highlight": False}
        if title:
            self._map(self.doc.add_heading(title, level=min(depth, 100)), info)
        text_el = sec.find(f"{V}text")
        if text_el is not None:
            self.blocks(text_el, info)
        for excerpt in sec.findall(f"{V}excerpt"):
            hl_text = excerpt.find(f"{V}highlight/{V}text")
            if hl_text is not None:
                hl_info = dict(info, highlight=True)
                heading = f"{title} (Highlights)" if title else "Highlights"
                self._map(self.doc.add_heading(heading, level=min(depth + 1, 100)), hl_info)
                self.blocks(hl_text, hl_info)
        for comp in sec.findall(f"{V}component"):
            sub = comp.find(f"{V}section")
            if sub is not None:
                self.section(sub, depth + 1, patient)

    def blocks(self, container: ET.Element, info: dict, parent=None) -> None:
        if container.text and container.text.strip():
            self._map(self.doc.add_text(DocItemLabel.TEXT, WS.sub(" ", container.text).strip(),
                                        parent=parent), info)
        for child in container:
            tag = _local(child.tag)
            if tag == "list":
                self.list(child, info, parent)
            elif tag == "table":
                self.table_or_layout(child, info, parent)
            elif tag == "renderMultiMedia":
                self.images += 1
            else:  # paragraph or stray inline content
                self.images += sum(1 for _ in child.iter(f"{V}renderMultiMedia"))
                text = _text(child)
                if text:
                    self._map(self.doc.add_text(DocItemLabel.TEXT, text, parent=parent), info)
            if child.tail and child.tail.strip():
                self._map(self.doc.add_text(DocItemLabel.TEXT, WS.sub(" ", child.tail).strip(),
                                            parent=parent), info)

    def list(self, lst: ET.Element, info: dict, parent=None) -> None:
        group = self.doc.add_list_group(parent=parent)
        enumerated = lst.get("listType") == "ordered"
        for item in lst.findall(f"{V}item"):
            self.images += sum(1 for _ in item.iter(f"{V}renderMultiMedia"))
            text = LEADING_BULLET.sub("", _text(item))
            anchor = group
            if text:
                li = self.doc.add_list_item(text, enumerated=enumerated, parent=group)
                self._map(li, info)
                anchor = li
            for sub in item:
                tag = _local(sub.tag)
                if tag == "list":
                    self.list(sub, info, anchor)
                elif tag == "table":
                    self.table_or_layout(sub, info, anchor)

    def table_or_layout(self, tbl: ET.Element, info: dict, parent=None) -> None:
        cells = [c for c in tbl.iter() if _local(c.tag) in ("td", "th")]
        if any(len(_text(c, skip={"renderMultiMedia"})) > LAYOUT_TABLE_CELL_CHARS for c in cells):
            self.layout_tables += 1
            for cell in cells_in_row_order(tbl):
                self.blocks(cell, info, parent)
        else:
            self.table(tbl, info, parent)

    def table(self, tbl: ET.Element, info: dict, parent=None) -> None:
        rows: list[tuple[ET.Element, bool]] = []
        for part in tbl:
            tag = _local(part.tag)
            if tag in ("thead", "tbody", "tfoot"):
                rows.extend((tr, tag == "thead") for tr in part.findall(f"{V}tr"))
            elif tag == "tr":
                rows.append((part, False))
        occupied: set[tuple[int, int]] = set()
        cells: list[TableCell] = []
        n_cols = 0
        for r, (tr, in_head) in enumerate(rows):
            c = 0
            for cell in tr:
                ctag = _local(cell.tag)
                if ctag not in ("td", "th"):
                    continue
                while (r, c) in occupied:
                    c += 1
                rs = max(1, int(cell.get("rowspan") or 1))
                cs = max(1, int(cell.get("colspan") or 1))
                self.images += sum(1 for _ in cell.iter(f"{V}renderMultiMedia"))
                cells.append(TableCell(
                    text=_text(cell, skip={"caption", "renderMultiMedia"}), row_span=rs,
                    col_span=cs, start_row_offset_idx=r, end_row_offset_idx=r + rs,
                    start_col_offset_idx=c, end_col_offset_idx=c + cs,
                    column_header=in_head or ctag == "th"))
                occupied.update((i, j) for i in range(r, r + rs) for j in range(c, c + cs))
                c += cs
                n_cols = max(n_cols, c)
        n_rows = max([r for r, _ in occupied], default=-1) + 1
        caption = None
        cap_text = _text(tbl.find(f"{V}caption"), skip={"renderMultiMedia"})
        if cap_text:
            caption = self.doc.add_text(DocItemLabel.CAPTION, cap_text, parent=parent)
            self._map(caption, info)
        if cells:
            item = self.doc.add_table(data=TableData(num_rows=n_rows, num_cols=n_cols,
                                                     table_cells=cells),
                                      caption=caption, parent=parent)
            self._map(item, info)


def cells_in_row_order(tbl: ET.Element) -> list[ET.Element]:
    """Top-level cells of a table (not of nested tables), row by row."""
    out = []
    for part in tbl:
        rows = part.findall(f"{V}tr") if _local(part.tag) in ("thead", "tbody", "tfoot") \
            else ([part] if _local(part.tag) == "tr" else [])
        for tr in rows:
            out.extend(c for c in tr if _local(c.tag) in ("td", "th"))
    return out


def parse_spl(xml_bytes: bytes) -> SplLabel:
    root = ET.fromstring(xml_bytes)
    header = spl_header(root)
    if not all(header.values()):
        raise SplError(f"SPL header incomplete: {header}")
    body = root.find(f".//{V}structuredBody")
    if body is None:
        raise SplError("SPL has no structuredBody")
    b = _Builder(name=header["document_id"])
    for comp in body.findall(f"{V}component"):
        sec = comp.find(f"{V}section")
        if sec is not None:
            b.section(sec, depth=1, patient=False)
    return SplLabel(doc=b.doc, item_sections=b.item_sections, skipped_sections=b.skipped,
                    images=b.images, layout_tables=b.layout_tables, **header)
