"""Safe markdown for native UIs (codeveil/rendering/markdown.py).

The parity cases reuse the inputs of the former UI parser tests. Their
expected trees are written in that parser's tree format and converted
with from_web, so the correspondence is explicit.
"""

from __future__ import annotations

import time
import unittest

from codeveil.rendering import markdown as md
from codeveil.rendering.markdown import (
    blocks_from_segments,
    parse_markdown,
    parse_response,
    safe_href,
    to_rich_text,
)


def text_node(v):
    return {"t": "text", "v": v}


def paragraph(*c):
    return {"t": "p", "c": list(c)}


BR = {"t": "br"}


def from_web_inline(elements):
    spans = []
    for element in elements:
        kind = element["t"]
        if kind == "text":
            spans.append({"type": "text", "text": element["v"]})
        elif kind == "code":
            spans.append({"type": "code", "text": element["v"]})
        elif kind == "br":
            spans.append({"type": "break"})
        else:
            spans.append({
                "type": "bold" if kind == "strong" else "italic",
                "spans": from_web_inline(element["c"]),
            })
    return spans


def from_web(tree):
    """Former UI parser tree (parseMarkdown) -> block schema of the Python module."""
    blocks = []
    for block in tree:
        kind = block["t"]
        if kind == "p":
            blocks.append({"type": "paragraph", "spans": from_web_inline(block["c"])})
        elif kind == "h":
            blocks.append({"type": "heading", "level": block["level"],
                           "spans": from_web_inline(block["c"])})
        else:
            blocks.append({
                "type": "list", "ordered": kind == "ol", "start": block.get("start", 1),
                "items": [from_web_inline(item) for item in block["items"]],
            })
    return blocks


def text(value):
    return {"type": "text", "text": value}


def plain_paragraph(*spans):
    return {"type": "paragraph", "spans": list(spans)}


class TestWebParity(unittest.TestCase):
    """Same inputs as the former UI parser tests (extended=False)."""

    def check(self, source, web_tree, extended=False):
        self.assertEqual(parse_markdown(source, extended=extended), from_web(web_tree))

    def test_paragraphs_and_breaks(self):
        self.check("hello\nworld\n\nother", [
            paragraph(text_node("hello"), BR, text_node("world")),
            paragraph(text_node("other")),
        ])
        self.assertEqual(parse_markdown(""), [])
        self.assertEqual(parse_markdown("\n\n"), [])
        self.assertEqual(parse_markdown(None), [])

    def test_headings(self):
        self.check("# One\n## Two ##\n### Three\n#### Four\n#none", [
            {"t": "h", "level": 1, "c": [text_node("One")]},
            {"t": "h", "level": 2, "c": [text_node("Two")]},
            {"t": "h", "level": 3, "c": [text_node("Three")]},
            paragraph(text_node("#### Four"), BR, text_node("#none")),
        ])

    def test_lists(self):
        self.check("- a\n- b\n  continues\n* c\n\n3. x\n4) y\n- z", [
            {"t": "ul", "items": [[text_node("a")], [text_node("b"), BR, text_node("continues")],
                                  [text_node("c")]]},
            {"t": "ol", "start": 3, "items": [[text_node("x")], [text_node("y")]]},
            {"t": "ul", "items": [[text_node("z")]]},
        ])

    def test_list_after_paragraph_and_paragraph_after_list(self):
        self.check("Steps:\n1. one\nend", [
            paragraph(text_node("Steps:")),
            {"t": "ol", "start": 1, "items": [[text_node("one")]]},
            paragraph(text_node("end")),
        ])

    def test_inline(self):
        self.check("use `fn(a*b)` and **very *important* today** or *italic*", [paragraph(
            text_node("use "), {"t": "code", "v": "fn(a*b)"}, text_node(" and "),
            {"t": "strong", "c": [
                text_node("very "), {"t": "em", "c": [text_node("important")]},
                text_node(" today"),
            ]},
            text_node(" or "), {"t": "em", "c": [text_node("italic")]},
        )])

    def test_code_with_backticks_and_spaces(self):
        self.check("`` a`b ``", [paragraph({"t": "code", "v": "a`b"})])

    def test_unrecognized_stays_plain(self):
        self.check("2 * 3 * 4", [paragraph(text_node("2 * 3 * 4"))])
        self.check("**unclosed", [paragraph(text_node("**unclosed"))])
        self.check("`unclosed", [paragraph(text_node("`unclosed"))])
        self.check("** apart **", [paragraph(text_node("** apart **"))])
        self.check("<b>html</b> &amp;", [paragraph(text_node("<b>html</b> &amp;"))])
        self.check("> quote\n---", [paragraph(text_node("> quote"), BR, text_node("---"))])
        self.check("a_b_c and __x__", [paragraph(text_node("a_b_c and __x__"))])

    def test_crlf_and_elements_in_heading_and_list(self):
        self.check("## Change in `fn1`\r\n- **Cls1**: ready?", [
            {"t": "h", "level": 2, "c": [text_node("Change in "), {"t": "code", "v": "fn1"}]},
            {"t": "ul", "items": [[{"t": "strong", "c": [text_node("Cls1")]},
                                   text_node(": ready?")]]},
        ])

    def test_extended_mode_keeps_parity_without_new_syntax(self):
        """Inputs without quotes, rules or links parse the same in both modes."""
        for source in (
            "hello\nworld\n\nother", "# One\n## Two ##", "- a\n- b\n  continues\n3. x",
            "use `fn(a*b)` and **very *important* today**", "`` a`b ``",
            "2 * 3 * 4", "<b>html</b> &amp;", "a_b_c and __x__",
        ):
            self.assertEqual(parse_markdown(source), parse_markdown(source, extended=False))


