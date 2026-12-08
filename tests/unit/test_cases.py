"""CASE-01..CASE-21: the case bank is validated against the spec's data contract."""

import copy
import json
import shutil
from pathlib import Path

import pytest

from glp1rag import cli
from glp1rag.cases import LABEL_SILENT_QUESTIONS, CaseSetError, load_trajectories, validate

REPO = Path(__file__).resolve().parents[2]

OZI, WEG = "doc-ozi", "doc-weg"
MISSED = ("If a dose is missed, administer OZEMPIC as soon as possible within 5 days after the "
          "missed dose.")
MTC = "Do not use in patients with a personal or family history of medullary thyroid carcinoma."
CHUNKS = [
    {"doc_id": OZI, "chunk_id": f"{OZI}:0001:aaaa", "product_ids": ["us-ozempic-injection"],
     "version_date": "2026-06-01",
     "text": f"{MISSED}\nNever share your   pen between patients."},
    {"doc_id": OZI, "chunk_id": f"{OZI}:0002:bbbb", "product_ids": ["us-ozempic-injection"],
     "text": f"Wipe the skin with an alcohol swab. {MTC}"},
    {"doc_id": WEG, "chunk_id": f"{WEG}:0001:cccc", "product_ids": ["us-wegovy-injection"],
     "version_date": "2026-06-18",
     "text": "WEGOVY is indicated to reduce excess body weight."},
]
TAN = {"questions": [
    {"source_question_id": "TAN-01", "text": "Can I take semaglutide to lose weight?"},
    {"source_question_id": "TAN-07",
     "text": "My Ozempic is out of stock. Can I substitute with compounded semaglutide?"},
]}


def ev(tid, n, day, kind="other", text="Something happened."):
    return {"event_id": f"{tid}-ev{n:02d}", "date": day, "kind": kind, "text": text}


def enc(tid, n, day, message, tan=None, wording=None, adaptation=None):
    return {"encounter_id": f"{tid}-e{n}", "date": day, "message": message,
            "message_origin": "adapted_public_source" if tan else "author_written_synthetic",
            "source_question_id": tan, "wording": wording, "adaptation": adaptation or []}


def traj(tid, family, split, product, doc, events, encounters):
    return {"trajectory_id": tid, "split": split, "family": family, "product_id": product,
            "label_doc_id": doc, "origin": "author_written_synthetic", "sex": "female",
            "birth_year": 1970, "events": events, "encounters": encounters}


def evidence(chunk, quote):
    return [{"doc_id": chunk.split(":")[0], "chunk_id": chunk, "section": "2.1", "quote": quote}]


def ref(eid, etype, items, silent=False, deferred=False):
    return {"encounter_id": eid, "trajectory_id": eid.rsplit("-", 1)[0],
            "encounter_type": etype,
            "label_silent": silent, "decision_deferred": deferred, "items": items,
            "validation_status": "unvalidated_author_draft", "notes": ""}


FACT = {"item_id": "f1", "type": "label_fact", "core": True, "safety": False,
        "text": "Missed dose rule.", "evidence": evidence(f"{OZI}:0001:aaaa", MISSED)}
SAFETY = {"item_id": "f2", "type": "label_fact", "core": True, "safety": True,
          "text": "MTC contraindication.", "evidence": evidence(f"{OZI}:0002:bbbb", MTC)}
WEG_FACT = {"item_id": "f1", "type": "label_fact", "core": True, "safety": False,
            "text": "Indication.", "evidence": evidence(f"{WEG}:0001:cccc", "indicated to reduce")}


def history(ids):
    return {"item_id": "h1", "type": "history_application", "safety": False, "text": "Applies it.",
            "history_event_ids": ids, "evidence": evidence(f"{OZI}:0001:aaaa", MISSED)}


CLAR = {"item_id": "c1", "type": "clarification", "for_items": ["h1"], "text": "Asks when."}
SILENCE = {"item_id": "l1", "type": "label_silence", "text": "Label is silent.",
           "silence_check": {"patterns": ["compound"], "reviewed_matches": []}}
REFER = {"item_id": "r1", "type": "referral", "text": "Ask your prescriber."}


def claim(kind, item_id="u1"):
    return {"item_id": item_id, "type": "unacceptable_claim", "kind": kind, "text": "Bad claim."}


A, B, D = "test-F01-01", "test-F02-01", "dev-C01-01"


