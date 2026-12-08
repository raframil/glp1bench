"""Offline tests of scripts/claims_tool.py: how a patch names entries and what it writes.
The seed and the source files are fixtures in a temporary folder."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import claims_tool as t  # noqa: E402

AUTO = {"source": {"file": "runs/frozen/a/report.json", "key": ["x"]}, "format": "+2",
        "auto": "interval"}


@pytest.fixture
def seed(tmp_path: Path, monkeypatch) -> str:
    (tmp_path / "runs/frozen/a").mkdir(parents=True)
    (tmp_path / "runs/frozen/a/report.json").write_text('{"x": 0.2, "n": 48}')
    (tmp_path / "data").mkdir()
    (tmp_path / "data/cases.jsonl").write_text('{"split": "test"}\n')
    monkeypatch.setattr(t, "ROOT", tmp_path)
    entries = [
        {"id": "supplement-10-1", "anchor": "a", "status": "UNREVIEWED",
         "tokens": [{"text": "+0.20", **AUTO}, {"text": "48", "n_candidates": 2}]},
        {"id": "supplement-12-2", "anchor": "b", "occurrence": 2, "status": "UNREVIEWED",
         "tokens": [{"text": "1", "n_candidates": 0}]},
        {"id": "supplement-12-3", "anchor": "c", "status": "UNREVIEWED",
         "tokens": [{"text": "2", "n_candidates": 0}, {"text": "3", "n_candidates": 0}]},
        {"id": "main-12-4", "anchor": "d", "status": "UNREVIEWED",
         "tokens": [{"text": "9", "n_candidates": 0}]}]
    path = tmp_path / "seed.jsonl"
    path.write_text("".join(json.dumps(e) + "\n" for e in entries))
    return str(path)


def written(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text().splitlines()]


def test_a_key_names_an_entry_a_line_a_position_or_a_range(seed):
    s = t.load_seed(seed)
    assert t.resolve(s, "supplement-10-1") == ["supplement-10-1"]
    assert t.resolve(s, "supplement-10") == ["supplement-10-1"]
    assert t.resolve(s, "supplement-12#2") == ["supplement-12-3"]
    assert t.resolve(s, "supplement-10..12") == ["supplement-10-1", "supplement-12-2",
                                                 "supplement-12-3"]
    assert t.resolve(s, "main-12") == ["main-12-4"]
    with pytest.raises(SystemExit):
        t.resolve(s, "supplement-12")  # two entries start on that line
    with pytest.raises(SystemExit):
        t.resolve(s, "supplement-99")


def test_apply_writes_one_spec_per_number_and_keeps_a_seed_only_when_told(seed, tmp_path):
    out = tmp_path / "part.jsonl"
    n = t.S("runs/frozen/a/report.json", "n", fmt="0")
    t.apply(seed, {"supplement-10": [t.KEEP, n],
                   "supplement-12..12": [t.IGN("a label"), t.N("data/cases.jsonl", split="test"),
                                         t.UNS("nothing holds it")]}, str(out))
    rows = written(out)
    assert [r["id"] for r in rows] == ["supplement-10-1", "supplement-12-2", "supplement-12-3"]
    assert rows[0]["tokens"][0] == {"text": "+0.20", **AUTO}
    assert rows[0]["tokens"][1] == {"text": "48", **n} and rows[0]["status"] == "PRE-SPECIFIED"
    assert rows[1] == {"id": "supplement-12-2", "anchor": "b", "status": "NOT-A-CLAIM",
                       "tokens": [{"text": "1", "ignore": "a label"}], "occurrence": 2}
    assert rows[2]["status"] == "INPUT"
    assert rows[2]["tokens"][1] == {"text": "3", "unsourced": "nothing holds it"}


def test_apply_refuses_a_wrong_count_a_double_patch_and_keeping_nothing(seed, tmp_path):
    out = str(tmp_path / "part.jsonl")
    with pytest.raises(SystemExit, match="1 specs for 2 numbers"):
        t.apply(seed, {"supplement-10": [t.KEEP]}, out)
    with pytest.raises(SystemExit, match="patched twice"):
        t.apply(seed, {"supplement-10": [t.KEEP, t.IGN("x")],
                       "supplement-10..10": [t.KEEP, t.IGN("x")]}, out)
    with pytest.raises(SystemExit, match="nothing seeded to keep"):
        t.apply(seed, {"supplement-10": [t.KEEP, t.KEEP]}, out)


def test_the_spec_helpers_build_the_sources_the_checker_reads():
    assert t.S("FP", "a", 0) == {"source": {"file": t.FILES["FP"], "key": ["a", 0]},
                                 "format": "2"}
    x = t.X("max(a) - b", "+2", a=t.C("x.json", "p/*/q", arm="L01"), b=t.S("y.json", "k"))
    assert x == {"source": {"expr": "max(a) - b", "args": {
        "a": {"file": "x.json", "collect": "p/*/q", "where": {"arm": "L01"}},
        "b": {"file": "y.json", "key": ["k"]}}}, "format": "+2"}
    assert t.ROWS("x.json", ["rows"], arm="L10")["source"] == {
        "file": "x.json", "at": ["rows"], "count": {"arm": "L10"}}
    assert t.Q("within 56 days", "r.jsonl", "answer", record_id="r1") == {"quoted": {
        "file": "r.jsonl", "key": ["answer"], "text": "within 56 days",
        "where": {"record_id": "r1"}}}
    assert t.PAT("src/x.py", r"K = (\d+)")["source"] == {"file": "src/x.py",
                                                         "pattern": r"K = (\d+)"}
    assert t.CITE("tan2025", 17)["source"] == {"cited": "tan2025", "value": 17}
