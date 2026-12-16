"""Code pasted in the message box (codeveil.ui_logic.pasted_code).

Detection must stay quiet on normal messages (prose, lists, stack traces,
short inline code) and find whole code blocks, fenced or not; the language
is only a guess with a clear winner. Synthetic code only.
"""

from __future__ import annotations

import unittest

from codeveil.ui_logic import pasted_code as pc

KOTLIN = (
    "class InvoiceService(private val repo: InvoiceRepository) {\n"
    "    fun total(customer: String): Double {\n"
    '        val label = "internal-billing"\n'
    "        return repo.findAll().filter { it.customer == customer }.sumOf { it.amount }\n"
    "    }\n"
    "}"
)
SWIFT = (
    "import SwiftUI\n\n"
    "struct CounterView: View {\n"
    "    @State private var count = 0\n"
    "    var body: some View {\n"
    '        Text("Count")\n'
    "    }\n"
    "}"
)
JAVA = (
    "package com.example.shop;\n\n"
    "import java.util.List;\n\n"
    "public class Cart {\n"
    "    @Override\n"
    "    public String toString() {\n"
    '        return "cart";\n'
    "    }\n"
    "}"
)
GRADLE = (
    "plugins {\n"
    "    id 'com.android.application'\n"
    "}\n\n"
    "dependencies {\n"
    "    implementation 'androidx.core:core-ktx:1.12.0'\n"
    "}"
)
XML = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<LinearLayout xmlns:android="http://schemas.android.com/apk/res/android"\n'
    '    android:layout_width="match_parent">\n'
    '    <TextView android:id="@+id/title" />\n'
    "</LinearLayout>"
)
# A whole file pasted at once (reported from a manual test): blank lines,
# comments, string templates, a return of a sentence in a string and a
# top-level function after the class. All of it must reach the snippet.
DISPATCHER = (
    "package com.example.logistics.core\n"
    "\n"
    'class GadgetDispatcher(private val apiEndpoint: String = "https://example.internal") {\n'
    "\n"
    '    private val internalAuthKey = "DEMO_SECRET_RUNNER_99"\n'
    "    private var dispatchedCount = 0\n"
    "\n"
    "    data class GadgetOrder(\n"
    "        val orderId: String,\n"
    "        val productName: String,\n"
    "        val recipient: String,\n"
    "        val isExplosive: Boolean\n"
    "    )\n"
    "\n"
    "    fun dispatchOrder(order: GadgetOrder): String {\n"
    "        if (!verifyClearance(order.recipient)) {\n"
    '            return "DENIED: Recipient is not cleared for any of our shipments."\n'
    "        }\n"
    "\n"
    "        dispatchedCount++\n"
    '        val trackingCode = "DEMO-${order.orderId.uppercase()}-$dispatchedCount"\n'
    "\n"
    "        // MINI BUG: the condition is inverted (!order.isExplosive instead of order.isExplosive),\n"
    "        // so every safe item is tagged as dangerous and the other way around.\n"
    '        val hazardTag = if (!order.isExplosive) "HAZARD-TNT" else "STANDARD-SAFE"\n'
    "\n"
    '        return "[$trackingCode] Sending \'${order.productName}\' to ${order.recipient} via $apiEndpoint | Tag: $hazardTag"\n'
    "    }\n"
    "\n"
    "    private fun verifyClearance(recipient: String): Boolean {\n"
    '        return recipient.equals("Road Runner", ignoreCase = true) && internalAuthKey.startsWith("DEMO_")\n'
    "    }\n"
    "}\n"
    "\n"
    "fun main() {\n"
    "    val dispatcher = GadgetDispatcher()\n"
    "\n"
    "    val anvilOrder = GadgetDispatcher.GadgetOrder(\n"
    '        orderId = "ord-404",\n'
    '        productName = "Steel anvil 500kg",\n'
    '        recipient = "Road Runner",\n'
    "        isExplosive = false\n"
    "    )\n"
    "\n"
    "    // Prints HAZARD-TNT for a plain anvil because of the bug in dispatchOrder\n"
    "    println(dispatcher.dispatchOrder(anvilOrder))\n"
    "}"
)

