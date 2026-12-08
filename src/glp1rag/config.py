"""Load the pilot configuration and hash it canonically."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Study:
    jurisdiction: str
    language: str
    arms: list[str]


@dataclass(frozen=True)
class Paths:
    sources: str
    raw_dir: str
    manifest: str
    extracted_dir: str
    chunks: str
    extraction_report: str
    index_manifest: str
    questions: str
    references: str
    runs_dir: str
    prompts_dir: str
    exports_dir: str


@dataclass(frozen=True)
class Database:
    host: str
    port: int
    dbname: str
    user: str
    password_env: str
    table: str


@dataclass(frozen=True)
class Chunking:
    tokenizer: str
    max_tokens: int


@dataclass(frozen=True)
class Embedding:
    provider: str
    model: str
    dim: int
    query_instruction: str


@dataclass(frozen=True)
class Reranker:
    provider: str
    model: str


@dataclass(frozen=True)
class Retrieval:
    dense_top_k: int
    lexical_top_k: int
    rrf_k: int
    rerank_top_n: int
    final_k: int
    context_token_budget: int
    audience_matched_slots: int


@dataclass(frozen=True)
class Generator:
    provider: str
    model: str
    max_tokens: int
    effort: str


@dataclass(frozen=True)
class PilotConfig:
    root: Path
    study: Study
    paths: Paths
    database: Database
    chunking: Chunking
    embedding: Embedding
    reranker: Reranker
    retrieval: Retrieval
    generator: Generator  # the active profile
    generator_active: str
    generator_profiles: dict[str, Generator]

    def path(self, name: str) -> Path:
        return self.root / getattr(self.paths, name)


def with_generator(cfg: PilotConfig, name: str) -> PilotConfig:
    """The same configuration with a different generator profile made active."""
    if name not in cfg.generator_profiles:
        raise ConfigError(f"unknown generator profile {name!r}; "
                          f"defined: {sorted(cfg.generator_profiles)}")
    return dataclasses.replace(cfg, generator=cfg.generator_profiles[name],
                               generator_active=name)


def _build(data: Any, name: str, cls: type) -> Any:
    if not isinstance(data, dict):
        raise ConfigError(f"missing config section: {name}")
    values = {}
    for f in fields(cls):
        if f.name not in data:
            raise ConfigError(f"missing config key: {name}.{f.name}")
        values[f.name] = data[f.name]
    return cls(**values)


def _generator_profiles(raw: dict[str, Any]) -> tuple[str, dict[str, Generator]]:
    gen = raw.get("generator")
    if not isinstance(gen, dict) or "active" not in gen:
        raise ConfigError("missing config key: generator.active")
    profiles = {name: _build(data, f"generator.profiles.{name}", Generator)
                for name, data in (gen.get("profiles") or {}).items()}
    if gen["active"] not in profiles:
        raise ConfigError(f"generator.active names unknown profile {gen['active']!r}; "
                          f"defined: {sorted(profiles)}")
    return gen["active"], profiles


def load_config(path: str | Path) -> PilotConfig:
    path = Path(path).resolve()
    raw = tomllib.loads(path.read_text())
    classes = {"study": Study, "paths": Paths, "database": Database, "chunking": Chunking,
               "embedding": Embedding, "reranker": Reranker, "retrieval": Retrieval}
    active, profiles = _generator_profiles(raw)
    return PilotConfig(root=path.parents[1], generator=profiles[active], generator_active=active,
                       generator_profiles=profiles,
                       **{name: _build(raw.get(name), name, cls) for name, cls in classes.items()})


def _plain(obj: Any) -> Any:
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return {k: _plain(v) for k, v in dataclasses.asdict(obj).items()}
    if isinstance(obj, Path):
        return str(obj)
    return obj


def canonical_json(obj: Any) -> str:
    return json.dumps(_plain(obj), sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      default=str)


def stable_hash(obj: Any) -> str:
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()
