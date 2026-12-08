"""CORP-05: explicit printed revision dates only; never inferred from download time."""

from glp1rag.extract import all_revision_dates, find_version_date


def test_two_digit_month():
    assert find_version_date("... Revised: 05/2026\n...") == "05/2026"


def test_single_digit_month_is_zero_padded():
    assert find_version_date("Revised: 1/2026") == "01/2026"


def test_no_revision_statement_is_unknown():
    assert find_version_date("HIGHLIGHTS OF PRESCRIBING INFORMATION") == "unknown"


def test_first_statement_wins_and_all_are_listed():
    text = "Highlights ... Revised: 05/2026 ... Instructions for Use ... Revised: 01/2025"
    assert find_version_date(text) == "05/2026"
    assert all_revision_dates(text) == ["05/2026", "01/2025"]


def test_revised_without_colon_is_accepted():
    assert find_version_date("Revised 06/2026") == "06/2026"


def test_invalid_month_is_ignored():
    assert find_version_date("Revised: 13/2026") == "unknown"
