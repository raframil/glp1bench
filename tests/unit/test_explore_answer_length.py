"""Offline test of the answer-length measure in scripts/explore_answer_length.py (plan D4)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from explore_answer_length import answer_words  # noqa: E402


def test_markers_are_stripped_before_counting():
    assert answer_words("Take it within 5 days [E1]. Then resume [E2, E3].") == 7


def test_brackets_without_an_evidence_label_count_as_words():
    assert answer_words("Call your doctor [if needed].") == 5


def test_empty_and_missing_answers_have_length_zero():
    assert answer_words("") == 0
    assert answer_words(None) == 0
