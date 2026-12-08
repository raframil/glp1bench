"""Offline tests of the D13 review application and the ratings export (plan D13-T, D13-R).

Texts, review rows and rating rows are small synthetic fixtures written for the test; no request
is sent to Supabase or to any model provider.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from d13_apply_review import check_review, reviewed_mapping  # noqa: E402
from d13_export_ratings import anonymise, headers, latest  # noqa: E402

from glp1rag.translation import text_key  # noqa: E402

SOURCES = ["Says to stop.", "Call your doctor."]
DONE = {text_key(s): {"source_key": text_key(s), "source": s, "translation": t}
        for s, t in zip(SOURCES, ["Ele diz para parar.", "Ligue para o seu médico."], strict=True)}


def row(source, decision, corrected=""):
    return {"source_key": text_key(source), "decision": decision, "corrected": corrected}


def test_complete_review_applies_corrections_and_logs_them():
    rows = [row(SOURCES[0], "corrected", "Afirma que deve parar."), row(SOURCES[1], " OK ")]
    assert check_review(rows, DONE, SOURCES) == []
    mapping, corrections = reviewed_mapping(rows, DONE)
    assert mapping[text_key(SOURCES[0])] == "Afirma que deve parar."
    assert mapping[text_key(SOURCES[1])] == "Ligue para o seu médico."
    assert corrections == [{"source_key": text_key(SOURCES[0]), "source": SOURCES[0],
                            "before": "Ele diz para parar.", "after": "Afirma que deve parar."}]


def test_incomplete_review_is_refused():
    rows = [row(SOURCES[0], ""), row(SOURCES[0], "corrected")]
    problems = check_review(rows, DONE, SOURCES)
    assert any("is not ok or corrected" in p for p in problems)
    assert any("duplicate row" in p for p in problems)
    assert any("corrected without a corrected text" in p for p in problems)
    assert any("source not in review.csv" in p for p in problems)
    assert check_review([row(SOURCES[0], "ok", "x"), row(SOURCES[1], "ok")], DONE, SOURCES)


def rating(id_, user, unit, verdict, sha="a" * 64):
    return {"id": id_, "user_id": user, "items_sha256": sha, "sample": unit[0], "unit_id": unit,
            "verdict": verdict, "unclear": False, "comment": "", "seconds": 5}


def test_export_pseudonymises_and_keeps_the_last_row_per_unit():
    ratings = [rating(3, "u-b", "A01", "absent"), rating(1, "u-a", "A01", "present"),
               rating(2, "u-a", "A01", "partial"), rating(4, "u-a", "B01-1", "acceptable")]
    profiles = [{"user_id": "u-a", "profession": "nurse", "years_practice": 9},
                {"user_id": "u-z", "profession": "never rated", "years_practice": 1}]
    rows, raters = anonymise(ratings, profiles)
    assert [r["rater"] for r in rows] == ["R1", "R1", "R2", "R1"]
    assert all("user_id" not in r for r in rows)
    assert raters == {"R1": {"profession": "nurse", "years_practice": 9}}
    final = latest(rows)
    assert [(r["rater"], r["unit_id"], r["verdict"]) for r in final] == [
        ("R1", "A01", "partial"), ("R1", "B01-1", "acceptable"), ("R2", "A01", "absent")]


def test_secret_key_headers():
    assert headers("sb_secret_x") == {"apikey": "sb_secret_x", "Accept": "application/json"}
    assert headers("eyJ.jwt")["Authorization"] == "Bearer eyJ.jwt"


def test_scope_keeps_the_first_answers_of_each_flag_group_in_screen_order():
    from d13_scope import select_b

    key_b = [{"id": f"B{n:02d}", "flagged_by": g}
             for n, g in enumerate(["both", "one", "both", "one", "one", "both"], 1)]
    assert select_b(key_b, {"both": 2, "one": 2}) == ["B01", "B02", "B03", "B04"]
    assert select_b(key_b, {"both": 5, "one": 1}) == ["B01", "B02", "B03", "B06"]


def test_rules_review_decides_every_text_and_logs_the_rule():
    from d13_apply_review import rules_review

    done = {text_key(s): {"source_key": text_key(s), "source": s, "translation": t}
            for s, t in [("Says to stop.", "Ele diz para parar."), ("Hi.", "Oi.")]}
    rows = rules_review(done, ["Says to stop.", "Hi."])
    assert [(r["decision"], r["basis"]) for r in rows] == [("corrected", "says"),
                                                           ("ok", "as translated")]
    assert rows[0]["corrected"] == "Diz para parar."
    assert check_review(rows, done, ["Says to stop.", "Hi."]) == []
