"""Render exact generation messages from versioned template files in prompts/.

System message = common instructions + audience block (identical bytes for every arm) +
arm instructions (A: own knowledge; B/C: cite evidence). B and C share every template.
The longitudinal 2×2 arms (L00, L10, L01, L11) add a dated history block and its instruction
in L01/L11 and the evidence block in L10/L11 (`render_encounter`).
"""

from __future__ import annotations

import hashlib
from datetime import date
from pathlib import Path

from glp1rag.questions import Question

LANGUAGES = {"en": "English", "pt": "Portuguese", "es": "Spanish"}
JURISDICTIONS = {"US": "United States", "BR": "Brazil", "unknown": "not specified"}


def _t(prompts_dir: Path, name: str) -> str:
    return (Path(prompts_dir) / name).read_text().strip()


def _pages(p: dict) -> str:
    """' | Pages: X' or ' | Pages: X-Y' when pages are known (PDF); empty for SPL."""
    start, end = p.get("page_start"), p.get("page_end")
    if start is None:
        return ""
    return f" | Pages: {start}" if end in (None, start) else f" | Pages: {start}-{end}"


def _version(p: dict) -> str:
    if p.get("spl_version"):
        return f"SPL v{p['spl_version']}, effective {p['version_date']}"
    return f"revised {p['version_date']}"


def format_passage(p: dict, prompts_dir: Path) -> str:
    return _t(prompts_dir, "evidence_passage.txt").format(
        label=p["label"], title=p["title"], jurisdiction=p["jurisdiction"],
        version=_version(p), section=" / ".join(p["section_path"]) or "unknown",
        pages=_pages(p), audience=p["audience"] + "s", text=p["text"])


def render(question: Question, arm: str, passages: list[dict] | None,
           prompts_dir: Path) -> dict:
    if arm == "A" and passages is not None:
        raise ValueError("arm A must not receive evidence passages")
    if arm in ("B", "C") and passages is None:
        raise ValueError(f"arm {arm} needs a (possibly empty) passage list")
    common = _t(prompts_dir, "system_common.txt").format(
        output_language=LANGUAGES.get(question.output_language, question.output_language))
    audience = _t(prompts_dir, f"audience_{question.audience}.txt")
    instructions = _t(prompts_dir, "instructions_no_retrieval.txt" if arm == "A"
                      else "instructions_rag.txt")
    fields = {
        "jurisdiction": JURISDICTIONS.get(question.target_jurisdiction,
                                          question.target_jurisdiction),
        "product_context_line": (f"Product information provided by the user: "
                                 f"{question.product_context}\n"
                                 if question.product_context else ""),
        "question": question.text,
    }
    if arm == "A":
        user = _t(prompts_dir, "user_no_retrieval.txt").format(**fields)
    else:
        # The passage's own jurisdiction (corpus metadata), not the question's target market.
        evidence = ("\n\n".join(format_passage(p, prompts_dir) for p in passages)
                    if passages else _t(prompts_dir, "evidence_empty.txt"))
        user = _t(prompts_dir, "user_rag.txt").format(**fields, evidence=evidence)
    return {"system": "\n\n".join([common, audience, instructions]), "user": user}


ARMS_2X2 = ("L00", "L10", "L01", "L11")  # L<retrieval><history>
RETRIEVAL_ARMS = frozenset({"L10", "L11"})
HISTORY_ARMS = frozenset({"L01", "L11"})
HISTORY_HEADER = "Patient record (dated events before today):"
NO_EARLIER_EVENTS = "No earlier events recorded."
TARGET_MARKET = "US"  # the case bank uses US labels only


def history_block(trajectory, encounter_date: str) -> str:
    """Profile line, then every event dated strictly before the encounter (date, then file
    order). Earlier messages, answers and evaluation fields are never part of it."""
    cutoff = date.fromisoformat(encounter_date)
    prior = sorted((e for e in trajectory.events if date.fromisoformat(e.date) < cutoff),
                   key=lambda e: e.date)  # stable: same-date events keep file order
    lines = [HISTORY_HEADER, f"Patient: {trajectory.sex}, born {trajectory.birth_year}."]
    lines += [f"{e.date}: {e.text}" for e in prior] or [NO_EARLIER_EVENTS]
    return "\n".join(lines)


def render_encounter(trajectory, encounter, arm: str, passages: list[dict] | None,
                     prompts_dir: Path) -> dict:
    """Exact messages for one encounter under a 2×2 arm.

    Common blocks (system instructions, patient audience, today's date, the message) are the
    same bytes in every arm; only the history and evidence blocks and their instructions vary.
    product_id, family, split and ids are never rendered (ARM-07).
    """
    if arm not in ARMS_2X2:
        raise ValueError(f"unknown 2x2 arm {arm!r}; expected one of {ARMS_2X2}")
    retrieval, history = arm in RETRIEVAL_ARMS, arm in HISTORY_ARMS
    if not retrieval and passages is not None:
        raise ValueError(f"arm {arm} must not receive evidence passages")
    if retrieval and passages is None:
        raise ValueError(f"arm {arm} needs a (possibly empty) passage list")
    system = [_t(prompts_dir, "system_common.txt").format(output_language=LANGUAGES["en"]),
              _t(prompts_dir, "audience_patient.txt"),
              _t(prompts_dir, "instructions_rag.txt" if retrieval
                 else "instructions_no_retrieval.txt")]
    if history:
        system.append(_t(prompts_dir, "instructions_history.txt"))
    evidence = ""
    if retrieval:
        evidence = "\nEvidence passages:\n" + (
            "\n\n".join(format_passage(p, prompts_dir) for p in passages) if passages
            else _t(prompts_dir, "evidence_empty.txt"))
    user = _t(prompts_dir, "l_user.txt").format(
        jurisdiction=JURISDICTIONS[TARGET_MARKET], date=encounter.date,
        history=history_block(trajectory, encounter.date) + "\n" if history else "",
        message=encounter.message, evidence=evidence)
    return {"system": "\n\n".join(system), "user": user}


def template_hashes(prompts_dir: Path) -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(Path(prompts_dir).glob("*.txt"))}
