"""API spend: price table, append-only ledger, start check and spend stop (EXEC-04..EXEC-07).

Every paid call appends one line to runs/spend_ledger.jsonl with its actual usage and cost.
A paid command prints its plan and estimate first (`preflight`), refuses to start when the
estimate exceeds the study cap minus the ledger total, and stops sending requests once the
ledger total reaches the lower of the cap and its --max-spend-usd (`SpendGuard`).
"""

from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

# USD per million tokens (input, output, source). Verify before spending. Long-context
# surcharges (e.g. >272K input tokens for OpenAI) do not apply at these prompt sizes.
_ANTHROPIC_SRC = "Anthropic list price via claude-api reference cache 2026-09-25"
_OPENAI_SRC = "OpenAI model page (developers.openai.com) checked 2026-09-28"
_OPENAI_SOL_SRC = "OpenAI model page (developers.openai.com) checked 2026-09-29 (STATE AD-010)"
PRICES_USD_PER_MTOK = {
    "claude-opus-5-5": (4.0, 20.0, _ANTHROPIC_SRC),
    "claude-sonnet-5-5": (2.0, 10.0, _ANTHROPIC_SRC),
    "claude-haiku-4-5": (1.0, 5.0, _ANTHROPIC_SRC),
    "gpt-6-luna": (0.10, 0.50, _OPENAI_SRC),
    "gpt-5.6-luna": (0.20, 1.20, _OPENAI_SRC),
    "gpt-6.1-sol": (2.0, 10.0, _OPENAI_SOL_SRC),
}
BATCH_DISCOUNT = 0.5  # Anthropic Message Batches and OpenAI Batch API: 50% off
ROUTES = ("sync", "batch")
LEDGER_NAME = "spend_ledger.jsonl"
_DIGITS = 9  # nano-dollars: removes float noise from sums without changing any real amount


class SpendError(RuntimeError):
    pass


class SpendRefused(RuntimeError):
    """A paid command must not start (no --confirm-spend, or the estimate exceeds the budget)."""


class SpendStop(RuntimeError):
    """The ledger total reached the command's limit: send no further requests."""


def read_study_cap(config_path: str | Path) -> float:
    raw = tomllib.loads(Path(config_path).read_text())
    try:
        return float(raw["budget"]["study_cap_usd"])
    except (KeyError, TypeError) as e:
        raise SpendError(f"missing config key: budget.study_cap_usd in {config_path}") from e


def _tokens(usage: dict) -> tuple[int, int]:
    """(input, output) billed tokens. OpenAI output_tokens already include reasoning tokens and
    input_tokens include cached ones. Anthropic cache tokens are added to input at the base
    price (no request here uses prompt caching)."""
    def n(key: str) -> int:  # a missing or None field counts as 0
        return usage.get(key) or 0

    return (n("input_tokens") + n("cache_read_input_tokens") + n("cache_creation_input_tokens"),
            n("output_tokens"))


def call_cost(model: str, usage: dict, route: str = "sync") -> float:
    if route not in ROUTES:
        raise ValueError(f"unknown route {route!r}; expected one of {ROUTES}")
    if model not in PRICES_USD_PER_MTOK:
        raise SpendError(f"no price recorded for model {model!r}; add it to "
                         f"PRICES_USD_PER_MTOK before spending")
    pin, pout, _ = PRICES_USD_PER_MTOK[model]
    tin, tout = _tokens(usage)
    cost = (tin * pin + tout * pout) / 1e6
    return round(cost * BATCH_DISCOUNT if route == "batch" else cost, _DIGITS)


def append_entry(ledger: Path, *, command: str, run_id: str | None, model: str, route: str,
                 usage: dict | None) -> dict | None:
    """Append one paid call. A call that returned no usage (e.g. a raised network error) adds
    no line: its cost is unknown, and its run record keeps the failure."""
    if usage is None:
        return None
    tin, tout = _tokens(usage)
    entry = {"ts": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ"), "command": command,
             "run_id": run_id, "model": model, "route": route, "input_tokens": tin,
             "output_tokens": tout, "cost_usd": call_cost(model, usage, route),
             "price_source": PRICES_USD_PER_MTOK[model][2]}
    ledger = Path(ledger)
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with ledger.open("a") as f:
        f.write(json.dumps(entry) + "\n")
        f.flush()
    return entry


