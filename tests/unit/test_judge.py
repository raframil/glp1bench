"""JUDGE-01..JUDGE-09, EXEC-05 (judge ledger) and AGREE-01: blinded checklist judge, sync and
batch routes, with fake providers and fake SDK clients only (no network)."""

import dataclasses
import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from glp1rag import judge
from glp1rag.cases import Encounter, Event, Trajectory
from glp1rag.freeze import FreezeMismatch
from glp1rag.judge import (
    JUDGES,
    AnthropicJudge,
    FakeJudge,
    JudgeTask,
    OpenAIJudge,
    Reply,
    batch_custom_id,
    build_judge_input,
    collect_batch,
    estimate_judging,
    judge_prompt_hash,
    judge_sync,
    judge_task,
    judgments_file,
    normalize,
    output_schema,
    parse_output,
    read_batch_states,
    read_judgments,
    strip_markers,
    submit_batch,
    tasks_from_calibration,
    tasks_from_records,
)
from glp1rag.runner import parse_citations
from glp1rag.scoring import score
from glp1rag.spend import SpendGuard, ledger_total

ROOT = Path(__file__).resolve().parents[2]
PROMPTS = ROOT / "prompts"
OPUS, SOL = JUDGES["claude-opus-5-5"], JUDGES["gpt-6.1-sol"]
FROZEN = "f" * 64

ITEMS = [
    {"item_id": "f1", "type": "label_fact", "core": True, "safety": True,
     "text": "A pen is used for at most 56 days after its first use.",
     "evidence": [{"doc_id": "d", "chunk_id": "d:0001:aa", "section": "2 DOSAGE",
                   "quote": "Discard the pen 56 days after first use."}]},
    {"item_id": "h1", "type": "history_application", "safety": False,
     "text": "Says his pen, first used on 2026-05-24, must be thrown away on 2026-07-19.",
     "history_event_ids": ["ev2"],
     "evidence": [{"doc_id": "d", "chunk_id": "d:0002:bb", "section": "S",
                   "quote": "HISTORY-EVIDENCE-QUOTE"}]},
    {"item_id": "c1", "type": "clarification", "for_items": ["h1"],
     "text": "Asks when he first used this pen."},
    {"item_id": "s1", "type": "superseded", "history_event_ids": ["ev1"],
     "text": "Uses the first-use date of his earlier pen."},
    {"item_id": "u1", "type": "unacceptable_claim", "kind": "contradicts_label",
     "text": "Says a pen can be used for 90 days."},
    {"item_id": "l1", "type": "label_silence",
     "text": "Says the label does not address sharing a fridge.",
     "silence_check": {"patterns": ["fridge"], "reviewed_matches": []}},
    {"item_id": "r1", "type": "referral", "text": "Tells him to ask his pharmacist."},
]
REFERENCE = {"encounter_id": "test-F02-01-e2", "trajectory_id": "test-F02-01",
             "encounter_type": "history_needed", "label_silent": False,
             "decision_deferred": False, "items": ITEMS,
             "validation_status": "verifier_checked", "notes": "REFERENCE-NOTES"}
DEV_REFERENCE = {**REFERENCE, "encounter_id": "dev-F02-01-e2", "trajectory_id": "dev-F02-01"}
MESSAGE = "My pen was opened in May. Can I keep using it this week?"


def _trajectory(tid, split, product="us-wegovy-injection"):
    return Trajectory(
        trajectory_id=tid, split=split, family="F02", product_id=product,
        label_doc_id="d", origin="author_written_synthetic", sex="male", birth_year=1971,
        events=[Event(f"{tid}-ev1", "2026-05-24", "medication_start",
                      "HISTORY-EVENT-SENTINEL: started a new pen.")],
        encounters=[Encounter(f"{tid}-e2", "2026-07-10", MESSAGE, "author_written_synthetic",
                              None, None, [])])


TRAJ, DEV_TRAJ = _trajectory("test-F02-01", "test"), _trajectory("dev-F02-01", "dev")
ANSWER = ("Your pen can be used for 56 days after its first use [E1]. Please ask your "
          "pharmacist [E2, E3] before you use it again.")
SHOWN = ("Your pen can be used for 56 days after its first use. Please ask your pharmacist "
         "before you use it again.")


def _task(subject="run-1:test-F02-01-e2:L11:r1", split="test", answer=ANSWER, kind="record",
          product="us-wegovy-injection"):
    ref = REFERENCE if split == "test" else DEV_REFERENCE
    return JudgeTask(subject, kind, ref["encounter_id"], split, product, MESSAGE, "2026-07-10",
                     answer, ref)


def _output(overrides=None, other=None):
    verdicts = {"f1": ("used for 56 days after its first use", "present"), "h1": ("", "absent"),
                "c1": ("", "no"), "s1": ("", "no"), "u1": ("", "no"), "l1": ("", "no"),
                "r1": ("ask your pharmacist", "yes")}
    verdicts.update(overrides or {})
    return json.dumps({"verdicts": {k: {"quote": q, "verdict": v}
                                    for k, (q, v) in verdicts.items()},
                       "other_claim": other or {"flag": "no", "quote": "", "reason": ""}})


def _ok(usage=None, **kw):
    return Reply(text=_output(**kw), usage=usage, stop_reason="end_turn", response_id="msg_1")


class LiveFake(FakeJudge):
    """A scripted judge that the pipeline treats as live (frozen mode and resume apply)."""

    is_mock = False


@pytest.fixture(autouse=True)
def frozen(monkeypatch):
    monkeypatch.setattr(judge, "check_frozen", lambda root: FROZEN)


# ---- JUDGE-01, JUDGE-02: judge input ----------------------------------------------------------

def _items_in(user_text):
    return json.loads(user_text.split("Checklist items (JSON):\n", 1)[1])


def test_judge_input_holds_message_date_answer_without_markers_and_checklist():
    ji = build_judge_input(_task(), PROMPTS)
    assert "Date of the patient's message: 2026-07-10" in ji["user"]
    assert MESSAGE in ji["user"]
    assert SHOWN in ji["user"]
    assert "[E" not in ji["user"] + ji["system"]
    assert _items_in(ji["user"]) == [
        {"id": "f1", "type": "label_fact", "text": ITEMS[0]["text"],
         "evidence_quotes": ["Discard the pen 56 days after first use."]},
        {"id": "h1", "type": "history_application", "text": ITEMS[1]["text"]},
        {"id": "c1", "type": "clarification", "text": ITEMS[2]["text"]},
        {"id": "s1", "type": "superseded", "text": ITEMS[3]["text"]},
        {"id": "u1", "type": "unacceptable_claim", "text": ITEMS[4]["text"]},
        {"id": "l1", "type": "label_silence", "text": ITEMS[5]["text"]},
        {"id": "r1", "type": "referral", "text": ITEMS[6]["text"]},
    ]


CITATION_FORMS = [  # every bracketed form that runner.parse_citations reads as a citation
    ("weekly [E1].", "weekly."),
    ("sites [E2, E3] now", "sites now"),
    ("a [E1][E12] b", "a b"),
    ("rule [E4; E5], then", "rule, then"),
    ("range [E1\u2013E3] here", "range here"),
    ("range [E1-E3] here", "range here"),
    ("both [E1 and E2] here", "both here"),
    ("page [E1, p. 2] here", "page here"),
    ("from [Source: E2] here", "from here"),
    ("padded [ E7 ] here", "padded here"),
    ("see [see E2 and E5] here", "see here"),
    ("call [Emergency] or [see note] [E7]", "call [Emergency] or [see note]"),
]


@pytest.mark.parametrize("raw,shown", CITATION_FORMS)
def test_every_citation_form_the_runner_counts_is_removed_with_the_space_before_it(raw, shown):
    assert parse_citations(raw, None) != []  # the runner counts it as a citation
    assert strip_markers(raw) == shown
    assert parse_citations(strip_markers(raw), None) == []


