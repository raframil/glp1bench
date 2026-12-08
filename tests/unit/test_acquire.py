"""CORP-01..04, SACQ-01..02: acquisition provenance, failures, dedup, ids, SPL zips."""

import hashlib
import io
import json
import zipfile
from datetime import UTC, datetime

from glp1rag.acquire import FetchResult, acquire, make_doc_id

PDF = b"%PDF-1.7\nfake label bytes\n"


def _source(**kw):
    base = {
        "source_id": "src1",
        "url": "https://example.test/label.pdf",
        "source_org": "Test Org",
        "jurisdiction": "US",
        "source_language": "en",
        "document_type": "label",
        "application_number": "NDA000001",
        "supplement": "SUPPL-1",
        "product_ids": ["p1"],
        "notes": "",
    }
    base.update(kw)
    return base


def _fetch_ok(url):
    return FetchResult(status=200, content_type="application/pdf", body=PDF, error=None)


def _now():
    return datetime(2026, 9, 28, 12, 0, 0, tzinfo=UTC)


def _manifest(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def test_successful_download_records_all_provenance_fields(tmp_path):
    manifest = tmp_path / "manifest.jsonl"
    acquire([_source()], tmp_path / "raw", manifest, fetch=_fetch_ok, now=_now, root=tmp_path)
    [rec] = _manifest(manifest)
    for key in ["doc_id", "source_url", "sha256", "retrieved_at", "source_org", "jurisdiction",
                "source_language", "product_ids", "application_number", "supplement",
                "document_type", "http_status", "acquisition_status"]:
        assert key in rec, key
    assert rec["sha256"] == hashlib.sha256(PDF).hexdigest()
    assert rec["retrieved_at"] == "2026-09-28T12:00:00Z"
    assert rec["acquisition_status"] == "ok"
    assert rec["http_status"] == 200
    assert rec["product_ids"] == ["p1"]
    assert (tmp_path / rec["raw_path"]).read_bytes() == PDF


def test_http_failure_is_recorded_without_document(tmp_path):
    manifest = tmp_path / "manifest.jsonl"

    def fetch(url):
        return FetchResult(status=404, content_type="text/html", body=b"<html>", error=None)

    acquire([_source()], tmp_path / "raw", manifest, fetch=fetch, now=_now, root=tmp_path)
    [rec] = _manifest(manifest)
    assert rec["acquisition_status"] == "failed"
    assert rec["doc_id"] is None
    assert "404" in rec["error"]
    assert not any((tmp_path / "raw").glob("*"))


def test_non_pdf_content_is_recorded_as_failed(tmp_path):
    manifest = tmp_path / "manifest.jsonl"

    def fetch(url):
        return FetchResult(status=200, content_type="text/html", body=b"<html>", error=None)

    acquire([_source()], tmp_path / "raw", manifest, fetch=fetch, now=_now, root=tmp_path)
    [rec] = _manifest(manifest)
    assert rec["acquisition_status"] == "failed"
    assert rec["doc_id"] is None
    assert "not a PDF" in rec["error"]


def test_network_error_is_recorded_as_failed(tmp_path):
    manifest = tmp_path / "manifest.jsonl"

    def fetch(url):
        return FetchResult(status=None, content_type=None, body=None, error="timed out")

    acquire([_source()], tmp_path / "raw", manifest, fetch=fetch, now=_now, root=tmp_path)
    [rec] = _manifest(manifest)
    assert rec["acquisition_status"] == "failed"
    assert rec["error"] == "timed out"


def test_reacquiring_same_source_does_not_duplicate_document(tmp_path):
    manifest = tmp_path / "manifest.jsonl"
    for _ in range(2):
        acquire([_source()], tmp_path / "raw", manifest, fetch=_fetch_ok, now=_now, root=tmp_path,
                refresh=True)
    ok = [r for r in _manifest(manifest) if r["acquisition_status"] == "ok"]
    assert len(ok) == 1


def test_identical_bytes_from_another_url_is_marked_duplicate(tmp_path):
    manifest = tmp_path / "manifest.jsonl"
    sources = [_source(), _source(source_id="src2", url="https://example.test/copy.pdf")]
    acquire(sources, tmp_path / "raw", manifest, fetch=_fetch_ok, now=_now, root=tmp_path)
    recs = _manifest(manifest)
    assert [r["acquisition_status"] for r in recs] == ["ok", "duplicate"]
    assert recs[1]["doc_id"] is None
    assert recs[1]["duplicate_of"] == recs[0]["doc_id"]
    assert len(list((tmp_path / "raw").glob("*.pdf"))) == 1


def test_doc_id_is_deterministic_and_content_bound():
    a = make_doc_id("US", "NDA209637", "ab" * 32)
    assert a == make_doc_id("US", "NDA209637", "ab" * 32)
    assert a != make_doc_id("US", "NDA209637", "cd" * 32)
    assert a.startswith("us-nda209637-")


# ---- spl-corpus SACQ-01..02 ----

SPL_XML = (b'<?xml version="1.0"?><document xmlns="urn:hl7-org:v3"><id root="doc-77"/>'
           b'<setId root="set-abc"/><versionNumber value="7"/><effectiveTime value="20260130"/>'
           b'<component><structuredBody/></component></document>')


def _zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def _spl_source(**kw):
    return _source(source_id="spl1", format="spl", setid="set-abc", spl_version=7,
                   url="https://example.test/getFile?setid=set-abc&version=7", **kw)


def _fetch_bytes(body):
    return lambda url: FetchResult(status=200, content_type="application/zip", body=body,
                                   error=None)


def test_spl_zip_records_header_fields_and_stores_the_xml(tmp_path):
    body = _zip({"doc-77.xml": SPL_XML, "figure.jpg": b"\xff\xd8"})
    manifest = tmp_path / "m.jsonl"
    acquire([_spl_source()], tmp_path / "raw", manifest, fetch=_fetch_bytes(body), now=_now,
            root=tmp_path)
    [rec] = _manifest(manifest)
    assert rec["acquisition_status"] == "ok"
    assert (rec["format"], rec["setid"], rec["spl_version"], rec["spl_document_id"],
            rec["effective_time"]) == ("spl", "set-abc", "7", "doc-77", "20260130")
    assert rec["sha256"] == hashlib.sha256(SPL_XML).hexdigest()
    assert rec["zip_sha256"] == hashlib.sha256(body).hexdigest()
    assert rec["raw_path"].endswith(".xml")
    assert (tmp_path / rec["raw_path"]).read_bytes() == SPL_XML


def test_spl_version_mismatch_fails_without_document(tmp_path):
    body = _zip({"d.xml": SPL_XML.replace(b'value="7"', b'value="8"')})
    manifest = tmp_path / "m.jsonl"
    acquire([_spl_source()], tmp_path / "raw", manifest, fetch=_fetch_bytes(body), now=_now,
            root=tmp_path)
    [rec] = _manifest(manifest)
    assert rec["acquisition_status"] == "failed" and rec["doc_id"] is None
    assert "set-abc v7" in rec["error"] and "v8" in rec["error"]
    assert not any((tmp_path / "raw").glob("*"))


def test_spl_setid_mismatch_fails(tmp_path):
    body = _zip({"d.xml": SPL_XML.replace(b"set-abc", b"set-other")})
    manifest = tmp_path / "m.jsonl"
    acquire([_spl_source()], tmp_path / "raw", manifest, fetch=_fetch_bytes(body), now=_now,
            root=tmp_path)
    [rec] = _manifest(manifest)
    assert rec["acquisition_status"] == "failed" and "set-other" in rec["error"]


def test_spl_download_that_is_not_a_single_xml_zip_fails(tmp_path):
    cases = [b"<html>not a zip</html>", _zip({"a.xml": SPL_XML, "b.xml": SPL_XML}),
             _zip({"only.jpg": b"x"})]
    for i, body in enumerate(cases):
        manifest = tmp_path / f"m{i}.jsonl"
        acquire([_spl_source()], tmp_path / f"raw{i}", manifest, fetch=_fetch_bytes(body),
                now=_now, root=tmp_path)
        [rec] = _manifest(manifest)
        assert rec["acquisition_status"] == "failed" and rec["doc_id"] is None, i


def test_pdf_records_carry_their_format(tmp_path):
    manifest = tmp_path / "m.jsonl"
    acquire([_source()], tmp_path / "raw", manifest, fetch=_fetch_ok, now=_now, root=tmp_path)
    assert _manifest(manifest)[0]["format"] == "pdf"



def test_corrupt_zip_or_unparsable_xml_is_recorded_as_failed(tmp_path):
    cases = [b"PK\x03\x04 this is not really a zip", _zip({"d.xml": b"<document><unclosed>"})]
    for i, body in enumerate(cases):
        manifest = tmp_path / f"c{i}.jsonl"
        acquire([_spl_source(), _source(source_id="pdf-after")], tmp_path / f"r{i}", manifest,
                fetch=lambda url, b=body: (_fetch_bytes(b)(url) if "set-abc" in url
                                           else _fetch_ok(url)),
                now=_now, root=tmp_path)
        recs = _manifest(manifest)
        assert [r["acquisition_status"] for r in recs] == ["failed", "ok"], i  # run continues
        assert "unreadable SPL download" in recs[0]["error"], i



def test_corrupted_deflate_stream_is_recorded_as_failed(tmp_path):
    payload = b"<document>" + b"".join(hashlib.sha256(str(i).encode()).hexdigest().encode()
                                        for i in range(400)) + b"</document>"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("d.xml", payload)
    body = bytearray(buf.getvalue())
    body[35] = body[36] = 0xFF  # first bytes of the deflate stream: raises zlib.error on read
    manifest = tmp_path / "z.jsonl"
    acquire([_spl_source()], tmp_path / "raw", manifest, fetch=_fetch_bytes(bytes(body)),
            now=_now, root=tmp_path)
    [rec] = _manifest(manifest)
    assert rec["acquisition_status"] == "failed" and "error" in rec["error"].lower()
    assert "unreadable SPL download" in rec["error"]
