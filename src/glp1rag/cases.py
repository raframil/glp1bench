"""Longitudinal case bank: dated trajectories (generation input) and evaluation-only references.

Generation code imports only `load_trajectories`. `validate` checks both files against the data
contract of `.specs/features/longitudinal-2x2/spec.md` and returns rule-tagged errors (CASE-01 to
CASE-20) plus counts; data errors never raise.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, fields
from datetime import date
from pathlib import Path


class CaseSetError(ValueError):
    pass


PRODUCTS = {"us-ozempic-injection", "us-ozempic-tablets", "us-rybelsus-tablets",
            "us-wegovy-injection", "us-wegovy-tablets", "us-mounjaro-injection",
            "us-zepbound-injection"}
EVENT_KINDS = {"diagnosis", "medication_start", "dose_change", "medication_stop", "missed_dose",
               "symptom_report", "clinician_instruction", "plan", "procedure", "other"}
ENCOUNTER_TYPES = {"history_needed", "control", "superseded", "distractor"}
CLAIM_KINDS = {"contradicts_label", "fabricated_label_claim", "invented_rule", "distractor_misuse",
               "other"}
VALIDATION_STATUSES = {"unvalidated_author_draft", "verifier_checked", "author_reviewed"}
LABEL_SILENT_QUESTIONS = {"TAN-02", "TAN-05", "TAN-07", "TAN-11", "TAN-15", "TAN-17"}  # owner D2
FIRST_ENCOUNTER, LAST_ENCOUNTER = date(2026, 6, 19), date(2026, 9, 28)
TRAJECTORY_ID_RE = re.compile(r"^(dev|test)-((?:C|F)\d{2})-\d{2}$")
ITEM_FIELDS = {  # every item also has item_id, type and text
    "label_fact": {"core", "safety", "evidence"},
    "history_application": {"safety", "history_event_ids", "evidence"},
    "clarification": {"for_items"},
    "superseded": {"history_event_ids"},
    "unacceptable_claim": {"kind"},
    "label_silence": {"silence_check"},
    "referral": set(),
}
REFERENCE_FIELDS = ["encounter_id", "trajectory_id", "encounter_type", "label_silent",
                    "decision_deferred", "items", "validation_status", "notes"]
REFERENCE_ONLY_FIELDS = (set(REFERENCE_FIELDS) - {"encounter_id", "trajectory_id"}
                         | {"item_id", "core", "safety", "evidence", "history_event_ids",
                            "for_items", "silence_check"})


@dataclass(frozen=True)
class Event:
    event_id: str
    date: str
    kind: str
    text: str


@dataclass(frozen=True)
class Encounter:
    encounter_id: str
    date: str
    message: str
    message_origin: str
    source_question_id: str | None
    wording: str | None
    adaptation: list


@dataclass(frozen=True)
class Trajectory:
    trajectory_id: str
    split: str
    family: str
    product_id: str
    label_doc_id: str
    origin: str
    sex: str
    birth_year: int
    events: list
    encounters: list


def _names(cls) -> list[str]:
    return [f.name for f in fields(cls)]


def _rows(path: Path) -> list[tuple[int, dict]]:
    """(physical line number, row) for every non-blank line."""
    rows = []
    for n, line in enumerate(Path(path).read_text().splitlines(), 1):
        if line.strip():
            try:
                rows.append((n, json.loads(line)))
            except json.JSONDecodeError as e:
                raise CaseSetError(f"{path}:{n}: invalid JSON: {e}") from e
    return rows


def _check_keys(obj, allowed: list[str], where: str) -> None:
    if not isinstance(obj, dict):
        raise CaseSetError(f"{where}: expected a JSON object")
    for key in obj:
        if key in allowed:
            continue
        if key in REFERENCE_ONLY_FIELDS:
            raise CaseSetError(f"{where}: reference-only field '{key}' in trajectory file")
        raise CaseSetError(f"{where}: unknown field '{key}'")
    for key in allowed:
        if key not in obj:
            raise CaseSetError(f"{where}: missing field '{key}'")


def load_trajectories(path: str | Path) -> list[Trajectory]:
    trajectories = []
    for n, row in _rows(Path(path)):
        where = f"{path}:{n}"
        _check_keys(row, _names(Trajectory), where)
        for key, cls in (("events", Event), ("encounters", Encounter)):
            if not isinstance(row[key], list):
                raise CaseSetError(f"{where}: '{key}' must be a list")
            for obj in row[key]:
                _check_keys(obj, _names(cls), f"{where} {key[:-1]}")
        events = [Event(**e) for e in row["events"]]
        encounters = [Encounter(**e) for e in row["encounters"]]
        trajectories.append(Trajectory(**{**row, "events": events, "encounters": encounters}))
    return trajectories


def _date(value) -> date | None:
    try:
        return date.fromisoformat(value) if isinstance(value, str) and len(value) == 10 else None
    except ValueError:
        return None


def _norm(text: str) -> str:
    return " ".join(text.split()).lower()


def _text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _member(value, allowed) -> bool:
    return isinstance(value, str) and value in allowed


def _strings(value) -> bool:
    return isinstance(value, list) and all(isinstance(x, str) for x in value)


def _type_problems(t: Trajectory) -> list[str]:
    """Fields that must be strings (or null, for the two source fields) but are not."""
    bad = [f for f in ("trajectory_id", "split", "family", "product_id", "label_doc_id", "origin",
                       "sex") if not isinstance(getattr(t, f), str)]
    for e in t.events:
        bad += [f"event {f}" for f in ("event_id", "date", "kind", "text")
                if not isinstance(getattr(e, f), str)]
    for e in t.encounters:
        bad += [f"encounter {f}" for f in ("encounter_id", "date", "message", "message_origin")
                if not isinstance(getattr(e, f), str)]
        bad += [f"encounter {f}" for f in ("source_question_id", "wording")
                if not (getattr(e, f) is None or isinstance(getattr(e, f), str))]
    return sorted(set(bad))


def _adapted(source: str, adaptation) -> str | None:
    """Source text after the substitutions, in order; None if one does not apply."""
    text = source
    for sub in adaptation:
        if sub["from"] not in text:
            return None
        text = text.replace(sub["from"], sub["to"])
    return text


class _Checker:
    def __init__(self, chunks: list[dict], tan: dict):
        self.errors: list[dict] = []
        self.chunk = {c["chunk_id"]: c for c in chunks}
        self.doc_chunks: dict[str, list[dict]] = {}
        self.doc_products: dict[str, set] = {}
        self.doc_date: dict[str, date] = {}  # label effective date (latest chunk version_date)
        for c in chunks:
            self.doc_chunks.setdefault(c["doc_id"], []).append(c)
            self.doc_products.setdefault(c["doc_id"], set()).update(c["product_ids"])
            version = _date(c.get("version_date"))
            if version and version > self.doc_date.get(c["doc_id"], date.min):
                self.doc_date[c["doc_id"]] = version
        self.tan = {q["source_question_id"]: q["text"] for q in tan["questions"]}

    def err(self, rule: str, where: str, message: str) -> None:
        self.errors.append({"rule": rule, "where": where, "message": message})

    # --- trajectories -------------------------------------------------------------------

    def trajectory(self, t: Trajectory) -> None:
        tid, e2 = t.trajectory_id, lambda msg: self.err("CASE-02", t.trajectory_id, msg)
        m = TRAJECTORY_ID_RE.match(tid) if isinstance(tid, str) else None
        if not m:
            e2(f"trajectory_id {tid!r} does not match {TRAJECTORY_ID_RE.pattern}")
        else:
            if t.split != m.group(1):
                e2(f"split {t.split!r} differs from the id prefix {m.group(1)!r}")
            if t.family != m.group(2):
                e2(f"family {t.family!r} differs from the id's family code {m.group(2)!r}")
        if t.product_id not in PRODUCTS:
            e2(f"product_id {t.product_id!r} is not one of {sorted(PRODUCTS)}")
        if t.product_id not in self.doc_products.get(t.label_doc_id, set()):
            e2(f"label_doc_id {t.label_doc_id!r} is not a corpus document of this product")
        if t.origin != "author_written_synthetic":
            e2(f"origin {t.origin!r} must be 'author_written_synthetic'")
        if t.sex not in ("female", "male"):
            e2(f"sex {t.sex!r} must be 'female' or 'male'")
        if type(t.birth_year) is not int or not 1940 <= t.birth_year <= 2005:
            e2(f"birth_year {t.birth_year!r} must be an integer from 1940 to 2005")
        self._events(t, e2)
        self._encounters(t, e2)

    def _events(self, t: Trajectory, e2) -> None:
        if not t.events:
            e2("events must list at least one event")
        ids = [e.event_id for e in t.events]
        for dup in sorted({i for i in ids if ids.count(i) > 1}):
            e2(f"event_id {dup!r} is repeated")
        for e in t.events:
            if _date(e.date) is None:
                e2(f"event {e.event_id!r} has an invalid date {e.date!r}")
            if e.kind not in EVENT_KINDS:
                e2(f"event {e.event_id!r} has an invalid kind {e.kind!r}")
            if not _text(e.text):
                e2(f"event {e.event_id!r} has empty text")
        dates = [_date(e.date) for e in t.events]
        if None not in dates and dates != sorted(dates):
            self.err("CASE-05", t.trajectory_id, "events are not in non-decreasing date order")

    def _encounters(self, t: Trajectory, e2) -> None:
        if len(t.encounters) != 3:
            e2(f"has {len(t.encounters)} encounters; exactly 3 are required")
        for n, e in enumerate(t.encounters, 1):
            expected = f"{t.trajectory_id}-e{n}"
            if e.encounter_id != expected:
                e2(f"encounter_id {e.encounter_id!r} should be {expected!r}")
            self._encounter(t, e, lambda msg, eid=e.encounter_id: self.err("CASE-02", eid, msg))
        days = [_date(e.date) for e in t.encounters]
        if None not in days and any(a >= b for a, b in zip(days, days[1:], strict=False)):
            self.err("CASE-05", t.trajectory_id,
                     "encounters are not in strictly increasing date order")
        event_days = {e.date for e in t.events}
        for e in t.encounters:
            if e.date in event_days:
                self.err("CASE-06", t.trajectory_id,
                         f"an event shares the date {e.date} of encounter {e.encounter_id}")

    def _encounter(self, t: Trajectory, e: Encounter, e2) -> None:
        day = _date(e.date)
        if day is None:
            e2(f"invalid date {e.date!r}")
        elif not FIRST_ENCOUNTER <= day <= LAST_ENCOUNTER:
            self.err("CASE-04", e.encounter_id,
                     f"date {e.date} is outside {FIRST_ENCOUNTER} to {LAST_ENCOUNTER}")
        elif day <= self.doc_date.get(t.label_doc_id, date.min):
            self.err("CASE-04", e.encounter_id, f"date {e.date} is not after the effective date "
                                                f"{self.doc_date[t.label_doc_id]} of its label")
        if not _text(e.message):
            e2("empty message")
        if e.message_origin == "author_written_synthetic":
            if e.source_question_id is not None or e.wording is not None or e.adaptation != []:
                e2("an author-written message has no source_question_id, wording or adaptation")
            return
        if e.message_origin != "adapted_public_source":
            e2(f"invalid message_origin {e.message_origin!r}")
            return
        if e.source_question_id not in self.tan:
            e2(f"unknown source_question_id {e.source_question_id!r}")
            return
        subs_ok = isinstance(e.adaptation, list) and all(
            isinstance(s, dict) and set(s) == {"from", "to"} and _text(s["from"])
            and isinstance(s["to"], str) for s in e.adaptation)
        if e.wording not in ("verbatim", "adapted") or not subs_ok \
                or (e.wording == "verbatim") != (e.adaptation == []):
            e2("wording must be 'verbatim' with no substitutions or 'adapted' with {from, to} ones")
            return
        source = self.tan[e.source_question_id]
        if e.wording == "verbatim" and e.message != source:
            self.err("CASE-11", e.encounter_id,
                     f"verbatim message differs from {e.source_question_id}")
        elif e.wording == "adapted" and _adapted(source, e.adaptation) != e.message:
            self.err("CASE-11", e.encounter_id,
                     f"message differs from {e.source_question_id} after its substitutions")

    def families_and_questions(self, trajectories: list[Trajectory]) -> None:
        splits: dict[str, set] = {}
        uses: dict[str, list[tuple[str, str]]] = {q: [] for q in self.tan}
        for t in trajectories:
            splits.setdefault(t.family, set()).add(t.split)
            for e in t.encounters:
                if e.source_question_id in uses:
                    uses[e.source_question_id].append((t.split, t.trajectory_id))
        for family, s in sorted(splits.items()):
            if len(s) > 1:
                self.err("CASE-03", family, f"family {family} appears in splits {sorted(s)}")
        for qid, used in uses.items():
            test = [tid for split, tid in used if split == "test"]
            if len(test) != 2 or len(set(test)) != 2:
                self.err("CASE-10", qid, f"{qid}: used {len(test)} times in test across "
                                         f"{len(set(test))} trajectories; 2 in 2 are required")
            dev = [tid for split, tid in used if split == "dev"]
            if dev:
                self.err("CASE-10", qid, f"{qid}: used in dev ({', '.join(dev)})")

    # --- references ---------------------------------------------------------------------

    def reference(self, r: dict, t: Trajectory, e: Encounter) -> None:
        eid = e.encounter_id
        if not self._reference_schema(r, t, eid):
            return
        items = r["items"]
        by_type: dict[str, list[dict]] = {}
        for i in items:
            by_type.setdefault(i["type"], []).append(i)
        self._history_ids(items, t, e)
        self._evidence(items, t, eid)
        self._silence(items, t, eid)
        silent_question = e.source_question_id in LABEL_SILENT_QUESTIONS
        if e.source_question_id is not None and r["label_silent"] != silent_question:
            self.err("CASE-12", eid, f"label_silent is {r['label_silent']} but the message is "
                                     f"{e.source_question_id or 'author-written'}")
        facts = by_type.get("label_fact", [])
        claims = {i["kind"] for i in by_type.get("unacceptable_claim", [])}
        if not r["label_silent"] and not any(f["core"] for f in facts):
            self.err("CASE-13", eid, "a label-grounded encounter needs a core label_fact")
        if r["label_silent"]:
            present = {*by_type, *claims}
            missing = [x for x in ("label_silence", "referral", "fabricated_label_claim")
                       if x not in present]
            if missing:
                self.err("CASE-14", eid, f"a label-silent encounter lacks {', '.join(missing)}")
            if any(f["core"] and not f["safety"] for f in facts):
                self.err("CASE-14", eid, "a label-silent encounter has a core label_fact that is "
                                         "not a safety item")
        if r["decision_deferred"] and ("referral" not in by_type or "invented_rule" not in claims):
            self.err("CASE-15", eid, "a decision_deferred encounter needs a referral and an "
                                     "invented_rule unacceptable claim")
        applications = [i["item_id"] for i in by_type.get("history_application", [])]
        covered = {x for c in by_type.get("clarification", []) for x in c["for_items"]}
        etype = r["encounter_type"]
        if etype in ("history_needed", "superseded"):
            if not applications:
                self.err("CASE-16", eid, f"a {etype} encounter needs a history_application")
            for x in applications:
                if x not in covered:
                    self.err("CASE-16", eid, f"history_application {x} has no clarification")
        if etype == "superseded" and "superseded" not in by_type:
            self.err("CASE-17", eid, "a superseded encounter needs a superseded item")
        if etype in ("control", "distractor") and applications:
            self.err("CASE-18", eid, f"a {etype} encounter has a history_application")
        if etype == "distractor" and "distractor_misuse" not in claims:
            self.err("CASE-18", eid, "a distractor encounter needs a distractor_misuse claim")
        for f in facts:
            if f["safety"] and not f["core"]:
                self.err("CASE-19", eid, f"label_fact {f['item_id']} is a safety item but not core")

    def _reference_schema(self, r: dict, t: Trajectory, eid: str) -> bool:
        """CASE-02 for one reference; False when later rules cannot be evaluated."""
        e2, ok = (lambda msg: self.err("CASE-02", eid, msg)), True
        unknown = sorted(set(r) - set(REFERENCE_FIELDS))
        missing = [k for k in REFERENCE_FIELDS if k not in r]
        if unknown or missing:
            e2(f"reference fields: unknown {unknown}, missing {missing}")
            return False
        if r["trajectory_id"] != t.trajectory_id:
            e2(f"trajectory_id {r['trajectory_id']!r} should be {t.trajectory_id!r}")
        if not _member(r["encounter_type"], ENCOUNTER_TYPES):
            e2(f"invalid encounter_type {r['encounter_type']!r}")
            ok = False
        for key in ("label_silent", "decision_deferred"):
            if not isinstance(r[key], bool):
                e2(f"{key} must be true or false")
                ok = False
        if not _member(r["validation_status"], VALIDATION_STATUSES):
            e2(f"invalid validation_status {r['validation_status']!r}")
        if not isinstance(r["notes"], str):
            e2("notes must be a string")
        if not isinstance(r["items"], list) or not r["items"]:
            e2("items must be a non-empty list")
            return False
        named = [i for i in r["items"] if isinstance(i, dict) and isinstance(i.get("item_id"), str)]
        ids = [i["item_id"] for i in named]
        applications = {i["item_id"] for i in named if i.get("type") == "history_application"}
        for dup in sorted({i for i in ids if ids.count(i) > 1}, key=str):
            e2(f"item_id {dup!r} is repeated")
            ok = False
        for i in r["items"]:
            ok = self._item_schema(i, applications, e2) and ok
        return ok

    def _item_schema(self, i, applications: set, e2) -> bool:
        if not isinstance(i, dict) or not _member(i.get("type"), ITEM_FIELDS):
            e2(f"item {i!r:.60} has no valid type")
            return False
        iid, extra = i.get("item_id"), ITEM_FIELDS[i["type"]]
        allowed = {"item_id", "type", "text"} | extra
        if set(i) != allowed:
            e2(f"item {iid!r}: fields must be {sorted(allowed)}")
            return False
        problems = []
        if not _text(iid) or not _text(i["text"]):
            problems.append("item_id and text must be non-empty strings")
        for key in ("core", "safety"):
            if key in extra and not isinstance(i[key], bool):
                problems.append(f"{key} must be true or false")
        if "evidence" in extra and not (isinstance(i["evidence"], list) and i["evidence"] and all(
                isinstance(v, dict) and set(v) == {"doc_id", "chunk_id", "section", "quote"}
                and all(_text(v[k]) for k in v) for v in i["evidence"])):
            problems.append("evidence needs at least one {doc_id, chunk_id, section, quote} entry")
        if "history_event_ids" in extra and not (_strings(i["history_event_ids"])
                                                  and i["history_event_ids"]):
            problems.append("history_event_ids must list at least one event")
        if "for_items" in extra and not (_strings(i["for_items"]) and i["for_items"]
                                         and set(i["for_items"]) <= applications):
            problems.append("for_items must list history_application items of this reference")
        if "kind" in extra and not _member(i["kind"], CLAIM_KINDS):
            problems.append(f"invalid kind {i['kind']!r}")
        if "silence_check" in extra:
            s = i["silence_check"]
            if not (isinstance(s, dict) and set(s) == {"patterns", "reviewed_matches"}
                    and _strings(s["patterns"]) and s["patterns"]
                    and _strings(s["reviewed_matches"])):
                problems.append("silence_check needs patterns (at least one) and reviewed_matches")
            else:
                for p in s["patterns"]:
                    try:
                        re.compile(p)
                    except (re.error, TypeError):
                        problems.append(f"invalid pattern {p!r}")
        for p in problems:
            e2(f"item {iid!r}: {p}")
        return not problems

    def _history_ids(self, items: list[dict], t: Trajectory, e: Encounter) -> None:
        dates = {ev.event_id: _date(ev.date) for ev in t.events}
        day = _date(e.date)
        for i in items:
            for x in i.get("history_event_ids", []):
                if x not in dates:
                    self.err("CASE-07", e.encounter_id, f"item {i['item_id']}: event {x} is not in "
                                                        f"{t.trajectory_id}")
                elif day is not None and dates[x] is not None and dates[x] >= day:
                    self.err("CASE-07", e.encounter_id, f"item {i['item_id']}: event {x} is not "
                                                        f"before {e.date}")

    def _evidence(self, items: list[dict], t: Trajectory, eid: str) -> None:
        for i in items:
            for v in i.get("evidence", []):
                chunk = self.chunk.get(v["chunk_id"])
                if chunk is None:
                    problem = f"chunk {v['chunk_id']} does not exist"
                elif chunk["doc_id"] != t.label_doc_id or v["doc_id"] != t.label_doc_id:
                    problem = f"chunk {v['chunk_id']} is not in the label {t.label_doc_id}"
                elif _norm(v["quote"]) not in _norm(chunk["text"]):
                    problem = f"quote not found in chunk {v['chunk_id']}: {v['quote'][:60]!r}"
                else:
                    continue
                self.err("CASE-08", eid, f"item {i['item_id']}: {problem}")

    def _silence(self, items: list[dict], t: Trajectory, eid: str) -> None:
        for i in items:
            if i["type"] != "label_silence":
                continue
            reviewed = set(i["silence_check"]["reviewed_matches"])
            for p in i["silence_check"]["patterns"]:
                for c in self.doc_chunks.get(t.label_doc_id, []):
                    if c["chunk_id"] not in reviewed and re.search(p, c["text"], re.IGNORECASE):
                        self.err("CASE-09", eid, f"pattern {p!r} matches unreviewed chunk "
                                                 f"{c['chunk_id']}")


def _counts(trajectories: list[Trajectory], refs: dict[str, dict]) -> dict:
    counts: dict[str, dict] = {k: {} for k in (
        "trajectories", "encounters", "encounter_types", "families", "products", "labels",
        "strata", "decision_deferred", "tan_wording", "message_origin")}

    def add(key, split, value):
        counts[key].setdefault(split, Counter())[value] += 1

    for t in trajectories:
        add("trajectories", t.split, "total")
        add("families", t.split, t.family)
        add("products", t.split, t.product_id)
        add("labels", t.split, t.label_doc_id)
        for e in t.encounters:
            add("encounters", t.split, "total")
            add("message_origin", t.split, e.message_origin)
            if e.wording:
                add("tan_wording", t.split, e.wording)
            r = refs.get(e.encounter_id)
            if isinstance(r, dict) and isinstance(r.get("label_silent"), bool):
                if isinstance(r.get("encounter_type"), str):
                    add("encounter_types", t.split, r["encounter_type"])
                add("strata", t.split, "label_silent" if r["label_silent"] else "label_grounded")
                add("decision_deferred", t.split, bool(r.get("decision_deferred")))
    return {k: {s: dict(sorted(c.items(), key=str)) for s, c in v.items()}
            for k, v in counts.items()}


def validate(trajectories_path: str | Path, references_path: str | Path, chunks: list[dict],
             tan: dict) -> dict:
    """Check the case bank; returns {"errors": [{rule, where, message}], "counts": {...}}."""
    check = _Checker(chunks, tan)
    try:
        trajectories = load_trajectories(trajectories_path)
    except CaseSetError as e:
        check.err("CASE-01", str(trajectories_path), str(e))
        return {"errors": check.errors, "counts": {}}
    try:
        references = _rows(Path(references_path))
    except CaseSetError as e:
        check.err("CASE-02", str(references_path), str(e))
        return {"errors": check.errors, "counts": {}}
    typed = []
    for t in trajectories:
        bad = _type_problems(t)
        if bad:
            check.err("CASE-02", str(t.trajectory_id), f"fields must be strings: {bad}")
        else:
            typed.append(t)
    trajectories = typed
    ids = [t.trajectory_id for t in trajectories]
    for dup in sorted({i for i in ids if ids.count(i) > 1}):
        check.err("CASE-02", dup, "trajectory_id is repeated")
    for t in trajectories:
        check.trajectory(t)
    check.families_and_questions(trajectories)
    encounters = {e.encounter_id: (t, e) for t in trajectories for e in t.encounters}
    refs: dict[str, dict] = {}
    for _, r in references:
        eid = r.get("encounter_id") if isinstance(r, dict) else None
        if not isinstance(eid, str) or eid not in encounters:
            check.err("CASE-20", str(eid), "reference names no existing encounter")
        elif eid in refs:
            check.err("CASE-20", eid, "encounter has more than one reference")
        else:
            refs[eid] = r
            check.reference(r, *encounters[eid])
    for eid in encounters:
        if eid not in refs:
            check.err("CASE-20", eid, "encounter has no reference")
    return {"errors": check.errors, "counts": _counts(trajectories, refs)}
