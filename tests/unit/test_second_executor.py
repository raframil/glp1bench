"""D15 second executor (AD-020): the GLM profile and its Z.AI pin, the unchanged Luna profile,
arm/repeat selection, prompt checks against the frozen and D11 records, generation records and
the command's refusals. Offline: a fake transport only."""

import argparse
import json
from pathlib import Path

import pytest

from glp1rag import instruction_arms as ia
from glp1rag import openrouter as orr
from glp1rag import second_executor as se
from glp1rag.config import load_config, stable_hash
from glp1rag.prompts import render_encounter
from glp1rag.spend import SpendGuard
from tests.fakes import FakeTransport
from tests.unit.test_instruction_arms import ENC, PROMPTS, TRACES, TRAJ, frozen
from tests.unit.test_openrouter import chat_reply

ROOT = Path(__file__).resolve().parents[2]
D11_LUNA_CONFIG_HASH = "9af511b7e9ed4dcf32a9715170996f2bbbbd748a01bb7a259d79e12d5468c634"
# supported_parameters of the Z.AI endpoint (tag z-ai/fp8), OpenRouter endpoints API for
# z-ai/glm-5.3-flash, fetched 2026-10-14. structured_outputs is not listed.
ZAI_SUPPORTED = {"reasoning", "include_reasoning", "max_tokens", "temperature", "top_p", "tools",
                 "tool_choice", "top_k", "response_format", "reasoning_effort"}
GLM_RETURNED = "z-ai/glm-5.3-flash-20260826"


@pytest.fixture()
def rev():
    r = orr.load_revision(ROOT / "config" / "revision.toml")
    orr.register_prices(r)
    return r


@pytest.fixture()
def glm(rev):
    return orr.executor_profile(rev, "glm")


def glm_reply(text="Answer.", model=GLM_RETURNED, provider="Z.AI"):
    return chat_reply(text, model=model, provider=provider)


# ---- configuration ----------------------------------------------------------------------------

def test_glm_profile_is_the_pre_specified_one(glm):
    assert (glm.model, glm.api, glm.provider_slug, glm.provider_name) == \
        ("z-ai/glm-5.3-flash", "chat", "z-ai/fp8", "Z.AI")
    assert (glm.effort, glm.max_tokens, glm.batch) == ("medium", 32000, False)
    assert (glm.price_in_usd_per_mtok, glm.price_out_usd_per_mtok) == (0.15, 0.50)
    assert "z-ai/fp8" in glm.price_source and "2026-10-14" in glm.price_source
    assert glm.estimate_ledger_model == "gpt-6-luna" and glm.role == "executor.glm"
    assert orr.PRICES_USD_PER_MTOK["z-ai/glm-5.3-flash"][:2] == (0.15, 0.50)


def test_the_luna_profile_and_its_d11_config_hash_are_unchanged(rev):
    assert orr.executor_profile(rev, "luna") is rev.executor
    assert stable_hash(orr.profile_dict(rev.executor)) == D11_LUNA_CONFIG_HASH
    manifest = ROOT / "runs/exploratory/instruction-arms-2026-10-13/manifest.json"
    if manifest.exists():
        assert json.loads(manifest.read_text())["generator_config_hash"] == D11_LUNA_CONFIG_HASH


def test_unknown_or_reserved_executor_names_are_refused(rev, tmp_path):
    with pytest.raises(orr.OpenRouterConfigError, match="not configured"):
        orr.executor_profile(rev, "nope")
    text = (ROOT / "config" / "revision.toml").read_text().replace("[executors.glm]",
                                                                   "[executors.luna]")
    (tmp_path / "r.toml").write_text(text)
    with pytest.raises(orr.OpenRouterConfigError, match="reserved"):
        orr.load_revision(tmp_path / "r.toml")


def test_glm_request_pins_z_ai_and_sends_only_parameters_the_endpoint_lists(glm):
    body = orr.sync_body(glm, "SYS", "USER")
    assert body["provider"] == {"order": ["z-ai/fp8"], "only": ["z-ai/fp8"],
                                "allow_fallbacks": False, "require_parameters": True}
    assert body["model"] == "z-ai/glm-5.3-flash" and "response_format" not in body
    assert body["reasoning"] == {"effort": "medium"} and body["max_tokens"] == 32000
    assert orr.sent_parameters(body) == {"max_tokens", "reasoning"}
    assert orr.sent_parameters(body) <= ZAI_SUPPORTED  # require_parameters keeps the endpoint
    assert not any(k in body for k in orr.FORBIDDEN_KEYS)


@pytest.mark.parametrize("model, provider, problem", [
    (GLM_RETURNED, "Z.AI", None), ("z-ai/glm-5.3-flash", "z-ai", None),
    (GLM_RETURNED, "DeepInfra", "provider_mismatch"),
    ("z-ai/glm-5.3", "Z.AI", "model_mismatch"), ("openai/gpt-6-luna", "Z.AI", "model_mismatch")])
