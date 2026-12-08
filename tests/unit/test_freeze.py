"""FREEZE-01..FREEZE-03: study inputs are fixed by hash before the final runs."""

import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from glp1rag.cli import main
from glp1rag.freeze import FROZEN_PATHS, FreezeMismatch, check_frozen, freeze_path, write_freeze


def _project(tmp_path):
    for rel in FROZEN_PATHS:
        p = tmp_path / rel
        if p.suffix:  # a file
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(f"content of {rel}\n")
        else:  # a directory with two files, one nested
            (p / "sub").mkdir(parents=True, exist_ok=True)
            (p / "a.txt").write_text("a\n")
            (p / "sub" / "b.txt").write_text("b\n")
    (tmp_path / "corpus").mkdir()
    (tmp_path / "corpus" / "index_manifest.json").write_text(json.dumps({"corpus_hash": "c0ffee"}))
    return tmp_path


def test_freeze_manifest_lists_every_frozen_input_with_its_sha256(tmp_path):
    root = _project(tmp_path)
    path = write_freeze(root, commit="abc123")
    manifest = json.loads(path.read_text())
    assert path == root / "data" / "freeze" / "freeze-v1.json"
    assert manifest["version"] == "v1"
    assert manifest["git_commit"] == "abc123"
    assert manifest["corpus_hash"] == "c0ffee"
    spec = ".specs/features/longitudinal-2x2/spec.md"
    assert manifest["files"][spec] == hashlib.sha256(
        (root / spec).read_bytes()).hexdigest()
    assert manifest["files"]["prompts/sub/b.txt"] == hashlib.sha256(b"b\n").hexdigest()
    expected = {rel for rel in FROZEN_PATHS if "." in rel.rsplit("/", 1)[-1]}
    assert expected <= set(manifest["files"])


def test_frozen_paths_cover_the_spec_list():
    for rel in ("data/cases/trajectories.jsonl", "data/cases/references.jsonl",
                "data/cases/analysis_tags.json", "data/cases/sources/tan2025_table1.json",
                "data/calibration", "prompts", "config/pilot.toml", "src/glp1rag/scoring.py",
                "src/glp1rag/analysis2x2.py", "src/glp1rag/judge.py",
                ".specs/features/longitudinal-2x2/spec.md"):
        assert rel in FROZEN_PATHS


def test_check_passes_and_returns_the_freeze_file_hash(tmp_path):
    root = _project(tmp_path)
    path = write_freeze(root, commit="abc123")
    assert check_frozen(root) == hashlib.sha256(path.read_bytes()).hexdigest()
    assert freeze_path(root) == path


@pytest.mark.parametrize("rel", ["data/cases/references.jsonl", "prompts/sub/b.txt",
                                 "config/pilot.toml"])
def test_one_changed_byte_is_refused_and_named(tmp_path, rel):
    root = _project(tmp_path)
    write_freeze(root, commit="abc123")
    p = root / rel
    p.write_bytes(p.read_bytes()[:-1] + b"X")
    with pytest.raises(FreezeMismatch, match=rel):
        check_frozen(root)


def test_missing_and_added_files_are_refused(tmp_path):
    root = _project(tmp_path)
    write_freeze(root, commit="abc123")
    (root / "prompts" / "a.txt").unlink()
    with pytest.raises(FreezeMismatch, match="prompts/a.txt"):
        check_frozen(root)
    (root / "prompts" / "a.txt").write_text("a\n")
    (root / "prompts" / "new.txt").write_text("new\n")
    with pytest.raises(FreezeMismatch, match="prompts/new.txt"):
        check_frozen(root)


def test_changed_corpus_hash_is_refused(tmp_path):
    root = _project(tmp_path)
    write_freeze(root, commit="abc123")
    (root / "corpus" / "index_manifest.json").write_text(json.dumps({"corpus_hash": "beef"}))
    with pytest.raises(FreezeMismatch, match="corpus"):
        check_frozen(root)


def test_missing_freeze_file_is_refused(tmp_path):
    with pytest.raises(FreezeMismatch, match="freeze-v1.json"):
        check_frozen(_project(tmp_path))


def test_freeze_hash_changes_with_the_manifest(tmp_path):
    root = _project(tmp_path)
    write_freeze(root, commit="abc123")
    first = check_frozen(root)
    write_freeze(root, commit="def456")
    assert check_frozen(root) != first


def test_frozen_paths_include_the_rendering_and_runner_modules():
    assert {"src/glp1rag/prompts.py", "src/glp1rag/longitudinal.py"} <= set(FROZEN_PATHS)


def test_missing_frozen_input_refuses_the_freeze(tmp_path):
    root = _project(tmp_path)
    (root / "data/cases/analysis_tags.json").unlink()
    with pytest.raises(FreezeMismatch, match="data/cases/analysis_tags.json"):
        write_freeze(root, commit="abc123")
    assert not freeze_path(root).exists()