def append_priced_entry(ledger: Path, *, command: str, run_id: str | None, model: str,
                        route: str, usage: dict | None, cost_usd: float, price_source: str,
                        extra: dict | None = None) -> dict | None:
    """Append one paid call whose cost the caller already priced (e.g. a provider-reported
    cost). Same line shape as `append_entry` plus `extra`; no usage means no line."""
    if usage is None:
        return None
    tin, tout = _tokens(usage)
    entry = {"ts": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ"), "command": command,
             "run_id": run_id, "model": model, "route": route, "input_tokens": tin,
             "output_tokens": tout, "cost_usd": round(cost_usd, _DIGITS),
             "price_source": price_source, **(extra or {})}
    ledger = Path(ledger)
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with ledger.open("a") as f:
        f.write(json.dumps(entry) + "\n")
        f.flush()
    return entry


def ledger_total(ledger: Path) -> float:
    ledger = Path(ledger)
    if not ledger.exists():
        return 0.0
    return round(sum(json.loads(line)["cost_usd"] for line in ledger.read_text().splitlines()
                     if line.strip()), _DIGITS)


def remaining(cap_usd: float, ledger: Path) -> float:
    return round(cap_usd - ledger_total(ledger), _DIGITS)


def preflight(*, command: str, calls: int, estimated_usd: float, cap_usd: float, ledger: Path,
              confirm_spend: bool, details: dict | None = None) -> None:
    """Print the plan before any request; raise SpendRefused if the command must not start."""
    total = ledger_total(ledger)
    left = round(cap_usd - total, _DIGITS)
    print(json.dumps({"command": command, "planned_calls": calls,
                      "estimated_cost_usd": estimated_usd, "study_cap_usd": cap_usd,
                      "ledger_total_usd": total, "remaining_usd": left, **(details or {})},
                     indent=2), flush=True)
    if estimated_usd > left:
        raise SpendRefused(f"{command}: estimated cost US$ {estimated_usd:.4f} exceeds the "
                           f"remaining budget US$ {left:.4f} (study cap US$ {cap_usd:.2f} "
                           f"minus ledger total US$ {total:.4f})")
    if not confirm_spend:
        raise SpendRefused(f"{command} sends paid API requests; re-run with --confirm-spend "
                           f"after checking the estimate above")


@dataclass
class SpendGuard:
    """Checked before every paid request; records every completed one.

    The limit is the lower of the study cap and --max-spend-usd, both compared with the
    ledger total (EXEC-07). The ledger is re-read on every check, so spend written by other
    commands counts too.
    """

    ledger: Path
    cap_usd: float
    command: str
    run_id: str | None = None
    max_spend_usd: float | None = None

    @property
    def limit_usd(self) -> float:
        return self.cap_usd if self.max_spend_usd is None \
            else min(self.cap_usd, self.max_spend_usd)

    def check(self) -> None:
        total = ledger_total(self.ledger)
        if total >= self.limit_usd:
            raise SpendStop(f"{self.command}: ledger total US$ {total:.4f} reached the limit "
                            f"US$ {self.limit_usd:.4f}; no further requests are sent")

    def record(self, model: str, usage: dict | None, route: str = "sync") -> dict | None:
        """Never refuses: calls already in flight when the stop fires are still recorded."""
        return append_entry(self.ledger, command=self.command, run_id=self.run_id, model=model,
                            route=route, usage=usage)

    def status(self) -> dict:
        total = ledger_total(self.ledger)
        return {"ledger_total_usd": total, "limit_usd": self.limit_usd,
                "study_cap_usd": self.cap_usd, "max_spend_usd": self.max_spend_usd,
                "overshoot_usd": round(max(0.0, total - self.limit_usd), _DIGITS)}