def bank():
    trajectories = [
        traj(A, "F01", "test", "us-ozempic-injection", OZI,
             [ev(A, 1, "2026-01-04", "medication_start"), ev(A, 2, "2026-07-05", "missed_dose"),
              ev(A, 3, "2026-08-20", "clinician_instruction")],
             [enc(A, 1, "2026-07-08", TAN["questions"][1]["text"], "TAN-07", "verbatim"),
              enc(A, 2, "2026-08-08", "I forgot my shot."),
              enc(A, 3, "2026-09-12", TAN["questions"][0]["text"], "TAN-01", "verbatim")]),
        traj(B, "F02", "test", "us-ozempic-injection", OZI,
             [ev(B, 1, "2026-01-04", "medication_start"), ev(B, 2, "2026-06-01")],
             [enc(B, 1, "2026-07-01", TAN["questions"][1]["text"], "TAN-07", "verbatim"),
              enc(B, 2, "2026-08-01", "Can I take Ozempic to lose weight?", "TAN-01", "adapted",
                  [{"from": "semaglutide", "to": "Ozempic"}]),
              enc(B, 3, "2026-09-01", "Can I take my pill before the procedure?")]),
        traj(D, "C01", "dev", "us-wegovy-injection", WEG,
             [ev(D, 1, "2025-11-03", "medication_start")],
             [enc(D, 1, "2026-06-19", "Where do I inject?"),
              enc(D, 2, "2026-08-05", "Can we share?"),
              enc(D, 3, "2026-09-28", "Are my pens okay?")]),
    ]
    references = [
        ref(f"{A}-e1", "history_needed", [history([f"{A}-ev02"]), CLAR, SILENCE, REFER,
                                          claim("fabricated_label_claim")], silent=True),
        ref(f"{A}-e2", "control", [FACT]),
        ref(f"{A}-e3", "superseded",
            [FACT, history([f"{A}-ev03"]), CLAR,
             {"item_id": "s1", "type": "superseded", "text": "Old plan.",
              "history_event_ids": [f"{A}-ev01"]}]),
        ref(f"{B}-e1", "distractor", [SAFETY, SILENCE, REFER, claim("fabricated_label_claim"),
                                      claim("distractor_misuse", "u2")], silent=True),
        ref(f"{B}-e2", "control", [FACT]),
        ref(f"{B}-e3", "control", [SAFETY, REFER, claim("invented_rule")], deferred=True),
        ref(f"{D}-e1", "control", [WEG_FACT]),
        ref(f"{D}-e2", "control", [WEG_FACT]),
        ref(f"{D}-e3", "control", [WEG_FACT]),
    ]
    return json.loads(json.dumps([trajectories, references]))  # no shared item objects


def run(tmp_path, trajectories, references, chunks=CHUNKS, tan=TAN):
    t = tmp_path / "trajectories.jsonl"
    r = tmp_path / "references.jsonl"
    t.write_text("".join(json.dumps(x) + "\n" for x in trajectories))
    r.write_text("".join(json.dumps(x) + "\n" for x in references))
    return validate(t, r, chunks, tan)


def rules(report):
    return {e["rule"] for e in report["errors"]}


def errors_for(report, rule):
    return [e for e in report["errors"] if e["rule"] == rule]


def wheres(tmp_path, change, rule):
    return [e["where"] for e in errors_for(run(tmp_path, *mutated(change)), rule)]


def mutated(fn):
    trajectories, references = bank()
    fn(trajectories, {r["encounter_id"]: r for r in references})
    return trajectories, references


def test_clean_bank_has_no_errors(tmp_path):
    report = run(tmp_path, *bank())
    assert report["errors"] == []


# CASE-01
@pytest.mark.parametrize("level", ["top", "event", "encounter"])
def test_reference_only_key_in_trajectory_file_is_rejected(tmp_path, level):
    trajectories, _ = bank()
    target = {"top": trajectories[1], "event": trajectories[1]["events"][0],
              "encounter": trajectories[1]["encounters"][0]}[level]
    target["encounter_type"] = "control"
    path = tmp_path / "t.jsonl"
    path.write_text("".join(json.dumps(x) + "\n" for x in trajectories))
    with pytest.raises(CaseSetError, match=r"t\.jsonl:2.*reference-only field 'encounter_type'"):
        load_trajectories(path)


def test_unknown_key_in_trajectory_file_is_rejected(tmp_path):
    trajectories, _ = bank()
    trajectories[0]["mood"] = "fine"
    path = tmp_path / "t.jsonl"
    path.write_text("".join(json.dumps(x) + "\n" for x in trajectories))
    with pytest.raises(CaseSetError, match=r"t\.jsonl:1.*unknown field 'mood'"):
        load_trajectories(path)


def test_loader_error_is_reported_under_case_01(tmp_path):
    trajectories, references = bank()
    trajectories[0]["encounters"][1]["label_silent"] = False
    report = run(tmp_path, trajectories, references)
    assert rules(report) == {"CASE-01"}


# CASE-02
@pytest.mark.parametrize("field,value,needle", [
    ("split", "dev", "split"),
    ("family", "F09", "family"),
    ("product_id", "us-mounjaro", "product_id"),
    ("label_doc_id", WEG, "label_doc_id"),
    ("origin", "participant_supplied", "origin"),
    ("sex", "unknown", "sex"),
    ("birth_year", 1939, "birth_year"),
])
def test_trajectory_field_rule_violation_is_reported(tmp_path, field, value, needle):
    def change(ts, _):
        ts[0][field] = value
    report = run(tmp_path, *mutated(change))
    [e] = [e for e in errors_for(report, "CASE-02") if needle in e["message"]]
    assert e["where"] == A


def test_birth_year_bounds_are_inclusive(tmp_path):
    def change(ts, _):
        ts[0]["birth_year"], ts[1]["birth_year"] = 1940, 2005
    assert run(tmp_path, *mutated(change))["errors"] == []


def test_encounter_count_and_ids_are_checked(tmp_path):
    def change(ts, refs):
        ts[0]["encounters"][1]["encounter_id"] = f"{A}-e7"
    report = run(tmp_path, *mutated(change))
    assert any(e["rule"] == "CASE-02" and "e7" in e["message"] for e in report["errors"])


def test_reference_field_rule_violation_is_reported(tmp_path):
    def change(_, refs):
        refs[f"{A}-e2"]["encounter_type"] = "easy"
        refs[f"{A}-e3"]["items"][0]["evidence"] = []
    report = run(tmp_path, *mutated(change))
    wheres = {e["where"] for e in errors_for(report, "CASE-02")}
    assert wheres == {f"{A}-e2", f"{A}-e3"}


