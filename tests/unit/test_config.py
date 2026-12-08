"""RUN-01, PROF-01..PROF-03, PROF-05: hashed generator profiles; config errors name the key."""

import re
from pathlib import Path

import pytest

from glp1rag.config import ConfigError, load_config, stable_hash, with_generator

REPO_CONFIG = Path(__file__).resolve().parents[2] / "config" / "pilot.toml"


def _write(tmp_path: Path, text: str) -> Path:
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    p = cfg_dir / "pilot.toml"
    p.write_text(text)
    return p


def test_repo_config_loads_with_all_sections():
    cfg = load_config(REPO_CONFIG)
    assert cfg.study.jurisdiction == "US"
    assert cfg.retrieval.final_k == 6
    assert cfg.root == REPO_CONFIG.parents[1]


def test_shipped_active_profile_is_openai_luna_at_medium_effort():  # AD-010
    cfg = load_config(REPO_CONFIG)
    assert cfg.generator_active == "openai-luna"
    g = cfg.generator
    assert (g.provider, g.model, g.effort, g.max_tokens) == (
        "openai", "gpt-6-luna", "medium", 32000)
    claude = cfg.generator_profiles["claude-opus"]
    assert (claude.provider, claude.model) == ("anthropic", "claude-opus-5-5")


def test_with_generator_switches_profile():
    cfg = with_generator(load_config(REPO_CONFIG), "claude-opus")
    assert cfg.generator_active == "claude-opus"
    assert cfg.generator.provider == "anthropic"
    with pytest.raises(ConfigError, match="no-such-profile"):
        with_generator(cfg, "no-such-profile")


def test_same_config_same_hash():
    a = load_config(REPO_CONFIG)
    b = load_config(REPO_CONFIG)
    assert stable_hash(a.generator) == stable_hash(b.generator)
    assert len(stable_hash(a.generator)) == 64
    assert stable_hash(a.generator) != stable_hash(a.generator_profiles["claude-opus"])


@pytest.mark.parametrize(
    "old,new",
    [
        ("max_tokens = 32000", "max_tokens = 32001"),
        ('effort = "medium"   # the model', 'effort = "xhigh"   # the model'),
        ('model = "gpt-6-luna"', 'model = "gpt-5.6-luna"'),
    ],
)
def test_active_profile_setting_change_changes_hash(tmp_path, old, new):
    text = REPO_CONFIG.read_text()
    assert text.count(old) == 1
    changed = load_config(_write(tmp_path, text.replace(old, new)))
    assert stable_hash(changed.generator) != stable_hash(load_config(REPO_CONFIG).generator)


def test_missing_profile_key_names_the_key(tmp_path):
    text = re.sub(r"(?m)^max_tokens = 32000\n", "", REPO_CONFIG.read_text())
    assert "max_tokens = 32000" not in text
    with pytest.raises(ConfigError, match=r"generator\.profiles\.openai-luna\.max_tokens"):
        load_config(_write(tmp_path, text))


def test_active_naming_unknown_profile_is_rejected(tmp_path):
    text = REPO_CONFIG.read_text().replace('active = "openai-luna"', 'active = "gpt-typo"')
    with pytest.raises(ConfigError, match="gpt-typo"):
        load_config(_write(tmp_path, text))


def test_stable_hash_is_key_order_independent():
    assert stable_hash({"a": 1, "b": [1, 2]}) == stable_hash({"b": [1, 2], "a": 1})


def test_active_profile_is_resolved_by_name_not_position(tmp_path):
    text = REPO_CONFIG.read_text().replace('active = "openai-luna"', 'active = "claude-opus"')
    cfg = load_config(_write(tmp_path, text))
    assert cfg.generator_active == "claude-opus"
    assert cfg.generator == cfg.generator_profiles["claude-opus"]
    assert (cfg.generator.provider, cfg.generator.model) == ("anthropic", "claude-opus-5-5")
