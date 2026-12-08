"""Offline tests of scripts/check_claims.py (the numbers script of the camera-ready).

The LaTeX text, the manifest entries and the source files are small fixtures written for the
test, in a temporary folder. No file of the repository is read.
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import check_claims as c  # noqa: E402

TEX = r"""\documentclass{acmart}
\setlength{\tabcolsep}{3pt} \acmYear{2027}
\begin{document}
The gain was $+0.20$ [$+0.08$, $+0.33$] on 48 encounters (95\% CI), % a comment with 99
and $-0.13$ under Opus 5.5 in arm L01 of test-F12-01-e1 (Table~\ref{tab:x2}; RQ1; GLP-1).
Recall was 28\% over 3{,}000 tokens on 2026-06-24.
\begin{tabular}{@{}lll@{}}
A & 3 (3) & 0.00 \\[2pt]
\end{tabular}
\begin{tikzpicture} \draw (0,0) -- (12,7); \end{tikzpicture}
\end{document}
"""
PATTERNS = [{"pattern": r"Opus 5\.5", "reason": "model name"},
            {"pattern": r"95\\%(?= CI)", "reason": "confidence level"}]


def source(tex: str = TEX, name: str = "main.tex") -> c.Source:
    return c.read_source(name, tex, PATTERNS)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    frozen = tmp_path / "runs/frozen/a"
    frozen.mkdir(parents=True)
    (frozen / "report.json").write_text(json.dumps(
        {"contrasts": {"L01_minus_L00": {"estimate": 0.1979, "ci95": [0.0784, 0.33]}},
         "recall": 0.285, "n": 48, "budget": 3000, "tie": -0.125}))
    (frozen / "contrasts.csv").write_text("contrast,outcome,estimate\nx,acceptable,0.1979\n"
                                          "y,acceptable,-0.5\n")
    (frozen / "rows.jsonl").write_text('{"arm": "L00", "n": {"k": 1}}\n{"arm": "L01"}\n'
                                       '{"arm": "L01"}\n')
    for name, label in (("labelled", "EXPLORATORY post hoc"), ("bare", None)):
        d = tmp_path / "runs/exploratory" / name
        d.mkdir(parents=True)
        (d / "report.json").write_text(json.dumps({"label": label, "value": 3} if label
                                                  else {"value": 3}))
    (tmp_path / "config").mkdir()
    (tmp_path / "config/final.toml").write_text('[generation]\nmax_tokens = 3000\n')
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/x.json").write_text('{"v": 1}')
    return tmp_path


def src(file: str, *key, **more) -> dict:
    return {"file": file, "key": list(key), **more}


REPORT = "runs/frozen/a/report.json"


# ---- reading the LaTeX source --------------------------------------------------------------------

def test_tokens_skip_comments_preamble_structure_identifiers_and_patterns():
    texts = [t.text for t in source().tokens]
    assert texts == ["+0.20", "+0.08", "+0.33", "48", "-0.13", "28", "3,000", "2026-06-24",
                     "3", "3", "0.00"]


def test_hidden_numbers_are_counted_by_reason():
    assert source().hidden == {"model name": 1, "confidence level": 1}


def test_a_sign_belongs_to_the_number_only_in_math_mode():
    s = source("\\begin{document}\nfrom 4--11 events, $-0.5$ and L11$-$L01 and top-6\n")
    assert [t.text for t in s.tokens] == ["4", "11", "-0.5", "6"]


def test_the_text_argument_of_a_structural_command_is_still_text():
    s = source("\\begin{document}\n\\begin{table}[h]\n\\multicolumn{3}{l}{All 48 encounters} & "
               "\\multicolumn{2}{c}{Hits (26)} \\\\ \\cmidrule(lr){2-4} \\cmidrule{5-7}\n"
               "\\rule{0pt}{12pt} \\href{http://x/9}{page 7} \\vspace{3pt} 5 left\n")
    assert [t.text for t in s.tokens] == ["48", "26", "7", "5"]


def test_expressions_can_take_a_power():
    assert c.evaluate("1 - 0.05 ** (1 / n)", {"n": 12}) == pytest.approx(0.2209, abs=1e-4)


def test_thousands_are_one_number_with_a_comma_or_a_braced_comma():
    s = source("\\begin{document}\nwithin 3,000 tokens, 32{,}000 more, arms 1,2 and 10,20,300\n")
    assert [t.text for t in s.tokens] == ["3,000", "32,000", "1", "2", "10", "20,300"]


def test_expressions_can_slice_convert_and_count():
    assert c.evaluate("int(d[8:10])", {"d": "2026-10-01T00:53"}) == 1
    assert c.evaluate("d[0:4]", {"d": "2026-09-30"}) == "2026"
    assert c.evaluate("count(xs, 'a') + len(str(n))", {"xs": ["a", "b", "a"], "n": 10}) == 4


def test_a_number_at_the_start_of_a_line_is_a_number():
    s = source("\\begin{document}\nthe judge caught\n65 of 66 errors in arm\nL01 and\n7 more\n")
    assert [t.text for t in s.tokens] == ["65", "66", "7"]


def test_line_numbers_and_context_come_from_the_file():
    s = source()
    t = next(t for t in s.tokens if t.text == "28")
    assert s.line(t.start) == 6 and "Recall was 28" in s.context(t)


def test_an_anchor_is_found_across_line_breaks_and_must_be_unambiguous():
    a, b = source(), source("\\begin{document}\nAlso 48 encounters here.\n", "supplement.tex")
    found, start, end = c.find_anchor([a, b], "on 48 encounters (95\\% CI), and $-0.13$", None)
    assert found is a and a.text[start:end].startswith("on 48") and "\n" in a.text[start:end]
    with pytest.raises(c.ClaimError, match="2 times"):
        c.find_anchor([a, b], "48 encounters", None)
    assert c.find_anchor([a, b], "48 encounters", 2)[0] is b
    with pytest.raises(c.ClaimError, match="not found"):
        c.find_anchor([a, b], "49 encounters", None)


# ---- sources and formats -------------------------------------------------------------------------

def test_render_rounds_half_away_from_zero_and_formats_like_the_paper():
    assert c.render(0.1979, "+2") == "+0.20" and c.render(-0.125, "+2") == "-0.13"
    assert c.render(0.125, "2") == "0.13" and c.render(-0.004, "+2") == "0.00"
    assert c.render(0.285, "%0") == "29" and c.render(0.2849, "%0") == "28"
    assert c.render(3000, "0,") == "3,000" and c.render(48, "0") == "48"
    assert c.render(0.876, "%1") == "87.6" and c.render("2026-06-24", "text") == "2026-06-24"
    with pytest.raises(c.ClaimError):
        c.render(True, "0")
    with pytest.raises(c.ClaimError):
        c.render(0.5, "two decimals")


def test_loader_resolves_json_csv_jsonl_toml_counts_and_expressions(root):
    load = c.Loader(root)
    assert load.resolve(src(REPORT, "contrasts", "L01_minus_L00", "ci95", 1)) == (0.33,
                                                                                {"frozen"})
    row = {"file": "runs/frozen/a/contrasts.csv", "where": {"contrast": "y"},
           "key": ["estimate"]}
    assert load.resolve(row) == ("-0.5", {"frozen"})
    assert load.resolve({"file": "runs/frozen/a/rows.jsonl", "count": {"arm": "L01"}})[0] == 2
    assert load.resolve({"file": "runs/frozen/a/rows.jsonl", "where": {"n/k": 1},
                         "key": ["arm"]})[0] == "L00"
    assert load.resolve(src("config/final.toml", "generation", "max_tokens")) == (
        3000, {"configuration"})
    expr = {"expr": "(hi - lo) / 2", "args": {
        "hi": src(REPORT, "contrasts", "L01_minus_L00", "ci95", 1),
        "lo": src("runs/exploratory/labelled/report.json", "value")}}
    value, kinds = load.resolve(expr)
    assert value == pytest.approx((0.33 - 3) / 2) and kinds == {"frozen", "exploratory"}
    assert load.resolve({"cited": "tan2024", "value": 17}) == (17, {"cited"})
    dates = {"file": "runs/frozen/a/rows.jsonl", "collect": "*/arm", "where": {"arm": "L01"}}
    assert load.resolve(dates) == (["L01", "L01"], {"frozen"})
    widths = {"expr": "max(halfwidths(xs))", "args": {
        "xs": {"file": REPORT, "collect": "contrasts/*/ci95"}}}
    assert load.resolve(widths)[0] == pytest.approx((0.33 - 0.0784) / 2)
    assert c.evaluate("len(set(xs)) + min(lens(ys))", {"xs": [1, 1, 2], "ys": [[1], []]}) == 2
    assert c.gather({"a": [{"b": 1}, {"b": 2}]}, ["a", "1", "b"]) == [2]


def test_rows_can_be_a_list_inside_a_json_file(root):
    (root / "runs/frozen/a/nested.json").write_text(json.dumps(
        {"rows": [{"arm": "L10", "author": "yes"}, {"arm": "L11", "author": "no"},
                  {"arm": "L00", "author": "yes"}]}))
    load = c.Loader(root)
    nested = {"file": "runs/frozen/a/nested.json", "at": ["rows"]}
    assert load.resolve({**nested, "count": {"arm": {"in": ["L10", "L11"]}}})[0] == 2
    assert load.resolve({**nested, "count": {"arm": {"in": ["L10", "L11"]},
                                             "author": "yes"}})[0] == 1
    assert load.resolve({**nested, "where": {"arm": "L00"}, "key": ["author"]})[0] == "yes"


def test_a_constant_in_code_is_read_by_a_pattern_found_exactly_once(root):
    (root / "src").mkdir()
    (root / "src" / "scoring.py").write_text('WEIGHTS = {"present": 1.0, "partial": 0.5}\nK = 6\n')
    load = c.Loader(root)
    code = "src/scoring.py"
    assert load.resolve({"file": code, "pattern": r'"partial": ([\d.]+)'}) == (0.5,
                                                                             {"configuration"})
    assert load.resolve({"file": code, "pattern": r"K = (\d+)"})[0] == 6
    with pytest.raises(c.ClaimError, match="found 2 times"):
        load.resolve({"file": code, "pattern": r'": ([\d.]+)'})
    with pytest.raises(c.ClaimError, match="give a `pattern`"):
        load.resolve({"file": code, "key": ["K"]})


def test_where_conditions_and_the_bibliography_check(root):
    load = c.Loader(root, bib_keys={"tan2025"})
    rows = "runs/frozen/a/rows.jsonl"

    def count(**arm) -> int:
        return load.resolve({"file": rows, "count": {"arm": arm}})[0]
    assert count(prefix="L0") == 3
    assert count(prefix="L", not_in=["L00"]) == 2
    assert count(**{"in": ["L00"]}, not_prefix="X") == 1
    assert count(not_prefix="L0") == 0
    with pytest.raises(c.ClaimError, match="unknown condition"):
        load.resolve({"file": rows, "count": {"arm": {"like": "L%"}}})
    assert load.resolve({"cited": "tan2025", "value": 17}) == (17, {"cited"})
    with pytest.raises(c.ClaimError, match="not in the bibliography"):
        load.resolve({"cited": "nobody2020", "value": 17})


def test_loader_refuses_other_roots_unlabelled_records_and_ambiguous_rows(root):
    load = c.Loader(root)
    with pytest.raises(c.ClaimError, match="outside the allowed roots"):
        load.resolve(src("docs/x.json", "v"))
    with pytest.raises(c.ClaimError, match="without a label"):
        load.resolve(src("runs/exploratory/bare/report.json", "value"))
    with pytest.raises(c.ClaimError, match="2 rows"):
        load.resolve({"file": "runs/frozen/a/contrasts.csv", "where": {"outcome": "acceptable"},
                      "key": ["estimate"]})


def test_a_file_in_a_subfolder_of_a_labelled_run_is_labelled(root):
    for name in ("labelled", "bare"):
        sub = root / "runs/exploratory" / name / "judgments"
        sub.mkdir()
        (sub / "j.jsonl").write_text('{"verdicts": {"a": 1, "b": 2}}\n{"verdicts": {"c": 3}}\n')
    load = c.Loader(root)
    inside = {"expr": "sum(lens(xs))", "args": {"xs": {
        "file": "runs/exploratory/labelled/judgments/j.jsonl", "collect": "*/verdicts"}}}
    assert load.resolve(inside) == (3, {"exploratory"})
    with pytest.raises(c.ClaimError, match="without a label"):
        load.resolve({"file": "runs/exploratory/bare/judgments/j.jsonl", "count": {}})


def test_expressions_are_arithmetic_only():
    assert c.evaluate("abs(a - b) + len(xs)", {"a": 1, "b": 3, "xs": [1, 2]}) == 4
    for bad in ("__import__('os')", "a.real", "open('x')", "[x for x in a]", "lambda: 1"):
        with pytest.raises(c.ClaimError):
            c.evaluate(bad, {"a": 1})


# ---- the check -----------------------------------------------------------------------------------

def entry(id_, anchor, tokens, status="PRE-SPECIFIED", **more):
    return {"id": id_, "anchor": anchor, "status": status, "tokens": tokens, "_where": "t:1",
            **more}


def tok(text, source=None, fmt="+2", **more):
    return {"text": text, **({"source": source, "format": fmt} if source else {}), **more}


GAIN = entry("gain", "The gain was $+0.20$ [$+0.08$, $+0.33$] on 48 encounters", [
    tok("+0.20", src(REPORT, "contrasts", "L01_minus_L00", "estimate")),
    tok("+0.08", src(REPORT, "contrasts", "L01_minus_L00", "ci95", 0)),
    tok("+0.33", src(REPORT, "contrasts", "L01_minus_L00", "ci95", 1)),
    tok("48", src(REPORT, "n"), "0")])
REST = [
    entry("tie", "and $-0.13$ under", [tok("-0.13", src(REPORT, "tie"), auto=True)]),
    entry("recall", "Recall was 28\\% over 3{,}000 tokens on 2026-06-24.", [
        tok("28", src(REPORT, "recall"), "%0"),
        tok("3,000", src("config/final.toml", "generation", "max_tokens"), "0,"),
        tok("2026-06-24", ignore="date of the fixture")], status="INPUT"),
    entry("table", "A & 3 (3) & 0.00", [
        tok("3", src("runs/exploratory/labelled/report.json", "value"), "0"),
        tok("3", unsourced="owner statement"), tok("0.00")], status="POST-HOC")]


def test_check_counts_by_kind_and_fails_on_what_is_not_mapped(root):
    out = c.check([source()], [GAIN, *REST], c.Loader(root))
    s = out["summary"]["main.tex"]
    assert s["tokens"] == 11
    # recall 0.285 prints as 29, not as the 28 of the text: a mismatch
    assert s["mapped_ok_by_kind"] == {"frozen": 5, "configuration": 1, "exploratory": 1}
    assert s["mapped_ok_seeded_by_value_search"] == 1
    assert (s["not_a_claim"], s["mismatch"], s["unsourced"], s["to_map"], s["unmapped"]) == (
        1, 1, 1, 1, 0)
    assert out["passed"] is False
    assert [(f["text"], f["result"]) for f in out["failures"]] == [
        ("28", "mismatch"), ("3", "unsourced"), ("0.00", "todo")]
    assert out["failures"][0]["computed"] == "29"


def test_a_complete_manifest_passes(root):
    fixed = [entry("recall", "Recall was 28\\% over 3{,}000 tokens on 2026-06-24.", [
        tok("28", {"expr": "r - 0.005", "args": {"r": src(REPORT, "recall")}}, "%0"),
        tok("3,000", src(REPORT, "budget"), "0,"), tok("2026-06-24", ignore="date")],
        status="INPUT"),
        entry("table", "A & 3 (3) & 0.00", [tok("3", ignore="x"), tok("3", ignore="x"),
                                            tok("0.00", ignore="x")], status="NOT-A-CLAIM")]
    out = c.check([source()], [GAIN, REST[0], *fixed], c.Loader(root))
    assert out["passed"] is True and out["unmapped"] == [] and out["failures"] == []


def test_uncovered_tokens_are_listed_with_their_line(root):
    out = c.check([source()], [GAIN], c.Loader(root))
    assert out["passed"] is False
    assert [(u["line"], u["text"]) for u in out["unmapped"]][:2] == [(5, "-0.13"), (6, "28")]
    assert out["summary"]["main.tex"]["unmapped"] == 7


def test_entry_problems_are_reported_not_raised(root):
    changed = entry("gain2", "The gain was $+0.20$ [$+0.08$, $+0.33$]", [tok("+0.20")])
    missing = entry("gone", "This sentence was cut.", [tok("1")])
    bad_status = entry("bad", "and $-0.13$ under", [tok("-0.13")], status="FINAL")
    twice = [entry("tie", "and $-0.13$ under", [tok("-0.13", ignore="x")]),
             entry("tie-again", "$-0.13$ under Opus", [tok("-0.13", ignore="x")])]
    out = c.check([source()], [changed, missing, bad_status, *twice], c.Loader(root))
    problems = {p["entry"]: p["problem"] for p in out["entry_problems"]}
    assert "differ from the entry" in problems["gain2"]
    assert "anchor not found" in problems["gone"]
    assert "status must be" in problems["bad"]
    assert "also covered by tie" in problems["tie-again"]
    assert out["passed"] is False


def test_a_number_in_a_quotation_is_checked_against_the_record(root):
    (root / "runs/frozen/a/answers.jsonl").write_text(
        '{"id": "r1", "answer": "Use the pen\\nwithin 56 days of first use; 1,000 units."}\n')
    rec = {"file": "runs/frozen/a/answers.jsonl", "where": {"id": "r1"}, "key": ["answer"]}
    tex = "\\begin{document}\nThe answer said ``within 56 days of first use'' and 1{,}000 units.\n"
    def run(text56):
        e = entry("q", "``within 56 days of first use'' and 1{,}000 units", [
            {"text": "56", "quoted": {**rec, "text": text56}},
            {"text": "1,000", "quoted": {**rec, "text": "1,000 units"}}], status="INPUT")
        return c.check([source(tex)], [e], c.Loader(root))
    ok = run("pen within 56 days")  # the line break of the record is whitespace
    assert ok["passed"] and ok["summary"]["main.tex"]["mapped_ok_by_kind"] == {"quoted record": 2}
    assert [f["result"] for f in run("within 65 days")["failures"]] == ["mismatch"]
    assert [f["result"] for f in run("of first use")["failures"]] == ["mismatch"]  # no number in it


def test_repeated_ids_and_a_source_error_fail(root):
    dup = [entry("a", "and $-0.13$ under", [tok("-0.13", ignore="x")]),
           entry("a", "on 48 encounters", [tok("48", ignore="x")])]
    out = c.check([source()], dup, c.Loader(root))
    assert len(out["entry_problems"]) == 2
    broken = entry("b", "and $-0.13$ under", [tok("-0.13", src(REPORT, "no", "such", "key"))])
    out = c.check([source()], [broken], c.Loader(root))
    assert out["failures"][0]["result"] == "error" and "KeyError" in out["failures"][0]["detail"]


def test_a_path_command_hides_a_dated_report_path_and_a_versioned_model_id():
    patterns = json.loads((Path(__file__).resolve().parents[2]
                           / "scripts/claims/ignore.json").read_text())
    tex = (
        "\\begin{document}\n"
        "See \\path{runs/exploratory/retrieval-variants-2026-10-13/report.json}\n"
        "and (\\path{z-ai/glm-5.3-flash}).\n"
        "The gain was 0.20.\n"
        "\\end{document}\n")
    src = c.read_source("supplement.tex", tex, patterns)
    assert [t.text for t in src.tokens] == ["0.20"]


def test_read_manifest_reads_every_jsonl_file_and_the_patterns(tmp_path):
    (tmp_path / "b.jsonl").write_text('{"id": "b1"}\n\n{"id": "b2"}\n')
    (tmp_path / "a.jsonl").write_text('{"id": "a1"}\n')
    (tmp_path / "ignore.json").write_text(json.dumps(PATTERNS))
    entries, patterns = c.read_manifest(tmp_path)
    assert [(e["id"], e["_where"]) for e in entries] == [("a1", "a.jsonl:1"), ("b1", "b.jsonl:1"),
                                                         ("b2", "b.jsonl:3")]
    assert patterns == PATTERNS
