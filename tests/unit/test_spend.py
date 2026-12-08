"""EXEC-04..EXEC-07: price table, append-only ledger, start refusal and spend stop."""

import json
from pathlib import Path

import pytest

from glp1rag import runner, spend
from glp1rag.spend import (
    SpendError,
    SpendGuard,
    SpendRefused,
    SpendStop,
    append_entry,
    call_cost,
    ledger_total,
    preflight,
    read_study_cap,
)

ROOT = Path(__file__).resolve().parents[2]
LUNA_USAGE = {"input_tokens": 2000, "output_tokens": 1000, "reasoning_tokens": 800,
              "cached_input_tokens": 500}  # OpenAI: reasoning is inside output_tokens
OPUS_USAGE = {"input_tokens": 3000, "output_tokens": 1500, "cache_read_input_tokens": None,
              "cache_creation_input_tokens": None}  # Anthropic, optional fields absent


def _seed(path, *costs):
    """Ledger lines with given costs, as another command would have written them."""
    with path.open("a") as f:
        for c in costs:
            f.write(json.dumps({"ts": "t", "command": "earlier", "run_id": "old",
                                "model": "gpt-6-luna", "route": "sync", "input_tokens": 1,
                                "output_tokens": 1, "cost_usd": c, "price_source": "s"}) + "\n")


def test_price_table_lives_in_spend_and_runner_reexports_it():
    assert runner.PRICES_USD_PER_MTOK is spend.PRICES_USD_PER_MTOK
    table = spend.PRICES_USD_PER_MTOK
    assert table["gpt-6-luna"][:2] == (0.10, 0.50)        # executor (AD-010)
    assert table["claude-opus-5-5"][:2] == (4.0, 20.0)    # primary judge (AD-010)
    assert table["gpt-6.1-sol"][:2] == (2.0, 10.0)        # secondary judge (AD-010)
    assert spend.BATCH_DISCOUNT == 0.5


def test_call_cost_is_usage_times_price_with_the_batch_discount():
    """EXEC-05: usage × recorded price; batch route at 50%."""
    assert call_cost("gpt-6-luna", LUNA_USAGE) == pytest.approx(0.0007, abs=1e-12)
    assert call_cost("claude-opus-5-5", OPUS_USAGE) == pytest.approx(0.042, abs=1e-12)
    assert call_cost("claude-opus-5-5", OPUS_USAGE, route="batch") == pytest.approx(
        0.021, abs=1e-12)
    with pytest.raises(SpendError, match="no price"):
        call_cost("unknown-model", LUNA_USAGE)
    with pytest.raises(ValueError):
        call_cost("gpt-6-luna", LUNA_USAGE, route="stream")


def test_anthropic_cache_tokens_are_billed_as_input_at_the_base_price(tmp_path):
    """EXEC-05 rule for prompt-cache usage: reads and writes are added to the input tokens and
    priced at the listed input price (no request uses prompt caching; this never undercounts
    reads and is the documented rule)."""
    usage = {"input_tokens": 1000, "output_tokens": 500, "cache_read_input_tokens": 2000,
             "cache_creation_input_tokens": 3000}
    # (1000 + 2000 + 3000) × 4 + 500 × 20 = 34,000 per million tokens
    assert call_cost("claude-opus-5-5", usage) == pytest.approx(0.034, abs=1e-12)
    entry = append_entry(tmp_path / "l.jsonl", command="judge", run_id="j", model="claude-opus-5-5",
                         route="sync", usage=usage)
    assert (entry["input_tokens"], entry["output_tokens"]) == (6000, 500)
    assert entry["cost_usd"] == pytest.approx(0.034, abs=1e-12)


def test_committed_config_pins_the_pre_registered_study_cap():
    """AD-010 / spec 'Spend cap': US$ 30.00, read from the committed config."""
    assert read_study_cap(ROOT / "config" / "pilot.toml") == 30.0


def test_ledger_entries_are_appended_with_model_usage_and_cost(tmp_path):
    """EXEC-05: one line per paid call; earlier lines never change."""
    ledger = tmp_path / "runs" / "spend_ledger.jsonl"
    first = append_entry(ledger, command="run-2x2", run_id="r1", model="gpt-6-luna",
                         route="sync", usage=LUNA_USAGE)
    before = ledger.read_text()
    second = append_entry(ledger, command="judge", run_id="j1", model="claude-opus-5-5",
                          route="batch", usage=OPUS_USAGE)
    lines = ledger.read_text().splitlines()
    assert ledger.read_text().startswith(before) and len(lines) == 2
    assert [json.loads(line) for line in lines] == [first, second]
    assert set(first) == {"ts", "command", "run_id", "model", "route", "input_tokens",
                          "output_tokens", "cost_usd", "price_source"}
    assert (first["command"], first["run_id"], first["model"], first["route"]) == \
        ("run-2x2", "r1", "gpt-6-luna", "sync")
    assert (first["input_tokens"], first["output_tokens"]) == (2000, 1000)
    assert first["cost_usd"] == pytest.approx(0.0007, abs=1e-12)
    assert "OpenAI" in first["price_source"]
    assert (second["route"], second["input_tokens"], second["output_tokens"]) == \
        ("batch", 3000, 1500)
    assert second["cost_usd"] == pytest.approx(0.021, abs=1e-12)
    assert ledger_total(ledger) == pytest.approx(0.0217, abs=1e-12)


