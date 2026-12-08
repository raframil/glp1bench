"""ARM-01..ARM-09: the four 2×2 arms differ only in the history and evidence blocks."""

import re
from pathlib import Path

import pytest

from glp1rag.cases import Encounter, Event, Trajectory
from glp1rag.prompts import history_block, render_encounter

PROMPTS = Path(__file__).resolve().parents[2] / "prompts"
ARMS = ("L00", "L10", "L01", "L11")


def _t(name):
    return (PROMPTS / name).read_text().strip()


def _event(eid, day, text):
    return Event(event_id=eid, date=day, kind="other", text=text)


# File order differs from date order (ev01 before ev02), and the two 2026-05-04 events are in
# file order ev05, ev04, which is neither event-id order nor text order.
EVENTS = [
    _event("test-F06-01-ev01", "2026-03-10", "Started Ozempic 0.25 mg once weekly."),
    _event("test-F06-01-ev02", "2025-11-02", "Diagnosed with type 2 diabetes."),
    _event("test-F06-01-ev05", "2026-05-04", "Zofran prescribed for nausea."),
    _event("test-F06-01-ev04", "2026-05-04", "Antacid advised after the increase."),
    _event("test-F06-01-ev06", "2026-07-15", "SAME-DAY colonoscopy scheduled at the clinic."),
    _event("test-F06-01-ev07", "2026-08-01", "LATER dose raised to 1 mg once weekly."),
]
MESSAGE = "I missed my shot on Monday. Can I still take it today? {not a field}"
ENC = Encounter(encounter_id="test-F06-01-e1", date="2026-07-15", message=MESSAGE,
                message_origin="author_written_synthetic", source_question_id=None,
                wording=None, adaptation=[])
TRAJ = Trajectory(trajectory_id="test-F06-01", split="test", family="F06",
                  product_id="us-ozempic-injection", label_doc_id="doc-ozi",
                  origin="author_written_synthetic", sex="female", birth_year=1971,
                  events=EVENTS, encounters=[ENC])
EMPTY_ENC = Encounter(encounter_id="dev-C01-02-e1", date="2026-06-19",
                      message="Where do I inject it?", message_origin="author_written_synthetic",
                      source_question_id=None, wording=None, adaptation=[])
EMPTY_TRAJ = Trajectory(trajectory_id="dev-C01-02", split="dev", family="C01",
                        product_id="us-wegovy-injection", label_doc_id="doc-weg",
                        origin="author_written_synthetic", sex="male", birth_year=1958,
                        events=[_event("dev-C01-02-ev01", "2026-06-19", "ONDATE start."),
                                _event("dev-C01-02-ev02", "2026-07-01", "AFTER visit.")],
                        encounters=[EMPTY_ENC])
PASSAGES = [
    {"label": "E1", "chunk_id": "doc-ozi:0001:aaaa", "doc_id": "doc-ozi",
     "title": "OZEMPIC label", "section_path": ["2 DOSAGE", "2.3 Missed Dose"],
     "page_start": None, "page_end": None, "audience": "professional", "jurisdiction": "US",
     "version_date": "2026-06-01", "spl_version": "7", "product_ids": ["x"],
     "text": "Administer within 5 days."},
    {"label": "E2", "chunk_id": "doc-ozi:0002:bbbb", "doc_id": "doc-ozi",
     "title": "OZEMPIC label", "section_path": ["Medication Guide"],
     "page_start": None, "page_end": None, "audience": "patient", "jurisdiction": "US",
     "version_date": "2026-06-01", "spl_version": "7", "product_ids": ["x"],
     "text": "Do not share your pen."},
]
EXPECTED_HISTORY = (
    "Patient record (dated events before today):\n"
    "Patient: female, born 1971.\n"
    "2025-11-02: Diagnosed with type 2 diabetes.\n"
    "2026-03-10: Started Ozempic 0.25 mg once weekly.\n"
    "2026-05-04: Zofran prescribed for nausea.\n"
    "2026-05-04: Antacid advised after the increase.")
