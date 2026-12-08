"""Download declared official sources and record their provenance."""

from __future__ import annotations

import hashlib
import json
import tomllib
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

USER_AGENT = "glp1rag-research-pilot/0.1 (academic research; contact via repository owner)"


@dataclass(frozen=True)
class FetchResult:
    status: int | None
    content_type: str | None
    body: bytes | None
    error: str | None


def http_fetch(url: str, timeout: float = 120.0) -> FetchResult:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return FetchResult(resp.status, resp.headers.get("Content-Type"), resp.read(), None)
    except urllib.error.HTTPError as e:
        return FetchResult(e.code, e.headers.get("Content-Type"), None, f"HTTP {e.code}")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return FetchResult(None, None, None, str(e))


def make_doc_id(jurisdiction: str, application_number: str, sha256: str) -> str:
    return f"{jurisdiction.lower()}-{application_number.lower()}-{sha256[:12]}"


def load_sources(path: str | Path) -> dict:
    return tomllib.loads(Path(path).read_text())


def read_manifest(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def _utc(now: Callable[[], datetime]) -> str:
    return now().astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def acquire(sources: list[dict], raw_dir: Path, manifest_path: Path,
            fetch: Callable[[str], FetchResult] = http_fetch,
            now: Callable[[], datetime] = lambda: datetime.now(UTC),
            root: Path | None = None, refresh: bool = False) -> list[dict]:
    """Fetch each source once and append one manifest record per attempt.

    A source already acquired successfully is skipped unless `refresh` is set. Bytes already
    in the manifest (same SHA-256) never create a second document.
    """
    root = root or Path.cwd()
    raw_dir.mkdir(parents=True, exist_ok=True)
    existing = read_manifest(manifest_path)
    ok_by_sha = {r["sha256"]: r for r in existing if r["acquisition_status"] == "ok"}
    ok_sources = {r["source_id"] for r in existing if r["acquisition_status"] == "ok"}
    new: list[dict] = []
    for src in sources:
        if src["source_id"] in ok_sources and not refresh:
            continue
        res = fetch(src["url"])
        rec = {
            "source_id": src["source_id"], "doc_id": None, "source_url": src["url"],
            "sha256": None, "retrieved_at": _utc(now), "source_org": src["source_org"],
            "jurisdiction": src["jurisdiction"], "source_language": src["source_language"],
            "product_ids": list(src["product_ids"]),
            "application_number": src["application_number"], "supplement": src["supplement"],
            "document_type": src["document_type"], "http_status": res.status,
            "content_type": res.content_type, "acquisition_status": "failed", "error": None,
            "raw_path": None, "duplicate_of": None, "notes": src.get("notes", ""),
        }
        fmt = src.get("format", "pdf")
        rec["format"] = fmt
        payload, suffix = None, ".pdf"
        if res.error or res.body is None:
            rec["error"] = res.error or f"HTTP {res.status}: empty body"
        elif res.status != 200:
            rec["error"] = f"HTTP {res.status}"
        elif fmt == "spl":
            payload, err, extra = _spl_payload(res.body, src)
            rec["error"] = err
            rec.update(extra)
            suffix = ".xml"
        elif not res.body.startswith(b"%PDF"):
            rec["error"] = f"not a PDF (content-type {res.content_type!r})"
        else:
            payload = res.body
        if payload is not None:
            sha = hashlib.sha256(payload).hexdigest()
            rec["sha256"] = sha
            if sha in ok_by_sha:
                if ok_by_sha[sha]["source_id"] == src["source_id"]:
                    continue  # unchanged re-download: nothing new to record
                rec["acquisition_status"] = "duplicate"
                rec["duplicate_of"] = ok_by_sha[sha]["doc_id"]
            else:
                doc_id = make_doc_id(src["jurisdiction"], src["application_number"], sha)
                raw_path = raw_dir / f"{doc_id}{suffix}"
                raw_path.write_bytes(payload)
                rec.update(doc_id=doc_id, acquisition_status="ok",
                           raw_path=str(raw_path.resolve().relative_to(root.resolve())))
                ok_by_sha[sha] = rec
        new.append(rec)
    with manifest_path.open("a") as f:
        for rec in new:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return new


def _spl_payload(body: bytes, src: dict) -> tuple[bytes | None, str | None, dict]:
    """Unzip a DailyMed SPL download and check it is the declared set id and version."""
    import io
    import xml.etree.ElementTree as ET
    import zipfile
    import zlib

    from glp1rag.spl import spl_header

    extra = {"zip_sha256": hashlib.sha256(body).hexdigest()}
    if not body.startswith(b"PK"):
        return None, "not a zip archive (DailyMed SPL download expected)", extra
    try:
        zf = zipfile.ZipFile(io.BytesIO(body))
        xmls = [n for n in zf.namelist() if n.lower().endswith(".xml")]
        if len(xmls) != 1:
            return None, f"expected one SPL XML in the zip, found {len(xmls)}", extra
        xml = zf.read(xmls[0])
        header = spl_header(ET.fromstring(xml))
    except (zipfile.BadZipFile, zlib.error, ET.ParseError, KeyError, OSError) as e:
        return None, f"unreadable SPL download: {type(e).__name__}: {e}", extra
    extra.update(setid=header["set_id"], spl_version=header["version"],
                 spl_document_id=header["document_id"], effective_time=header["effective_time"])
    declared = (src["setid"], str(src["spl_version"]))
    if (header["set_id"], header["version"]) != declared:
        return None, (f"SPL mismatch: declared setId {declared[0]} v{declared[1]}, got "
                      f"{header['set_id']} v{header['version']}"), extra
    return xml, None, extra


def current_documents(manifest_path: Path) -> list[dict]:
    """Latest successful record per source; earlier successful records are prior versions."""
    latest: dict[str, dict] = {}
    for rec in read_manifest(manifest_path):
        if rec["acquisition_status"] == "ok":
            latest[rec["source_id"]] = rec
    return list(latest.values())
