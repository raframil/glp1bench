"""TABLE-01/02 and NORM-04 at the pipeline level (cli.make_chunker, converter, report)."""

import json
import shutil
from pathlib import Path

from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions, TableFormerMode

import glp1rag.cli as cli
import glp1rag.extract as extract
from glp1rag import chunking
from glp1rag.chunking import NORMALIZATION_RULE, chunk_document
from tests.unit.test_chunking import PRODUCTS, RECORD, _switching_table_doc, _WhitespaceTokenizer

ROOT = Path(__file__).resolve().parents[2]


def _non_default_options():
    opts = PdfPipelineOptions(do_ocr=False, do_table_structure=True)
    opts.table_structure_options.do_cell_matching = False
    opts.table_structure_options.mode = TableFormerMode.FAST
    return opts


def test_cli_chunker_serializes_tables_as_markdown(monkeypatch):
    import docling_core.transforms.chunker.tokenizer.huggingface as hf
    import transformers

    monkeypatch.setattr(transformers.AutoTokenizer, "from_pretrained", lambda name: object())
    monkeypatch.setattr(hf, "HuggingFaceTokenizer",
                        lambda tokenizer, max_tokens: _WhitespaceTokenizer(max_tokens=max_tokens))
    cfg = cli.load_config(ROOT / "config" / "pilot.toml")
    chunks, _ = chunk_document(_switching_table_doc(), RECORD, PRODUCTS, cli.make_chunker(cfg),
                               title="Fixture", version_date="05/2026")
    table = next(c for c in chunks if "7 mg once daily" in c["text"])
    header = next(ln for ln in table["text"].splitlines() if ln.startswith("|"))
    assert [cell.strip() for cell in header.strip("|").split("|")] == ["BRANDA", "BRANDB Tablets"]


def test_extraction_settings_follow_the_actual_pipeline_options(monkeypatch):
    monkeypatch.setattr(extract, "pipeline_options", _non_default_options)
    s = extract.extraction_settings()
    assert s["table_structure"] == {"enabled": True, "mode": "fast", "do_cell_matching": False}


def test_converter_uses_the_pipeline_options(monkeypatch):
    opts = _non_default_options()
    monkeypatch.setattr(extract, "pipeline_options", lambda: opts)
    converter = extract.make_converter()
    assert converter.format_to_options[InputFormat.PDF].pipeline_options is opts


def test_extract_report_records_the_settings(tmp_path, monkeypatch):
    doc_id = RECORD["doc_id"]
    for d in ("config", "corpus/extracted", "corpus/raw"):
        (tmp_path / d).mkdir(parents=True)
    shutil.copy(ROOT / "config" / "pilot.toml", tmp_path / "config" / "pilot.toml")
    (tmp_path / "corpus" / "sources.toml").write_text(
        '[[products]]\nproduct_id = "p1"\nbrand = "BRANDX"\ningredient = "ingredienta"\n'
        'dosage_form = "tablets"\nroute = "oral"\napplication_number = "NDA000001"\n'
        'jurisdiction = "US"\n\n[[sources]]\nsource_id = "src1"\ntitle = "Fixture label"\n'
        'url = "https://example.test/x.pdf"\n')
    rec = dict(RECORD, source_id="src1", acquisition_status="ok", raw_path="corpus/raw/x.pdf")
    (tmp_path / "corpus" / "manifest.jsonl").write_text(json.dumps(rec) + "\n")
    _switching_table_doc().save_as_json(tmp_path / "corpus" / "extracted" / f"{doc_id}.json")
    monkeypatch.setattr(extract, "pipeline_options", _non_default_options)
    monkeypatch.setattr(cli, "make_chunker",
                        lambda cfg: chunking.make_chunker(_WhitespaceTokenizer()))
    assert cli.main(["--config", str(tmp_path / "config" / "pilot.toml"), "extract"]) == 0
    report = json.loads((tmp_path / "corpus" / "extraction_report.json").read_text())
    assert report["settings"] == {
        "ocr": False, "table_structure": {"enabled": True, "mode": "fast",
                                          "do_cell_matching": False},
        "chunk_table_serialization": "markdown", "text_normalization": NORMALIZATION_RULE}


def test_extract_chunks_indexed_spl_and_skips_non_indexed_pdf(tmp_path, monkeypatch):
    from tests.unit.test_spl import SPL

    for d in ("config", "corpus/extracted", "corpus/raw"):
        (tmp_path / d).mkdir(parents=True)
    shutil.copy(ROOT / "config" / "pilot.toml", tmp_path / "config" / "pilot.toml")
    (tmp_path / "corpus" / "sources.toml").write_text(
        '[[products]]\nproduct_id = "p1"\nbrand = "BRANDX"\ningredient = "ingredienta"\n'
        'dosage_form = "tablets"\nroute = "oral"\napplication_number = "NDA000001"\n'
        'jurisdiction = "US"\n\n'
        '[[sources]]\nsource_id = "pdf1"\ntitle = "PDF label"\nformat = "pdf"\nindexed = false\n\n'
        '[[sources]]\nsource_id = "spl1"\ntitle = "SPL label"\nformat = "spl"\nindexed = true\n')
    (tmp_path / "corpus" / "raw" / "spl-doc.xml").write_bytes(SPL)
    pdf = dict(RECORD, doc_id="pdf-doc", source_id="pdf1", format="pdf",
               acquisition_status="ok", raw_path="corpus/raw/missing.pdf")
    spl = dict(RECORD, doc_id="spl-doc", source_id="spl1", format="spl", spl_version="7",
               effective_time="20260130", acquisition_status="ok",
               raw_path="corpus/raw/spl-doc.xml")
    (tmp_path / "corpus" / "manifest.jsonl").write_text(
        json.dumps(pdf) + "\n" + json.dumps(spl) + "\n")
    monkeypatch.setattr(cli, "make_chunker",
                        lambda cfg: chunking.make_chunker(_WhitespaceTokenizer()))
    assert cli.main(["--config", str(tmp_path / "config" / "pilot.toml"), "extract"]) == 0
    chunks = [json.loads(line) for line in
              (tmp_path / "corpus" / "chunks.jsonl").read_text().splitlines()]
    assert {c["doc_id"] for c in chunks} == {"spl-doc"}
    assert {c["title"] for c in chunks} == {"SPL label"}
    assert {c["version_date"] for c in chunks} == {"2026-01-30"}
    assert {c["audience"] for c in chunks} == {"patient", "professional"}
    report = {d["doc_id"]: d for d in json.loads(
        (tmp_path / "corpus" / "extraction_report.json").read_text())["documents"]}
    assert report["pdf-doc"]["status"] == "not_indexed"
    s = report["spl-doc"]
    assert (s["format"], s["spl_version"], s["effective_time"], s["audience_rule"]) == (
        "spl", "7", "20260130", "spl_section_codes")
    assert (s["layout_tables"], s["images"]) == (1, 1)
    assert [x["code"] for x in s["skipped_sections"]] == ["48780-1", "51945-4"]
    assert s["chunk_count"] == len(chunks) == s["patient_chunks"] + s["professional_chunks"]
