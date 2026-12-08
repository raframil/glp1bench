"""Freeze the study inputs by hash (spec FREEZE-01..FREEZE-03).

`write_freeze` records the SHA-256 of every frozen input, the corpus hash and the git commit (HEAD)
in data/freeze/freeze-<version>.json. It refuses when a frozen input or the corpus hash is missing,
and, when it reads the commit from git, when a frozen input has uncommitted changes. Frozen-mode
commands call `check_frozen`, which recomputes the hashes and raises FreezeMismatch naming the first
changed, missing or added file. The tag freeze-<version> marks the commit that adds the freeze file.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

FROZEN_PATHS = [
    "data/cases/trajectories.jsonl",
    "data/cases/references.jsonl",
    "data/cases/analysis_tags.json",
    "data/cases/sources/tan2025_table1.json",
    "data/calibration",
    "prompts",
    "config/pilot.toml",
    "src/glp1rag/prompts.py",
    "src/glp1rag/longitudinal.py",
    "src/glp1rag/scoring.py",
    "src/glp1rag/analysis2x2.py",
    "src/glp1rag/judge.py",
    ".specs/features/longitudinal-2x2/spec.md",
]
INDEX_MANIFEST = "corpus/index_manifest.json"


class FreezeMismatch(RuntimeError):
    pass


def freeze_path(root: Path, version: str = "v1") -> Path:
    return Path(root) / "data" / "freeze" / f"freeze-{version}.json"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _visible_files(root: Path, rel: str) -> list[Path]:
    """Files under a frozen directory, skipping gitignored ones when root is a git checkout."""
    p = root / rel
    files = sorted(f for f in p.rglob("*") if f.is_file() and "__pycache__" not in f.parts)
    try:
        listed = _git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--",
                      rel)
    except (OSError, subprocess.CalledProcessError):
        return files  # not a git checkout (e.g. a test fixture): hash every file
    keep = {name for name in listed.split("\0") if name}  # -z: names unquoted, NUL-separated
    return [f for f in files if f.relative_to(root).as_posix() in keep]


def file_hashes(root: Path) -> dict[str, str]:
    """SHA-256 of every file under the frozen paths, keyed by path relative to root."""
    root = Path(root)
    out = {}
    for rel in FROZEN_PATHS:
        p = root / rel
        files = _visible_files(root, rel) if p.is_dir() else [p] if p.exists() else []
        for f in files:
            out[f.relative_to(root).as_posix()] = _sha256(f)
    return dict(sorted(out.items()))


def _corpus_hash(root: Path) -> str | None:
    p = Path(root) / INDEX_MANIFEST
    return json.loads(p.read_text()).get("corpus_hash") if p.exists() else None


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True,
                          check=True).stdout


def _git_commit(root: Path) -> str:
    """HEAD, refusing when a frozen input or the index manifest has uncommitted changes."""
    try:
        dirty = _git(root, "status", "--porcelain", "--", *FROZEN_PATHS, INDEX_MANIFEST).strip()
        head = _git(root, "rev-parse", "HEAD").strip()
    except (OSError, subprocess.CalledProcessError) as e:
        raise FreezeMismatch(f"cannot read the git commit in {root}: {e}") from e
    if dirty:
        raise FreezeMismatch("commit the frozen inputs before freezing; uncommitted:\n" + dirty)
    return head


def write_freeze(root: Path, version: str = "v1", commit: str | None = None) -> Path:
    root = Path(root)
    missing = [rel for rel in FROZEN_PATHS if not (root / rel).exists()]
    if missing:
        raise FreezeMismatch(f"frozen inputs missing: {', '.join(missing)}")
    corpus_hash = _corpus_hash(root)
    if not corpus_hash:
        raise FreezeMismatch(f"{INDEX_MANIFEST} is missing or has no corpus_hash")
    manifest = {"version": version, "created_at": datetime.now(UTC).isoformat(),
                "git_commit": commit if commit is not None else _git_commit(root),
                "corpus_hash": corpus_hash, "frozen_paths": FROZEN_PATHS,
                "files": file_hashes(root)}
    path = freeze_path(root, version)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=1) + "\n")
    return path


def check_frozen(root: Path, version: str = "v1") -> str:
    """Return the freeze file's SHA-256, or raise FreezeMismatch naming what changed."""
    path = freeze_path(root, version)
    if not path.exists():
        raise FreezeMismatch(f"{path.relative_to(root)} does not exist; run `glp1rag freeze`")
    manifest = json.loads(path.read_text())
    frozen, current = manifest["files"], file_hashes(root)
    for rel in sorted(set(frozen) | set(current)):
        if rel not in current:
            raise FreezeMismatch(f"{rel} is missing (it is in freeze-{version})")
        if rel not in frozen:
            raise FreezeMismatch(f"{rel} was added after freeze-{version}")
        if frozen[rel] != current[rel]:
            raise FreezeMismatch(f"{rel} changed after freeze-{version}")
    if not manifest["corpus_hash"] or manifest["corpus_hash"] != _corpus_hash(root):
        raise FreezeMismatch(f"corpus hash changed after freeze-{version} "
                             f"({manifest['corpus_hash']} -> {_corpus_hash(root)})")
    return _sha256(path)