class TestExtensions(unittest.TestCase):
    def test_quote_and_rule(self):
        self.assertEqual(parse_markdown("> quote\n> *more*\n---\nend"), [
            {"type": "quote", "spans": [
                text("quote"), {"type": "break"},
                {"type": "italic", "spans": [text("more")]},
            ]},
            {"type": "rule"},
            plain_paragraph(text("end")),
        ])
        self.assertEqual(parse_markdown("* * *\n___"), [{"type": "rule"}, {"type": "rule"}])

    def test_safe_links(self):
        self.assertEqual(
            parse_markdown("see [the docs](https://example.com/a?b=1) or [mail](mailto:a@b.c)"),
            [plain_paragraph(
                text("see "),
                {"type": "link", "href": "https://example.com/a?b=1", "text": "the docs"},
                text(" or "),
                {"type": "link", "href": "mailto:a@b.c", "text": "mail"},
            )],
        )

    def test_unsafe_links_stay_text(self):
        for source in (
            "[x](javascript:alert(1))", "[x](JavaScript:alert(1))",
            "[x](&#106;avascript:alert(1))", "[x](data:text/html,hi)",
            "[x](vbscript:msgbox)", "[x](file:///etc/passwd)", "[x](/relative)",
            "[x](//evil.example)", "[x](http:evil)", "[x](https://a b)",
            '[x](https://a"onmouseover=1)', "[x](https://a<b)", "[](https://a.b)",
            "[x](https://e.com/\x00)", "[x](https://" + "a" * md.MAX_HREF + ")",
        ):
            blocks = parse_markdown(source)
            spans = blocks[0]["spans"]
            self.assertFalse(any(span["type"] == "link" for span in spans), source)
            self.assertNotIn("<a", to_rich_text(blocks), source)

    def test_images_are_never_loaded(self):
        source = "![logo](https://example.com/x.png) and ![t](javascript:x)"
        self.assertEqual(parse_markdown(source), [plain_paragraph(text(source))])
        self.assertNotIn("<img", to_rich_text(parse_markdown(source)))
        self.assertNotIn("<a", to_rich_text(parse_markdown(source)))

    def test_safe_href(self):
        self.assertTrue(safe_href("https://x.org"))
        self.assertTrue(safe_href("HTTP://x.org/path#frag"))
        self.assertTrue(safe_href("mailto:me@x.org"))
        for url in ("", None, "javascript:x", " https://x.org", "https://", "ftp://x.org",
                    "https://x.org\n", "https://x.org\\@evil"):
            self.assertFalse(safe_href(url), url)