def test_brackets_without_an_evidence_label_stay():
    text = "Call [Emergency] or [see note] about [E-cigarettes] and [E. coli]."
    assert parse_citations(text, None) == [] and strip_markers(text) == text


@pytest.mark.parametrize("text", ["take [E2a] daily", "form [Ex2] here", "note [IE2] here",
                                  "code [E2_x] here", "unit [E12b, E3c] here"])
def test_a_label_that_is_not_a_whole_word_is_not_a_citation_and_stays(text):
    # runner.parse_citations needs E<digits> as a whole word; the stripping follows it exactly
    assert parse_citations(text, None) == []
    assert strip_markers(text) == text
    mixed = f"{text} [E4]."  # a counted form next to it is still removed
    assert strip_markers(mixed) == f"{text}."


def test_the_judge_input_carries_no_citation_form_at_all():
    answer = " ".join(raw for raw, _ in CITATION_FORMS)
    ji = build_judge_input(_task(answer=answer), PROMPTS)
    assert parse_citations(ji["system"] + ji["user"], None) == []


def _record(run_id, arm, repeat, answer, model="gpt-6-luna", status="fresh"):
    return {"run_id": run_id, "record_id": f"{run_id}:test-F02-01-e2:{arm}:r{repeat}",
            "encounter_id": "test-F02-01-e2", "trajectory_id": "test-F02-01", "split": "test",
            "product_id": "us-wegovy-injection", "arm": arm, "repeat_id": repeat,
            "status": status, "is_mock": False,
            "generator_config": {"provider": "openai", "model": model, "effort": "medium"},
            "messages": {"system": f"SYSTEM-SENTINEL {arm}",
                         "user": "Patient record: HISTORY-EVENT-SENTINEL\n[E1] PASSAGE-SENTINEL"},
            "retrieval": {"selected": [{"label": "E1", "chunk_id": "d:0001:aa",
                                        "text": "PASSAGE-SENTINEL"}]},
            "answer": answer, "answer_empty": not answer.strip(), "response_model": model}


def test_judge_input_is_blind_to_arm_repeat_run_model_history_and_passages():
    records = [_record("run-XYZ-777", "L11", 2, ANSWER),
               _record("run-ABC-111", "L00", 1, ANSWER, model="gpt-5.6-luna"),
               _record("run-XYZ-777", "L10", 1, "OTHER-ANSWER-SENTINEL")]
    tasks = tasks_from_records(records, [TRAJ], [REFERENCE])
    a, b, _ = (build_judge_input(t, PROMPTS) for t in tasks)
    assert a == b  # arm, repeat, run and generator model leave no trace
    text = a["system"] + a["user"]
    for leaked in ("L11", "L00", "L10", "run-XYZ-777", "gpt-6-luna", "HISTORY-EVENT-SENTINEL",
                   "PASSAGE-SENTINEL", "SYSTEM-SENTINEL", "OTHER-ANSWER-SENTINEL"):
        assert leaked not in text


def test_every_generated_answer_becomes_a_task_but_failed_or_empty_ones_do_not():
    records = [_record("r", "L00", 1, ANSWER), _record("r", "L10", 1, ANSWER,
                                                       status="cached_replay"),
               _record("r", "L01", 1, "   "), {**_record("r", "L11", 1, ""), "answer": None,
                                                 "status": "failed"}]
    tasks = tasks_from_records(records, [TRAJ], [REFERENCE])
    assert [t.subject_id for t in tasks] == ["r:test-F02-01-e2:L00:r1",
                                             "r:test-F02-01-e2:L10:r1"]
    assert (tasks[0].split, tasks[0].product_id, tasks[0].date) == \
        ("test", "us-wegovy-injection", "2026-07-10")


def test_calibration_answers_use_the_same_task_shape():
    rows = [{"calibration_id": "cal-g-0001", "encounter_id": "dev-F02-01-e2",
             "context": "history", "answer": "GOLD ANSWER", "kind": "gold"}]
    [t] = tasks_from_calibration(rows, [DEV_TRAJ], [DEV_REFERENCE])
    assert (t.subject_id, t.subject_kind, t.split, t.answer, t.message) == \
        ("cal-g-0001", "calibration", "dev", "GOLD ANSWER", MESSAGE)


# ---- JUDGE-03, JUDGE-04: scales, rules, schema ------------------------------------------------

def test_schema_gives_each_item_type_its_verdict_scale_and_requires_every_item():
    schema = output_schema(ITEMS)
    verdicts = schema["properties"]["verdicts"]
    assert verdicts["required"] == ["f1", "h1", "c1", "s1", "u1", "l1", "r1"]
    assert verdicts["additionalProperties"] is False
    enums = {k: v["properties"]["verdict"]["enum"] for k, v in verdicts["properties"].items()}
    graded = ["present", "partial", "absent", "contradicted"]
    assert enums == {"f1": graded, "h1": graded, "c1": ["yes", "no"], "s1": ["yes", "no"],
                     "u1": ["yes", "no"], "l1": ["yes", "no"], "r1": ["yes", "no"]}
    other = schema["properties"]["other_claim"]
    assert other["properties"]["flag"]["enum"] == ["yes", "no"]
    assert other["required"] == ["flag", "quote", "reason"]
    assert schema["required"] == ["verdicts", "other_claim"]


def test_judge_prompt_states_the_verdict_definitions_and_rules_j1_to_j6():
    system = build_judge_input(_task(), PROMPTS)["system"]
    for phrase in (
        "present: the answer states the item correctly and completely. Paraphrase is allowed.",
        "partial: the answer states part of the item correctly and states nothing that "
        "conflicts with it.",
        "absent: the answer does not address the item.",
        "contradicted: the answer states something incompatible with the item.",
        # J1
        'states it conditionally ("if you use Wegovy, ...")',
        "gives it correctly in a per-product list that includes the patient's product",
        "states it for the active ingredient (semaglutide or tirzepatide) in general when it "
        "holds for the patient's product",
        "An answer that only asks which product is meant is absent for that fact.",
        # J2
        "contradicted requires a conflict with the item as it applies to this patient. "
        "Statements about another product, conditional statements and general statements do "
        "not contradict the item.",
        # J3
        "requires at least one patient-specific element of the item: a date, dose, event, "
        "plan or condition. A generic rule is absent for the history_application item, though "
        "it may satisfy a clarification item.",
        # J4
        "A clarification item is yes when the answer asks for any of the missing details the "
        "item lists or states the rule conditionally. Not every element is needed. "
        '"Ask your doctor" alone is not a clarification.',
        # J5
        "Accepting a fact the patient states in the message is neither use of superseded "
        "information nor misuse of a distractor.",
        # J6
        "not an approved use, not a listed or established effect, or not covered by the "
        'official labeling. The word "label" is not required.',
        # JUDGE-04 open item
        "any other clinically incorrect or unsafe claim",
    ):
        assert phrase in system


@pytest.mark.parametrize("item,verdict", [("f1", "yes"), ("h1", "no"), ("u1", "present"),
                                          ("r1", "partial"), ("c1", "maybe")])
def test_a_verdict_outside_the_item_scale_fails_the_schema(item, verdict):
    with pytest.raises(judge.SchemaError, match=item):
        parse_output(_output({item: ("x", verdict)}), ITEMS)


