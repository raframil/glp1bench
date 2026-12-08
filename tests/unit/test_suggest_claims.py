"""Offline tests of scripts/suggest_claims.py (the seeder of the claims manifest).

The LaTeX text and the source files are small fixtures in a temporary folder. No file of the
repository is read.
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import check_claims as c  # noqa: E402
import suggest_claims as s  # noqa: E402

TEX = r"""\begin{document}
The gain was $+0.20$ [$+0.08$, $+0.33$] and the cost 0.31 over 192 answers and 7 cases.
%% Source: runs/frozen/a/report.json (contrasts).

\begin{tabular}{@{}lll@{}}
L00 & 0.58 & 0.46 \\
L10 & 0.81 & 0.79 \\
\end{tabular}
%% Source: runs/exploratory/b (per_arm).

A lone 0.99 with no source file that holds it.

There were 48 encounters in this study, which is a sentence about the fixture and no more.
%% Source: runs/frozen/a/report.json (n).

1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1
\end{document}
"""


@pytest.fixture
def root(tmp_path: Path) -> Path:
    a = tmp_path / "runs/frozen/a"
    a.mkdir(parents=True)
    (a / "report.json").write_text(json.dumps({
        "contrasts": {"gain": {"estimate": 0.1979, "ci95": [0.0784, 0.33]},
                      "other": {"estimate": 0.2, "ci95": [0.01, 0.5]}},
        "cost": 0.3125, "answers": 192, "cases": 7, "n": 48, "m": 48}))
    b = tmp_path / "runs/exploratory/b"
    b.mkdir(parents=True)
    (b / "report.json").write_text(json.dumps({
        "label": "EXPLORATORY post hoc split",
        "judges": {"p": {"per_arm": {"L00": 0.577, "L10": 0.808, "L01": 0.808}},
                   "q": {"per_arm": {"L00": 0.462, "L10": 0.788, "L01": 0.577}}}}))
    return tmp_path


def seeded(root: Path) -> tuple[list[dict], list[c.Source]]:
    sources = [c.read_source("main.tex", TEX, []),
               c.read_source("supplement.tex", "\\begin{document}\n\\end{document}\n", [])]
    return s.seed(sources, {"main.tex": TEX, "supplement.tex": ""}, set(),
                  c.Loader(root)), sources


def tokens(entries: list[dict]) -> dict[str, list[dict]]:
    out = {}
    for e in entries:
        for t in e["tokens"]:
            out.setdefault(t["text"], []).append({**t, "status": e["status"]})
    return out


def test_formats_follow_the_shape_of_the_printed_number():
    assert s.formats("+0.20") == ["+2"] and s.formats("-1") == ["+0"]
    assert s.formats("0.58") == ["2"] and s.formats("0.00") == ["2", "+2"]
    assert s.formats("28") == ["0", "%0"] and s.formats("3,000") == ["0,"]
    assert s.formats("87.6") == ["1", "%1"]


def test_comment_groups_join_wrapped_paths_and_expand_folders(root):
    raw = "text\n%% Source: runs/frozen/a/\n%% report.json and runs/exploratory/b (x)\nmore\n"
    (start, end, paths), = s.comment_groups(raw)
    assert raw[start:end].startswith("%% Source") and raw[end:] == "more\n"
    assert paths == ["runs/frozen/a/report.json", "runs/exploratory/b"]
    assert s.expand(paths, root) == ["runs/frozen/a/report.json",
                                     "runs/exploratory/b/report.json"]
    assert s.expand(["runs/frozen/none.json"], root) == []


def test_an_interval_is_mapped_to_the_one_node_that_prints_all_three(root):
    by_text = tokens(seeded(root)[0])
    gain = by_text["+0.20"][0]
    assert gain["auto"] == "interval" and gain["format"] == "+2" and "n_nodes" not in gain
    assert gain["source"] == {"file": "runs/frozen/a/report.json",
                              "key": ["contrasts", "gain", "estimate"]}
    assert by_text["+0.33"][0]["source"]["key"] == ["contrasts", "gain", "ci95", 1]
    assert gain["status"] == "PRE-SPECIFIED"


def test_a_lone_match_is_trusted_for_decimals_and_never_for_whole_numbers(root):
    by_text = tokens(seeded(root)[0])
    assert by_text["0.31"][0]["auto"] == "unique"
    many = by_text["192"][0]
    assert "source" not in many and many["candidates"] == ["runs/frozen/a/report.json:answers"]
    seven = by_text["7"][0]
    assert "source" not in seven and seven["n_candidates"] == 1
    assert seven["candidates"] == ["runs/frozen/a/report.json:cases"]


def test_table_cells_are_mapped_by_the_row_label_and_their_neighbours(root):
    by_text = tokens(seeded(root)[0])
    # 0.58 prints from two values (p.L00 and q.L01); q.L01 lines up with three neighbours and
    # p.L00 with two, but the row is named L00
    cell = by_text["0.58"][0]
    # a proposal for a person, not a source: the checker does not count it
    assert "source" not in cell and "auto" not in cell and cell["n_candidates"] == 2
    assert cell["proposal"]["source"]["key"] == ["judges", "p", "per_arm", "L00"]
    lone = by_text["0.79"][0]  # one value prints as 0.79: a source
    assert lone["auto"] == "unique" and lone["source"]["key"] == ["judges", "q", "per_arm", "L10"]
    assert lone["status"] == "POST-HOC"  # from the label of the exploratory record


def test_what_cannot_be_decided_is_left_to_a_person_and_unreviewed(root):
    by_text = tokens(seeded(root)[0])
    lone = by_text["0.99"][0]
    assert "source" not in lone and lone["n_candidates"] == 0
    (n,) = by_text["48"]
    assert "source" not in n and n["n_candidates"] == 2  # two keys hold 48: a person decides
    assert lone["status"] == "UNREVIEWED"


def test_by_context_needs_a_score_of_two_and_a_single_best():
    def m(*key, file="runs/exploratory/x.json"):
        return {"source": {"file": file, "key": list(key)}, "format": "2"}
    row = [[m("p", "L00"), m("q", "L01")], [m("p", "L10")], [m("p", "L01")]]
    assert s.by_context(row, 0, set()) == m("p", "L00")  # two neighbours line up
    assert s.by_context([row[0], row[1]], 0, set()) is None  # one neighbour is not enough
    assert s.by_context([row[0], row[1]], 0, {"L00"}) == m("p", "L00")  # the text names it
    assert s.by_context([row[0]], 0, {"L01", "L00"}) is None  # both named: no single best
    twins = [[m("p", "L00"), m("r", "L00")], [m("p", "L10"), m("r", "L10")],
             [m("p", "L01"), m("r", "L01")]]
    assert s.by_context(twins, 0, {"L00"}) is None  # two equally good candidates
    frozen = m("p", "L00", file="runs/frozen/x.json")
    mixed = [[m("p", "L00"), frozen], [m("p", "L10"), m("p", "L10", file="runs/frozen/x.json")],
             [m("p", "L01"), m("p", "L01", file="runs/frozen/x.json")]]
    assert s.by_context(mixed, 0, set()) == frozen  # a frozen run breaks the tie


def test_context_words_read_a_contrast_name_and_stop_at_the_row():
    source = c.read_source("main.tex", "\\begin{document}\nL00 & 0.5 \\\\\n"
                           "L10$-$L00, hits & $+0.23$ \\\\\nL01 & 0.7\n", [])
    token = next(x for x in source.tokens if x.text == "+0.23")
    words = s.context_words(source, token)
    assert "L10_minus_L00" in words and "hits" in words
    assert "L01" not in words and "begin" not in words


def test_every_seeded_entry_is_accepted_by_the_checker(root):
    entries, sources = seeded(root)
    for e in entries:
        e["_where"] = "seed:1"
    out = c.check(sources, entries, c.Loader(root))
    assert out["entry_problems"] == [] and out["unmapped"] == []
    assert not any(f["result"] in ("mismatch", "error") for f in out["failures"])
    main = out["summary"]["main.tex"]
    # to map: 192, 7, 0.99, 48, the sixteen ones, and 0.58 and 0.81, which only have proposals
    assert main["tokens"] == 28 and main["to_map"] == 22
    assert main["mapped_ok_seeded_by_value_search"] == 6
    assert main["mapped_ok_by_kind"] == {"frozen": 4, "exploratory": 2}


def test_repeated_text_gets_distinct_anchors(root):
    entries, sources = seeded(root)
    again = [e for e in entries if [t["text"] for t in e["tokens"]] == ["1"] * 8]
    assert len(again) == 2
    spans = [c.find_anchor(sources, e["anchor"], e.get("occurrence"))[1] for e in again]
    assert spans[0] < spans[1]


def test_an_anchor_that_cannot_be_unique_gets_its_occurrence_number():
    tex = "\\begin{document}\n" + "A & 7 \\\\\n" * 5
    source = c.read_source("main.tex", tex, [])
    other = c.read_source("supplement.tex", "", [])
    middle = source.tokens[2]
    anchor = s.anchor_for(source, [source, other], [middle])
    assert anchor["occurrence"] == 2  # the same row text occurs three times
    found, start, end = c.find_anchor([source, other], anchor["anchor"], anchor["occurrence"])
    assert found is source and start <= middle.start < end
    assert [x for x in source.tokens if start <= x.start and x.end <= end] == [middle]


def test_an_interval_kept_in_two_reports_takes_the_frozen_one_and_says_so(root):
    (root / "runs/exploratory/b/twin.json").write_text(json.dumps(
        {"copy": {"estimate": 0.1979, "ci95_trajectory_bootstrap": [0.0784, 0.33]}}))
    tex = ("\\begin{document}\nAgain $+0.20$ [$+0.08$, $+0.33$].\n"
           "%% Source: runs/exploratory/b/twin.json and runs/frozen/a/report.json.\n")
    sources = [c.read_source("main.tex", tex, []), c.read_source("supplement.tex", "", [])]
    (entry,) = s.seed(sources, {"main.tex": tex, "supplement.tex": ""}, set(), c.Loader(root))
    assert [t["source"]["file"] for t in entry["tokens"]] == ["runs/frozen/a/report.json"] * 3
    assert all(t["auto"] == "interval" and t["n_nodes"] == 2 for t in entry["tokens"])
    assert entry["status"] == "PRE-SPECIFIED"


def test_a_new_seed_never_repeats_an_id_of_the_manifest(root):
    sources = [c.read_source("main.tex", TEX, []),
               c.read_source("supplement.tex", "\\begin{document}\n\\end{document}\n", [])]
    first = s.seed(sources, {"main.tex": TEX, "supplement.tex": ""}, set(), c.Loader(root))
    taken = {first[0]["id"], first[1]["id"]}
    again = s.seed(sources, {"main.tex": TEX, "supplement.tex": ""}, set(), c.Loader(root), taken)
    assert [e["id"] for e in again][:2] == [first[0]["id"] + "b", first[1]["id"] + "b"]
    assert len({e["id"] for e in again} | taken) == len(again) + 2