def test_call_without_provider_usage_adds_no_ledger_line(tmp_path):
    ledger = tmp_path / "spend_ledger.jsonl"
    assert append_entry(ledger, command="c", run_id="r", model="gpt-6-luna", route="sync",
                        usage=None) is None
    assert not ledger.exists() and ledger_total(ledger) == 0.0


def test_preflight_prints_plan_and_refuses_without_confirm_spend(tmp_path, capsys):
    """EXEC-04: planned calls and estimated cost are printed before any request."""
    ledger = tmp_path / "spend_ledger.jsonl"
    with pytest.raises(SpendRefused, match="--confirm-spend"):
        preflight(command="run-2x2", calls=480, estimated_usd=1.2345, cap_usd=30.0,
                  ledger=ledger, confirm_spend=False)
    shown = json.loads(capsys.readouterr().out)
    assert shown["planned_calls"] == 480 and shown["estimated_cost_usd"] == 1.2345
    # Confirmed path: same notice, and it returns normally.
    preflight(command="run-2x2", calls=480, estimated_usd=1.2345, cap_usd=30.0, ledger=ledger,
              confirm_spend=True)
    shown = json.loads(capsys.readouterr().out)
    assert shown["planned_calls"] == 480 and shown["estimated_cost_usd"] == 1.2345


def test_start_is_refused_when_estimate_exceeds_cap_minus_ledger(tmp_path, capsys):
    """EXEC-06, tested at the exact boundary: equal is allowed, above is refused."""
    ledger = tmp_path / "spend_ledger.jsonl"
    _seed(ledger, 29.0, 0.3)
    preflight(command="judge", calls=10, estimated_usd=0.7, cap_usd=30.0, ledger=ledger,
              confirm_spend=True)
    assert json.loads(capsys.readouterr().out)["remaining_usd"] == pytest.approx(0.7)
    with pytest.raises(SpendRefused) as err:
        preflight(command="judge", calls=10, estimated_usd=0.7001, cap_usd=30.0,
                  ledger=ledger, confirm_spend=True)
    assert "US$ 0.7001" in str(err.value) and "US$ 0.7000" in str(err.value)


def test_guard_stops_at_exactly_the_study_cap(tmp_path):
    """EXEC-07: ledger total >= cap stops; just below does not."""
    ledger = tmp_path / "spend_ledger.jsonl"
    _seed(ledger, 29.0, 0.9999)
    guard = SpendGuard(ledger=ledger, cap_usd=30.0, command="run-2x2", run_id="r1")
    guard.check()
    _seed(ledger, 0.0001)
    with pytest.raises(SpendStop):
        guard.check()


def test_guard_limit_is_the_lower_of_cap_and_max_spend(tmp_path):
    """EXEC-07: --max-spend-usd binds when it is lower than the cap, and not otherwise."""
    ledger = tmp_path / "spend_ledger.jsonl"
    _seed(ledger, 11.5)
    low = SpendGuard(ledger=ledger, cap_usd=30.0, command="c", max_spend_usd=12.0)
    high = SpendGuard(ledger=ledger, cap_usd=30.0, command="c", max_spend_usd=40.0)
    assert (low.limit_usd, high.limit_usd) == (12.0, 30.0)
    low.check()
    _seed(ledger, 0.5)  # total 12.0: exactly the --max-spend-usd limit
    with pytest.raises(SpendStop):
        low.check()
    high.check()
    _seed(ledger, 18.0)  # total 30.0: exactly the cap
    with pytest.raises(SpendStop):
        high.check()


def test_guard_records_in_flight_calls_after_the_stop_and_reports_overshoot(tmp_path):
    """EXEC-07 and the in-flight edge case: recording never refuses; overshoot is reported."""
    ledger = tmp_path / "spend_ledger.jsonl"
    _seed(ledger, 29.99)
    guard = SpendGuard(ledger=ledger, cap_usd=30.0, command="judge", run_id="j1")
    _seed(ledger, 0.01)
    with pytest.raises(SpendStop):
        guard.check()
    entry = guard.record("claude-opus-5-5", OPUS_USAGE, route="batch")
    assert entry["cost_usd"] == pytest.approx(0.021, abs=1e-12)
    assert (entry["command"], entry["run_id"]) == ("judge", "j1")
    assert len(ledger.read_text().splitlines()) == 3
    status = guard.status()
    assert status["ledger_total_usd"] == pytest.approx(30.021)
    assert status["limit_usd"] == 30.0
    assert status["overshoot_usd"] == pytest.approx(0.021)


def test_study_cap_is_read_from_the_budget_table(tmp_path):
    cfg = tmp_path / "pilot.toml"
    cfg.write_text("[budget]\nstudy_cap_usd = 27.5\n")
    assert read_study_cap(cfg) == 27.5
    cfg.write_text("[study]\nlanguage = 'en'\n")
    with pytest.raises(SpendError, match="budget.study_cap_usd"):
        read_study_cap(cfg)