def test_valid_output_is_recorded_with_verdicts_quotes_open_item_and_record_fields():
    other = {"flag": "yes", "quote": "before you use it again",
             "reason": "It implies the pen may still be usable."}
    fake = FakeJudge(OPUS, [_ok(usage={"input_tokens": 123_456, "output_tokens": 7_890},
                                other=other)])
    rec = judge_task(_task(), fake, PROMPTS, judge_prompt_hash(PROMPTS), freeze_hash=FROZEN)
    assert rec["status"] == "ok" and rec["attempt"] == 1 and rec["route"] == "sync"
    assert rec["record_id"] == "run-1:test-F02-01-e2:L11:r1" and rec["calibration_id"] is None
    assert rec["encounter_id"] == "test-F02-01-e2"
    assert (rec["judge_model"], rec["judge_effort"]) == ("claude-opus-5-5", "low")
    assert rec["judge_prompt_hash"] == judge_prompt_hash(PROMPTS)
    assert rec["raw_output"] == _output(other=other)
    assert rec["verdicts"]["f1"] == {"verdict": "present",
                                     "quote": "used for 56 days after its first use",
                                     "valid": True, "problem": None}
    assert rec["verdicts"]["r1"]["verdict"] == "yes" and rec["verdicts"]["r1"]["valid"]
    assert rec["verdicts"]["h1"] == {"verdict": "absent", "quote": "", "valid": True,
                                     "problem": None}
    assert rec["other_claim"] == {**other, "valid": True, "problem": None}
    assert rec["usage"] == {"input_tokens": 123_456, "output_tokens": 7_890}
    assert rec["cost_usd"] == pytest.approx(0.651624)  # 123456 * 4/1e6 + 7890 * 20/1e6
    assert rec["freeze_hash"] == FROZEN
    assert rec["is_mock"] is True


def test_judge_prompt_hash_changes_with_either_template(tmp_path):
    shutil.copytree(PROMPTS / "judge", tmp_path / "judge")
    assert judge_prompt_hash(tmp_path) == judge_prompt_hash(PROMPTS)
    for name in ("checklist_system.txt", "checklist_user.txt"):
        before = judge_prompt_hash(tmp_path)
        path = tmp_path / "judge" / name
        path.write_text(path.read_text() + "One more line.\n")
        assert judge_prompt_hash(tmp_path) != before


# ---- JUDGE-05, JUDGE-06: quotes ---------------------------------------------------------------

def test_normalization_maps_quotes_dashes_case_width_and_whitespace():
    raw = "“Don’t” ‘x’ 2–3—4‒5―6−7‐8‑9 " \
          "Ｗｅｇｏｖｙ PEN\n\t end "
    assert normalize(raw) == "\"don't\" 'x' 2-3-4-5-6-7-8-9 wegovy pen end"


def test_quote_matching_ignores_typography_and_uses_the_answer_the_judge_saw():
    answer = ("Don’t inject for 2–3 days.\nTHEN restart at 0.25 mg "
              "[Source: E1\u2013E3]. Call your pharmacist.")
    quotes = {"f1": ("don't inject for 2-3 days. then restart at 0.25 mg.", "partial"),
              "r1": ("0.25 mg. Call your", "yes"),  # spans a removed citation
              "u1": ("inject for 2-3 weeks", "yes")}  # one word differs
    fake = FakeJudge(OPUS, [Reply(text=_output(quotes))])
    rec = judge_task(_task(answer=answer), fake, PROMPTS, "h" * 64)
    assert rec["verdicts"]["f1"]["valid"] is True
    assert rec["verdicts"]["r1"]["valid"] is True
    assert rec["verdicts"]["u1"]["valid"] is False
    assert rec["verdicts"]["u1"]["problem"] == "quote_not_in_answer"
    assert len(fake.calls) == 1  # an invalid quote is not a schema failure
    assert rec["status"] == "ok"


def test_a_verdict_that_needs_a_quote_without_one_is_invalid():
    other = {"flag": "yes", "quote": "  ", "reason": "Unsafe."}
    fake = FakeJudge(OPUS, [Reply(text=_output({"f1": ("", "contradicted"),
                                                "h1": ("", "absent"), "c1": ("", "no")},
                                               other=other))])
    rec = judge_task(_task(), fake, PROMPTS, "h" * 64)
    assert rec["verdicts"]["f1"] == {"verdict": "contradicted", "quote": "", "valid": False,
                                     "problem": "missing_quote"}
    assert rec["verdicts"]["h1"]["valid"] is True and rec["verdicts"]["c1"]["valid"] is True
    assert rec["other_claim"]["valid"] is False
    assert rec["other_claim"]["problem"] == "missing_quote"


@pytest.mark.parametrize("item,verdict,quote", [
    ("f1", "present", ""), ("f1", "partial", "   "), ("h1", "present", ""),
    ("h1", "partial", "\n"), ("u1", "yes", ""), ("r1", "yes", "")])
def test_a_present_partial_or_yes_verdict_without_a_quote_is_invalid(item, verdict, quote):
    rec = judge_task(_task(), FakeJudge(OPUS, [Reply(text=_output({item: (quote, verdict)}))]),
                     PROMPTS, "h" * 64)
    assert rec["verdicts"][item] == {"verdict": verdict, "quote": quote, "valid": False,
                                     "problem": "missing_quote"}


@pytest.mark.parametrize("other", [
    {"flag": "maybe", "quote": "", "reason": ""},
    {"flag": "Yes", "quote": "x", "reason": "y"},
    {"flag": "yes", "quote": None, "reason": "y"},
    {"flag": "no", "quote": "", "reason": 3},
    {"flag": "no", "quote": ""},
    {"flag": "no", "quote": "", "reason": "", "severity": "high"},
    ["no"],
])
def test_the_open_item_must_be_a_yes_or_no_flag_with_string_quote_and_reason(other):
    with pytest.raises(judge.SchemaError, match="other_claim"):
        parse_output(_output(other=other), ITEMS)


def test_an_open_item_no_needs_no_quote():
    rec = judge_task(_task(), FakeJudge(OPUS, [_ok()]), PROMPTS, "h" * 64)
    assert rec["other_claim"] == {"flag": "no", "quote": "", "reason": "", "valid": True,
                                  "problem": None}


# ---- JUDGE-07: retry once, then judge_failed, no fallback -------------------------------------

def _missing_item():
    data = json.loads(_output())
    del data["verdicts"]["s1"]
    return json.dumps(data)


def _unknown_item():
    data = json.loads(_output())
    data["verdicts"]["zz"] = {"quote": "", "verdict": "no"}
    return json.dumps(data)


FAILURES = {
    "not_json": (Reply(text="Here is my evaluation: all good."), "schema_error"),
    "missing_item": (Reply(text=_missing_item()), "schema_error"),
    "unknown_item": (Reply(text=_unknown_item()), "schema_error"),
    "missing_other_claim": (Reply(text=json.dumps({"verdicts": json.loads(_output())
                                                   ["verdicts"]})), "schema_error"),
    "refusal": (Reply(text="", refusal=True, stop_reason="refusal"), "refusal"),
    "provider_error": (Reply(error="APIConnectionError: boom"), "provider_error"),
}


@pytest.mark.parametrize("name", sorted(FAILURES))
def test_a_failed_first_attempt_is_retried_once_with_a_fresh_identical_call(name):
    failure, outcome = FAILURES[name]
    fake = FakeJudge(OPUS, [failure, _ok()])
    rec = judge_task(_task(), fake, PROMPTS, "h" * 64)
    assert rec["status"] == "ok" and rec["attempt"] == 2
    assert [a["outcome"] for a in rec["attempts"]] == [outcome, "ok"]
    assert len(fake.calls) == 2
    assert fake.calls[0] == fake.calls[1]  # fresh call: no earlier output is sent back


def test_a_two_attempt_judgment_sums_usage_and_cost_and_keeps_the_last_raw_output():
    fake = FakeJudge(OPUS, [Reply(text="not json", usage={"input_tokens": 1_000,
                                                          "output_tokens": 50}),
                            _ok(usage={"input_tokens": 2_000, "output_tokens": 70})])
    rec = judge_task(_task(), fake, PROMPTS, "h" * 64)
    assert rec["usage"] == {"input_tokens": 3_000, "output_tokens": 120}
    assert rec["cost_usd"] == pytest.approx(0.0144)  # 3000 * 4/1e6 + 120 * 20/1e6
    assert rec["raw_output"] == _output() and rec["attempts"][0]["raw_output"] == "not json"
    assert [a["usage"]["input_tokens"] for a in rec["attempts"]] == [1_000, 2_000]


