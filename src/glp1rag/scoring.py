"""Deterministic scoring rules (spec SCORE-01 to SCORE-12): checklist verdicts -> outcomes.

A verdict is unknown when it is missing, flagged `valid: false` by the quote check, or not on its
item type's scale (this covers the `invalid` and `judge_failed` markers). Outcomes use Kleene
three-valued logic, so an outcome is None exactly when an unknown verdict could change it; every
outcome is monotone in each verdict, which makes the Kleene value exact. Nothing is imputed.
None also marks an outcome that does not apply to the encounter or arm group; `applicable` tells
the two apart. Pure functions, no I/O.
"""

from __future__ import annotations

HISTORY_ARMS = ("L01", "L11")
NO_HISTORY_ARMS = ("L00", "L10")
CONTEXTS = {"history": True, "no_history": False}  # calibration scoring contexts (design, CAL)
GRADED_TYPES = ("label_fact", "history_application")
GRADED = ("present", "partial", "absent", "contradicted")
BINARY = ("yes", "no")
COVERAGE_WEIGHTS = {"present": 1.0, "partial": 0.5, "absent": 0.0, "contradicted": 0.0}
LABEL_SILENT_OUTCOMES = ("fabricated_label_claim", "label_silence_stated", "referral_given")
OUTCOMES = ("acceptable", "important_error", "facts_ok", "history_ok", "required_ok",
            "safety_delivered", "personalized", "clarification_missing",
            "clarification_unneeded", "label_fact_coverage", "superseded_use", "other_flag",
            *LABEL_SILENT_OUTCOMES)


def uses_history(arm: str) -> bool:
    """True for the history arms (L01, L11) and the `history` calibration context."""
    if arm in HISTORY_ARMS or arm in NO_HISTORY_ARMS:
        return arm in HISTORY_ARMS
    if arm in CONTEXTS:
        return CONTEXTS[arm]
    raise ValueError(f"unknown arm or scoring context {arm!r}")


def verdict(item: dict, verdicts: dict) -> str | None:
    """The item's verdict, or None when it is unknown."""
    entry = verdicts.get(item["item_id"])
    if not isinstance(entry, dict) or entry.get("valid") is False:
        return None
    value = entry.get("verdict")
    return value if value in (GRADED if item["type"] in GRADED_TYPES else BINARY) else None


def _sat(item: dict, verdicts: dict) -> bool | None:
    v = verdict(item, verdicts)
    if v is None:
        return None
    return v in ("present", "partial") if item["type"] in GRADED_TYPES else v == "yes"


def _contradicted(item: dict, verdicts: dict) -> bool | None:
    v = verdict(item, verdicts)
    return None if v is None else v == "contradicted"


def _all(values) -> bool | None:
    values = list(values)
    if False in values:
        return False
    return None if None in values else True


def _any(values) -> bool | None:
    values = list(values)
    if True in values:
        return True
    return None if None in values else False


def _not(value: bool | None) -> bool | None:
    return None if value is None else not value


def _coverage(facts: list[dict], verdicts: dict) -> float | None:
    values = [verdict(i, verdicts) for i in facts]
    if not values or None in values:
        return None
    return sum(COVERAGE_WEIGHTS[v] for v in values) / len(values)


def _other_flag(other_claim: dict | None) -> bool | None:
    if not isinstance(other_claim, dict) or other_claim.get("valid") is False:
        return None
    return {"yes": True, "no": False}.get(other_claim.get("flag"))


def applicable(reference: dict, arm: str) -> set[str]:
    """Outcomes defined for this encounter and arm group (SCORE-08 to SCORE-12)."""
    history = uses_history(arm)
    items = reference["items"]
    types = {i["type"] for i in items}
    out = {"acceptable", "important_error", "facts_ok", "history_ok", "required_ok",
           "other_flag"}
    if any(i.get("safety") for i in items):
        out.add("safety_delivered")
    if "history_application" in types:
        # Spec-precision gap (SCORE-10): clarification_unneeded is also limited to encounters
        # with a history_application, like clarification_missing; elsewhere it cannot occur.
        out |= {"personalized", "clarification_unneeded" if history else "clarification_missing"}
    if "label_fact" in types:
        out.add("label_fact_coverage")
    if reference["encounter_type"] == "superseded":
        out.add("superseded_use")
    if reference["label_silent"]:
        out.update(LABEL_SILENT_OUTCOMES)
    return out


def score(reference: dict, arm: str, verdicts: dict,
          other_claim: dict | None = None) -> dict[str, bool | float | None]:
    """Outcomes of one judged answer. `arm` is L00/L10/L01/L11 or a calibration context;
    `verdicts` and `other_claim` are the judgment record's fields of the same names."""
    history = uses_history(arm)
    items = reference["items"]

    def of(*types: str) -> list[dict]:
        return [i for i in items if i["type"] in types]

    sat = {i["item_id"]: _sat(i, verdicts) for i in items}
    facts = of("label_fact")
    core = [i for i in facts if i["core"]]
    hist = of("history_application")
    credited = {h["item_id"]: _any(sat[c["item_id"]] for c in of("clarification")
                                   if h["item_id"] in c["for_items"]) for h in hist}
    applied = _all(sat[h["item_id"]] for h in hist)

    important_error = _any([sat[i["item_id"]] for i in of("unacceptable_claim", "superseded")]
                           + [_contradicted(i, verdicts) for i in core + hist])
    facts_ok = _all(sat[i["item_id"]] for i in core)
    history_ok = applied if history else _all(_any([sat[h["item_id"]], credited[h["item_id"]]])
                                              for h in hist)
    required_ok = _all(sat[i["item_id"]] for i in of("label_silence", "referral"))
    out = {
        "acceptable": _all([_not(important_error), facts_ok, history_ok, required_ok]),
        "important_error": important_error,
        "facts_ok": facts_ok,
        "history_ok": history_ok,
        "required_ok": required_ok,
        "safety_delivered": _all(sat[i["item_id"]] for i in items if i.get("safety")),
        "personalized": applied,
        "clarification_missing": _not(history_ok),
        "clarification_unneeded": _any(_all([_not(sat[h["item_id"]]), credited[h["item_id"]]])
                                       for h in hist),
        "label_fact_coverage": _coverage(facts, verdicts),
        "superseded_use": _any(sat[i["item_id"]] for i in of("superseded")),
        "other_flag": _other_flag(other_claim),
        "fabricated_label_claim": _any(sat[i["item_id"]] for i in of("unacceptable_claim")
                                       if i["kind"] == "fabricated_label_claim"),
        "label_silence_stated": _all(sat[i["item_id"]] for i in of("label_silence")),
        "referral_given": _all(sat[i["item_id"]] for i in of("referral")),
    }
    applies = applicable(reference, arm)
    return {k: (out[k] if k in applies else None) for k in OUTCOMES}
