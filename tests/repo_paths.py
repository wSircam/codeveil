"""Paths shared by the tests, so a test does not depend on how deep its
folder is under tests/."""

import os

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(TESTS_DIR)
