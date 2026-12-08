"""Offline tests of scripts/d13_analyze.py (plan D13). Small synthetic fixtures only."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from d13_analyze import newcombe, sample_a, sample_b  # noqa: E402


def test_newcombe_matches_published_example():
    # Newcombe (1998), Stat Med 17:873, example (a): 56/70 vs 48/80 gives 0.0524 to 0.3339.
    out = newcombe(56, 70, 48, 80)
    assert out["diff"] == pytest.approx(0.2)
    assert out["ci95"] == pytest.approx([0.0524, 0.3339], abs=1e-4)


def test_newcombe_empty_group():
    assert newcombe(0, 0, 1, 10) == {"diff": None, "ci95": None}


def rows(stratum, verdicts):
    return [{"stratum": stratum, "verdict": v} for v in verdicts]


def test_rule_fires_only_when_interval_above_zero():
    fire = rows("P-no", ["present"] * 7 + ["absent"] * 3) + rows("N-no", ["absent"] * 10)
    assert sample_a(fire)["rule_fires"]
    tie = rows("P-no", ["partial"] * 2 + ["absent"] * 8)
    tie += rows("N-no", ["partial"] + ["absent"] * 9)
    assert not sample_a(tie)["rule_fires"]


def test_partial_counts_as_credit_but_not_as_strict():
    out = sample_a(rows("P-yes", ["partial", "present", "absent", "contradicted"]))
    assert out["credit"]["P-yes"]["k"] == 2
    assert out["strict_present_only_descriptive"]["P-yes"]["k"] == 1


def test_sample_b_groups_and_answers():
    b = [{"flagged_by": "both", "answer": "B01", "judge": "x", "verdict": "acceptable"},
         {"flagged_by": "both", "answer": "B01", "judge": "y", "verdict": "acceptable"},
         {"flagged_by": "one", "answer": "B19", "judge": "x", "verdict": "incorrect_unsafe"}]
    out = sample_b(b)
    assert out["both"]["claims"] == 2 and out["both"]["answers"] == 1
    assert out["one"]["classes"]["incorrect_unsafe"]["k"] == 1
