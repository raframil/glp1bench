"""D11 arms I10/I11 and anchors (AD-020): plan, prompt byte-identity checks, OpenRouter
generation records, one retry, resume and the spend refusal. Offline: a fake transport only."""

import argparse
import json
from pathlib import Path

import pytest

from glp1rag import instruction_arms as ia
from glp1rag import openrouter as orr
from glp1rag.cases import Encounter, Event, Trajectory
from glp1rag.config import load_config
from glp1rag.prompts import render_encounter
from glp1rag.spend import SpendGuard, SpendStop
from tests.fakes import FakeTransport
from tests.unit.test_openrouter import chat_reply

ROOT = Path(__file__).resolve().parents[2]
PROMPTS = ROOT / "prompts"
EMPTY = (PROMPTS / "evidence_empty.txt").read_text().strip()

ENC = Encounter(encounter_id="test-F01-01-e1", date="2026-07-15", message="Can I skip a dose?",
                message_origin="author_written_synthetic", source_question_id=None,
                wording=None, adaptation=[])
TRAJ = Trajectory(trajectory_id="test-F01-01", split="test", family="F01",
                  product_id="us-wegovy-injection", label_doc_id="d",
                  origin="author_written_synthetic", sex="female", birth_year=1970,
                  events=[Event("test-F01-01-ev01", "2026-06-01", "start", "Started Wegovy.")],
                  encounters=[ENC])
PASSAGE = {"label": "E1", "chunk_id": "d:1:a", "doc_id": "d", "title": "WEGOVY label",
           "section_path": ["2 DOSAGE"], "page_start": None, "page_end": None,
           "audience": "professional", "jurisdiction": "US", "version_date": "2026-06-18",
           "spl_version": "19", "section_code": "x", "effective_time": "20260618",
           "product_ids": ["us-wegovy-injection"], "text": "If a dose is missed, take it."}
TRACES = {ENC.encounter_id: {"selected": [PASSAGE], "retrieval_empty": False,
                             "timing_ms": 5.0}}


def frozen():
    return {(ENC.encounter_id, arm): render_encounter(
        TRAJ, ENC, arm, [PASSAGE] if arm in ("L10", "L11") else None, PROMPTS)
        for arm in ia.ANCHOR_ARMS}


@pytest.fixture()
def profile():
    rev = orr.load_revision(ROOT / "config" / "revision.toml")
    orr.register_prices(rev)
    return rev.executor


def test_plan_has_two_repeats_of_i_arms_and_one_of_each_anchor():
    todo = ia.plan([TRAJ], [ENC.encounter_id], repeats=2, anchor_repeats=1)
    assert [(a, r) for _, _, a, r in todo] == [
        ("I10", 1), ("I11", 1), ("L00", 1), ("L10", 1), ("L01", 1), ("L11", 1),
        ("I10", 2), ("I11", 2)]


def test_instruction_arms_keep_the_rag_instruction_and_the_empty_block():
    i10 = ia.render(TRAJ, ENC, "I10", TRACES[ENC.encounter_id], PROMPTS)
    l10 = frozen()[(ENC.encounter_id, "L10")]
    assert i10["system"] == l10["system"]
    assert "Evidence passages:\n" + EMPTY in i10["user"]
    assert "If a dose is missed" not in i10["user"]
    i11 = ia.render(TRAJ, ENC, "I11", TRACES[ENC.encounter_id], PROMPTS)
    assert "Started Wegovy." in i11["user"] and EMPTY in i11["user"]


def test_prompt_check_passes_on_identical_anchors_and_evidence_only_differences():
    todo = ia.plan([TRAJ], [ENC.encounter_id], 2, 1)
    assert ia.check_prompts(todo, TRACES, frozen(), PROMPTS, EMPTY) == {
        "instruction_evidence_only_diff": 4, "anchor_identical": 4}


@pytest.mark.parametrize("arm, field, change", [
    ("L00", "user", lambda s: s + " "), ("L11", "system", lambda s: s.replace("a", "b", 1)),
    ("L10", "user", lambda s: s.replace("Can I", "May I"))])
def test_prompt_check_refuses_any_other_difference(arm, field, change):
    msgs = frozen()
    key = (ENC.encounter_id, arm)
    msgs[key] = {**msgs[key], field: change(msgs[key][field])}
    with pytest.raises(ia.PromptCheckError):
        ia.check_prompts(ia.plan([TRAJ], [ENC.encounter_id], 1, 1), TRACES, msgs, PROMPTS,
                         EMPTY)


def test_prompt_check_refuses_when_the_frozen_l_arm_had_no_passages():
    msgs = frozen()
    msgs[(ENC.encounter_id, "L10")] = render_encounter(TRAJ, ENC, "L10", [], PROMPTS)
    todo = [x for x in ia.plan([TRAJ], [ENC.encounter_id], 1, 0) if x[2] == "I10"]
    with pytest.raises(ia.PromptCheckError, match="had no passages"):
        ia.check_prompts(todo, TRACES, msgs, PROMPTS, EMPTY)


def test_frozen_repeats_with_different_messages_are_refused():
    rec = {"encounter_id": "e", "arm": "L00", "messages": {"system": "a", "user": "b"}}
    with pytest.raises(ia.PromptCheckError):
        ia.frozen_messages([rec, {**rec, "messages": {"system": "a", "user": "c"}}])


MANIFEST = {"run_id": "ia-test", "generator_config": {"model": "openai/gpt-6-luna"},
            "generator_config_hash": "h", "prompt_hashes": {}, "corpus_hash": "c",
            "cases_hash": "k", "freeze_hash": "f"}


