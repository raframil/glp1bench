import os
import uuid
from pathlib import Path

import pytest
from dotenv import dotenv_values

from glp1rag.config import load_config

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session")
def cfg():
    cfg = load_config(ROOT / "config" / "pilot.toml")
    # Load only the DB password; tests/conftest.py keeps provider keys out of the environment.
    password = dotenv_values(ROOT / ".env").get(cfg.database.password_env)
    assert password, "integration tests need .env with the DB password"
    os.environ[cfg.database.password_env] = password
    return cfg


@pytest.fixture
def table_name(cfg):
    from glp1rag.store import drop_table

    name = f"test_{uuid.uuid4().hex[:10]}"
    yield name
    drop_table(cfg.database, name)
