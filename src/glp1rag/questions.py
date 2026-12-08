"""Question inputs and evaluation-only references.

Generation code imports only `load_questions`. References are read by evaluation code
(`analysis`), never by retrieval, prompting or generation.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, fields
from pathlib import Path


class QuestionSetError(ValueError):
    pass


AUDIENCES = {"patient", "professional"}
SPLITS = {"dev", "test"}
ORIGINS = {"participant_supplied", "adapted_public_source", "adapted_authorized_local",
           "author_written_synthetic"}
ANSWERABILITY = {"answerable", "partially_answerable", "not_in_corpus"}
JURISDICTION_RE = re.compile(r"^([A-Z]{2}|unknown)$")


@dataclass(frozen=True)
class Question:
    question_id: str
    intent_group_id: str
    text: str
    input_language: str
    output_language: str
    target_jurisdiction: str
    audience: str
    origin: str
    category: str
    product_context: str | None
    split: str


@dataclass(frozen=True)
class Reference:
    question_id: str
    expected_facts: list
    evidence: list
    answerability_in_corpus: str
    acceptable_handling: str
    unacceptable_claims: list
    validation_status: str
    notes: str = ""


QUESTION_FIELDS = [f.name for f in fields(Question)]
REFERENCE_ONLY_FIELDS = {f.name for f in fields(Reference)} - {"question_id"}


def _rows(path: Path) -> list[dict]:
    rows = []
    for n, line in enumerate(Path(path).read_text().splitlines(), 1):
        if line.strip():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as e:
                raise QuestionSetError(f"{path}:{n}: invalid JSON: {e}") from e
    return rows


def _check_enum(row: dict, field: str, allowed: set[str], where: str) -> None:
    if row[field] not in allowed:
        raise QuestionSetError(
            f"{where}: invalid {field}={row[field]!r}; allowed {sorted(allowed)}")


def load_questions(path: str | Path) -> list[Question]:
    questions: list[Question] = []
    seen_ids: set[str] = set()
    group_splits: dict[str, set[str]] = {}
    for n, row in enumerate(_rows(Path(path)), 1):
        where = f"{path}:{n}"
        for key in row:
            if key in REFERENCE_ONLY_FIELDS:
                raise QuestionSetError(f"{where}: reference-only field '{key}' in question file")
            if key not in QUESTION_FIELDS:
                raise QuestionSetError(f"{where}: unknown field '{key}'")
        for key in QUESTION_FIELDS:
            if key not in row:
                raise QuestionSetError(f"{where}: missing field '{key}'")
        _check_enum(row, "audience", AUDIENCES, where)
        _check_enum(row, "split", SPLITS, where)
        _check_enum(row, "origin", ORIGINS, where)
        if not JURISDICTION_RE.match(row["target_jurisdiction"]):
            raise QuestionSetError(f"{where}: invalid target_jurisdiction="
                                   f"{row['target_jurisdiction']!r}; use ISO alpha-2 or 'unknown'")
        if row["question_id"] in seen_ids:
            raise QuestionSetError(f"{where}: duplicate question_id '{row['question_id']}'")
        seen_ids.add(row["question_id"])
        group_splits.setdefault(row["intent_group_id"], set()).add(row["split"])
        questions.append(Question(**row))
    leaked = sorted(g for g, s in group_splits.items() if len(s) > 1)
    if leaked:
        raise QuestionSetError(f"intent groups span more than one split: {leaked}")
    return questions


def load_references(path: str | Path) -> dict[str, Reference]:
    required = [f.name for f in fields(Reference) if f.name != "notes"]
    refs: dict[str, Reference] = {}
    for n, row in enumerate(_rows(Path(path)), 1):
        where = f"{path}:{n}"
        for key in required:
            if key not in row:
                raise QuestionSetError(f"{where}: missing field '{key}'")
        _check_enum(row, "answerability_in_corpus", ANSWERABILITY, where)
        refs[row["question_id"]] = Reference(**row)
    return refs
