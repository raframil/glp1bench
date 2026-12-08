"""EXEC-05..07 guard: live static A/B/C runs are retired because they bypass the spend ledger."""

import shutil
from pathlib import Path

import pytest

from glp1rag.cli import main

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def project(tmp_path):
    for rel in ("config", "prompts", "data/questions"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(REPO / "config", tmp_path / "config")
    shutil.copytree(REPO / "prompts", tmp_path / "prompts")
    shutil.copytree(REPO / "data" / "questions", tmp_path / "data" / "questions")
    return tmp_path


@pytest.mark.parametrize("confirm", [[], ["--confirm-spend"]])
def test_live_static_run_is_refused_and_points_to_run_2x2(project, capsys, confirm):
    code = main(["--config", str(project / "config" / "pilot.toml"), "run", *confirm])
    err = capsys.readouterr().err
    assert code == 2
    assert "run-2x2" in err
    assert not (project / "runs").exists()