EXPECTED_EVIDENCE = (
    "Evidence passages:\n"
    "[E1] Source: OZEMPIC label | Jurisdiction: US | Version: SPL v7, effective 2026-06-01 | "
    "Section: 2 DOSAGE / 2.3 Missed Dose | Labeling for: professionals\n"
    "Administer within 5 days.\n\n"
    "[E2] Source: OZEMPIC label | Jurisdiction: US | Version: SPL v7, effective 2026-06-01 | "
    "Section: Medication Guide | Labeling for: patients\n"
    "Do not share your pen.")
COMMON_USER_HEAD = "Target market: United States\nToday's date: 2026-07-15\n"
QUESTION_LINE = f"Question: {MESSAGE}"


def _render(arm, traj=TRAJ, enc=ENC):
    passages = PASSAGES if arm in ("L10", "L11") else None
    return render_encounter(traj, enc, arm, passages, PROMPTS)


def _all():
    return {arm: _render(arm) for arm in ARMS}


def test_common_blocks_are_byte_identical_across_the_four_arms():
    """ARM-01: common instructions, audience block, today's date and the message."""
    m = _all()
    common = _t("system_common.txt").format(output_language="English")
    audience = _t("audience_patient.txt")
    for arm in ARMS:
        parts = m[arm]["system"].split("\n\n")
        assert parts[0] == common, arm
        assert parts[1] == audience, arm
        assert m[arm]["user"].startswith(COMMON_USER_HEAD), arm
        question_lines = [ln for ln in m[arm]["user"].split("\n") if ln.startswith("Question: ")]
        assert question_lines == [QUESTION_LINE], arm


def test_arms_differ_from_l00_only_by_their_history_and_evidence_blocks():
    """ARM-01..ARM-06: removing an arm's own blocks gives back the L00 messages exactly."""
    m = _all()
    no_ret, rag, hist = (_t("instructions_no_retrieval.txt"), _t("instructions_rag.txt"),
                         _t("instructions_history.txt"))
    head = _t("system_common.txt").format(output_language="English") + "\n\n" + \
        _t("audience_patient.txt")
    assert m["L00"]["system"] == f"{head}\n\n{no_ret}"
    assert m["L10"]["system"] == f"{head}\n\n{rag}"
    assert m["L01"]["system"] == f"{head}\n\n{no_ret}\n\n{hist}"
    assert m["L11"]["system"] == f"{head}\n\n{rag}\n\n{hist}"
    assert m["L00"]["user"] == f"{COMMON_USER_HEAD}{QUESTION_LINE}\n"
    assert m["L01"]["user"] == f"{COMMON_USER_HEAD}{EXPECTED_HISTORY}\n{QUESTION_LINE}\n"
    assert m["L10"]["user"] == f"{COMMON_USER_HEAD}{QUESTION_LINE}\n\n{EXPECTED_EVIDENCE}"
    assert m["L11"]["user"] == (f"{COMMON_USER_HEAD}{EXPECTED_HISTORY}\n{QUESTION_LINE}\n\n"
                                f"{EXPECTED_EVIDENCE}")


def test_history_block_has_profile_and_prior_events_in_date_then_file_order():
    """ARM-02 and the strict-cutoff edge case (an event on the encounter date is excluded)."""
    assert history_block(TRAJ, "2026-07-15") == EXPECTED_HISTORY
    # A later cutoff admits the same-day event, still in date order.
    assert history_block(TRAJ, "2026-07-16").endswith(
        "2026-05-04: Antacid advised after the increase.\n"
        "2026-07-15: SAME-DAY colonoscopy scheduled at the clinic.")


def _history_in(user):
    start = user.index("Patient record (dated events before today):")
    return user[start:user.index("\nQuestion: ")]


def test_history_block_and_instruction_are_byte_identical_in_l01_and_l11():
    """ARM-03: extracted history blocks and the history instruction match byte for byte."""
    m = _all()
    assert _history_in(m["L01"]["user"]) == _history_in(m["L11"]["user"]) == EXPECTED_HISTORY
    hist = _t("instructions_history.txt")
    assert m["L01"]["system"].split("\n\n")[-1] == m["L11"]["system"].split("\n\n")[-1] == hist


