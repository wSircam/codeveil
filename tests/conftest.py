"""Test-wide setup: every test runs with an in-memory keychain, so no test
reads or writes the real OS keychain (opt-in real-keychain tests restore it
themselves)."""

import pytest

import keyring_stub
from codeveil.providers import keystore

_REAL_BACKEND = keystore._load_platform_backend


@pytest.fixture(autouse=True)
def memory_keyring():
    backend = keyring_stub.install()
    yield backend
    keystore._load_platform_backend = _REAL_BACKEND
    keystore.reset_cache()
