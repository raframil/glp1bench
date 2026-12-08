"""Offline tests of the t-interval arithmetic in scripts/explore_t_intervals.py (plan D9)."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from explore_t_intervals import entries, excludes_zero, recompute, t_critical  # noqa: E402


def test_t_critical_values():
    assert t_critical(19) == pytest.approx(2.093024, abs=1e-6)
    assert t_critical(11) == pytest.approx(2.200985, abs=1e-6)
    assert t_critical(100000) == pytest.approx(1.959964, abs=1e-4)


def test_excludes_zero():
    assert excludes_zero([0.01, 0.3]) and excludes_zero([-0.3, -0.01])
    assert not excludes_zero([-0.01, 0.3])


def test_df_is_the_smaller_cluster_count_minus_one_and_widening_can_cover_zero():
    se, est = 0.05, 0.1
    entry = {"estimate": est, "se_two_way": se, "clusters": {"trajectory": 12, "question": 18},
             "ci95_two_way": [est - 1.959964 * se, est + 1.959964 * se]}
    out = recompute(entry)
    assert out["df"] == 11
    assert out["ci95_t"][0] == pytest.approx(est - t_critical(11) * se)
    assert out["excludes_zero_normal"] and not out["excludes_zero_t"] and out["changed"]


def test_entries_walk_the_primary_and_split_intervals():
    c = {"estimate": 0.0, "se_two_way": 0.1, "clusters": {"trajectory": 2, "question": 3},
         "ci95_two_way": [-0.2, 0.2]}
    split = {"n_encounters": 2, "per_arm": {}, "L10_minus_L00": c}
    report = {"judges": {"j": {"contrasts": {"interaction": c},
                               "hit_rules": {"chunk": {"n_hit": 1, "hit": split,
                                                       "miss": split}}}}}
    got = [(j, s, n) for j, s, n, _ in entries(report)]
    assert got == [("j", "primary", "interaction"), ("j", "chunk_hit", "L10_minus_L00"),
                   ("j", "chunk_miss", "L10_minus_L00")]