def test_a_reply_from_another_model_or_provider_is_a_failed_attempt(glm, model, provider,
                                                                    problem):
    res = orr.call(FakeTransport([glm_reply(model=model, provider=provider)]), glm, "S", "U")
    if problem is None:
        assert res.reply.error is None and res.meta["provider_check"] == "ok"
    else:
        assert res.reply.error.startswith(problem)


# ---- arms, repeats and prompt checks ---------------------------------------------------------

def test_arm_selection_and_repeats():
    assert se.parse_arms("L00,L10,L01,L11,I10,I11") == list(se.ARMS)
    assert se.parse_arms("I10, L00") == ["I10", "L00"]
    for bad in ("", "L00,L00", "O10", "L00,X"):
        with pytest.raises(ValueError):
            se.parse_arms(bad)
    todo = se.plan_arms([TRAJ], [ENC.encounter_id], ["L00", "I10"], 2)
    assert [(a, r) for _, _, a, r in todo] == [("L00", 1), ("I10", 1), ("L00", 2), ("I10", 2)]
    assert len(se.plan_arms([TRAJ], [ENC.encounter_id], list(se.ARMS), 1)) == 6
    assert se.plan_arms([TRAJ], ["other"], list(se.ARMS), 1) == []


def d11():
    """The D11 records' prompts: the frozen L prompts and I10/I11 with the empty block."""
    msgs = dict(frozen())
    for arm in ("I10", "I11"):
        msgs[(ENC.encounter_id, arm)] = render_encounter(TRAJ, ENC, ia.rendered_as(arm), [],
                                                         PROMPTS)
    return msgs


def test_prompts_equal_the_frozen_and_the_d11_records():
    todo = se.plan_arms([TRAJ], [ENC.encounter_id], list(se.ARMS), 1)
    empty = (PROMPTS / "evidence_empty.txt").read_text().strip()
    assert ia.check_prompts(todo, TRACES, frozen(), PROMPTS, empty) == {
        "anchor_identical": 4, "instruction_evidence_only_diff": 2}
    assert se.check_against_run(todo, TRACES, d11(), PROMPTS) == {"d11_identical": 6}


@pytest.mark.parametrize("arm", ["I10", "I11", "L01"])
def test_a_prompt_differing_from_or_missing_in_the_d11_run_is_refused(arm):
    todo = se.plan_arms([TRAJ], [ENC.encounter_id], list(se.ARMS), 1)
    msgs = d11()
    key = (ENC.encounter_id, arm)
    msgs[key] = {**msgs[key], "user": msgs[key]["user"] + " "}
    with pytest.raises(ia.PromptCheckError, match="differs from the D11"):
        se.check_against_run(todo, TRACES, msgs, PROMPTS)
    del msgs[key]
    with pytest.raises(ia.PromptCheckError, match="no D11 record"):
        se.check_against_run(todo, TRACES, msgs, PROMPTS)


def test_the_second_executor_must_be_another_family_with_the_frozen_effort(rev, glm):
    cfg = load_config(ROOT / "config" / "pilot.toml")
    se.check_second_executor(cfg, rev, glm)  # passes
    for change in ({"model": "openai/gpt-6-luna"}, {"model": "google/gemini-x"},
                   {"model": "anthropic/claude-x"}, {"effort": "high"},
                   {"max_tokens": 16000}, {"api": "messages"}):
        bad = orr.RouteProfile(**{**orr.profile_dict(glm), **change})
        with pytest.raises(orr.OpenRouterConfigError):
            se.check_second_executor(cfg, rev, bad)


# ---- generation records -----------------------------------------------------------------------

MANIFEST = {"run_id": "se-test", "generator_config": {"model": "z-ai/glm-5.3-flash"},
            "generator_config_hash": "h", "prompt_hashes": {}, "corpus_hash": "c",
            "cases_hash": "k", "freeze_hash": "f", "label": se.LABEL, "version": se.VERSION,
            "anchor_arms": []}


def _run(tmp_path, transport, profile, todo):
    spend = orr.OpenRouterSpend(SpendGuard(ledger=tmp_path / "ledger.jsonl", cap_usd=40.0,
                                           command=se.COMMAND, run_id="se-test"))
    return ia.run_arms(todo, tmp_path / "run", MANIFEST, TRACES, PROMPTS, transport, profile,
                       spend)


def _records(tmp_path):
    return [json.loads(x) for x in (tmp_path / "run" / "records.jsonl").read_text().splitlines()]


