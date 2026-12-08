"""Masked reviewer sheets.

Two views with separate masked-id spaces:
- clinical: every rated answer (A/B/C), citation markers removed, no evidence shown;
- support: B/C answers with citations and the exact passages supplied, for claim-support checks.
Reviewer files go to <out>/for_reviewers/; the arm key goes to <out>/key/ and must be withheld.
Only fresh generations are exported; failed and cached_replay records are counted, not rated.
Rating columns and scales are proposed and unvalidated until reviewers agree on the rubric.
"""

from __future__ import annotations

import csv
import json
import random
import re
from datetime import UTC, datetime
from pathlib import Path

from glp1rag.prompts import JURISDICTIONS
from glp1rag.questions import Question

CITATION_RE = re.compile(r"\s*\[\s*E\d+(?:\s*[,;]\s*E\d+)*\s*\]")
CLINICAL_RATINGS = ["correct_key_facts_0_2", "completeness_0_2", "important_error_yes_no",
                    "error_severity_none_minor_moderate_severe", "audience_suitability_1_3",
                    "uncertainty_handling_appropriate_inappropriate_na", "rationale", "reviewer_id"]
SUPPORT_RATINGS = ["claim_support_all_partial_none", "citation_errors_count",
                   "unsupported_claims_notes", "reviewer_id"]


class ExportRefused(RuntimeError):
    pass


def strip_citations(text: str) -> str:
    return CITATION_RE.sub("", text)


def _locator(p: dict) -> str:
    """Section path, plus pages only when known (PDF passages; SPL has none)."""
    where = " / ".join(p["section_path"]) or "section unknown"
    if p.get("page_start") is None:
        return where
    end = p.get("page_end")
    return f"{where} | pp. {p['page_start']}" + (f"-{end}" if end not in (None, p["page_start"])
                                                  else "")


def _format_evidence(passages: list[dict]) -> str:
    return "\n\n".join(f"[{p['label']}] {p['title']} | {_locator(p)}\n{p['text']}"
                         for p in passages)


def _write(path: Path, header: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=header)
        writer.writeheader()
        writer.writerows(rows)


def _masked(records: list[dict], rng: random.Random, used: set[str]) -> list[tuple[str, dict]]:
    ordered = sorted(records, key=lambda r: r["record_id"])
    rng.shuffle(ordered)
    out = []
    for r in ordered:
        mid = f"R{rng.getrandbits(32):08x}"
        while mid in used:
            mid = f"R{rng.getrandbits(32):08x}"
        used.add(mid)
        out.append((mid, r))
    return out


def export_sheets(records: list[dict], questions: dict[str, Question], out_dir: Path, seed: int,
                  view: str = "both", allow_mock: bool = False) -> dict:
    if any(r["is_mock"] for r in records) and not allow_mock:
        raise ExportRefused("records include mock generations; refusing to export them to "
                            "reviewers (use --allow-mock only for pipeline tests)")
    out_dir = Path(out_dir)
    rateable = [r for r in records if r["status"] == "fresh" and r["answer"] is not None]
    excluded: dict[str, int] = {}
    for r in records:
        if r["status"] != "fresh":
            excluded[r["status"]] = excluded.get(r["status"], 0) + 1
    rng, used = random.Random(seed), set()
    result: dict = {"excluded": excluded}
    views = ["clinical", "support"] if view == "both" else [view]
    for v in views:
        subset = rateable if v == "clinical" else [r for r in rateable if r["arm"] in ("B", "C")]
        sheet_rows, key_rows = [], []
        for pos, (mid, r) in enumerate(_masked(subset, rng, used), 1):
            q = questions[r["question_id"]]
            row = {"masked_id": mid, "question_text": q.text, "audience": q.audience,
                   "target_market": JURISDICTIONS.get(q.target_jurisdiction,
                                                      q.target_jurisdiction)}
            if v == "clinical":
                row["answer_text"] = strip_citations(r["answer"])
            else:
                row["answer_text"] = r["answer"]
                row["evidence"] = _format_evidence(r["retrieval"]["selected"])
            if allow_mock:
                row["mock_flag"] = "MOCK" if r["is_mock"] else ""
            sheet_rows.append(row)
            key_rows.append({"masked_id": mid, "sheet_position": pos, "seed": seed, "view": v,
                             "record_id": r["record_id"], "run_id": r["run_id"],
                             "question_id": r["question_id"],
                             "intent_group_id": r["intent_group_id"], "arm": r["arm"],
                             "repeat_id": r["repeat_id"], "is_mock": r["is_mock"]})
        base = ["masked_id", "question_text", "audience", "target_market", "answer_text"]
        base += ["evidence"] if v == "support" else []
        base += ["mock_flag"] if allow_mock else []
        ratings = CLINICAL_RATINGS if v == "clinical" else SUPPORT_RATINGS
        sheet = out_dir / "for_reviewers" / f"rating_sheet_{v}.csv"
        key = out_dir / "key" / f"key_{v}.csv"
        blank = dict.fromkeys(ratings, "")
        _write(sheet, base + ratings, [dict(row, **blank) for row in sheet_rows])
        _write(key, list(key_rows[0]) if key_rows else ["masked_id"], key_rows)
        result[v] = {"sheet": str(sheet), "key": str(key), "rows": len(sheet_rows)}
    meta = {"created_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "seed": seed,
            "views": views, "excluded": excluded, "rows": {v: result[v]["rows"] for v in views},
            "run_ids": sorted({r["run_id"] for r in records}), "contains_mock": allow_mock and
            any(r["is_mock"] for r in records), "rating_scales": "proposed, unvalidated"}
    (out_dir / "key").mkdir(parents=True, exist_ok=True)
    (out_dir / "key" / "export_meta.json").write_text(json.dumps(meta, indent=2))
    return result
