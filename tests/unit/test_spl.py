"""SPARSE-01..05: SPL XML -> DoclingDocument (synthetic SPL with placeholder text only)."""

import pytest
from docling_core.types.doc import ListItem, SectionHeaderItem, TableItem, TextItem

from glp1rag.spl import LAYOUT_TABLE_CELL_CHARS, SplError, parse_spl

LONG = "Placeholder layout prose. " * (LAYOUT_TABLE_CELL_CHARS // 20)

SPL = f"""<?xml version="1.0" encoding="UTF-8"?>
<document xmlns="urn:hl7-org:v3">
  <id root="doc-0001"/>
  <setId root="set-0001"/>
  <versionNumber value="7"/>
  <effectiveTime value="20260130"/>
  <component><structuredBody>
    <component><section><id root="s-data"/><code code="48780-1"/>
      <text><paragraph>product data, must be skipped</paragraph></text></section></component>
    <component><section><id root="s-dose"/><code code="34068-7"/>
      <title>2 DOSAGE AND ADMINISTRATION</title>
      <text><paragraph>Take one placeholder<br/>tablet daily [see Section (
          <linkHtml href="#x">2.2</linkHtml>
          )] .</paragraph>
        <list listType="unordered">
          <item><caption>o</caption>Bullet caption is dropped.</item>
          <item>&#8226; Leading bullet glyph is dropped.
            <list listType="ordered"><item>Nested ordered item.</item></list></item>
        </list>
        <table><tbody>
          <tr><td/><td>Weeks</td><td>Dose</td></tr>
          <tr><td>Starting</td><td>1 through 4</td><td>0.25 mg</td></tr>
          <tr><td rowspan="2">Dose<br/>Escalation</td><td>5 through 8</td><td>0.5 mg</td></tr>
          <tr><td>9 through 12</td><td>1 mg</td></tr>
        </tbody></table>
        <renderMultiMedia referencedObject="img-1"/>
      </text>
      <excerpt><highlight><text>
        <paragraph>Highlight placeholder line.</paragraph>
      </text></highlight></excerpt>
      <component><section><id root="s-dose-21"/><code code="42229-5"/>
        <title>2.1 Important Placeholder Instructions</title>
        <text><paragraph>Subsection placeholder text.</paragraph></text></section></component>
    </section></component>
    <component><section><id root="s-mg"/><code code="42231-1"/>
      <title>Medication Guide</title>
      <text><table><tbody><tr><td>
        <paragraph>{LONG}</paragraph>
        <list listType="unordered"><item>Layout list item.</item></list>
      </td></tr></tbody></table></text>
      <component><section><id root="s-mg-sub"/><code code="42229-5"/>
        <title>What is placeholder?</title>
        <text><paragraph>Patient subsection text.</paragraph></text></section></component>
    </section></component>
    <component><section><id root="s-pkg"/><code code="51945-4"/>
      <title>Package Label</title>
      <text><paragraph>carton text</paragraph></text></section></component>
  </structuredBody></component>
</document>""".encode()


@pytest.fixture(scope="module")
def label():
    return parse_spl(SPL)


def _items(label, cls):
    return [it for it, _ in label.doc.iterate_items() if isinstance(it, cls)]


def test_header_fields(label):
    assert (label.set_id, label.version, label.document_id, label.effective_time) == (
        "set-0001", "7", "doc-0001", "20260130")
    assert label.effective_date == "2026-01-30"


def test_headings_follow_section_nesting_depth(label):
    levels = {h.text: h.level for h in _items(label, SectionHeaderItem)}
    assert levels["2 DOSAGE AND ADMINISTRATION"] == 1
    assert levels["2.1 Important Placeholder Instructions"] == 2
    assert levels["2 DOSAGE AND ADMINISTRATION (Highlights)"] == 2
    assert levels["What is placeholder?"] == 2


def test_paragraph_br_and_link_spacing(label):
    texts = [t.text for t in _items(label, TextItem) if not isinstance(t, SectionHeaderItem)]
    assert "Take one placeholder tablet daily [see Section (2.2)]." in texts


def test_list_items_drop_bullet_captions_and_glyphs(label):
    items = {li.text: li.enumerated for li in _items(label, ListItem)}
    assert items["Bullet caption is dropped."] is False
    assert items["Leading bullet glyph is dropped."] is False
    assert items["Nested ordered item."] is True
    assert not any("•" in t for t in items)


def test_table_preserves_rowspan(label):
    [table] = [t for t in _items(label, TableItem) if t.data.num_rows == 4]
    span = next(c for c in table.data.table_cells if c.text == "Dose Escalation")
    assert (span.row_span, span.start_row_offset_idx, span.end_row_offset_idx) == (2, 2, 4)
    nine = next(c for c in table.data.table_cells if c.text == "9 through 12")
    assert (nine.start_row_offset_idx, nine.start_col_offset_idx) == (3, 1)
    one = next(c for c in table.data.table_cells if c.text == "1 mg")
    assert (one.start_row_offset_idx, one.start_col_offset_idx) == (3, 2)


def test_layout_table_becomes_prose(label):
    assert label.layout_tables == 1
    texts = [t.text for t in _items(label, TextItem)]
    assert any(t.startswith("Placeholder layout prose.") for t in texts)
    assert "Layout list item." in [li.text for li in _items(label, ListItem)]
    assert all(t.data.num_rows == 4 for t in _items(label, TableItem))


def test_skipped_sections_and_images_are_reported(label):
    assert [s["code"] for s in label.skipped_sections] == ["48780-1", "51945-4"]
    assert label.images == 1
    all_text = " ".join(getattr(it, "text", "") for it, _ in label.doc.iterate_items())
    assert "carton text" not in all_text and "product data" not in all_text


def test_highlights_are_marked(label):
    hl = [label.item_sections[t.self_ref] for t in _items(label, TextItem)
          if t.text == "Highlight placeholder line."]
    assert hl and hl[0]["highlight"] is True and hl[0]["section_code"] == "34068-7"


def test_patient_flag_follows_section_codes_and_inheritance(label):
    by_text = {getattr(it, "text", None): label.item_sections.get(it.self_ref)
               for it, _ in label.doc.iterate_items()}
    assert by_text["Patient subsection text."]["patient"] is True  # inherits 42231-1
    assert by_text["Patient subsection text."]["section_code"] == "42229-5"
    assert by_text["Subsection placeholder text."]["patient"] is False


def test_incomplete_header_is_rejected():
    bad = SPL.replace(b'<versionNumber value="7"/>', b"")
    with pytest.raises(SplError, match="version"):
        parse_spl(bad)



A390, B401 = "a" * 390, "b" * 401  # literal lengths around the 400-character layout rule

SPL_TABLES = f"""<?xml version="1.0" encoding="UTF-8"?>
<document xmlns="urn:hl7-org:v3">
  <id root="doc-t"/><setId root="set-t"/><versionNumber value="3"/>
  <effectiveTime value="20260618"/>
  <component><structuredBody>
    <component><section><id root="s-t"/><code code="34069-5"/><title>16 HOW SUPPLIED</title>
      <text>
        <table>
          <thead><tr><th colspan="2">Pens</th><th>Other</th></tr></thead>
          <tbody>
            <tr><td>Prior to first use</td><td>After first use</td><td>x</td></tr>
            <tr><td colspan="2">Merged body cell</td><td>tail</td></tr>
            <tr><th>Body header</th><td>v</td><td>w</td></tr>
          </tbody>
        </table>
        <table><tbody><tr><td>{A390}</td><td>short</td></tr></tbody></table>
        <table><tbody><tr><td>{B401}</td><td>short2</td></tr></tbody></table>
      </text></section></component>
  </structuredBody></component>
</document>""".encode()


def _cells(table):
    return {c.text: c for c in table.data.table_cells}


def test_colspan_cells_span_columns_and_shift_the_next_cell():
    lab = parse_spl(SPL_TABLES)
    [table] = [t for t in _items(lab, TableItem) if "Pens" in _cells(t)]
    cells = _cells(table)
    assert table.data.num_cols == 3 and table.data.num_rows == 4
    pens, other = cells["Pens"], cells["Other"]
    assert (pens.col_span, pens.start_col_offset_idx, pens.end_col_offset_idx) == (2, 0, 2)
    assert other.start_col_offset_idx == 2
    merged, tail = cells["Merged body cell"], cells["tail"]
    assert (merged.col_span, merged.start_col_offset_idx, merged.start_row_offset_idx) == (2, 0, 2)
    assert (tail.start_col_offset_idx, tail.start_row_offset_idx) == (2, 2)


def test_thead_rows_and_th_cells_are_column_headers():
    lab = parse_spl(SPL_TABLES)
    [table] = [t for t in _items(lab, TableItem) if "Pens" in _cells(t)]
    cells = _cells(table)
    assert cells["Pens"].column_header is True and cells["Other"].column_header is True
    assert cells["Body header"].column_header is True
    assert cells["Prior to first use"].column_header is False
    assert cells["v"].column_header is False


def test_layout_rule_turns_only_tables_with_a_cell_over_400_characters_into_prose():
    assert LAYOUT_TABLE_CELL_CHARS == 400
    lab = parse_spl(SPL_TABLES)
    tables = _items(lab, TableItem)
    assert lab.layout_tables == 1
    assert any(A390 in _cells(t) for t in tables)  # 390 characters: still a data table
    assert not any(B401 in _cells(t) for t in tables)
    texts = [t.text for t in _items(lab, TextItem)]
    assert B401 in texts and "short2" in texts



C400 = "c" * 400  # exactly at the rule: not longer than 400, so still a data table

SPL_TABLES2 = f"""<?xml version="1.0" encoding="UTF-8"?>
<document xmlns="urn:hl7-org:v3">
  <id root="doc-t2"/><setId root="set-t2"/><versionNumber value="4"/>
  <effectiveTime value="20260618"/>
  <component><structuredBody>
    <component><section><id root="s-t2"/><code code="34092-7"/><title>14 STUDIES</title>
      <text>
        <table>
          <thead><tr><td>TD header one</td><td>TD header two</td></tr></thead>
          <tbody><tr><td>x1</td><td>x2</td></tr></tbody>
        </table>
        <table><tbody><tr><td>{C400}</td><td>at400</td></tr></tbody></table>
        <table><tbody>
          <tr><td rowspan="2" colspan="2">Big</td><td>r0c2</td></tr>
          <tr><td>r1c2</td></tr>
        </tbody></table>
        <table><tbody>
          <tr><td>a</td><td colspan="3">wide</td></tr>
          <tr><td>b</td></tr>
        </tbody></table>
      </text></section></component>
  </structuredBody></component>
</document>""".encode()


def _table_with(lab, text):
    [table] = [t for t in _items(lab, TableItem) if text in _cells(t)]
    return table


def test_thead_rows_of_td_cells_are_column_headers():
    lab = parse_spl(SPL_TABLES2)
    cells = _cells(_table_with(lab, "TD header one"))
    assert cells["TD header one"].column_header is True
    assert cells["TD header two"].column_header is True
    assert cells["x1"].column_header is False


def test_cell_of_exactly_400_characters_keeps_a_data_table():
    lab = parse_spl(SPL_TABLES2)
    assert lab.layout_tables == 0
    assert _cells(_table_with(lab, C400))["at400"].start_col_offset_idx == 1


def test_cell_with_row_and_column_span_blocks_the_next_row():
    lab = parse_spl(SPL_TABLES2)
    table = _table_with(lab, "Big")
    cells = _cells(table)
    big = cells["Big"]
    assert (big.start_row_offset_idx, big.end_row_offset_idx,
            big.start_col_offset_idx, big.end_col_offset_idx) == (0, 2, 0, 2)
    assert (cells["r1c2"].start_row_offset_idx, cells["r1c2"].start_col_offset_idx) == (1, 2)
    assert (table.data.num_rows, table.data.num_cols) == (2, 3)


def test_row_ending_in_a_colspan_sets_the_table_width():
    lab = parse_spl(SPL_TABLES2)
    table = _table_with(lab, "wide")
    wide = _cells(table)["wide"]
    assert (wide.start_col_offset_idx, wide.end_col_offset_idx) == (1, 4)
    assert (table.data.num_rows, table.data.num_cols) == (2, 4)