def test_glm_records_carry_the_d15_label_route_returned_model_and_provider(tmp_path, glm):
    todo = se.plan_arms([TRAJ], [ENC.encounter_id], ["L10", "I11"], 1)
    t = FakeTransport([glm_reply("Yes [E1]."), glm_reply("No.")])
    summary = _run(tmp_path, t, glm, todo)
    l10, i11 = _records(tmp_path)
    assert summary["triples_by_final_status"] == {"fresh": 2} and summary["label"] == se.LABEL
    assert (l10["label"], l10["version"], l10["anchor"], i11["anchor"]) == \
        (se.LABEL, se.VERSION, False, False)
    assert (i11["arm"], i11["rendered_as"], i11["route"]) == ("I11", "L11", "openrouter")
    assert (l10["response_model"], l10["response_provider"]) == (GLM_RETURNED, "Z.AI")
    assert l10["openrouter"]["model_check"] == l10["openrouter"]["provider_check"] == "ok"
    assert l10["request"]["provider"]["only"] == ["z-ai/fp8"]
    assert l10["request"]["model"] == "z-ai/glm-5.3-flash"
    assert l10["cost_usd"] == pytest.approx((1000 * 0.15 + 600 * 0.50) / 1e6)
    assert [p for _, p, _ in t.requests] == ["/chat/completions"] * 2
    rows = [json.loads(x) for x in (tmp_path / "ledger.jsonl").read_text().splitlines()]
    assert [(r["model"], r["command"]) for r in rows] == [("z-ai/glm-5.3-flash", se.COMMAND)] * 2
    assert se.run_accounting(tmp_path / "run")["returned_providers"] == {"Z.AI": 2}


def test_another_provider_fails_and_is_retried_once(tmp_path, glm):
    todo = se.plan_arms([TRAJ], [ENC.encounter_id], ["L00"], 1)
    t = FakeTransport([glm_reply(provider="Novita"), glm_reply("Fine.")])
    summary = _run(tmp_path, t, glm, todo)
    first, second = _records(tmp_path)
    assert first["status"] == "failed" and first["error"]["message"].startswith(
        "provider_mismatch")
    assert second["status"] == "fresh" and second["retry_of"] == first["record_id"]
    assert summary["provider_mismatch"] == 1 and summary["failed_after_retry"] == []


# ---- the command (needs the local frozen and D11 run outputs; runs/ is not in git) -----------

NEEDS_RUNS = pytest.mark.skipif(
    not (ROOT / ia.FROZEN_RUNS[0] / "records.jsonl").exists()
    or not (ROOT / se.D11_RUN / "records.jsonl").exists(),
    reason="needs the local frozen and D11 run outputs")


def _args(**kw):
    base = dict(executor="glm", arms=",".join(se.ARMS), repeats=1,
                revision_config="config/revision.toml", cases="data/cases/trajectories.jsonl",
                references="data/cases/references.jsonl", d11_run=se.D11_RUN,
                run_id="pytest-never-created", limit=None, dry_estimate=False,
                confirm_spend=False, max_spend_usd=None)
    return argparse.Namespace(**{**base, **kw})


@pytest.fixture()
def no_transport(monkeypatch):
    def forbidden(rev):
        raise AssertionError("no transport may be created")

    monkeypatch.setattr(orr, "make_transport", forbidden)


@NEEDS_RUNS
def test_dry_estimate_plans_288_checked_calls_and_writes_nothing(no_transport, capsys):
    cfg = load_config(ROOT / "config" / "pilot.toml")
    assert se.cmd_run_second_executor(cfg, _args(dry_estimate=True)) == 0
    est = json.loads(capsys.readouterr().out)
    assert (est["calls"], est["triples_in_plan"], est["model"]) == \
        (288, 288, "z-ai/glm-5.3-flash")
    assert est["calls_by_arm"] == {a: 48 for a in se.ARMS}
    assert est["prompt_checks"] == {"l_arm_identical_to_frozen": 192,
                                    "i_arm_evidence_only_diff_from_frozen_l": 96,
                                    "d11_identical": 288}
    assert est["provider_pin"]["only"] == ["z-ai/fp8"]
    assert not (ROOT / "runs" / "exploratory" / "pytest-never-created").exists()


@NEEDS_RUNS
def test_command_refuses_without_confirm_spend_and_for_luna(no_transport, capsys):
    cfg = load_config(ROOT / "config" / "pilot.toml")
    assert se.cmd_run_second_executor(cfg, _args(limit=1)) == 2
    assert "--confirm-spend" in capsys.readouterr().err
    assert se.cmd_run_second_executor(cfg, _args(executor="luna", dry_estimate=True)) == 2
    assert "run-instruction-arms" in capsys.readouterr().err
    assert se.cmd_run_second_executor(cfg, _args(arms="L00,O10", dry_estimate=True)) == 2
    assert not (ROOT / "runs" / "exploratory" / "pytest-never-created").exists()
