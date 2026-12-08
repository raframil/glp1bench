"""Harness guard: provider endpoints are unreachable and keys absent during tests."""

import os

import anthropic
import openai

from tests.conftest import BASE_URL_VARS, PROVIDER_KEY_VARS, UNROUTABLE


def test_provider_keys_are_absent_and_endpoints_unroutable():
    assert not [v for v in PROVIDER_KEY_VARS if os.environ.get(v)]
    assert {os.environ.get(v) for v in BASE_URL_VARS} == {UNROUTABLE}


def test_sdk_clients_built_in_tests_point_at_the_unroutable_endpoint():
    assert str(openai.OpenAI(api_key="test-not-used").base_url).startswith(UNROUTABLE)
    assert str(anthropic.Anthropic(api_key="test-not-used").base_url).startswith(UNROUTABLE)