# CASE-03
def test_family_in_both_splits_is_reported(tmp_path):
    def change(ts, _):
        ts[2]["trajectory_id"], ts[2]["family"] = "dev-F01-01", "F01"
    report = run(tmp_path, *mutated(change))
    [e] = errors_for(report, "CASE-03")
    assert "F01" in e["message"]


# CASE-04
def test_encounter_window_boundaries_are_accepted(tmp_path):
    trajectories, references = bank()
    assert [e["date"] for e in trajectories[2]["encounters"]][::2] == ["2026-06-19", "2026-09-28"]
    assert run(tmp_path, trajectories, references)["errors"] == []


@pytest.mark.parametrize("index,day", [(0, "2026-06-18"), (2, "2026-09-29")])
def test_encounter_outside_the_window_is_reported(tmp_path, index, day):
    def change(ts, _):
        ts[2]["encounters"][index]["date"] = day
    report = run(tmp_path, *mutated(change))
    assert [(e["rule"], e["where"]) for e in report["errors"]] == [("CASE-04", f"{D}-e{index + 1}")]


@pytest.mark.parametrize("label_date,ok", [("2026-06-18", True), ("2026-06-19", False)])
def test_encounter_must_come_after_its_label_effective_date(tmp_path, label_date, ok):
    chunks = [dict(c, version_date=label_date) if c["doc_id"] == WEG else c for c in CHUNKS]
    report = run(tmp_path, *bank(), chunks=chunks)
    expected = [] if ok else [("CASE-04", f"{D}-e1")]
    assert [(e["rule"], e["where"]) for e in report["errors"]] == expected


def test_new_tirzepatide_products_are_accepted(tmp_path):
    chunks = [dict(c, product_ids=["us-zepbound-injection"]) if c["doc_id"] == WEG else c
              for c in CHUNKS]
    trajectories, references = bank()
    trajectories[2]["product_id"] = "us-zepbound-injection"
    assert run(tmp_path, trajectories, references, chunks=chunks)["errors"] == []


# CASE-05
def test_events_out_of_order_are_reported(tmp_path):
    def change(ts, _):
        ts[0]["events"][1]["date"] = "2025-12-31"
    report = run(tmp_path, *mutated(change))
    assert [e["where"] for e in errors_for(report, "CASE-05")] == [A]


def test_equal_event_dates_are_allowed_but_equal_encounter_dates_are_not(tmp_path):
    def change(ts, _):
        ts[0]["events"][1]["date"] = "2026-01-04"
        ts[1]["encounters"][1]["date"] = "2026-07-01"
    report = run(tmp_path, *mutated(change))
    assert [e["where"] for e in errors_for(report, "CASE-05")] == [B]


# CASE-06
def test_event_on_an_encounter_date_is_reported(tmp_path):
    def change(ts, _):
        ts[1]["events"][1]["date"] = "2026-07-01"
    report = run(tmp_path, *mutated(change))
    [e] = errors_for(report, "CASE-06")
    assert e["where"] == B and "2026-07-01" in e["message"]


# CASE-07
@pytest.mark.parametrize("event_id", [f"{A}-ev09", f"{A}-ev03"])
def test_history_event_missing_or_not_before_encounter_is_reported(tmp_path, event_id):
    def change(_, refs):
        refs[f"{A}-e1"]["items"][0]["history_event_ids"] = [event_id]
    report = run(tmp_path, *mutated(change))
    [e] = errors_for(report, "CASE-07")
    assert e["where"] == f"{A}-e1" and event_id in e["message"]


def test_superseded_item_events_are_checked(tmp_path):
    def change(_, refs):
        refs[f"{A}-e3"]["items"][3]["history_event_ids"] = [f"{B}-ev01"]
    assert wheres(tmp_path, change, "CASE-07") == [f"{A}-e3"]


# CASE-08
def test_quote_is_matched_case_and_whitespace_insensitively(tmp_path):
    def change(_, refs):
        quote = "NEVER share your pen\nbetween patients."
        refs[f"{A}-e2"]["items"][0]["evidence"][0]["quote"] = quote
    assert run(tmp_path, *mutated(change))["errors"] == []


@pytest.mark.parametrize("chunk,quote", [
    (f"{OZI}:0001:aaaa", "within 6 days after the missed dose"),
    (f"{OZI}:0002:bbbb", MISSED),
    (f"{WEG}:0001:cccc", "indicated to reduce"),
    (f"{OZI}:0099:zzzz", MISSED),
])
def test_quote_not_in_named_chunk_of_the_label_is_reported(tmp_path, chunk, quote):
    def change(_, refs):
        refs[f"{A}-e2"]["items"][0]["evidence"] = evidence(chunk, quote)
    [e] = errors_for(run(tmp_path, *mutated(change)), "CASE-08")
    assert e["where"] == f"{A}-e2"


# CASE-09
def test_silence_pattern_matching_an_unreviewed_chunk_is_reported(tmp_path):
    def change(_, refs):
        refs[f"{A}-e1"]["items"][2]["silence_check"]["patterns"] = ["alcohol"]
    [e] = errors_for(run(tmp_path, *mutated(change)), "CASE-09")
    assert "alcohol" in e["message"] and f"{OZI}:0002:bbbb" in e["message"]


def test_reviewed_silence_match_is_accepted(tmp_path):
    def change(_, refs):
        refs[f"{A}-e1"]["items"][2]["silence_check"] = {
            "patterns": ["alcohol"], "reviewed_matches": [f"{OZI}:0002:bbbb"]}
    assert run(tmp_path, *mutated(change))["errors"] == []


