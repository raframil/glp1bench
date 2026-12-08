"""Offline tests of scripts/explore_third_judge.py (plan D14, AD-020).

References, records, judgments and gate reports are small synthetic fixtures written for the
test; nothing reaches a provider.
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from explore_third_judge import (  # noqa: E402
    LABEL,
    AnalysisStop,
    analyze,
    check_sample,
    excludes_zero,
    one_repeat,
    require_gate,
    sign_comparison,
)

from glp1rag.analysis2x2 import ARMS, CONTRASTS  # noqa: E402
from glp1rag.revision_judge import SAMPLE_SEED, frozen_sample  # noqa: E402

MODEL, EFFORT, HASH = "google/gemini-x", "medium", "h" * 64
TRAJS = ["test-X01-01", "test-X02-01", "test-X03-01"]
ENCOUNTERS = [f"{t}-e1" for t in TRAJS]


def ref(eid):
    return {"encounter_id": eid, "trajectory_id": eid.rsplit("-", 1)[0],
            "encounter_type": "control", "label_silent": False, "decision_deferred": False,
            "items": [{"item_id": "f1", "type": "label_fact", "core": True, "safety": True,
                       "text": "f"},
                      {"item_id": "u1", "type": "unacceptable_claim",
                       "kind": "contradicts_label", "text": "bad"}]}


REFERENCES = [ref(e) for e in ENCOUNTERS]
TRAJECTORIES = [{"trajectory_id": t, "product_id": "us-ozempic-injection"} for t in TRAJS]


def rid(eid, arm, rep):
    return f"final:{eid}:{arm}:r{rep}"


RECORDS = [{"record_id": rid(e, a, r), "encounter_id": e, "arm": a, "repeat_id": r,
            "status": "fresh"} for e in ENCOUNTERS for a in ARMS for r in (1, 2)]


def judgment(record_id, ok=True, model=MODEL, effort=EFFORT, status="ok", invalid=False,
             returned=None):
    eid = record_id.split(":")[1]
    return {"record_id": record_id, "encounter_id": eid, "judge_model": model,
            "judge_effort": effort, "judge_prompt_hash": HASH, "status": status,
            "is_mock": False, "attempt": 1, "cost_usd": 0.001,
            "judge_returned_model": returned or model,
            "verdicts": None if status != "ok" else {
                "f1": {"verdict": "present" if ok else "absent", "quote": "q",
                       "valid": not invalid},
                "u1": {"verdict": "no", "quote": "", "valid": True}},
            "other_claim": None}


def sample():
    return [rid(e, a, 2 if a in ("L01", "L11") else 1) for e in ENCOUNTERS for a in ARMS]


def third_rows(acceptable_arms=("L01", "L11")):
    return [judgment(r, ok=r.split(":")[2] in acceptable_arms) for r in sample()]


def frozen(acceptable_arms, model):
    """Two-repeat frozen judgments; the non-sampled repeat says the opposite."""
    sampled = set(sample())
    out = []
    for r in RECORDS:
        ok = r["arm"] in acceptable_arms
        out.append(judgment(r["record_id"], ok=ok if r["record_id"] in sampled else not ok,
                            model=model, effort="low"))
    return out


def run(third=None, frozen_judges=None, **kw):
    frozen_judges = frozen_judges or {"claude-opus-5-5": frozen(("L01", "L11"),
                                                                "claude-opus-5-5"),
                                      "gpt-6.1-sol": frozen(("L01",), "gpt-6.1-sol")}
    return analyze(third_rows=third_rows() if third is None else third, frozen=frozen_judges,
                   records=RECORDS, sample_ids=sample(), references=REFERENCES,
                   trajectories=TRAJECTORIES, encounters=ENCOUNTERS, model=MODEL,
                   effort=EFFORT, prompt_hash=HASH, **kw)


# ---- sample and repeats -----------------------------------------------------------------------

def test_one_repeat_renumbers_each_sampled_answer_as_repeat_1():
    out = one_repeat(RECORDS, sample())
    assert len(out) == 12 and {r["repeat_id"] for r in out} == {1}
    assert {r["frozen_repeat_id"] for r in out if r["arm"] == "L01"} == {2}


def test_one_repeat_refuses_two_answers_in_one_cell_or_an_unknown_id():
    with pytest.raises(ValueError, match="two sampled"):
        one_repeat(RECORDS, [rid(ENCOUNTERS[0], "L00", 1), rid(ENCOUNTERS[0], "L00", 2)])
    with pytest.raises(ValueError, match="missing"):
        one_repeat(RECORDS, ["final:nope:L00:r1"])


def test_check_sample_accepts_the_seeded_draw_and_refuses_another():
    ids = frozen_sample(RECORDS, ENCOUNTERS, "cell", SAMPLE_SEED)
    saved = {"unit": "cell", "seed": SAMPLE_SEED, "record_ids": ids}
    assert check_sample(saved, RECORDS, ENCOUNTERS) == ids
    with pytest.raises(AnalysisStop, match="differs"):
        check_sample({**saved, "record_ids": list(reversed(ids))}, RECORDS, ENCOUNTERS)
    with pytest.raises(AnalysisStop, match="not the D14"):
        check_sample({**saved, "unit": "encounter"}, RECORDS, ENCOUNTERS)


# ---- gate -------------------------------------------------------------------------------------

def gate_file(tmp_path, passed=True, model=MODEL, effort=EFFORT, prompt_hash=HASH):
    path = tmp_path / "report.json"
    path.write_text(json.dumps({
        "key": {"judge_model": model, "judge_effort": effort, "judge_prompt_hash": prompt_hash},
        "gate": {"passed": passed, "reasons": [] if passed else ["sensitivity"]}}))
    return path


def test_gate_passed_for_the_same_key_is_accepted(tmp_path):
    out = require_gate(gate_file(tmp_path), MODEL, EFFORT, HASH)
    assert out["gate"]["passed"] is True


@pytest.mark.parametrize("kw", [{"passed": False}, {"passed": "true"}, {"model": "other/m"},
                                {"effort": "high"}, {"prompt_hash": "x" * 64}])
def test_gate_refuses_a_failed_gate_or_another_key(tmp_path, kw):
    with pytest.raises(AnalysisStop, match="refused"):
        require_gate(gate_file(tmp_path, **kw), MODEL, EFFORT, HASH)


def test_gate_refuses_a_missing_report(tmp_path):
    with pytest.raises(AnalysisStop, match="refused"):
        require_gate(tmp_path / "none.json", MODEL, EFFORT, HASH)


# ---- the report -------------------------------------------------------------------------------

def test_third_judge_contrasts_use_one_repeat_per_cell():
    rep = run()
    a = rep["judges"]["third"]["acceptable"]
    assert {arm: v["mean"] for arm, v in a["per_arm"].items()} == \
        {"L00": 0.0, "L10": 0.0, "L01": 1.0, "L11": 1.0}
    assert a["contrasts"]["L01_minus_L00"]["estimate"] == 1.0
    assert a["contrasts"]["interaction"]["estimate"] == 0.0
    assert a["contrasts"]["L01_minus_L00"]["n_trajectories"] == 3
    assert rep["complete"] and rep["label"] == LABEL
    assert "never pooled" in LABEL and "not clinical validation" in LABEL


def test_frozen_judges_are_restricted_to_the_sampled_answers():
    # The non-sampled repeat of every cell says the opposite: a two-repeat mean would be 0.5.
    rep = run()
    opus = rep["judges"]["claude-opus-5-5"]["acceptable_same_sample"]
    sol = rep["judges"]["gpt-6.1-sol"]["acceptable_same_sample"]
    assert {a: v["mean"] for a, v in opus["per_arm"].items()} == \
        {"L00": 0.0, "L10": 0.0, "L01": 1.0, "L11": 1.0}
    assert sol["per_arm"]["L11"]["mean"] == 0.0
    assert sol["contrasts"]["interaction"]["estimate"] == -1.0


def test_agreement_is_on_the_same_answers():
    agr = run()["agreement"]["by_frozen_judge"]
    assert agr["claude-opus-5-5"]["n_answers"] == 12
    assert agr["claude-opus-5-5"]["item_sat"]["percent_agreement"] == 1.0
    assert agr["claude-opus-5-5"]["answer_acceptable"]["cohen_kappa"] == 1.0
    sol = agr["gpt-6.1-sol"]["answer_acceptable"]
    assert sol["n"] == 12 and sol["percent_agreement"] == 0.75
    assert sol["gwet_ac1"] is not None


def test_sign_comparison_against_opus_on_the_same_sample():
    signs = run()["sign_comparison"]["contrasts"]
    assert set(signs) == set(CONTRASTS)
    assert signs["L01_minus_L00"]["same_sign_as_opus"] is True
    assert signs["L01_minus_L00"]["third_ci_excludes_zero"] is True
    assert signs["interaction"]["same_sign_as_opus"] is True  # both 0
    assert signs["interaction"]["same_sign_as_sol"] is False
    assert signs["interaction"]["third_ci_excludes_zero"] is False


def test_sign_comparison_rules():
    c = {n: {"estimate": 0.1, "ci95": [-0.05, 0.2]} for n in CONTRASTS}
    o = {n: {"estimate": -0.1, "ci95": None} for n in CONTRASTS}
    s = sign_comparison(c, o)
    assert s["interaction"]["same_sign_as_opus"] is False
    assert s["interaction"]["third_ci_excludes_zero"] is False
    assert "same_sign_as_sol" not in s["interaction"]
    assert excludes_zero([0.01, 0.2]) and excludes_zero([-0.3, -0.01])
    assert not excludes_zero([0.0, 0.2]) and excludes_zero(None) is None


def test_failures_and_returned_models_are_counted():
    rows = third_rows()
    rows[0] = judgment(rows[0]["record_id"], status="failed")
    rows[1] = judgment(rows[1]["record_id"], invalid=True, returned="google/gemini-x-20261001")
    rows.append(judgment(rows[2]["record_id"], effort="high"))  # another key: not selected
    rows.append(judgment("final:other-e1:L00:r1"))  # outside the sample
    f = run(third=rows)["failures"]
    assert f["by_status"] == {"ok": 11, "failed": 1}
    assert f["judge_failed_record_ids"] == [rows[0]["record_id"]]
    assert f["invalid_verdicts"] == 1
    assert f["file_rows_other_key_or_mock"] == 1 and f["file_rows_outside_sample"] == 1
    assert f["returned_models"] == {MODEL: 11, "google/gemini-x-20261001": 1}
    assert f["unscored_cells"]["L00"] == {"judge_failed": 1}
    assert f["not_judged"] == 0 and f["judged"] == 12


def test_incomplete_judging_refuses_unless_allowed():
    rows = third_rows()[:5]
    with pytest.raises(AnalysisStop, match="7 of 12"):
        run(third=rows)
    rep = run(third=rows, allow_incomplete=True)
    assert not rep["complete"] and rep["label"].startswith("INCOMPLETE")
    assert rep["failures"]["not_judged"] == 7


def test_no_judgments_for_the_key_refuses():
    with pytest.raises(AnalysisStop, match="no judgments"):
        run(third=[judgment(r, effort="high") for r in sample()], allow_incomplete=True)
