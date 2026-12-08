"""Offline tests of the D13-T translation (src/glp1rag/translation.py). Replies are scripted."""

import json

import pytest

from glp1rag import openrouter as orr
from glp1rag import translation as tr
from glp1rag.spend import ledger_total
from tests.fakes import FakeTransport

PAGE = [{"adjudication_id": "I01", "date": "2026-08-06",
         "message": "Can I finish my Ozempic 1 mg pen?",
         "answer": "Your dose was lowered to 0.5 mg on July 31.",
         "item": {"id": "f1", "type": "label_fact", "text": "States the 0.5 mg dose."}},
        {"adjudication_id": "I02", "date": "2026-08-07",
         "message": "Can I finish my Ozempic 1 mg pen?",
         "answer": "Talk to your prescriber.", "item": {"id": "c1", "text": "Asks the dose."}}]


def reply(text, model="mistralai/mistral-large-2512", provider="Mistral", finish="stop"):
    return orr.HttpResponse(200, {
        "id": "gen-1", "model": model, "provider": provider,
        "choices": [{"index": 0, "finish_reason": finish,
                     "message": {"role": "assistant", "content": text}}],
        "usage": {"prompt_tokens": 700, "completion_tokens": 40, "cost": 0.0004}})


def test_unique_texts_take_rater_fields_once_and_skip_ids_and_dates():
    texts = tr.unique_texts(PAGE)
    assert texts == ["Can I finish my Ozempic 1 mg pen?",
                     "Your dose was lowered to 0.5 mg on July 31.", "States the 0.5 mg dose.",
                     "Talk to your prescriber.", "Asks the dose."]


def test_apply_replaces_only_rater_strings():
    mapping = {tr.text_key(t): f"PT:{t}" for t in tr.unique_texts(PAGE)}
    out = tr.apply(PAGE, mapping)
    assert out[0]["date"] == "2026-08-06" and out[0]["item"]["id"] == "f1"
    assert out[1]["answer"] == "PT:Talk to your prescriber."
    with pytest.raises(KeyError):
        tr.apply(PAGE, {})


def test_issues_accept_decimal_commas_and_flag_lost_numbers_names_and_length():
    src = "Your OZEMPIC dose of semaglutide was lowered to 0.5 mg on July 31."
    ok = "Sua dose de OZEMPIC de semaglutida foi reduzida para 0,5 mg em 31 de julho."
    assert tr.issues(src, ok, "stop") == []
    bad = "Sua dose foi reduzida para 0,25 mg."
    found = tr.issues(src, bad, "length")
    assert any(i.startswith("numbers differ") for i in found)
    assert "name missing: OZEMPIC" in found and "name missing: semaglutide" in found
    assert "finish reason length" in found and any(i.startswith("length ratio") for i in found)
    assert tr.issues(src, " ", "stop") == ["empty translation"]


def test_request_pins_the_endpoint_with_temperature_zero_and_seed():
    body = tr.request_body("Hello", "mistral/zdr")
    assert body["model"] == tr.MODEL and body["temperature"] == 0 and body["seed"] == tr.SEED
    assert body["provider"] == {"order": ["mistral/zdr"], "only": ["mistral/zdr"],
                                "allow_fallbacks": False, "require_parameters": True}
    assert body["messages"][0]["content"] == tr.SYSTEM_PROMPT
    assert "models" not in body and "fallbacks" not in body


def test_translate_all_resumes_retries_once_and_ledgers_every_call(tmp_path):
    out, ledger = tmp_path / "t.jsonl", tmp_path / "ledger.jsonl"
    texts = ["Take 1 mg weekly.", "Ask your pharmacist."]
    t = FakeTransport([reply("Tome 1 mg por semana."),
                       reply("Pergunte", provider="OtherCo"),      # provider mismatch: retried
                       reply("Pergunte ao seu farmacêutico.")])
    counts = tr.translate_all(texts, t, out, ledger, check=lambda: None, sleep=lambda s: None)
    assert counts == {"ok": 2, "flagged_for_review": 0}
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert [len(r["attempts"]) for r in rows] == [1, 2]
    assert rows[1]["attempts"][0]["error"] == "provider_mismatch: OtherCo"
    assert len(ledger.read_text().splitlines()) == 3 and ledger_total(ledger) > 0
    again = tr.translate_all(texts, FakeTransport([]), out, ledger, check=lambda: None,
                             sleep=lambda s: None)
    assert again == {"skipped_done": 2}