QUIET = {
    "prose": "Hi, please check why the login fails when there is no session.\n"
             "I think it is something about the token.\nThanks!",
    "accented prose": "Revisa por qu\u00e9 falla el login cuando no hay sesi\u00f3n activa.\n"  # allow-spanish
                      "Creo que es algo del token de acceso.\nGracias!",  # allow-spanish
    "inline names": "Fix the bug in getUser() when the list is empty.\n"
                    "Also check `fetchAll` please.\nThanks.",
    "list": "Tasks:\n- check the login\n- change the button color\n- bump the version to 1.2",
    "parentheses": "Check the login method (the one in auth)\n"
                   "Also the sign up one (the new one)\nAnd the logout (just in case)",
    "email": "Hi team,\n\nAttached is the sprint report.\n\nBest,\nAna",
    "markdown": "## Summary\n- Added login\n- Fixed the crash\n\n**Notes:** nothing else.",
    "numbered": "1) install dependencies\n2) run the build\n3) open the app",
    "labels": "Problem: the button does not respond.\nSteps: open the app, tap the button.\n"
              "Expected: it opens the detail screen.",
    "stack trace": "java.lang.NullPointerException: boom\n\tat com.example.Foo.bar(Foo.kt:12)\n"
                   "\tat com.example.Main.main(Main.kt:3)\nCaused by: java.lang.IllegalStateException\n"
                   "\t... 3 more",
    "two code lines": "val a = 1\nval b = 2",
    "empty": "",
}


class TestFindCode(unittest.TestCase):

    def test_normal_messages_are_not_code(self):
        for name, text in QUIET.items():
            with self.subTest(name):
                self.assertIsNone(pc.find_code(text))
                self.assertFalse(pc.has_code(text))

    def test_whole_blocks_are_found(self):
        for name, code in (("kotlin", KOTLIN), ("swift", SWIFT), ("java", JAVA),
                           ("gradle", GRADLE), ("xml", XML)):
            with self.subTest(name):
                found = pc.find_code(code)
                self.assertIsNotNone(found)
                self.assertEqual(found.code, code)
                self.assertEqual((found.start, found.end), (0, len(code)))

    def test_a_whole_file_with_odd_lines_is_found_entirely(self):
        found = pc.find_code(DISPATCHER + "\n")
        self.assertEqual(found.code, DISPATCHER)
        self.assertEqual(pc.guess_language(found.code), "kotlin")
        self.assertEqual(pc.suggest_name(found.code), "GadgetDispatcher")

    def test_a_sentence_in_a_string_is_code(self):
        self.assertNotEqual(pc.classify_line('    return "Not allowed for this user at the moment."'), pc.PROSE)
        self.assertEqual(pc.classify_line("Please check what is not allowed for this user."), pc.PROSE)

    def test_code_between_prose_is_cut_out(self):
        text = "This fails with empty lists:\n\n" + KOTLIN + "\n\nWhat should I change?"
        found = pc.find_code(text)
        self.assertEqual(found.code, KOTLIN)
        self.assertEqual(text[found.start:found.end], KOTLIN)

    def test_a_fenced_block_is_code_with_its_fences(self):
        text = "This:\n```kotlin\nval x = 1\n```\nthanks"
        found = pc.find_code(text)
        self.assertEqual(found.code, "val x = 1")
        self.assertEqual(found.fence_tag, "kotlin")
        self.assertEqual(text[found.start:found.end], "```kotlin\nval x = 1\n```")

    def test_windows_newlines(self):
        found = pc.find_code(KOTLIN.replace("\n", "\r\n"))
        self.assertEqual(found.code, KOTLIN)


