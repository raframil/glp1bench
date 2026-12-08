"""Test-session guard: no test can reach a paid model API.

Provider keys are removed and both SDKs are pointed at a closed local port, so even a leaked
key or a test bug cannot send a live request.
"""

import os

import pytest

PROVIDER_KEY_VARS = ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN",
                     "ANTHROPIC_PROFILE", "OPENROUTER_API_KEY")
UNROUTABLE = "http://127.0.0.1:9"
BASE_URL_VARS = ("OPENAI_BASE_URL", "ANTHROPIC_BASE_URL", "OPENROUTER_BASE_URL")


@pytest.fixture(autouse=True, scope="session")
def no_live_provider_calls():
    saved = {v: os.environ.get(v) for v in (*PROVIDER_KEY_VARS, *BASE_URL_VARS)}
    for var in PROVIDER_KEY_VARS:
        os.environ.pop(var, None)
    for var in BASE_URL_VARS:
        os.environ[var] = UNROUTABLE
    yield
    for var, value in saved.items():
        if value is None:
            os.environ.pop(var, None)
        else:
            os.environ[var] = value
