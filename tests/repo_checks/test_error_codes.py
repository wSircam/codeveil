"""The error code registry: stable snake_case codes with English messages."""

import glob
import os
import re
import unittest

from codeveil.errors import ALL_CODES, AppError, ErrorCode, error_payload
from repo_paths import REPO_ROOT


class TestErrorCodes(unittest.TestCase):
    def test_codes_are_unique_snake_case(self):
        self.assertEqual(len(ALL_CODES), len(set(ALL_CODES)))
        for code in ALL_CODES:
            self.assertRegex(code, r"^[a-z][a-z0-9_]*$")

    def test_every_code_used_in_the_source_is_registered(self):
        root = os.path.join(REPO_ROOT, "codeveil")
        used = set()
        for path in glob.glob(os.path.join(root, "**", "*.py"), recursive=True):
            with open(path, encoding="utf-8") as handle:
                used.update(re.findall(r"ErrorCode\.([A-Z0-9_]+)", handle.read()))
        for name in used:
            self.assertTrue(hasattr(ErrorCode, name), name)

    def test_payload_shape(self):
        self.assertEqual(error_payload("x_y", "text"), {"code": "x_y", "message": "text"})
        self.assertEqual(error_payload("x_y", "text", {"a": 1})["params"], {"a": 1})
        error = AppError("x_y", "text", {"a": 1}, 404)
        self.assertEqual((error.status, str(error)), (404, "text"))
        self.assertEqual(error.payload()["params"], {"a": 1})


if __name__ == "__main__":
    unittest.main()