def test_missing_corpus_hash_refuses_the_freeze(tmp_path):
    root = _project(tmp_path)
    (root / "corpus" / "index_manifest.json").unlink()
    with pytest.raises(FreezeMismatch, match="index_manifest.json"):
        write_freeze(root, commit="abc123")


def _repo(tmp_path):
    root = _project(tmp_path)

    def vcs(*args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                               *args], cwd=root, check=True, capture_output=True,
                              text=True).stdout.strip()
    vcs("init", "-q")
    vcs("add", "-A")
    vcs("commit", "-q", "-m", "inputs")
    return root, vcs


def test_default_commit_is_head_of_a_clean_checkout(tmp_path):
    root, vcs = _repo(tmp_path)
    manifest = json.loads(write_freeze(root).read_text())
    assert manifest["git_commit"] == vcs("rev-parse", "HEAD")


def test_uncommitted_frozen_input_refuses_the_freeze(tmp_path):
    root, _ = _repo(tmp_path)
    (root / "config" / "pilot.toml").write_text("edited\n")
    with pytest.raises(FreezeMismatch, match="config/pilot.toml"):
        write_freeze(root)


def test_untracked_file_in_a_frozen_directory_refuses_the_freeze(tmp_path):
    root, _ = _repo(tmp_path)
    (root / "prompts" / "new.txt").write_text("new\n")
    with pytest.raises(FreezeMismatch, match="prompts/new.txt"):
        write_freeze(root)


def test_uncommitted_index_manifest_refuses_the_freeze(tmp_path):
    root, _ = _repo(tmp_path)
    (root / "corpus" / "index_manifest.json").write_text(json.dumps({"corpus_hash": "beef"}))
    with pytest.raises(FreezeMismatch, match="index_manifest.json"):
        write_freeze(root)


def test_non_ascii_file_names_are_frozen_in_a_git_checkout(tmp_path):
    root, vcs = _repo(tmp_path)
    (root / "prompts" / "résumé.txt").write_text("accent\n")
    vcs("add", "-A")
    vcs("commit", "-q", "-m", "accent")
    manifest = json.loads(write_freeze(root).read_text())
    assert "prompts/résumé.txt" in manifest["files"]
    (root / "prompts" / "résumé.txt").write_text("changed\n")
    with pytest.raises(FreezeMismatch, match="résumé.txt"):
        check_frozen(root)


def test_untracked_file_added_after_the_freeze_is_refused_in_a_git_checkout(tmp_path):
    root, _ = _repo(tmp_path)
    write_freeze(root)
    (root / "prompts" / "later.txt").write_text("later\n")
    with pytest.raises(FreezeMismatch, match="prompts/later.txt was added"):
        check_frozen(root)


def test_gitignored_files_are_not_frozen(tmp_path):
    root, vcs = _repo(tmp_path)
    (root / ".gitignore").write_text(".DS_Store\n")
    vcs("add", ".gitignore")
    vcs("commit", "-q", "-m", "ignore")
    (root / "prompts" / ".DS_Store").write_text("finder\n")
    manifest = json.loads(write_freeze(root).read_text())
    assert "prompts/.DS_Store" not in manifest["files"]
    assert "prompts/a.txt" in manifest["files"]


def test_freeze_file_with_a_null_corpus_hash_is_refused(tmp_path):
    root = _project(tmp_path)
    path = write_freeze(root, commit="abc123")
    manifest = json.loads(path.read_text())
    manifest["corpus_hash"] = None
    path.write_text(json.dumps(manifest))
    (root / "corpus" / "index_manifest.json").write_text(json.dumps({}))
    with pytest.raises(FreezeMismatch, match="corpus hash"):
        check_frozen(root)


def _cli_project(tmp_path, commit):
    root = _project(tmp_path)
    (root / "config" / "pilot.toml").write_text(
        (Path(__file__).resolve().parents[2] / "config" / "pilot.toml").read_text())
    if commit:
        for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "inputs"]):
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                           cwd=root, check=True, capture_output=True)
    return root


def test_freeze_command_writes_the_manifest(tmp_path, capsys):
    root = _cli_project(tmp_path, commit=True)
    assert main(["--config", str(root / "config" / "pilot.toml"), "freeze"]) == 0
    assert freeze_path(root).exists()
    assert "freeze-v1" in capsys.readouterr().out


def test_freeze_command_refusal_is_a_message_and_exit_2(tmp_path, capsys):
    root = _cli_project(tmp_path, commit=False)  # not a git checkout: no commit to record
    assert main(["--config", str(root / "config" / "pilot.toml"), "freeze"]) == 2
    assert "freeze refused" in capsys.readouterr().err
    assert not freeze_path(root).exists()