class TestGuessLanguage(unittest.TestCase):

    def test_clear_winners(self):
        for expected, code in (("kotlin", KOTLIN), ("swift", SWIFT), ("java", JAVA),
                               ("groovy", GRADLE), ("xml", XML)):
            with self.subTest(expected):
                self.assertEqual(pc.guess_language(code), expected)

    def test_fence_tag_wins_and_an_unknown_tag_means_unsure(self):
        self.assertEqual(pc.guess_language(SWIFT, "kotlin"), "kotlin")
        self.assertEqual(pc.guess_language(KOTLIN, "python"), "")

    def test_unsupported_or_ambiguous_code_is_unsure(self):
        python = "def total(items):\n    s = 0\n    for i in items:\n        s += i\n    return s"
        self.assertEqual(pc.guess_language(python), "")
        self.assertEqual(pc.guess_language("x = 1"), "")

    def test_only_offered_languages(self):
        self.assertEqual(pc.guess_language(KOTLIN, known_ids=["swift"]), "")
        self.assertEqual(pc.guess_language(KOTLIN, "kotlin", known_ids=["swift"]), "")


class TestNameAndRemoval(unittest.TestCase):

    def test_suggested_name(self):
        self.assertEqual(pc.suggest_name(KOTLIN), "InvoiceService")
        self.assertEqual(pc.suggest_name(SWIFT), "CounterView")
        self.assertEqual(pc.suggest_name("fun first(items: List<Int>) = items[0]"), "first")
        self.assertEqual(pc.suggest_name(GRADLE, language_id="groovy"), "build")
        self.assertEqual(pc.suggest_name("x = 1"), pc.DEFAULT_NAME)
        self.assertEqual(pc.suggest_name(KOTLIN, ["invoiceservice"]), "InvoiceService2")
        self.assertEqual(pc.suggest_name("x", ["Snippet", "Snippet2"]), "Snippet3")

    def test_remove_segment(self):
        text = "Look:\n\n" + KOTLIN + "\n\nWhat fails?"
        self.assertEqual(pc.remove_segment(text, KOTLIN, 7), "Look:\n\nWhat fails?")
        # A wrong hint falls back to the first occurrence.
        self.assertEqual(pc.remove_segment(text, KOTLIN, 0), "Look:\n\nWhat fails?")
        self.assertEqual(pc.remove_segment(KOTLIN, KOTLIN, 0), "")
        # Gone from the text (edited meanwhile): unchanged.
        self.assertEqual(pc.remove_segment("hello", KOTLIN, 0), "hello")
        self.assertEqual(pc.remove_segment("hello", "", 0), "hello")


if __name__ == "__main__":
    unittest.main()


class TidyIndent(unittest.TestCase):
    """Owner test (2026-12-16): code copied from the middle of a method kept
    the method's indent, and the first line (where the selection began) had
    none. Only shared leading whitespace goes; nothing is re-indented."""

    def test_selection_started_mid_line(self):
        from codeveil.ui_logic.pasted_code import tidy_indent
        code = ("boolean done = false;\n            Order order = (Order) item;\n\n"
                "            if (order.ready) {\n                done = true;\n            }\n")
        self.assertEqual(tidy_indent(code), "boolean done = false;\nOrder order = (Order) item;\n\n"
                                            "if (order.ready) {\n    done = true;\n}\n")

    def test_shared_indent_and_blank_edges(self):
        from codeveil.ui_logic.pasted_code import tidy_indent
        self.assertEqual(tidy_indent("\n    a();\n    if (b) {\n        c();\n    }\n\n"),
                         "a();\nif (b) {\n    c();\n}\n")

    def test_partial_code_and_block_openers_keep_their_shape(self):
        from codeveil.ui_logic.pasted_code import tidy_indent
        # From the middle of a function to its end: braces close at the left.
        tail = "        save(x)\n    }\n}\n"
        self.assertEqual(tidy_indent(tail), tail)
        # A first line that opens a block keeps its body indented.
        opened = "class Shelf {\n    val size = 1\n"
        self.assertEqual(tidy_indent(opened), opened)
