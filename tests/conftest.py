"""Test-wide setup: every test runs with an in-memory keychain, so no test
reads or writes the real OS keychain (opt-in real-keychain tests restore it
themselves).

Tests live in one folder per area (tests/core, tests/desktop, ...). The
shared helpers (service_base, keyring_stub, repo_paths, ...) stay in tests/,
and some test modules import others (test_api, test_desktop_shell), so
tests/ and every area folder go on sys.path before any test is imported."""

import os
import sys

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
for _name in sorted(os.listdir(_TESTS_DIR)):
    _path = os.path.join(_TESTS_DIR, _name)
    if os.path.isdir(_path) and _name not in ("fixtures", "__pycache__"):
        sys.path.insert(0, _path)
sys.path.insert(0, _TESTS_DIR)
sys.path.insert(0, os.path.dirname(_TESTS_DIR))

import pytest  # noqa: E402

import keyring_stub  # noqa: E402
from codeveil.providers import keystore  # noqa: E402

_REAL_BACKEND = keystore._load_platform_backend


@pytest.fixture(autouse=True)
def memory_keyring():
    backend = keyring_stub.install()
    yield backend
    keystore._load_platform_backend = _REAL_BACKEND
    keystore.reset_cache()