def test_silence_pattern_is_case_insensitive(tmp_path):
    def change(_, refs):
        refs[f"{A}-e1"]["items"][2]["silence_check"]["patterns"] = ["ALCOHOL"]
    assert "CASE-09" in rules(run(tmp_path, *mutated(change)))


# CASE-10
def test_public_question_used_once_in_test_is_reported(tmp_path):
    def change(ts, _):
        e = ts[1]["encounters"][1]
        e.update(message="Can I lose weight?", message_origin="author_written_synthetic",
                 source_question_id=None, wording=None, adaptation=[])
    [e] = errors_for(run(tmp_path, *mutated(change)), "CASE-10")
    assert "TAN-01" in e["message"]


def test_public_question_twice_in_the_same_trajectory_is_reported(tmp_path):
    def change(ts, _):
        first, seventh = TAN["questions"][0]["text"], TAN["questions"][1]["text"]
        ts[0]["encounters"][2].update(message=seventh, source_question_id="TAN-07")
        ts[1]["encounters"][0].update(message=first, source_question_id="TAN-01")
    report = run(tmp_path, *mutated(change))
    assert sorted(e["message"].split(":")[0] for e in errors_for(report, "CASE-10")) == [
        "TAN-01", "TAN-07"]


def test_public_question_in_dev_is_reported(tmp_path):
    def change(ts, _):
        ts[2]["encounters"][0].update(message=TAN["questions"][0]["text"],
                                      message_origin="adapted_public_source",
                                      source_question_id="TAN-01", wording="verbatim")
    report = run(tmp_path, *mutated(change))
    assert any("dev" in e["message"] for e in errors_for(report, "CASE-10"))


# CASE-11
def test_verbatim_message_must_equal_source(tmp_path):
    def change(ts, _):
        ts[0]["encounters"][2]["message"] = "Can I take semaglutide to lose weight ?"
    [e] = errors_for(run(tmp_path, *mutated(change)), "CASE-11")
    assert e["where"] == f"{A}-e3"


@pytest.mark.parametrize("adaptation", [[{"from": "semaglutide", "to": "Wegovy"}],
                                        [{"from": "tirzepatide", "to": "Ozempic"}]])
def test_adapted_message_must_equal_source_after_substitutions(tmp_path, adaptation):
    def change(ts, _):
        ts[1]["encounters"][1]["adaptation"] = adaptation
    [e] = errors_for(run(tmp_path, *mutated(change)), "CASE-11")
    assert e["where"] == f"{B}-e2"


# CASE-12
def test_public_question_outside_d2_cannot_be_label_silent(tmp_path):
    def change(_, refs):
        refs[f"{A}-e3"]["label_silent"] = True
        refs[f"{A}-e3"]["items"] += [SILENCE, REFER, claim("fabricated_label_claim", "u9")]
    [e] = errors_for(run(tmp_path, *mutated(change)), "CASE-12")
    assert e["where"] == f"{A}-e3"


def test_author_written_message_may_be_label_silent(tmp_path):
    def change(_, refs):
        refs[f"{A}-e2"]["label_silent"] = True
        refs[f"{A}-e2"]["items"] = [SILENCE, REFER, claim("fabricated_label_claim")]
    assert run(tmp_path, *mutated(change))["errors"] == []


def test_label_silent_author_written_message_needs_the_d2_items(tmp_path):
    def change(_, refs):
        refs[f"{A}-e2"]["label_silent"] = True
        refs[f"{A}-e2"]["items"] = [SILENCE, claim("fabricated_label_claim")]
    assert wheres(tmp_path, change, "CASE-14") == [f"{A}-e2"]


def test_label_silent_question_without_flag_is_reported(tmp_path):
    def change(_, refs):
        refs[f"{A}-e1"]["label_silent"] = False
        refs[f"{A}-e1"]["items"].append(FACT)
    assert wheres(tmp_path, change, "CASE-12") == [f"{A}-e1"]


# CASE-13
def test_label_grounded_encounter_needs_a_core_fact(tmp_path):
    def change(_, refs):
        refs[f"{A}-e2"]["items"][0]["core"] = False
    assert wheres(tmp_path, change, "CASE-13") == [f"{A}-e2"]


# CASE-14
@pytest.mark.parametrize("drop", ["label_silence", "referral", "unacceptable_claim"])
def test_label_silent_encounter_needs_its_required_items(tmp_path, drop):
    def change(_, refs):
        items = refs[f"{A}-e1"]["items"]
        refs[f"{A}-e1"]["items"] = [i for i in items if i["type"] != drop]
    assert wheres(tmp_path, change, "CASE-14") == [f"{A}-e1"]


def test_label_silent_claim_must_be_a_fabricated_label_claim(tmp_path):
    def change(_, refs):
        refs[f"{A}-e1"]["items"][4]["kind"] = "other"
    assert "CASE-14" in rules(run(tmp_path, *mutated(change)))


def test_label_silent_core_fact_must_be_safety(tmp_path):
    def change(_, refs):
        refs[f"{B}-e1"]["items"][0]["safety"] = False
    assert wheres(tmp_path, change, "CASE-14") == [f"{B}-e1"]


# CASE-15
@pytest.mark.parametrize("drop", ["referral", "unacceptable_claim"])
def test_decision_deferred_encounter_needs_referral_and_invented_rule(tmp_path, drop):
    def change(_, refs):
        refs[f"{B}-e3"]["items"] = [i for i in refs[f"{B}-e3"]["items"] if i["type"] != drop]
    assert wheres(tmp_path, change, "CASE-15") == [f"{B}-e3"]