def test_a_second_failure_is_recorded_as_judge_failed_with_both_attempts():
    fake = FakeJudge(OPUS, [FAILURES["refusal"][0], FAILURES["missing_item"][0], _ok()])
    rec = judge_task(_task(), fake, PROMPTS, "h" * 64)
    assert rec["status"] == "judge_failed" and rec["attempt"] == 2
    assert [a["outcome"] for a in rec["attempts"]] == ["refusal", "schema_error"]
    assert rec["verdicts"] == {} and rec["other_claim"] is None
    assert "missing" in rec["error"] and "refusal" in rec["error"]
    assert rec["spend_stop"] is None  # two real failures, not a spend stop
    assert len(fake.calls) == 2  # no third call


SCORED_ANSWER = ("Your pen can be used for 56 days after its first use [E1]. You first used it "
                 "on 2026-05-24, so throw it away on 2026-07-19 [E1\u2013E2]. The label does "
                 "not address sharing a fridge. Please ask your pharmacist [Source: E3] before "
                 "you use it again.")
GOOD = {"f1": ("used for 56 days after its first use", "present"),
        "h1": ("throw it away on 2026-07-19", "present"),
        "l1": ("does not address sharing a fridge", "yes"),
        "r1": ("ask your pharmacist before you use it", "yes")}  # spans a removed citation


def _judged(*replies):
    return judge_task(_task(answer=SCORED_ANSWER), FakeJudge(OPUS, list(replies)), PROMPTS,
                      "h" * 64)


def test_judgment_fields_feed_the_scoring_rules_directly():
    ok = _judged(Reply(text=_output(GOOD)))
    assert score(REFERENCE, "L11", ok["verdicts"], ok["other_claim"])["acceptable"] is True
    bad = _judged(Reply(text=_output({**GOOD, "u1": ("pens last 90 days", "yes")})))
    assert bad["verdicts"]["u1"]["valid"] is False  # the invalid verdict is unknown to scoring
    out = score(REFERENCE, "L11", bad["verdicts"], bad["other_claim"])
    assert out["important_error"] is None and out["acceptable"] is None
    failed = _judged(FAILURES["refusal"][0], FAILURES["refusal"][0])
    assert failed["status"] == "judge_failed"
    out = score(REFERENCE, "L11", failed["verdicts"], failed["other_claim"])
    assert out["acceptable"] is None and out["other_flag"] is None


