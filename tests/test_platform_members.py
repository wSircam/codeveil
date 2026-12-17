"""Constants and nested types of kept platform types stay. Fictional names."""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from codeveil.core.obfuscate import Block, InputDoc, obfuscate
from codeveil.core.textproc import Options

JAVA = """package com.bookshop.player;

import android.content.pm.ActivityInfo;
import android.provider.Settings;
import android.view.View;
import com.google.android.material.bottomsheet.BottomSheetBehavior;

public class ShelfScreen implements View.OnLayoutChangeListener {
    void rotate(Activity activity) {
        activity.setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE);
        int auto = Settings.System.getInt(resolver, Settings.System.ACCELEROMETER_ROTATION, 0);
        boolean upright = display.getRotation() == Surface.ROTATION_90;
        behavior.addBottomSheetCallback(new BottomSheetBehavior.BottomSheetCallback() {});
        int level = Build.VERSION.SDK_INT;
        String host = BuildConfig.SHELF_HOST;
        int shelves = ShelfScreen.MAX_SHELVES;
    }
}
"""


def _run(code, filename="ShelfScreen.java", prompt=""):
    result = obfuscate(InputDoc(prompt=prompt, blocks=[Block(filename, code)]), Options())
    return result, result.doc.blocks[0].code


class PlatformMembersStay(unittest.TestCase):
    def test_constants_and_nested_types_of_platform_types_stay(self):
        _result, code = _run(JAVA)
        for kept in ("ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE",
                     "Settings.System.ACCELEROMETER_ROTATION",
                     "Surface.ROTATION_90",
                     "View.OnLayoutChangeListener",
                     "BottomSheetBehavior.BottomSheetCallback",
                     "Build.VERSION.SDK_INT"):
            self.assertIn(kept, code)

    def test_the_apps_own_names_are_still_aliased(self):
        _result, code = _run(JAVA)
        # BuildConfig fields come from the app's build file.
        self.assertNotIn("SHELF_HOST", code)
        self.assertNotIn("MAX_SHELVES", code)
        self.assertNotIn("ShelfScreen", code)

    def test_the_message_keeps_them_too_without_a_leak(self):
        result, _code = _run(JAVA, prompt="Why is Surface.ROTATION_90 never true?")
        self.assertIn("Surface.ROTATION_90", result.doc.prompt)
        self.assertEqual(result.report.errors, [])

    def test_names_the_user_declares_are_aliased(self):
        code = ("fun Context.SHELF_WIDTH(): Int = 1\n"
                "val View.ShelfTag: String get() = \"\"\n"
                "fun use() = Context.SHELF_WIDTH + View.ShelfTag\n")
        _result, out = _run(code, "Shelf.kt")
        self.assertNotIn("SHELF_WIDTH", out)
        self.assertNotIn("ShelfTag", out)

    def test_lowercase_members_are_not_kept_by_this_rule(self):
        # Extensions can add static-looking members to platform types.
        _result, out = _run("val color = Color.shelfAccent\n", "Shelf.kt")
        self.assertNotIn("shelfAccent", out)

    def test_a_type_after_an_instance_is_not_a_platform_access(self):
        _result, out = _run("val x = shelf.View.SHELF_MODE\n", "Shelf.kt")
        self.assertNotIn("SHELF_MODE", out)


if __name__ == "__main__":
    unittest.main()