class TestSegments(unittest.TestCase):
    def test_blocks_from_segments(self):
        blocks = blocks_from_segments([
            {"type": "text", "text": "# Fix"},
            {"type": "code", "lang": "kotlin", "name": "Main.kt", "code": "fun a() = 1"},
            {"type": "text", "text": "done"},
        ])
        self.assertEqual(blocks, [
            {"type": "heading", "level": 1, "spans": [text("Fix")]},
            {"type": "code_block", "lang": "kotlin", "name": "Main.kt", "code": "fun a() = 1"},
            plain_paragraph(text("done")),
        ])

    def test_parse_response_splits_fences(self):
        blocks = parse_response("Intro\n\n```kotlin\nval x = \"<b>\"\n```\nbye")
        self.assertEqual([block["type"] for block in blocks],
                         ["paragraph", "code_block", "paragraph"])
        self.assertEqual(blocks[1]["code"], 'val x = "<b>"')
        self.assertEqual(blocks[1]["lang"], "kotlin")


class TestRichText(unittest.TestCase):
    def test_subset(self):
        html = to_rich_text(parse_markdown(
            "## T\n- **a** *b* `c<d>`\n\n3. x\n\n> q\n---\n[l](https://e.com/?a=1&b=\"2)"
        ))
        self.assertEqual(
            html,
            "<h4>T</h4><ul><li><b>a</b> <i>b</i> <tt>c&lt;d&gt;</tt></li></ul>"
            '<ol start="3"><li>x</li></ol><blockquote>q</blockquote><hr/>'
            "<p>[l](https://e.com/?a=1&amp;b=&quot;2)</p>",
        )

    def test_link_and_code_block(self):
        html = to_rich_text(parse_markdown("[go](https://e.com/?a=1&b=2)") + [
            {"type": "code_block", "lang": "", "name": "", "code": "<script>x</script>"},
        ])
        self.assertEqual(
            html,
            '<p><a href="https://e.com/?a=1&amp;b=2">go</a></p>'
            "<pre>&lt;script&gt;x&lt;/script&gt;</pre>",
        )

    def test_raw_html_and_entities_are_escaped(self):
        html = to_rich_text(parse_markdown(
            '<img src="https://x/y.png" onerror=alert(1)> <script>x</script> &#106; &lt;'
        ))
        self.assertNotIn("<img", html)
        self.assertNotIn("<script", html)
        self.assertIn("&amp;#106;", html)
        self.assertIn("&amp;lt;", html)

    def test_forged_link_span_is_not_emitted(self):
        """A span built by hand with an unsafe href is rendered as text."""
        html = to_rich_text([{"type": "paragraph", "spans": [
            {"type": "link", "href": "javascript:alert(1)", "text": "x"},
        ]}])
        self.assertEqual(html, "<p>x</p>")


class TestLimits(unittest.TestCase):
    def assert_fast(self, source, seconds=5.0):
        start = time.perf_counter()
        blocks = parse_markdown(source)
        to_rich_text(blocks)
        self.assertLess(time.perf_counter() - start, seconds)
        return blocks

    def test_adversarial_emphasis(self):
        self.assert_fast(("*a " * 3000 + "\n") * 40)
        self.assert_fast("**" * 4000)
        self.assert_fast("*" * 9000 + "a")

    def test_adversarial_backticks(self):
        source = " ".join("`" * n for n in range(1, 140))
        self.assert_fast((source + "\n") * 20)
        self.assert_fast("`a " * 3000)

    def test_adversarial_links(self):
        self.assert_fast("[" * 9000 + "](" * 9000)
        self.assert_fast(("[a](https://x " * 2000 + "\n") * 20)
        self.assert_fast("![a](" * 5000)

    def test_huge_input_keeps_all_text(self):
        source = "word *x* " * 70_000
        blocks = self.assert_fast(source, seconds=20.0)
        total = "".join(
            span.get("text", "") for block in blocks for span in block["spans"]
            if span["type"] == "text"
        )
        self.assertIn("word", total)
        self.assertGreater(len(blocks), 0)
        self.assertGreater(len(source), md.MAX_INPUT_CHARS)

    def test_deep_nesting_is_bounded(self):
        def depth(spans):
            inner = [depth(s["spans"]) for s in spans if "spans" in s]
            return 1 + max(inner) if inner else 0

        for source in ("**x" * 40 + "y" + "x**" * 40, "*a **b " * 500 + "c** d*" * 500):
            blocks = self.assert_fast(source)
            self.assertLessEqual(depth(blocks[0]["spans"]), md.MAX_NESTING)
        self.assert_fast("".join("*%s" % chr(97 + i % 26) for i in range(2000)) + "*" * 2000)
        old = md.MAX_NESTING
        md.MAX_NESTING = 1
        try:
            blocks = parse_markdown("**very *important* today**")
        finally:
            md.MAX_NESTING = old
        self.assertEqual(blocks, [plain_paragraph({"type": "bold", "spans": [text("very *important* today")]})])

    def test_budget_exhaustion_falls_back_to_plain_text(self):
        old = md.WORK_BUDGET
        md.WORK_BUDGET = 50
        try:
            blocks = parse_markdown("**a** " * 30)
        finally:
            md.WORK_BUDGET = old
        self.assertEqual(blocks, [plain_paragraph(text("**a** " * 30))])

    def test_long_line_is_not_inline_parsed(self):
        line = "**b** " + "x" * md.MAX_INLINE_LINE
        self.assertEqual(parse_markdown(line), [plain_paragraph(text(line))])