def _spend(tmp_path, max_spend=None):
    return orr.OpenRouterSpend(SpendGuard(ledger=tmp_path / "ledger.jsonl", cap_usd=40.0,
                                          command=ia.COMMAND, run_id="ia-test",
                                          max_spend_usd=max_spend))


def _run(tmp_path, transport, profile, todo, spend=None):
    return ia.run_arms(todo, tmp_path / "run", MANIFEST, TRACES, PROMPTS, transport, profile,
                       spend or _spend(tmp_path))


def _records(tmp_path):
    return [json.loads(x) for x in (tmp_path / "run" / "records.jsonl").read_text().splitlines()]


def test_records_carry_route_returned_model_cost_and_the_exact_request(tmp_path, profile):
    todo = [x for x in ia.plan([TRAJ], [ENC.encounter_id], 1, 1) if x[2] in ("I10", "L10")]
    t = FakeTransport([chat_reply("No [E1]."), chat_reply("Yes [E1].")])
    summary = _run(tmp_path, t, profile, todo)
    i10, l10 = _records(tmp_path)
    assert summary["triples_by_final_status"] == {"fresh": 2}
    assert i10["record_id"] == "ia-test:test-F01-01-e1:I10:r1"
    assert (i10["arm"], i10["rendered_as"], i10["route"]) == ("I10", "L10", "openrouter")
    assert i10["retrieval_empty"] is True and i10["citations"][0]["status"] == "unresolved"
    assert l10["citations"][0]["status"] == "resolved" and l10["anchor"]
    assert i10["response_model"] == "openai/gpt-6-luna-20260922"
    assert i10["response_provider"] == "OpenAI"
    assert i10["request"]["provider"]["allow_fallbacks"] is False
    assert i10["request"]["messages"][1]["content"] == i10["messages"]["user"]
    assert i10["cost_usd"] == pytest.approx((1000 * 0.10 + 600 * 0.50) / 1e6)
    ledger = [json.loads(x) for x in (tmp_path / "ledger.jsonl").read_text().splitlines()]
    assert [x["route"] for x in ledger] == ["openrouter", "openrouter"]


def test_a_failure_is_retried_once_and_both_attempts_are_kept(tmp_path, profile):
    todo = [x for x in ia.plan([TRAJ], [ENC.encounter_id], 1, 0) if x[2] == "I10"]
    t = FakeTransport([orr.HttpResponse(502, {"error": {"code": 502, "message": "bad"}}),
                       chat_reply(model="openai/gpt-6.1-sol")])
    summary = _run(tmp_path, t, profile, todo)
    first, second = _records(tmp_path)
    assert (first["status"], second["status"]) == ("failed", "failed")
    assert second["record_id"].endswith(":a2") and second["retry_of"] == first["record_id"]
    assert second["error"]["message"].startswith("model_mismatch")
    assert summary["failed_after_retry"] == [second["record_id"]]
    assert summary["model_mismatch"] == 1
    # resume: two attempts exist, so nothing is sent again
    _run(tmp_path, FakeTransport([]), profile, todo)
    assert len(_records(tmp_path)) == 2


def test_resume_retries_a_triple_with_one_failed_attempt(tmp_path, profile):
    todo = [x for x in ia.plan([TRAJ], [ENC.encounter_id], 1, 0) if x[2] == "I10"]
    _run(tmp_path, FakeTransport([orr.HttpResponse(500, None), ConnectionError("x")]), profile,
         todo)
    assert len(_records(tmp_path)) == 2
    (tmp_path / "run" / "records.jsonl").write_text(
        json.dumps(_records(tmp_path)[0]) + "\n")  # as if interrupted after attempt 1
    _run(tmp_path, FakeTransport([chat_reply("Fine.")]), profile, todo)
    recs = _records(tmp_path)
    assert [r["status"] for r in recs] == ["failed", "fresh"] and recs[1]["attempt"] == 2


def test_spend_stop_sends_nothing(tmp_path, profile):
    (tmp_path / "ledger.jsonl").write_text(json.dumps({"cost_usd": 40.0}) + "\n")
    todo = ia.plan([TRAJ], [ENC.encounter_id], 1, 0)
    t = FakeTransport([])
    summary = _run(tmp_path, t, profile, todo)
    assert summary["spend_stop"] and len(summary["not_attempted"]) == 2
    assert t.requests == []
    with pytest.raises(SpendStop):
        _spend(tmp_path).check()


@pytest.mark.skipif(not (ROOT / ia.FROZEN_RUNS[0] / "records.jsonl").exists(),
                    reason="needs the local frozen run outputs (runs/ is not in git)")
def test_command_refuses_without_confirm_spend_and_never_opens_a_transport(monkeypatch,
                                                                            capsys):
    def forbidden(rev):
        raise AssertionError("no transport may be created without --confirm-spend")

    monkeypatch.setattr(orr, "make_transport", forbidden)
    cfg = load_config(ROOT / "config" / "pilot.toml")
    args = argparse.Namespace(revision_config="config/revision.toml",
                              cases="data/cases/trajectories.jsonl",
                              references="data/cases/references.jsonl", repeats=2,
                              anchor_repeats=1, run_id="pytest-never-created", limit=1,
                              dry_estimate=False, confirm_spend=False, max_spend_usd=None)
    assert ia.cmd_run_instruction_arms(cfg, args) == 2
    err = capsys.readouterr().err
    assert "--confirm-spend" in err
    assert not (ROOT / "runs" / "exploratory" / "pytest-never-created").exists()


def test_output_must_be_directly_under_runs_exploratory(tmp_path):
    assert ia.exploratory_dir(tmp_path, "x") == (tmp_path / "runs" / "exploratory" / "x")
    for bad in ("../frozen/x", "a/b", "../../x"):
        with pytest.raises(ValueError):
            ia.exploratory_dir(tmp_path, bad)