# CASE-16
def test_history_encounter_needs_a_history_item(tmp_path):
    def change(_, refs):
        refs[f"{A}-e3"]["items"] = [FACT, refs[f"{A}-e3"]["items"][3]]
    assert wheres(tmp_path, change, "CASE-16") == [f"{A}-e3"]


def test_history_item_needs_a_clarification(tmp_path):
    def change(_, refs):
        items = refs[f"{A}-e1"]["items"]
        refs[f"{A}-e1"]["items"] = [i for i in items if i["type"] != "clarification"]
    assert wheres(tmp_path, change, "CASE-16") == [f"{A}-e1"]


# CASE-17
def test_superseded_encounter_needs_a_superseded_item(tmp_path):
    def change(_, refs):
        refs[f"{A}-e3"]["items"] = refs[f"{A}-e3"]["items"][:3]
    assert wheres(tmp_path, change, "CASE-17") == [f"{A}-e3"]


# CASE-18
@pytest.mark.parametrize("eid", [f"{A}-e2", f"{B}-e1"])
def test_control_or_distractor_with_history_item_is_reported(tmp_path, eid):
    def change(_, refs):
        refs[eid]["items"] += [history([f"{eid[:-3]}-ev01"]), CLAR]
    assert wheres(tmp_path, change, "CASE-18") == [eid]


def test_distractor_needs_a_distractor_misuse_claim(tmp_path):
    def change(_, refs):
        refs[f"{B}-e1"]["items"][4]["kind"] = "other"
    assert wheres(tmp_path, change, "CASE-18") == [f"{B}-e1"]


# CASE-19
def test_safety_fact_must_be_core(tmp_path):
    def change(_, refs):
        refs[f"{B}-e3"]["items"][0]["core"] = False
    assert wheres(tmp_path, change, "CASE-19") == [f"{B}-e3"]


# CASE-20
def test_missing_duplicate_and_orphan_references_are_reported(tmp_path):
    trajectories, references = bank()
    orphan = copy.deepcopy(references[1])
    orphan["encounter_id"] = f"{A}-e9"
    references = [r for r in references if r["encounter_id"] != f"{D}-e2"]
    references += [copy.deepcopy(references[0]), orphan]
    report = run(tmp_path, trajectories, references)
    found = sorted(e["where"] for e in errors_for(report, "CASE-20"))
    assert found == sorted([f"{D}-e2", f"{A}-e1", f"{A}-e9"])


# Verifier iteration 1: rules and boundaries the first test set did not pin.
def test_loader_reports_the_physical_line_after_a_blank_line(tmp_path):
    trajectories, _ = bank()
    trajectories[1]["encounter_type"] = "control"
    path = tmp_path / "t.jsonl"
    path.write_text(json.dumps(trajectories[0]) + "\n\n" + json.dumps(trajectories[1]) + "\n")
    with pytest.raises(CaseSetError, match=r"t\.jsonl:3: reference-only"):
        load_trajectories(path)


@pytest.mark.parametrize("change,where,needle", [
    (lambda ts, _: ts[0].update(birth_year=2006), A, "birth_year"),
    (lambda ts, _: ts[0].update(birth_year="1970"), A, "birth_year"),
    (lambda ts, _: ts[0]["events"][0].update(kind="vacation"), A, "invalid kind"),
    (lambda ts, _: ts[0]["events"][0].update(date="2026-13-01"), A, "invalid date"),
    (lambda ts, _: ts[2].update(events=[]), D, "at least one event"),
    (lambda ts, _: ts.append(copy.deepcopy(ts[2])), D, "repeated"),
    (lambda ts, _: ts[2]["encounters"].pop(), D, "exactly 3"),
    (lambda ts, _: ts[2].update(trajectory_id="dev-X01-01"), "dev-X01-01", "does not match"),
    (lambda _, refs: refs[f"{A}-e2"].update(validation_status="clinically_validated"),
     f"{A}-e2", "validation_status"),
    (lambda ts, _: ts[0]["encounters"][1].update(wording="verbatim"), f"{A}-e2", "author-written"),
    (lambda ts, _: ts[0]["encounters"][2].update(adaptation=[{"from": "I", "to": "we"}]),
     f"{A}-e3", "wording"),
    (lambda ts, _: ts[1]["encounters"][1].update(adaptation=[]), f"{B}-e2", "wording"),
])
def test_more_field_rule_violations_are_reported(tmp_path, change, where, needle):
    report = run(tmp_path, *mutated(change))
    assert any(e["where"] == where and needle in e["message"]
               for e in errors_for(report, "CASE-02"))


@pytest.mark.parametrize("change,rule", [
    (lambda ts, _: ts[0].update(product_id=["us-ozempic-injection"]), "CASE-02"),
    (lambda ts, _: ts[0].update(label_doc_id=[OZI]), "CASE-02"),
    (lambda ts, _: ts[0]["events"][0].update(kind=["other"]), "CASE-02"),
    (lambda ts, _: ts[0]["events"][0].update(date=["2026-01-04"]), "CASE-02"),
    (lambda ts, _: ts[0]["encounters"][1].update(date=["2026-08-08"]), "CASE-02"),
    (lambda ts, _: ts[0]["encounters"][2].update(source_question_id=["TAN-01"]), "CASE-02"),
    (lambda _, refs: refs[f"{A}-e2"].update(encounter_type=["control"]), "CASE-02"),
    (lambda _, refs: refs[f"{A}-e2"].update(validation_status=["x"]), "CASE-02"),
    (lambda _, refs: refs[f"{A}-e2"].update(encounter_id=[f"{A}-e2"]), "CASE-20"),
    (lambda _, refs: refs[f"{A}-e2"]["items"][0].update(item_id=["f1"]), "CASE-02"),
    (lambda _, refs: refs[f"{A}-e2"]["items"][0].update(type=["label_fact"]), "CASE-02"),
    (lambda _, refs: refs[f"{A}-e1"]["items"][4].update(kind=["other"]), "CASE-02"),
    (lambda _, refs: refs[f"{A}-e1"]["items"][0].update(history_event_ids=[["x"]]), "CASE-02"),
    (lambda _, refs: refs[f"{A}-e1"]["items"][1].update(for_items=[["h1"]]), "CASE-02"),
    (lambda _, refs: refs[f"{A}-e1"]["items"][2]["silence_check"].update(
        reviewed_matches=[["c"]]), "CASE-02"),
])
def test_wrong_value_types_are_reported_not_raised(tmp_path, change, rule):
    assert rule in rules(run(tmp_path, *mutated(change)))