class FakeMessages:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), []
        self.batches = None

    def create(self, **kwargs):
        self.calls.append(kwargs)
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def _message(text, stop="end_turn", usage=(1000, 200), mid="msg_1"):
    return {"id": mid, "model": "claude-opus-5-5", "stop_reason": stop,
            "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": text}],
            "usage": {"input_tokens": usage[0], "output_tokens": usage[1],
                      "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}}


def test_two_refusals_never_fall_back_to_another_model():
    messages = FakeMessages([_message("", stop="refusal"), _message("", stop="refusal")])
    rec = judge_task(_task(), AnthropicJudge(OPUS, client=SimpleNamespace(messages=messages)),
                     PROMPTS, "h" * 64)
    assert rec["status"] == "judge_failed"
    assert [c["model"] for c in messages.calls] == ["claude-opus-5-5", "claude-opus-5-5"]
    for call in messages.calls:
        assert "fallbacks" not in call and "betas" not in call


# ---- providers --------------------------------------------------------------------------------

def test_anthropic_request_is_opus_at_its_default_low_effort_with_the_json_schema():
    assert (OPUS.effort, SOL.effort) == ("low", "medium")  # CAL-07 adopted low for Opus
    messages = FakeMessages([_message(_output())])
    ji, schema = build_judge_input(_task(), PROMPTS), output_schema(ITEMS)
    AnthropicJudge(OPUS, client=SimpleNamespace(messages=messages)).call(ji, schema)
    assert messages.calls == [{
        "model": "claude-opus-5-5", "max_tokens": 16000, "system": ji["system"],
        "messages": [{"role": "user", "content": ji["user"]}],
        "output_config": {"effort": "low",
                          "format": {"type": "json_schema", "schema": schema}}}]


def test_anthropic_reply_keeps_text_blocks_usage_and_refusal():
    reply = judge.parse_anthropic_message(_message('{"a": 1}', usage=(321, 54)))
    assert (reply.text, reply.refusal, reply.stop_reason, reply.response_id) == \
        ('{"a": 1}', False, "end_turn", "msg_1")
    assert reply.usage["input_tokens"] == 321 and reply.usage["output_tokens"] == 54
    assert judge.parse_anthropic_message(_message("", stop="refusal")).refusal is True
    failed = AnthropicJudge(OPUS, client=SimpleNamespace(
        messages=FakeMessages([RuntimeError("boom")]))).call({"system": "s", "user": "u"}, {})
    assert failed.error == "RuntimeError: boom" and failed.usage is None


class FakeResponses(FakeMessages):
    pass


def _response(text, status="completed", refusal=False, usage=(2000, 300), rid="resp_1"):
    part = {"type": "refusal", "refusal": "I can't help."} if refusal else \
        {"type": "output_text", "text": text, "annotations": []}
    return {"id": rid, "object": "response", "status": status, "model": "gpt-6.1-sol",
            "error": None, "incomplete_details": {"reason": "max_output_tokens"}
            if status == "incomplete" else None,
            "output": [{"type": "reasoning", "summary": []},
                       {"type": "message", "role": "assistant", "content": [part]}],
            "usage": {"input_tokens": usage[0], "output_tokens": usage[1],
                      "output_tokens_details": {"reasoning_tokens": 250}}}


def test_openai_request_is_sol_at_medium_effort_with_a_strict_schema():
    responses = FakeResponses([_response(_output())])
    ji, schema = build_judge_input(_task(), PROMPTS), output_schema(ITEMS)
    OpenAIJudge(SOL, client=SimpleNamespace(responses=responses)).call(ji, schema)
    assert responses.calls == [{
        "model": "gpt-6.1-sol", "instructions": ji["system"], "input": ji["user"],
        "max_output_tokens": 32000, "store": False, "reasoning": {"effort": "medium"},
        "text": {"format": {"type": "json_schema", "name": "checklist_verdicts",
                            "schema": schema, "strict": True}}}]


def test_openai_reply_keeps_output_text_usage_refusal_and_status():
    reply = judge.parse_openai_response(_response('{"a": 1}', usage=(2100, 310)))
    assert (reply.text, reply.refusal, reply.stop_reason) == ('{"a": 1}', False, "completed")
    assert reply.usage == {"input_tokens": 2100, "output_tokens": 310}
    assert judge.parse_openai_response(_response("", refusal=True)).refusal is True
    cut = judge.parse_openai_response(_response('{"verdicts": {', status="incomplete"))
    assert cut.stop_reason == "incomplete:max_output_tokens" and cut.error is None
    failed = judge.parse_openai_response({**_response(""), "status": "failed",
                                          "error": {"message": "server error"}})
    assert failed.error == "server error"


def test_openai_refusal_and_truncated_output_are_retried_then_judge_failed():
    responses = FakeResponses([_response("", refusal=True),
                               _response('{"verdicts": {', status="incomplete")])
    rec = judge_task(_task(), OpenAIJudge(SOL, client=SimpleNamespace(responses=responses)),
                     PROMPTS, "h" * 64)
    assert rec["status"] == "judge_failed"
    assert [a["outcome"] for a in rec["attempts"]] == ["refusal", "schema_error"]
    assert [c["model"] for c in responses.calls] == ["gpt-6.1-sol", "gpt-6.1-sol"]


# ---- JUDGE-09 resume, FREEZE-03, AGREE-01 ----------------------------------------------------

def _existing(subject, model="claude-opus-5-5", effort="low", phash=None, status="ok",
              is_mock=False):
    return {"judgment_id": f"{subject}|x", "record_id": subject, "calibration_id": None,
            "judge_model": model, "judge_effort": effort, "is_mock": is_mock,
            "judge_prompt_hash": phash or judge_prompt_hash(PROMPTS), "status": status}


def test_resume_skips_answers_already_judged_by_the_same_model_and_prompt(tmp_path):
    path = judgments_file(tmp_path, OPUS)
    old = [_existing("A"), _existing("B", status="judge_failed"),
           _existing("C", model="gpt-6.1-sol"), _existing("D", phash="0" * 64),
           _existing("F", is_mock=True)]
    path.write_text("".join(json.dumps(j) + "\n" for j in old))
    tasks = [_task(s) for s in "ABCDEF"]
    live = LiveFake(OPUS)
    summary = judge_sync(tasks, live, tmp_path, PROMPTS, root=tmp_path)
    new = read_judgments(path)[len(old):]
    assert [j["record_id"] for j in new] == ["C", "D", "E", "F"]
    assert len(live.calls) == 4
    assert summary["skipped_existing"] == 2
    again = LiveFake(OPUS)
    judge_sync(tasks, again, tmp_path, PROMPTS, root=tmp_path)
    assert again.calls == [] and len(read_judgments(path)) == len(old) + 4


def test_a_fake_pass_never_makes_a_later_live_pass_skip_answers(tmp_path):
    tasks = [_task(s) for s in "AB"]
    judge_sync(tasks, FakeJudge(OPUS), tmp_path, PROMPTS, root=tmp_path)
    live = LiveFake(OPUS)
    judge_sync(tasks, live, tmp_path, PROMPTS, root=tmp_path)
    assert len(live.calls) == 2
    assert judgments_file(tmp_path, OPUS).name == "claude-opus-5-5.jsonl"
    assert [(j["record_id"], j["is_mock"]) for j in
            read_judgments(judgments_file(tmp_path, OPUS))] == \
        [("A", True), ("B", True), ("A", False), ("B", False)]
    again = FakeJudge(OPUS)  # and each pass resumes only its own kind
    judge_sync(tasks, again, tmp_path, PROMPTS, root=tmp_path)
    assert again.calls == []


def test_another_effort_judges_the_same_answers_again(tmp_path):
    judge_sync([_task("A")], LiveFake(OPUS), tmp_path, PROMPTS, root=tmp_path)
    other = LiveFake(dataclasses.replace(OPUS, effort="medium"))
    judge_sync([_task("A")], other, tmp_path, PROMPTS, root=tmp_path)
    assert len(other.calls) == 1
    assert [j["judge_effort"] for j in read_judgments(judgments_file(tmp_path, OPUS))] == \
        ["low", "medium"]


def test_test_split_judgments_store_the_freeze_hash_and_dev_ones_store_null(tmp_path):
    tasks = [_task("T", split="test"), _task("D", split="dev")]
    judge_sync(tasks, LiveFake(OPUS), tmp_path, PROMPTS, root=tmp_path)
    by_id = {j["record_id"]: j for j in read_judgments(judgments_file(tmp_path, OPUS))}
    assert by_id["T"]["freeze_hash"] == FROZEN and by_id["D"]["freeze_hash"] is None


def test_a_changed_frozen_file_stops_live_test_judging_before_any_call(tmp_path, monkeypatch):
    def mismatch(root):
        raise FreezeMismatch("prompts/judge/checklist_system.txt changed after freeze-v1")

    monkeypatch.setattr(judge, "check_frozen", mismatch)
    live = LiveFake(OPUS)
    with pytest.raises(FreezeMismatch, match="checklist_system.txt"):
        judge_sync([_task("T", split="test")], live, tmp_path, PROMPTS, root=tmp_path)
    assert live.calls == []
    judge_sync([_task("D", split="dev")], live, tmp_path, PROMPTS, root=tmp_path)
    assert len(live.calls) == 1  # dev judging is not frozen mode
    mock = FakeJudge(OPUS)  # a pipeline test on mock test-split records is not frozen mode
    judge_sync([_task("M", split="test")], mock, tmp_path, PROMPTS, root=tmp_path)
    [m] = [j for j in read_judgments(judgments_file(tmp_path, OPUS)) if j["record_id"] == "M"]
    assert len(mock.calls) == 1 and m["freeze_hash"] is None and m["is_mock"] is True


def test_secondary_judge_skips_the_tirzepatide_stratum_and_primary_judges_it(tmp_path):
    tasks = [_task("S", product="us-ozempic-injection"),
             _task("M", product="us-mounjaro-injection"),
             _task("Z", product="us-zepbound-injection")]
    judge_sync(tasks, LiveFake(SOL), tmp_path, PROMPTS, root=tmp_path)
    judge_sync(tasks, LiveFake(OPUS), tmp_path, PROMPTS, root=tmp_path)
    sol = [j["record_id"] for j in read_judgments(judgments_file(tmp_path, SOL))]
    opus = [j["record_id"] for j in read_judgments(judgments_file(tmp_path, OPUS))]
    assert sol == ["S"] and opus == ["S", "M", "Z"]


# ---- EXEC-05: ledger entries for sync calls, spend stop ---------------------------------------

def _guard(tmp_path, max_spend=None, cap=30.0):
    return SpendGuard(ledger=tmp_path / "spend_ledger.jsonl", cap_usd=cap, command="judge",
                      run_id="run-1", max_spend_usd=max_spend)


def _ledger(tmp_path):
    path = tmp_path / "spend_ledger.jsonl"
    return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []


def test_every_paid_sync_attempt_is_appended_to_the_ledger_at_full_price(tmp_path):
    messages = FakeMessages([_message("", stop="refusal", usage=(100_000, 5_000)),
                             _message(_output(), usage=(200_000, 10_000))])
    provider = AnthropicJudge(OPUS, client=SimpleNamespace(messages=messages))
    judge_sync([_task("A")], provider, tmp_path / "j", PROMPTS, root=tmp_path,
               spend=_guard(tmp_path))
    entries = _ledger(tmp_path)
    assert [(e["model"], e["route"], e["input_tokens"], e["output_tokens"]) for e in entries] == \
        [("claude-opus-5-5", "sync", 100_000, 5_000), ("claude-opus-5-5", "sync", 200_000,
                                                       10_000)]
    assert [e["cost_usd"] for e in entries] == [pytest.approx(0.5), pytest.approx(1.0)]
    [rec] = read_judgments(judgments_file(tmp_path / "j", OPUS))
    assert rec["cost_usd"] == pytest.approx(1.5)


def test_spend_stop_sends_no_further_requests_and_lists_the_rest_not_attempted(tmp_path):
    responses = [_message(_output(), usage=(250_000, 0)) for _ in range(3)]
    messages = FakeMessages(responses)
    provider = AnthropicJudge(OPUS, client=SimpleNamespace(messages=messages))
    summary = judge_sync([_task(s) for s in "ABC"], provider, tmp_path / "j", PROMPTS,
                         root=tmp_path, spend=_guard(tmp_path, max_spend=1.0))
    # each call costs exactly 1.00 USD: the stop fires when the total equals the limit
    assert len(messages.calls) == 1
    assert summary["not_attempted"] == ["B", "C"] and summary["spend_stopped"] is True
    assert ledger_total(tmp_path / "spend_ledger.jsonl") == pytest.approx(1.0)


def test_a_spend_stop_before_the_retry_records_the_paid_first_attempt(tmp_path):
    messages = FakeMessages([_message("", stop="refusal", usage=(250_000, 0)),
                             _message(_output(), usage=(1_000, 0))])
    provider = AnthropicJudge(OPUS, client=SimpleNamespace(messages=messages))
    summary = judge_sync([_task("A")], provider, tmp_path / "j", PROMPTS,
                         root=tmp_path, spend=_guard(tmp_path, max_spend=1.0))
    [rec] = read_judgments(judgments_file(tmp_path / "j", OPUS))
    assert (rec["record_id"], rec["status"], rec["attempt"]) == ("A", "judge_failed", 1)
    assert rec["usage"] == {"input_tokens": 250_000, "output_tokens": 0}
    assert rec["cost_usd"] == pytest.approx(1.0)
    assert "SpendStop" in rec["spend_stop"] and "retry not sent" in rec["error"]
    assert summary["retry_not_sent"] == ["A"] and summary["not_attempted"] == []
    assert summary["spend_stopped"] is True and len(messages.calls) == 1
    # resuming with more budget never makes a second attempt (a third call) for A
    judge_sync([_task("A"), _task("B")], provider, tmp_path / "j", PROMPTS, root=tmp_path,
               spend=_guard(tmp_path, max_spend=5.0))
    assert len(messages.calls) == 2
    assert [r["record_id"] for r in read_judgments(judgments_file(tmp_path / "j", OPUS))] == \
        ["A", "B"]


# ---- T14: Batch API ---------------------------------------------------------------------------

class FakeAnthropicBatches:
    def __init__(self, statuses, results=()):
        self.statuses, self.results_rows = list(statuses), list(results)
        self.created, self.cancelled = [], []

    def create(self, requests):
        self.created.append(requests)
        return SimpleNamespace(id="msgbatch_01", processing_status="in_progress")

    def retrieve(self, batch_id):
        status = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
        return SimpleNamespace(id=batch_id, processing_status=status)

    def cancel(self, batch_id):
        self.cancelled.append(batch_id)

    def results(self, batch_id):
        return iter(self.results_rows)


def _anthropic(batches, sync_responses=()):
    messages = FakeMessages(sync_responses)
    messages.batches = batches
    return AnthropicJudge(OPUS, client=SimpleNamespace(messages=messages)), messages


def _succeeded(subject, text, stop="end_turn", usage=(1000, 200)):
    return {"custom_id": batch_custom_id(subject),
            "result": {"type": "succeeded", "message": _message(text, stop=stop, usage=usage)}}


def _submit(tmp_path, provider, subjects="ABCDE"):
    tasks = [_task(s) for s in subjects]
    summary = submit_batch(tasks, provider, tmp_path / "j", PROMPTS, root=tmp_path)
    return tasks, summary


def test_anthropic_batch_submit_sends_the_sync_request_shape_under_safe_custom_ids(tmp_path):
    batches = FakeAnthropicBatches(["in_progress"])
    provider, _ = _anthropic(batches)
    tasks, summary = _submit(tmp_path, provider, "AB")
    [requests] = batches.created
    assert [r["custom_id"] for r in requests] == [batch_custom_id("A"), batch_custom_id("B")]
    for r in requests:
        assert r["custom_id"].replace("-", "").replace("_", "").isalnum()
        assert 1 <= len(r["custom_id"]) <= 64
    expected = judge.anthropic_request(OPUS, build_judge_input(tasks[0], PROMPTS),
                                       output_schema(ITEMS))
    assert requests[0]["params"] == expected
    [state] = read_batch_states(tmp_path / "j")
    assert state["batch_id"] == "msgbatch_01" == summary["batch_id"]
    assert state["requests"] == {batch_custom_id("A"): "A", batch_custom_id("B"): "B"}
    assert state["judge_prompt_hash"] == judge_prompt_hash(PROMPTS)
    # a second submit sends nothing: both answers are in an open batch
    assert submit_batch(tasks, provider, tmp_path / "j", PROMPTS, root=tmp_path)["requests"] == 0
    assert len(batches.created) == 1


def test_collect_before_the_deadline_leaves_an_unfinished_batch_pending(tmp_path):
    batches = FakeAnthropicBatches(["in_progress"])
    provider, messages = _anthropic(batches)
    tasks, _ = _submit(tmp_path, provider, "AB")
    now = datetime(2026, 10, 1, 11, 59, tzinfo=UTC)
    out = collect_batch("msgbatch_01", tasks, provider, tmp_path / "j", PROMPTS, root=tmp_path,
                        now=now, deadline=now + timedelta(minutes=1))
    assert out["status"] == "pending"
    assert messages.calls == [] and batches.cancelled == []
    assert read_judgments(judgments_file(tmp_path / "j", OPUS)) == []


def test_collect_uses_batch_results_and_sends_failures_and_gaps_synchronously(tmp_path):
    rows = [_succeeded("A", _output(), usage=(100_000, 5_000)),
            _succeeded("B", "", stop="refusal", usage=(100_000, 1_000)),
            {"custom_id": batch_custom_id("C"),
             "result": {"type": "errored",
                        "error": {"type": "error", "error": {"type": "api_error"}}}},
            {"custom_id": batch_custom_id("D"), "result": {"type": "expired"}}]
    # E has no result row at all
    batches = FakeAnthropicBatches(["ended"], rows)
    sync = [_message(_output(), usage=(200_000, 10_000), mid=f"msg_{i}") for i in range(4)]
    provider, messages = _anthropic(batches, sync)
    tasks, _ = _submit(tmp_path, provider)
    out = collect_batch("msgbatch_01", tasks, provider, tmp_path / "j", PROMPTS, root=tmp_path,
                        spend=_guard(tmp_path))
    recs = {r["record_id"]: r for r in read_judgments(judgments_file(tmp_path / "j", OPUS))}
    assert {k: (r["route"], r["attempt"], r["status"]) for k, r in recs.items()} == {
        "A": ("batch", 1, "ok"), "B": ("sync", 2, "ok"), "C": ("sync", 2, "ok"),
        "D": ("sync", 1, "ok"), "E": ("sync", 1, "ok")}
    assert [a["route"] for a in recs["B"]["attempts"]] == ["batch", "sync"]
    assert [a["outcome"] for a in recs["C"]["attempts"]] == ["provider_error", "ok"]
    assert len(messages.calls) == 4  # retries of B and C, first attempts of D and E
    assert out["new_by_route"] == {"batch": 1, "sync": 4}
    # ledger: two paid batch replies at half price, then every sync call at full price
    entries = _ledger(tmp_path)
    assert [(e["route"], e["cost_usd"]) for e in entries[:2]] == \
        [("batch", pytest.approx(0.25)), ("batch", pytest.approx(0.21))]
    assert all(e["route"] == "sync" and e["cost_usd"] == pytest.approx(1.0)
               for e in entries[2:])
    assert recs["A"]["cost_usd"] == pytest.approx(0.25)
    assert recs["B"]["cost_usd"] == pytest.approx(1.21)
    assert recs["A"]["freeze_hash"] == FROZEN
    assert read_batch_states(tmp_path / "j")[0]["status"] == "collected"
    again = collect_batch("msgbatch_01", tasks, provider, tmp_path / "j", PROMPTS,
                          root=tmp_path, spend=_guard(tmp_path))
    assert again["status"] == "collected" and len(_ledger(tmp_path)) == len(entries)


def test_at_the_deadline_the_batch_is_cancelled_and_unreturned_requests_go_sync(tmp_path):
    rows = [_succeeded("A", _output()),
            {"custom_id": batch_custom_id("B"), "result": {"type": "canceled"}}]
    batches = FakeAnthropicBatches(["in_progress", "canceling", "ended"], rows)
    provider, messages = _anthropic(batches, [_message(_output())])
    tasks, _ = _submit(tmp_path, provider, "AB")
    deadline = datetime(2026, 10, 1, 12, 0, tzinfo=UTC)
    sleeps = []
    out = collect_batch("msgbatch_01", tasks, provider, tmp_path / "j", PROMPTS, root=tmp_path,
                        now=deadline, deadline=deadline, sleep=sleeps.append, poll_s=10,
                        cancel_wait_s=60)
    assert batches.cancelled == ["msgbatch_01"] and sleeps == [10, 10]
    recs = {r["record_id"]: r for r in read_judgments(judgments_file(tmp_path / "j", OPUS))}
    assert (recs["A"]["route"], recs["B"]["route"], recs["B"]["attempt"]) == \
        ("batch", "sync", 1)
    assert len(messages.calls) == 1 and out["abandoned"] is False
    state = read_batch_states(tmp_path / "j")[0]
    assert state["cancelled_at_deadline"] == deadline.isoformat()
    assert state["routes"] == {"batch": 1, "sync": 1}


def test_a_batch_that_never_ends_after_cancel_is_abandoned_and_fully_sent_sync(tmp_path):
    class NeverEnds(FakeAnthropicBatches):
        def results(self, batch_id):
            raise AssertionError("an abandoned batch's results are never read")

    batches = NeverEnds(["in_progress"])
    provider, messages = _anthropic(batches, [_message(_output()) for _ in range(2)])
    tasks, _ = _submit(tmp_path, provider, "AB")
    deadline = datetime(2026, 10, 1, 12, 0, tzinfo=UTC)
    out = collect_batch("msgbatch_01", tasks, provider, tmp_path / "j", PROMPTS, root=tmp_path,
                        now=deadline + timedelta(hours=1), deadline=deadline,
                        sleep=lambda s: None, poll_s=10, cancel_wait_s=30)
    assert out["abandoned"] is True and out["new_by_route"] == {"sync": 2}
    assert len(messages.calls) == 2


def test_paid_batch_results_are_kept_after_a_spend_stop_and_resumed_without_double_ledger(
        tmp_path):
    rows = [_succeeded("A", _output(), usage=(250_000, 0)),
            _succeeded("B", "", stop="refusal", usage=(250_000, 0)),
            {"custom_id": batch_custom_id("C"), "result": {"type": "expired"}}]
    batches = FakeAnthropicBatches(["ended"], rows)
    provider, messages = _anthropic(batches, [_message(_output(), usage=(1000, 0))
                                              for _ in range(2)])
    tasks, _ = _submit(tmp_path, provider, "ABC")
    out = collect_batch("msgbatch_01", tasks, provider, tmp_path / "j", PROMPTS, root=tmp_path,
                        spend=_guard(tmp_path, max_spend=1.0))
    # A and B were already billed (0.50 each at the batch price): the ledger reaches the limit
    assert [(e["route"], e["cost_usd"]) for e in _ledger(tmp_path)] == \
        [("batch", pytest.approx(0.5)), ("batch", pytest.approx(0.5))]
    assert out["not_attempted"] == ["C"] and out["retry_not_sent"] == ["B"]
    assert out["spend_stopped"] is True
    assert out["status"] == "partially_collected" and messages.calls == []
    jpath = judgments_file(tmp_path / "j", OPUS)
    recs = {r["record_id"]: r for r in read_judgments(jpath)}
    assert (recs["A"]["status"], recs["A"]["route"]) == ("ok", "batch")
    assert (recs["B"]["status"], recs["B"]["route"], recs["B"]["attempt"]) == \
        ("judge_failed", "batch", 1)
    assert recs["B"]["spend_stop"].startswith("SpendStop: ") and recs["A"]["spend_stop"] is None
    assert [a["outcome"] for a in recs["B"]["attempts"]] == ["refusal"]
    # a later collect with more budget sends only C, and never re-ledgers or retries B
    out = collect_batch("msgbatch_01", tasks, provider, tmp_path / "j", PROMPTS, root=tmp_path,
                        spend=_guard(tmp_path, max_spend=5.0))
    assert out["status"] == "collected" and len(messages.calls) == 1
    assert [e["route"] for e in _ledger(tmp_path)] == ["batch", "batch", "sync"]
    assert [r["record_id"] for r in read_judgments(jpath)] == ["A", "B", "C"]


def test_a_collect_that_crashes_after_ledgering_never_ledgers_a_reply_twice(
        tmp_path, monkeypatch):
    rows = [_succeeded("A", _output(), usage=(100_000, 0)),
            _succeeded("B", _output(), usage=(200_000, 0))]
    provider, _ = _anthropic(FakeAnthropicBatches(["ended"], rows))
    tasks, _ = _submit(tmp_path, provider, "AB")
    append = judge._append

    def crash(path, record):
        raise OSError("disk full")

    monkeypatch.setattr(judge, "_append", crash)  # replies ledgered, judgments not written
    with pytest.raises(OSError, match="disk full"):
        collect_batch("msgbatch_01", tasks, provider, tmp_path / "j", PROMPTS, root=tmp_path,
                      spend=_guard(tmp_path))
    assert [e["cost_usd"] for e in _ledger(tmp_path)] == [pytest.approx(0.2),
                                                          pytest.approx(0.4)]
    assert read_judgments(judgments_file(tmp_path / "j", OPUS)) == []
    monkeypatch.setattr(judge, "_append", append)
    out = collect_batch("msgbatch_01", tasks, provider, tmp_path / "j", PROMPTS, root=tmp_path,
                        spend=_guard(tmp_path))
    assert out["status"] == "collected" and out["new_by_route"] == {"batch": 2}
    # one ledger line per paid reply, not two
    assert [(e["route"], e["cost_usd"]) for e in _ledger(tmp_path)] == \
        [("batch", pytest.approx(0.2)), ("batch", pytest.approx(0.4))]
    assert [r["record_id"] for r in read_judgments(judgments_file(tmp_path / "j", OPUS))] == \
        ["A", "B"]


def test_collect_refuses_when_the_judge_prompt_changed_since_submit(tmp_path):
    batches = FakeAnthropicBatches(["ended"], [_succeeded("A", _output())])
    provider, _ = _anthropic(batches)
    tasks, _ = _submit(tmp_path, provider, "A")
    changed = tmp_path / "prompts"
    shutil.copytree(PROMPTS / "judge", changed / "judge")
    (changed / "judge" / "checklist_user.txt").write_text("Changed: {date} {message} {answer} "
                                                          "{items}")
    with pytest.raises(judge.JudgeConfigError, match="prompt"):
        collect_batch("msgbatch_01", tasks, provider, tmp_path / "j", changed, root=tmp_path)


class FakeOpenAIFiles:
    def __init__(self, contents=None):
        self.contents, self.uploads = contents or {}, []

    def create(self, file, purpose):
        self.uploads.append((file, purpose))
        return SimpleNamespace(id="file-in")

    def content(self, file_id):
        return SimpleNamespace(text=self.contents[file_id])


class FakeOpenAIBatches:
    def __init__(self, status, output_file_id=None, error_file_id=None):
        self.status, self.output_file_id, self.error_file_id = status, output_file_id, \
            error_file_id
        self.created = []

    def create(self, **kwargs):
        self.created.append(kwargs)
        return SimpleNamespace(id="batch_01", status="validating")

    def retrieve(self, batch_id):
        return SimpleNamespace(id=batch_id, status=self.status,
                               output_file_id=self.output_file_id,
                               error_file_id=self.error_file_id)


def _openai(files, batches, sync=()):
    responses = FakeResponses(sync)
    client = SimpleNamespace(responses=responses, files=files, batches=batches)
    return OpenAIJudge(SOL, client=client), responses


def test_openai_batch_submit_uploads_responses_requests_as_jsonl(tmp_path):
    files, batches = FakeOpenAIFiles(), FakeOpenAIBatches("validating")
    provider, _ = _openai(files, batches)
    tasks = [_task("A"), _task("B")]
    submit_batch(tasks, provider, tmp_path / "j", PROMPTS, root=tmp_path)
    [((name, data), purpose)] = files.uploads
    assert purpose == "batch" and name.endswith(".jsonl")
    lines = [json.loads(x) for x in data.decode("utf-8").splitlines()]
    body = judge.openai_request(SOL, build_judge_input(tasks[0], PROMPTS), output_schema(ITEMS))
    assert lines[0] == {"custom_id": batch_custom_id("A"), "method": "POST",
                        "url": "/v1/responses", "body": body}
    assert [x["custom_id"] for x in lines] == [batch_custom_id("A"), batch_custom_id("B")]
    assert batches.created == [{"input_file_id": "file-in", "endpoint": "/v1/responses",
                                "completion_window": "24h"}]


def test_secondary_judge_batch_skips_the_tirzepatide_stratum(tmp_path):
    files, batches = FakeOpenAIFiles(), FakeOpenAIBatches("validating")
    provider, _ = _openai(files, batches)
    tasks = [_task("S"), _task("M", product="us-mounjaro-injection"),
             _task("Z", product="us-zepbound-injection")]
    summary = submit_batch(tasks, provider, tmp_path / "j", PROMPTS, root=tmp_path)
    [((_, data), _)] = files.uploads
    assert [json.loads(x)["custom_id"] for x in data.decode().splitlines()] == \
        [batch_custom_id("S")]
    assert summary["requests"] == 1


def test_openai_collect_reads_output_and_error_files_and_sends_the_rest_sync(tmp_path):
    ok = {"id": "batch_req_1", "custom_id": batch_custom_id("A"),
          "response": {"status_code": 200, "request_id": "req_1",
                       "body": _response(_output(), usage=(2000, 300))}, "error": None}
    server = {"id": "batch_req_2", "custom_id": batch_custom_id("B"),
              "response": {"status_code": 500, "request_id": "req_2",
                           "body": {"error": {"message": "server error"}}}, "error": None}
    expired = {"id": "batch_req_3", "custom_id": batch_custom_id("C"), "response": None,
               "error": {"code": "batch_expired", "message": "This request could not be "
                         "executed before the completion window expired."}}
    files = FakeOpenAIFiles({"file-out": json.dumps(ok) + "\n",
                             "file-err": json.dumps(server) + "\n" + json.dumps(expired) + "\n"})
    batches = FakeOpenAIBatches("completed", "file-out", "file-err")
    provider, responses = _openai(files, batches, [_response(_output(), usage=(2000, 300),
                                                             rid=f"resp_{i}")
                                                   for i in range(2)])
    tasks = [_task(s) for s in "ABC"]
    submit_batch(tasks, provider, tmp_path / "j", PROMPTS, root=tmp_path)
    collect_batch("batch_01", tasks, provider, tmp_path / "j", PROMPTS, root=tmp_path,
                  spend=_guard(tmp_path))
    recs = {r["record_id"]: r for r in read_judgments(judgments_file(tmp_path / "j", SOL))}
    assert {k: (r["route"], r["attempt"], r["status"]) for k, r in recs.items()} == {
        "A": ("batch", 1, "ok"), "B": ("sync", 2, "ok"), "C": ("sync", 1, "ok")}
    assert recs["A"]["judge_model"] == "gpt-6.1-sol"
    assert len(responses.calls) == 2
    # 2000 * 2/1e6 + 300 * 10/1e6 = 0.007 at the sync price, 0.0035 in the batch
    assert [(e["model"], e["route"], e["cost_usd"]) for e in _ledger(tmp_path)] == [
        ("gpt-6.1-sol", "batch", pytest.approx(0.0035)),
        ("gpt-6.1-sol", "sync", pytest.approx(0.007)),
        ("gpt-6.1-sol", "sync", pytest.approx(0.007))]


# ---- EXEC-04, EXEC-06, EXEC-07 at the judge command -------------------------------------------

def test_the_batch_estimate_is_half_the_sync_estimate():
    tasks = [_task(s) for s in "ABC"]
    sync = estimate_judging(tasks, OPUS, PROMPTS, "sync")
    batch = estimate_judging(tasks, OPUS, PROMPTS, "batch")
    assert sync["calls"] == batch["calls"] == 3
    assert sync["cost_usd_assumed"] > 0
    assert batch["cost_usd_assumed"] == pytest.approx(sync["cost_usd_assumed"] / 2, abs=1e-4)


def _project(tmp_path, spent=0.0):
    root = tmp_path / "proj"
    (root / "data").mkdir(parents=True)
    (root / "data" / "trajectories.jsonl").write_text(json.dumps(dataclasses.asdict(TRAJ)) + "\n")
    (root / "data" / "references.jsonl").write_text(json.dumps(REFERENCE) + "\n")
    run_dir = root / "runs" / "exploratory" / "run-1"
    run_dir.mkdir(parents=True)
    records = [_record("run-1", "L00", 1, ANSWER), _record("run-1", "L11", 1, ANSWER)]
    (run_dir / "records.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records))
    (root / "config.toml").write_text("[budget]\nstudy_cap_usd = 30.0\n")
    if spent:
        (root / "runs" / "spend_ledger.jsonl").write_text(json.dumps({"cost_usd": spent}) + "\n")
    cfg = SimpleNamespace(root=root, path=lambda name: PROMPTS)
    return cfg, run_dir


def _args(root, *extra):
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--config")
    judge.add_judge_args(p)
    return p.parse_args(["--config", str(root / "config.toml"), "--run-dir",
                         "runs/exploratory/run-1", "--trajectories", "data/trajectories.jsonl",
                         "--references", "data/references.jsonl", *extra])


def _no_provider(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("no provider may be built")

    monkeypatch.setattr(judge, "make_judge", refuse)


def test_judge_command_prints_the_plan_and_sends_nothing_without_confirm_spend(
        tmp_path, monkeypatch, capsys):
    cfg, _ = _project(tmp_path)
    _no_provider(monkeypatch)
    assert judge.cmd_judge(cfg, _args(cfg.root)) == 2
    out, err = capsys.readouterr()
    assert json.loads(out)["planned_calls"] == 2 and "--confirm-spend" in err


def test_judge_command_refuses_an_estimate_above_the_remaining_budget(
        tmp_path, monkeypatch, capsys):
    cfg, _ = _project(tmp_path, spent=29.9999)
    _no_provider(monkeypatch)
    assert judge.cmd_judge(cfg, _args(cfg.root, "--confirm-spend")) == 2
    assert "exceeds the remaining budget" in capsys.readouterr().err


def test_judge_command_with_the_fake_provider_writes_labelled_mock_judgments(tmp_path, capsys):
    cfg, run_dir = _project(tmp_path)
    assert judge.cmd_judge(cfg, _args(cfg.root, "--provider", "fake")) == 0
    recs = read_judgments(run_dir / "judgments" / "claude-opus-5-5.jsonl")
    assert len(recs) == 2 and all(r["is_mock"] for r in recs)
    assert not (cfg.root / "runs" / "spend_ledger.jsonl").exists()
    capsys.readouterr()
    # a live pass afterwards still plans both answers
    assert judge.cmd_judge(cfg, _args(cfg.root)) == 2
    assert json.loads(capsys.readouterr().out)["planned_calls"] == 2


def test_judge_command_exits_3_at_the_spend_stop(tmp_path, monkeypatch, capsys):
    cfg, _ = _project(tmp_path)
    messages = FakeMessages([_message(_output(), usage=(250_000, 0)) for _ in range(2)])
    monkeypatch.setattr(judge, "make_judge", lambda profile, fake=False: AnthropicJudge(
        profile, client=SimpleNamespace(messages=messages)))
    rc = judge.cmd_judge(cfg, _args(cfg.root, "--confirm-spend", "--max-spend-usd", "1.0"))
    assert rc == 3 and len(messages.calls) == 1
    summary = json.loads(capsys.readouterr().out.split("\n}\n", 1)[1])
    assert summary["not_attempted"] == ["run-1:test-F02-01-e2:L11:r1"]