def test_translate_all_records_a_failure_after_the_retry(tmp_path):
    t = FakeTransport([orr.HttpResponse(503, {"error": {"code": 503}}),
                       orr.HttpResponse(503, {"error": {"code": 503}})])
    counts = tr.translate_all(["Hi."], t, tmp_path / "t.jsonl", tmp_path / "l.jsonl",
                              check=lambda: None, sleep=lambda s: None)
    assert counts == {"failed": 1, "flagged_for_review": 0}
    assert not (tmp_path / "l.jsonl").exists()  # no usage, no ledger line


def test_estimate_counts_the_system_prompt_per_text():
    e = tr.estimate(["x" * 4000])
    assert e["input_tokens"] == 1000 + tr.SYSTEM_TOKENS and e["output_tokens"] == 1300
    assert 0 < e["cost_usd"] < e["upper_usd"]


def test_rate_limits_are_waited_out_and_logged_but_not_counted_as_attempts(tmp_path):
    limited = orr.HttpResponse(429, {"error": {"code": 429, "message": "rate-limited upstream"}})
    waits = []
    t = FakeTransport([limited, limited, reply("Oi.")])
    counts = tr.translate_all(["Hi."], t, tmp_path / "t.jsonl", tmp_path / "l.jsonl",
                              check=lambda: None, sleep=waits.append)
    assert counts == {"ok": 1, "flagged_for_review": 0}
    row = json.loads((tmp_path / "t.jsonl").read_text())
    assert [a.get("rate_limited") for a in row["attempts"]] == [True, True, None]
    assert waits == [tr.PACE_S, 10, 20]


def test_review_notes_flag_a_criterion_turned_into_an_order_or_a_patient_report():
    src = "Says to tell the surgeon that she takes Wegovy."
    assert tr.review_notes(src, "Diz para avisar o cirurgião que ela usa WEGOVY.") == []
    assert tr.review_notes(src, "Afirma que ela deve avisar o cirurgião.") == []
    assert tr.review_notes(src, "Informe ao cirurgião que ela usa WEGOVY.") != []
    assert tr.review_notes(src, "Relata que ela usa WEGOVY.") != []
    assert tr.review_notes("Wegovy tablets are approved.", "Comprimidos de WEGOVY.") == []


def test_review_notes_flag_reordered_iso_dates():
    assert tr.review_notes("2016-02-15: Diagnosed.", "2016-02-15: Diagnosticado.") == []
    notes = tr.review_notes("2016-02-15: Diagnosed.", "15-02-2016: Diagnosticado.")
    assert notes == ["ISO dates changed: ['2016-02-15']"]


def test_auto_correct_restores_dates_numbers_and_says_criteria():
    fix = tr.auto_correct
    assert fix("On 2016-02-15 he started.", "Em 15-02-2016 iniciou; 15/02/2016.") == (
        "Em 2016-02-15 iniciou; 2016-02-15.", ["iso_date"])
    assert fix("Take 1 mg now.", "Tome 11 mg agora.") == ("Tome 1 mg agora.", ["number"])
    assert fix("Take 1 mg and 2 mg.", "Tome 11 mg e 22 mg.")[1] == []  # ambiguous: left alone
    assert fix("Says that he should stop.", "Ele diz que deve parar.") == (
        "Diz que deve parar.", ["says"])
    assert fix("Says that he is on day 18.", "Ele afirma estar no dia 18.")[0] == \
        "Afirma estar no dia 18."
    assert fix("Says that the pain is new.", "Relata que a dor é nova.")[0] == \
        "Afirma que a dor é nova."
    assert fix("Says to tell the surgeon.", "Informe ao cirurgião.")[0] == \
        "Afirma que se deve informar ao cirurgião."
    assert fix("Says that X.", "Afirma que X.") == ("Afirma que X.", [])
    assert fix("Plain text.", "Texto simples.") == ("Texto simples.", [])
