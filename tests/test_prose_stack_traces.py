"""Stack traces and qualified names pasted in the message (owner test,
2026-12-16): platform names such as java.lang.NumberFormatException and
the JDK/Android frames stay as written, so the AI knows what failed; the
project's own frames (package, class, method, source file) get aliases and
the line numbers stay. Synthetic names only."""

from __future__ import annotations

import unittest

from codeveil.core.allowlist import Allowlist
from codeveil.core.mapping import Mapping
from codeveil.core.restore import restore_prose
from codeveil.core.textproc import Options, Report, transform_prose

TRACE = (
    "It fails with java.lang.NumberFormatException when I type 12,5:\n"
    "java.lang.NumberFormatException: For input string: \"12,5\"\n"
    "\tat java.base/jdk.internal.math.FloatingDecimal.readJavaFormatString(FloatingDecimal.java:2054)\n"
    "\tat java.base/java.lang.Double.parseDouble(Double.java:792)\n"
    "\tat com.quillmark.ledger.TallyBook.settle(TallyBook.java:6)\n"
    "\tat com.quillmark.ledger.LedgerScreen$1.onTap(LedgerScreen.kt:41)\n"
    "\tat android.view.View.performClick(View.java:7448)\n"
    "Caused by: kotlin.UninitializedPropertyAccessException: boom\n"
    "\tat com.quillmark.ledger.TallyBook.<init>(Unknown Source)\n"
)
SECRETS = ("quillmark", "ledger", "TallyBook", "settle", "LedgerScreen", "onTap")


class TestProseStackTraces(unittest.TestCase):

    def transform(self, text):
        mapping = Mapping()
        out = transform_prose(text, mapping, Allowlist.load_default(), Options(), Report())
        return out, mapping

    def test_platform_names_and_frames_stay(self):
        out, _ = self.transform(TRACE)
        for kept in ("It fails with java.lang.NumberFormatException when",
                     "java.lang.NumberFormatException: For input string",
                     "at java.base/jdk.internal.math.FloatingDecimal.readJavaFormatString(FloatingDecimal.java:2054)",
                     "at java.base/java.lang.Double.parseDouble(Double.java:792)",
                     "at android.view.View.performClick(View.java:7448)",
                     "Caused by: kotlin.UninitializedPropertyAccessException: boom"):
            self.assertIn(kept, out)

    def test_project_frames_get_aliases_and_keep_line_numbers(self):
        out, _ = self.transform(TRACE)
        for secret in SECRETS:
            self.assertNotIn(secret, out)
        self.assertRegex(out, r"at com\.pkg1\.pkg2\.(Cls\d+)\.fn\d+\(\1\.java:6\)")
        self.assertRegex(out, r"at com\.pkg1\.pkg2\.(Cls\d+)\$1\.fn\d+\(\1\.kt:41\)")
        self.assertRegex(out, r"at com\.pkg1\.pkg2\.Cls\d+\.<init>\(Unknown Source\)")

    def test_round_trip(self):
        out, mapping = self.transform(TRACE)
        self.assertEqual(restore_prose(out, mapping).text, TRACE)

    def test_hosts_and_plain_dotted_words_are_not_routes(self):
        text = "Open app.example.com or see e.g. the docs, then file.txt.\n"
        out, _ = self.transform(text)
        self.assertNotIn("pkg", out)


LOGCAT = (
    'Crash on Android:\n'
    'E/AndroidRuntime( 4321): FATAL EXCEPTION: main\n'
    'E/AndroidRuntime( 4321): Process: com.quillmark.ledger, PID: 4321\n'
    'E/AndroidRuntime( 4321): java.lang.NumberFormatException: For input string: "12,5"\n'
    'E/AndroidRuntime( 4321): \tat java.lang.Double.parseDouble(Double.java:792)\n'
    'E/AndroidRuntime( 4321): \tat com.quillmark.ledger.TallyBook.settle(TallyBook.kt:6)\n'
    '12-17 10:00:00.123  4321  4321 E AndroidRuntime: \tat com.quillmark.ledger.LedgerScreen$1.onTap(LedgerScreen.kt:41)\n'
    '2026-12-17 10:00:00.123  4321-4321  AndroidRuntime          com.quillmark.ledger                 E  \tat com.quillmark.ledger.TallyBook.settle(TallyBook.kt:6)\n'
    '2026-12-17 10:00:00.124  4321-4321  AndroidRuntime          com.quillmark.ledger:sync            E  \tat android.view.View.performClick(View.java:7448)\n'
    '2026-12-17 10:00:00.125  4321-4321  AndroidRuntime          com.quillmark.ledger                 E  Process: com.quillmark.ledger, PID: 4321\n'
)


class TestLogcatTraces(unittest.TestCase):
    """The same crash copied from logcat: every line has a prefix (old
    format, adb threadtime, Android Studio with the app id column), and the
    Process line names the app id."""

    def transform(self, text):
        mapping = Mapping()
        out = transform_prose(text, mapping, Allowlist.load_default(), Options(), Report())
        return out, mapping

    def test_app_names_and_app_id_get_aliases(self):
        out, _ = self.transform(LOGCAT)
        for secret in SECRETS:
            self.assertNotIn(secret, out)
        self.assertIn("E/AndroidRuntime( 4321): Process: com.pkg1.pkg2, PID: 4321", out)
        self.assertRegex(out, r"E/AndroidRuntime\( 4321\): \tat com\.pkg1\.pkg2\.(Cls\d+)\.fn\d+\(\1\.kt:6\)")
        self.assertRegex(out, r"4321  4321 E AndroidRuntime: \tat com\.pkg1\.pkg2\.(Cls\d+)\$1\.fn\d+\(\1\.kt:41\)")
        self.assertIn("AndroidRuntime          com.pkg1.pkg2                 E  \tat com.pkg1.pkg2.", out)
        self.assertIn("com.pkg1.pkg2:pkg3            E  \tat android.view.View.performClick(View.java:7448)", out)

    def test_platform_lines_stay(self):
        out, _ = self.transform(LOGCAT)
        for kept in ("E/AndroidRuntime( 4321): FATAL EXCEPTION: main",
                     "E/AndroidRuntime( 4321): java.lang.NumberFormatException: For input string",
                     "E/AndroidRuntime( 4321): \tat java.lang.Double.parseDouble(Double.java:792)"):
            self.assertIn(kept, out)

    def test_round_trip(self):
        out, mapping = self.transform(LOGCAT)
        self.assertEqual(restore_prose(out, mapping).text, LOGCAT)


class TestTraceRegistry(unittest.TestCase):
    """Formats are registered per runtime, and a format only touches its
    own lines."""

    def test_jvm_is_registered(self):
        from codeveil.core.traces import FORMATS
        self.assertIn("jvm", [f.name for f in FORMATS])

    def test_custom_format_runs_after_the_registered_ones(self):
        from codeveil.core.traces import FORMATS, apply_stack_traces

        class Upper:
            name = "upper"

            def apply(self, text, ctx):
                return text.replace("boom", ctx.protect("BOOM"))

        kept = []

        def protect(value):
            kept.append(value)
            return value

        out = apply_stack_traces("say boom", Mapping(), Allowlist.load_default(),
                                 protect, formats=FORMATS + (Upper(),))
        self.assertEqual(out, "say BOOM")
        self.assertEqual(kept, ["BOOM"])


if __name__ == "__main__":
    unittest.main()