class TestTables(unittest.TestCase):
    TABLE = ("| Name | Kind | Size |\n"
             "|:-----|:----:|-----:|\n"
             "| `a\\|b` | **cls** | 3 |\n"
             "| x | y\n")

    def test_gfm_table_with_alignment_and_inline_spans(self):
        blocks = parse_markdown("Intro\n" + self.TABLE + "after")
        self.assertEqual([b["type"] for b in blocks], ["paragraph", "table", "paragraph"])
        table = blocks[1]
        self.assertEqual(table["align"], ["left", "center", "right"])
        self.assertEqual(table["header"][0], [{"type": "text", "text": "Name"}])
        self.assertEqual(table["rows"][0][0], [{"type": "code", "text": "a|b"}])
        self.assertEqual(table["rows"][0][1][0]["type"], "bold")
        # A short row is padded to the header width.
        self.assertEqual(len(table["rows"][1]), 3)
        self.assertEqual(table["rows"][1][2], [])

    def test_not_a_table(self):
        for source in ("a | b\nno delimiter", "| a | b |\n|---|\n| 1 | 2 |",
                       "just --- text\n---"):
            self.assertNotIn("table", [b["type"] for b in parse_markdown(source)], source)
        self.assertNotIn("table", [b["type"] for b in parse_markdown(self.TABLE, extended=False)])

    def test_table_rich_text_is_escaped(self):
        html = to_rich_text(parse_markdown("| <b>x</b> |\n|---|\n| <script> |"))
        self.assertIn("<table", html)
        self.assertIn("<th>&lt;b&gt;x&lt;/b&gt;</th>", html)
        self.assertIn("<td>&lt;script&gt;</td>", html)
        self.assertNotIn("<script>", html)
        self.assertIn('<th align="center">', to_rich_text(parse_markdown("| a |\n|:-:|")))


class TestPathTint(unittest.TestCase):
    def test_sent_file_names_are_tinted_in_text_and_code(self):
        blocks = parse_markdown("See BookRepository.kt and `search/ui/Screen.kt`, not MyBookRepository.kt.")
        html = to_rich_text(blocks, ("BookRepository.kt", "Screen.kt", "search/ui/Screen.kt"))
        self.assertIn('See <span class="path">BookRepository.kt</span> and', html)
        self.assertIn('<tt><span class="path">search/ui/Screen.kt</span></tt>', html)
        self.assertIn("MyBookRepository.kt", html)
        self.assertEqual(html.count('class="path"'), 2)

    def test_tint_is_escaped_and_optional(self):
        blocks = parse_markdown("<b>A.kt</b>")
        self.assertEqual(to_rich_text(blocks), "<p>&lt;b&gt;A.kt&lt;/b&gt;</p>")
        self.assertIn('&lt;b&gt;<span class="path">A.kt</span>&lt;/b&gt;', to_rich_text(blocks, ("A.kt",)))


if __name__ == "__main__":
    unittest.main()


class TestEmphasisOpeningWithCode(unittest.TestCase):
    def test_bold_that_starts_with_inline_code(self):
        text = "y **`acme` is not in the code** of `X.kt`."
        html = to_rich_text(parse_response(text))
        self.assertIn("<b><tt>acme</tt> is not in the code</b>", html)
        self.assertIn("<tt>X.kt</tt>", html)
        self.assertNotIn("**", html)

    def test_italic_that_starts_with_inline_code(self):
        html = to_rich_text(parse_response("*`a` b* and `c`"))
        self.assertIn("<i><tt>a</tt> b</i>", html)