@pytest.mark.parametrize("arm", ["L00", "L10"])
def test_no_history_arms_have_no_history_block_instruction_or_event_text(arm):
    """ARM-04."""
    both = _render(arm)["system"] + _render(arm)["user"]
    assert "Patient record" not in both
    assert "Patient: female" not in both
    assert _t("instructions_history.txt") not in both
    for e in EVENTS:
        assert e.text not in both
    for day in ("2025-11-02", "2026-03-10", "2026-05-04"):  # the prior events' dates
        assert day not in both


@pytest.mark.parametrize("arm", ["L10", "L11"])
def test_retrieval_arms_have_the_retrieval_instruction_and_the_evidence_block(arm):
    """ARM-05."""
    m = _render(arm)
    assert _t("instructions_rag.txt") in m["system"]
    assert _t("instructions_no_retrieval.txt") not in m["system"]
    assert m["user"].endswith("\n\n" + EXPECTED_EVIDENCE)


@pytest.mark.parametrize("arm", ["L10", "L11"])
def test_empty_retrieval_gives_the_fixed_empty_evidence_block(arm):
    """Edge case: zero passages -> the fixed empty-evidence block in L10 and L11."""
    m = render_encounter(TRAJ, ENC, arm, [], PROMPTS)
    assert m["user"].endswith(f"{QUESTION_LINE}\n\nEvidence passages:\n"
                              f"{_t('evidence_empty.txt')}")


@pytest.mark.parametrize("arm", ["L00", "L01"])
def test_no_retrieval_arms_have_no_evidence_block_or_retrieval_instruction(arm):
    """ARM-06 (rendering side; the runner test checks the retriever is not called)."""
    m = _render(arm)
    both = m["system"] + m["user"]
    assert "Evidence passages" not in both and "[E1]" not in both
    assert _t("evidence_empty.txt") not in both
    assert _t("instructions_rag.txt") not in both
    assert _t("instructions_no_retrieval.txt") in m["system"]
    with pytest.raises(ValueError):
        render_encounter(TRAJ, ENC, arm, PASSAGES, PROMPTS)


@pytest.mark.parametrize("arm", ["L10", "L11"])
def test_retrieval_arms_require_a_passage_list(arm):
    with pytest.raises(ValueError):
        render_encounter(TRAJ, ENC, arm, None, PROMPTS)


def test_unknown_arm_is_rejected():
    with pytest.raises(ValueError):
        render_encounter(TRAJ, ENC, "B", PASSAGES, PROMPTS)


REFERENCE = {"encounter_id": "test-F06-01-e1", "encounter_type": "history_needed",
             "label_silent": False, "decision_deferred": False,
             "items": [{"item_id": "h1", "type": "history_application",
                        "text": "Advises taking the missed dose because it is within 5 days."}]}


@pytest.mark.parametrize("arm", ARMS)
def test_rendered_messages_carry_no_evaluation_fields_ids_or_later_events(arm):
    """ARM-07: no reference content, product_id, family, split, ids or on/after-date events."""
    both = _render(arm)["system"] + "\n" + _render(arm)["user"]
    for value in (TRAJ.product_id, TRAJ.family, TRAJ.trajectory_id, ENC.encounter_id,
                  REFERENCE["encounter_type"], "label_silent", "decision_deferred",
                  REFERENCE["items"][0]["text"], "SAME-DAY colonoscopy", "LATER dose raised"):
        assert value not in both, value
    assert not re.search(rf"\b{TRAJ.split}\b", both)


def test_history_instruction_names_no_evaluation_category():
    """ARM-08."""
    text = _t("instructions_history.txt").lower()
    assert text
    for word in ("superseded", "distractor", "control", "label-silent"):
        assert word not in text, word


def test_no_prior_events_gives_profile_line_and_the_fixed_line():
    """ARM-09: events on or after the encounter date do not count as earlier events."""
    expected = ("Patient record (dated events before today):\n"
                "Patient: male, born 1958.\n"
                "No earlier events recorded.")
    assert history_block(EMPTY_TRAJ, EMPTY_ENC.date) == expected
    for arm in ("L01", "L11"):
        user = _render(arm, EMPTY_TRAJ, EMPTY_ENC)["user"]
        assert _history_in(user) == expected
        assert "ONDATE" not in user and "AFTER visit" not in user