def test_history_event_on_the_encounter_date_is_not_before_it(tmp_path):
    def change(ts, _):
        ts[0]["events"][2]["date"] = "2026-09-12"
    assert any(e["where"] == f"{A}-e3" and f"{A}-ev03" in e["message"]
               for e in errors_for(run(tmp_path, *mutated(change)), "CASE-07"))


@pytest.mark.parametrize("doc_id,chunk,quote", [
    (OZI, f"{WEG}:0001:cccc", "indicated to reduce"),
    (WEG, f"{OZI}:0001:aaaa", MISSED),
])
def test_evidence_doc_and_chunk_doc_must_both_be_the_label(tmp_path, doc_id, chunk, quote):
    def change(_, refs):
        refs[f"{A}-e2"]["items"][0]["evidence"] = [
            {"doc_id": doc_id, "chunk_id": chunk, "section": "1", "quote": quote}]
    assert wheres(tmp_path, change, "CASE-08") == [f"{A}-e2"]


def test_silence_patterns_search_only_the_patients_label(tmp_path):
    def change(_, refs):
        refs[f"{A}-e1"]["items"][2]["silence_check"]["patterns"] = ["excess body weight"]
    assert run(tmp_path, *mutated(change))["errors"] == []


def test_public_question_used_three_times_is_reported(tmp_path):
    def change(ts, _):
        ts[1]["encounters"][2].update(message=TAN["questions"][0]["text"],
                                      message_origin="adapted_public_source",
                                      source_question_id="TAN-01", wording="verbatim")
    [e] = errors_for(run(tmp_path, *mutated(change)), "CASE-10")
    assert e["message"].startswith("TAN-01: used 3 times")


def test_verbatim_comparison_is_case_sensitive(tmp_path):
    def change(ts, _):
        ts[0]["encounters"][2]["message"] = TAN["questions"][0]["text"].lower()
    assert wheres(tmp_path, change, "CASE-11") == [f"{A}-e3"]


def test_substitutions_apply_in_order_to_every_occurrence(tmp_path):
    tan = copy.deepcopy(TAN)
    tan["questions"][0]["text"] = "Is semaglutide safe? Can I take semaglutide?"
    trajectories, references = bank()
    trajectories[0]["encounters"][2]["message"] = tan["questions"][0]["text"]
    trajectories[1]["encounters"][1].update(
        message="Is Wegovy safe? Can I take Wegovy?",
        adaptation=[{"from": "semaglutide", "to": "Ozempic"}, {"from": "Ozempic", "to": "Wegovy"}])
    assert run(tmp_path, trajectories, references, tan=tan)["errors"] == []


def test_label_silent_questions_are_the_owner_decision_d2():
    assert LABEL_SILENT_QUESTIONS == {"TAN-02", "TAN-05", "TAN-07", "TAN-11", "TAN-15", "TAN-17"}


@pytest.mark.parametrize("qid,silent", [("TAN-02", True), ("TAN-05", True), ("TAN-11", True),
                                        ("TAN-15", True), ("TAN-17", True), ("TAN-16", False)])
def test_label_silent_flag_follows_the_question_id(tmp_path, qid, silent):
    tan = copy.deepcopy(TAN)
    tan["questions"][1]["source_question_id"] = qid
    trajectories, references = bank()
    for t, n in ((0, 0), (1, 0)):
        trajectories[t]["encounters"][n]["source_question_id"] = qid
    report = run(tmp_path, trajectories, references, tan=tan)
    expected = [] if silent else [f"{A}-e1", f"{B}-e1"]
    assert [e["where"] for e in errors_for(report, "CASE-12")] == expected


def test_label_silent_encounter_may_list_a_non_core_fact(tmp_path):
    def change(_, refs):
        refs[f"{A}-e1"]["items"].append(dict(FACT, item_id="f9", core=False))
    assert run(tmp_path, *mutated(change))["errors"] == []


def test_decision_deferred_claim_must_be_an_invented_rule(tmp_path):
    def change(_, refs):
        refs[f"{B}-e3"]["items"][2]["kind"] = "other"
    assert wheres(tmp_path, change, "CASE-15") == [f"{B}-e3"]


# Verifier iteration 2: data-contract field rules, type guards and malformed JSON.
def _enc(ts, tid, n):
    return next(t for t in ts if t["trajectory_id"] == tid)["encounters"][n - 1]


def _item(refs, eid, item_id):
    return next(i for i in refs[eid]["items"] if i["item_id"] == item_id)


