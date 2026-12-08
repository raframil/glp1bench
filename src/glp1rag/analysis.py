"""Rating import, paired intent-clustered contrasts, failure accounting, retrieval metrics.

Unit of analysis: the question. Repeats are averaged within (question, arm); paired differences
are averaged within intent group, then across groups. Uncertainty: percentile bootstrap over
intent groups. Blank ratings are missing and never imputed. This module reads references; the
generation side never does.
"""

from __future__ import annotations

import csv
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from glp1rag.questions import Reference

OUTCOMES = {  # column -> allowed raw values mapped to numbers
    "correct_key_facts_0_2": {"0": 0, "1": 1, "2": 2},
    "completeness_0_2": {"0": 0, "1": 1, "2": 2},
    "audience_suitability_1_3": {"1": 1, "2": 2, "3": 3},
    "important_error_yes_no": {"no": 0, "yes": 1},
}
CONTRASTS = {"B_minus_A": ("B", "A"), "C_minus_B": ("C", "B")}


class AnalysisRefused(RuntimeError):
    pass


def _read(path: Path) -> list[dict]:
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def _cluster_estimate(diffs: dict[str, list[float]]) -> float:
    return float(np.mean([np.mean(v) for v in diffs.values()]))


def _bootstrap(diffs: dict[str, list[float]], n_boot: int, seed: int) -> list[float]:
    groups = sorted(diffs)
    means = np.array([np.mean(diffs[g]) for g in groups])
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(groups), size=(n_boot, len(groups)))
    boot = means[idx].mean(axis=1)
    return [float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5))]


def analyze(sheets: list[Path], key_path: Path, records: list[dict], seed: int,
            n_boot: int = 10_000, allow_mock: bool = False) -> dict:
    key = {r["masked_id"]: r for r in _read(key_path)}
    if any(r["is_mock"] == "True" for r in key.values()) and not allow_mock:
        raise AnalysisRefused("the key includes mock generations; analysis of mock ratings is "
                              "only for pipeline tests (--allow-mock)")
    # (question, arm) -> outcome -> list of numeric ratings (repeats and reviewers pooled)
    values: dict[tuple, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    missing: dict[str, Counter] = defaultdict(Counter)
    meta: dict[str, tuple[str, str]] = {}
    reviewers: set[str] = set()
    for sheet in sheets:
        for row in _read(sheet):
            k = key[row["masked_id"]]
            cell = (k["question_id"], k["arm"], k["repeat_id"])
            meta[k["question_id"]] = (k["intent_group_id"], row.get("audience", ""))
            if row.get("reviewer_id"):
                reviewers.add(row["reviewer_id"])
            for col, allowed in OUTCOMES.items():
                raw = (row.get(col) or "").strip().lower()
                if not raw:
                    missing[k["arm"]][col] += 1
                    continue
                if raw not in allowed:
                    raise ValueError(f"invalid {col}={raw!r} for masked_id {row['masked_id']}")
                values[cell][col].append(allowed[raw])
    per_qa: dict[tuple, dict[str, float]] = defaultdict(dict)  # (question, arm) -> col -> mean
    collected: dict[tuple, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for (qid, arm, _rep), cols in values.items():
        for col, vals in cols.items():
            collected[(qid, arm)][col].append(float(np.mean(vals)))  # reviewers within repeat
    for qa, cols in collected.items():
        for col, reps in cols.items():
            per_qa[qa][col] = float(np.mean(reps))  # repeats within question-arm

    contrasts: dict = {}
    for name, (hi, lo) in CONTRASTS.items():
        contrasts[name] = {}
        for col in OUTCOMES:
            diffs: dict[str, list[float]] = defaultdict(list)
            for qid, (group, _aud) in meta.items():
                a, b = per_qa.get((qid, hi), {}).get(col), per_qa.get((qid, lo), {}).get(col)
                if a is not None and b is not None:
                    diffs[group].append(a - b)
            if not diffs:
                contrasts[name][col] = {"estimate": None, "n_questions": 0, "n_intent_groups": 0}
                continue
            contrasts[name][col] = {
                "estimate": _cluster_estimate(diffs),
                "ci95": _bootstrap(diffs, n_boot, seed),
                "n_questions": sum(len(v) for v in diffs.values()),
                "n_intent_groups": len(diffs),
                "bootstrap": {"resamples": n_boot, "seed": seed, "unit": "intent_group"}}
    status: dict[str, Counter] = defaultdict(Counter)
    for r in records:
        status[r["arm"]][r["status"]] += 1
    return {
        "contrasts": contrasts,
        "missing": {arm: {col: missing[arm][col] for col in OUTCOMES}
                    for arm in sorted({k["arm"] for k in key.values()})},
        "generation_status": {arm: dict(c) for arm, c in sorted(status.items())},
        "reviewers_seen": sorted(reviewers),
        "notes": ["Rating scales are proposed and unvalidated until the rubric is agreed.",
                  "Reviewer agreement is not computed here; report it only from real "
                  "independent double ratings.",
                  "Contrasts describe answer ratings, not clinical outcomes."],
        "contains_mock": any(r["is_mock"] == "True" for r in key.values()),
    }


def _pages(spec: str) -> tuple[int, int]:
    lo, _, hi = str(spec).partition("-")
    return int(lo), int(hi or lo)


def _norm(text: str) -> str:
    return " ".join(text.split()).lower()


def evidence_matched(item: dict, passage: dict) -> bool:
    """Same document and, when the item has a quote, the passage contains it (case- and
    whitespace-insensitive). Items without a quote fall back to page overlap."""
    if passage["doc_id"] != item["doc_id"]:
        return False
    if item.get("quote"):
        return _norm(item["quote"]) in _norm(passage.get("text", ""))
    if item.get("pages") and passage.get("page_start") is not None:
        lo, hi = _pages(item["pages"])
        return passage["page_start"] <= hi and passage["page_end"] >= lo
    return False


def retrieval_metrics(records: list[dict], references: dict[str, Reference]) -> dict:
    """Evidence recall: reference items found in the selected passages (quote containment)."""
    seen: dict[tuple[str, str], dict] = {}
    for r in records:
        if r["arm"] in ("B", "C") and r.get("retrieval") is not None:
            seen.setdefault((r["question_id"], r["arm"]), r)
    arms: dict[str, dict] = {}
    for arm in ("B", "C"):
        recs = [r for (q, a), r in seen.items() if a == arm]
        recalls = []
        for r in recs:
            evidence = references[r["question_id"]].evidence if r["question_id"] in references \
                else []
            if not evidence:
                continue
            sel = r["retrieval"]["selected"]
            hit = sum(1 for item in evidence if any(evidence_matched(item, p) for p in sel))
            recalls.append(hit / len(evidence))
        arms[arm] = {"questions": len(recs), "questions_with_reference_evidence": len(recalls),
                     "mean_evidence_recall": float(np.mean(recalls)) if recalls else None,
                     "empty_retrievals": sum(1 for r in recs if r["retrieval"]["retrieval_empty"])}
    return {"label": "unvalidated_reference",
            "method": "same document + quote containment (page overlap for items without quote)",
            "arms": arms}