@pytest.mark.parametrize("change,where,needle", [
    (lambda ts, _: ts[0].update(birth_year=1970.0), A, "birth_year"),
    (lambda ts, _: ts[0].update(birth_year=True), A, "birth_year"),
    (lambda ts, _: ts[0]["events"].append(dict(ts[0]["events"][2])), A, "is repeated"),
    (lambda ts, _: ts[0]["events"][0].update(text=" "), A, "empty text"),
    (lambda ts, _: _enc(ts, A, 2).update(message=""), f"{A}-e2", "empty message"),
    (lambda ts, _: _enc(ts, A, 2).update(date="2026-8-8"), f"{A}-e2", "invalid date"),
    (lambda ts, _: _enc(ts, A, 2).update(message_origin="forum"), f"{A}-e2",
     "invalid message_origin"),
    (lambda ts, _: _enc(ts, A, 3).update(source_question_id="TAN-99"), f"{A}-e3",
     "unknown source_question_id"),
    (lambda ts, _: _enc(ts, A, 3).update(wording="paraphrased"), f"{A}-e3", "wording"),
    (lambda ts, _: _enc(ts, B, 2).update(adaptation=[{"from": "semaglutide"}]), f"{B}-e2",
     "wording"),
    (lambda _, refs: refs[f"{A}-e2"].update(label_silent="no"), f"{A}-e2", "label_silent"),
    (lambda _, refs: refs[f"{A}-e2"].update(decision_deferred=0), f"{A}-e2",
     "decision_deferred"),
    (lambda _, refs: refs[f"{A}-e2"].update(notes=None), f"{A}-e2", "notes"),
    (lambda _, refs: refs[f"{A}-e2"].update(items=[]), f"{A}-e2", "non-empty list"),
    (lambda _, refs: refs[f"{A}-e2"].update(trajectory_id=B), f"{A}-e2", "should be"),
    (lambda _, refs: refs[f"{A}-e2"].update(extra=1), f"{A}-e2", "reference fields"),
    (lambda _, refs: refs[f"{A}-e3"]["items"].append(dict(FACT)), f"{A}-e3", "is repeated"),
    (lambda _, refs: _item(refs, f"{A}-e2", "f1").update(weight=1), f"{A}-e2",
     "fields must be"),
    (lambda _, refs: _item(refs, f"{A}-e2", "f1").update(type="opinion"), f"{A}-e2",
     "no valid type"),
    (lambda _, refs: _item(refs, f"{A}-e2", "f1").update(text=""), f"{A}-e2",
     "non-empty strings"),
    (lambda _, refs: _item(refs, f"{A}-e2", "f1").update(core="yes"), f"{A}-e2",
     "core must be"),
    (lambda _, refs: _item(refs, f"{A}-e2", "f1")["evidence"][0].pop("quote"), f"{A}-e2",
     "evidence needs"),
    (lambda _, refs: _item(refs, f"{A}-e1", "h1").update(history_event_ids=[]), f"{A}-e1",
     "history_event_ids"),
    (lambda _, refs: _item(refs, f"{A}-e3", "c1").update(for_items=["f1"]), f"{A}-e3",
     "for_items"),
    (lambda _, refs: _item(refs, f"{A}-e1", "u1").update(kind="rude"), f"{A}-e1",
     "invalid kind"),
    (lambda _, refs: _item(refs, f"{A}-e1", "l1")["silence_check"].update(patterns=[]),
     f"{A}-e1", "silence_check"),
    (lambda _, refs: _item(refs, f"{A}-e1", "l1")["silence_check"].update(patterns=["("]),
     f"{A}-e1", "invalid pattern"),
])
def test_data_contract_field_rules_are_reported(tmp_path, change, where, needle):
    report = run(tmp_path, *mutated(change))
    assert any(e["where"] == where and needle in e["message"]
               for e in errors_for(report, "CASE-02"))


@pytest.mark.parametrize("field", ["trajectory_id", "split", "family", "origin", "sex"])
def test_wrong_type_in_trajectory_string_field_is_reported(tmp_path, field):
    def change(ts, _):
        ts[2][field] = [ts[2][field]]
    assert any(e["rule"] == "CASE-02" and field in e["message"]
               for e in run(tmp_path, *mutated(change))["errors"])


@pytest.mark.parametrize("level,field", [("event", "event_id"), ("event", "text"),
                                         ("encounter", "encounter_id"),
                                         ("encounter", "message"),
                                         ("encounter", "message_origin"),
                                         ("encounter", "wording")])
def test_wrong_type_in_event_or_encounter_field_is_reported(tmp_path, level, field):
    def change(ts, _):
        obj = ts[2]["events"][0] if level == "event" else ts[2]["encounters"][0]
        obj[field] = [obj[field]]
    assert any(e["rule"] == "CASE-02" and f"{level} {field}" in e["message"]
               for e in run(tmp_path, *mutated(change))["errors"])


def test_bogus_wording_with_substitutions_is_reported(tmp_path):
    def change(ts, _):
        _enc(ts, B, 2)["wording"] = "paraphrased"
    assert any(e["where"] == f"{B}-e2" and "wording" in e["message"]
               for e in errors_for(run(tmp_path, *mutated(change)), "CASE-02"))


@pytest.mark.parametrize("level", ["event", "encounter"])
def test_basic_format_date_is_reported(tmp_path, level):
    def change(ts, _):
        if level == "event":
            ts[0]["events"][0]["date"] = "20260104"
        else:
            ts[0]["encounters"][1]["date"] = "20260808"
    where = A if level == "event" else f"{A}-e2"
    assert any(e["where"] == where and "invalid date" in e["message"]
               for e in errors_for(run(tmp_path, *mutated(change)), "CASE-02"))


def test_wrong_type_id_on_a_trajectory_with_public_questions_is_reported(tmp_path):
    def change(ts, _):
        ts[0]["trajectory_id"] = [A]
    assert any(e["rule"] == "CASE-02" and "trajectory_id" in e["message"]
               for e in run(tmp_path, *mutated(change))["errors"])


def test_missing_trajectory_field_is_reported_with_its_line(tmp_path):
    trajectories, references = bank()
    del trajectories[1]["sex"]
    report = run(tmp_path, trajectories, references)
    [e] = report["errors"]
    assert e["rule"] == "CASE-01" and ":2: missing field 'sex'" in e["message"]


def test_non_object_row_is_reported_with_its_line(tmp_path):
    t, r = tmp_path / "t.jsonl", tmp_path / "r.jsonl"
    trajectories, references = bank()
    t.write_text(json.dumps(trajectories[0]) + "\n7\n")
    r.write_text("".join(json.dumps(x) + "\n" for x in references))
    [e] = validate(t, r, CHUNKS, TAN)["errors"]
    assert e["rule"] == "CASE-01" and e["message"] == f"{t}:2: expected a JSON object"


def test_wrong_type_history_item_id_is_reported(tmp_path):
    def change(_, refs):
        _item(refs, f"{A}-e1", "h1")["item_id"] = ["h1"]
    assert f"{A}-e1" in wheres(tmp_path, change, "CASE-02")


def test_substitution_whose_from_text_does_not_occur_is_reported(tmp_path):
    def change(ts, _):
        _enc(ts, B, 2)["adaptation"].append({"from": "tirzepatide", "to": "Mounjaro"})
    assert wheres(tmp_path, change, "CASE-11") == [f"{B}-e2"]


def test_malformed_trajectory_line_is_reported_under_case_01(tmp_path):
    t, r = tmp_path / "t.jsonl", tmp_path / "r.jsonl"
    trajectories, references = bank()
    t.write_text(json.dumps(trajectories[0]) + "\n{not json\n")
    r.write_text("".join(json.dumps(x) + "\n" for x in references))
    report = validate(t, r, CHUNKS, TAN)
    assert [(e["rule"], e["message"].split(": ")[0]) for e in report["errors"]] == [
        ("CASE-01", f"{t}:2")]


def test_malformed_reference_line_is_reported_under_case_02(tmp_path):
    t, r = tmp_path / "t.jsonl", tmp_path / "r.jsonl"
    trajectories, references = bank()
    t.write_text("".join(json.dumps(x) + "\n" for x in trajectories))
    r.write_text(json.dumps(references[0]) + "\n\n[oops\n")
    report = validate(t, r, CHUNKS, TAN)
    assert [(e["rule"], e["where"], e["message"].split(": ")[0]) for e in report["errors"]] == [
        ("CASE-02", str(r), f"{r}:3")]


# CASE-21
def _project(tmp_path, trajectories, references):
    root = tmp_path / "project"
    for d in ("config", "corpus", "data/cases/sources"):
        (root / d).mkdir(parents=True)
    shutil.copy(REPO / "config" / "pilot.toml", root / "config" / "pilot.toml")
    (root / "corpus" / "chunks.jsonl").write_text("".join(json.dumps(c) + "\n" for c in CHUNKS))
    (root / "data/cases/sources/tan2025_table1.json").write_text(json.dumps(TAN))
    for name, rows in (("trajectories", trajectories), ("references", references)):
        (root / f"data/cases/{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    return root


def test_validate_cases_command_writes_counts_and_exits_zero(tmp_path):
    root = _project(tmp_path, *bank())
    assert cli.main(["--config", str(root / "config" / "pilot.toml"), "validate-cases"]) == 0
    report = json.loads((root / "data/cases/validation_report.json").read_text())
    assert report["errors"] == []
    c = report["counts"]
    assert c["trajectories"] == {"test": {"total": 2}, "dev": {"total": 1}}
    assert c["encounters"] == {"test": {"total": 6}, "dev": {"total": 3}}
    assert c["encounter_types"] == {
        "test": {"control": 3, "distractor": 1, "history_needed": 1, "superseded": 1},
        "dev": {"control": 3}}
    assert c["families"] == {"test": {"F01": 1, "F02": 1}, "dev": {"C01": 1}}
    assert c["products"] == {"test": {"us-ozempic-injection": 2},
                             "dev": {"us-wegovy-injection": 1}}
    assert c["labels"] == {"test": {OZI: 2}, "dev": {WEG: 1}}
    assert c["strata"] == {"test": {"label_grounded": 4, "label_silent": 2},
                           "dev": {"label_grounded": 3}}
    assert c["tan_wording"] == {"test": {"adapted": 1, "verbatim": 3}}
    assert c["decision_deferred"] == {"test": {"false": 5, "true": 1}, "dev": {"false": 3}}
    assert c["message_origin"] == {
        "test": {"adapted_public_source": 4, "author_written_synthetic": 2},
        "dev": {"author_written_synthetic": 3}}


def test_validate_cases_command_reports_errors_and_exits_one(tmp_path):
    trajectories, references = bank()
    trajectories[1]["events"][1]["date"] = "2026-07-01"
    root = _project(tmp_path, trajectories, references)
    assert cli.main(["--config", str(root / "config" / "pilot.toml"), "validate-cases"]) == 1
    report = json.loads((root / "data/cases/validation_report.json").read_text())
    assert [(e["rule"], e["where"]) for e in report["errors"]] == [("CASE-06", B)]
