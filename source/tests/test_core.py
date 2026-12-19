"""Core conversion tests for KM-markdown-copy (runs without Sublime Text).

API under test:
    km_md_core.render_html(markdown_text: str) -> str
        Clean semantic HTML fragment (no <html>/<body>, no inline styles),
        raw HTML escaped, dangerous URL schemes removed.
    km_md_core.build_rich_payload(markdown_text: str) -> dict
        {"html": complete styled HTML document (inline styles, no <img>,
                 images replaced by alt text, no remote resource loads),
         "text": readable plain text with Markdown markers removed}
"""
import importlib
import os
import sys
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)  # test-only path setup


def _load_core():
    try:
        return importlib.import_module("km_md_core")
    except ModuleNotFoundError as exc:
        if exc.name == "km_md_core":
            return None
        raise


class _CoreTestBase(unittest.TestCase):
    def setUp(self):
        self.core = _load_core()
        self.assertIsNotNone(self.core, "missing implementation: km_md_core.py not found")

    def render(self, md):
        self.assertTrue(hasattr(self.core, "render_html"),
                        "missing implementation: km_md_core.render_html not defined")
        return self.core.render_html(md)

    def payload(self, md):
        self.assertTrue(hasattr(self.core, "build_rich_payload"),
                        "missing implementation: km_md_core.build_rich_payload not defined")
        result = self.core.build_rich_payload(md)
        self.assertIsInstance(result, dict)
        self.assertIsInstance(result.get("html"), str, "payload['html'] must be str")
        self.assertIsInstance(result.get("text"), str, "payload['text'] must be str")
        return result


class RenderHtmlTest(_CoreTestBase):
    def test_heading_and_strong_end_to_end(self):
        html = self.render("# Title\n\n**Hello**")
        self.assertIn("<h1>Title</h1>", html)
        self.assertIn("<strong>Hello</strong>", html)

    def test_fragment_is_clean_semantic(self):
        html = self.render("Para")
        self.assertNotIn("<html", html.lower())
        self.assertNotIn("<body", html.lower())
        self.assertNotIn("style=", html)

    def test_gfm_table(self):
        html = self.render("| A | B |\n|---|---|\n| 1 | 2 |\n")
        self.assertIn("<table", html)
        self.assertRegex(html, r"<th[^>]*>A</th>")
        self.assertRegex(html, r"<td[^>]*>2</td>")

    def test_strikethrough(self):
        self.assertIn("<del>gone</del>", self.render("~~gone~~"))

    def test_task_list(self):
        html = self.render("- [x] done\n- [ ] todo\n")
        self.assertEqual(html.count('type="checkbox"'), 2, html)
        self.assertIn("checked", html)
        self.assertIn("done", html)
        self.assertIn("todo", html)

    def test_fenced_code_escaped_with_language(self):
        html = self.render("```python\nif a < b and c > d: print('&')\n```\n")
        self.assertIn("<pre>", html)
        self.assertIn('class="language-python"', html)
        self.assertIn("a &lt; b", html)
        self.assertIn("c &gt; d", html)
        self.assertIn("&amp;", html)

    def test_raw_html_escaped(self):
        html = self.render('<script>alert(1)</script>\n\nhi <b onclick="x()">b</b>')
        self.assertNotIn("<script", html.lower())
        self.assertNotIn("<b ", html)
        self.assertIn("&lt;script&gt;", html)

    def test_dangerous_link_schemes_blocked(self):
        for url in ("javascript:alert(1)", "JaVaScRiPt:alert(1)",
                    "vbscript:msgbox(1)", "data:text/html,<script>x</script>"):
            with self.subTest(url=url):
                html = self.render("[click](%s)" % url).lower()
                self.assertNotIn("javascript:", html)
                self.assertNotIn("vbscript:", html)
                self.assertNotIn('href="data:', html)
                self.assertIn("click", html)

    def test_dangerous_image_scheme_blocked(self):
        html = self.render("![pic](javascript:alert(1))").lower()
        self.assertNotIn("javascript:", html)

    def test_safe_link_kept(self):
        html = self.render("[site](https://example.com/a?b=1&c=2)")
        self.assertIn('href="https://example.com/a?b=1&amp;c=2"', html)

    def test_literal_unicode_quotes_backticks(self):
        html = self.render('Say "hi" — café ✓ ``a`b``')
        self.assertIn("café", html)
        self.assertIn("—", html)
        self.assertIn("✓", html)
        self.assertRegex(html, r"(\"|&quot;|&#34;)hi(\"|&quot;|&#34;)")
        self.assertIn("<code>a`b</code>", html)


class BuildRichPayloadTest(_CoreTestBase):
    SAMPLE = (
        "# Title\n\nSome **bold** and *em* and ~~del~~ [link](https://example.com).\n\n"
        "- item one\n- item two\n\n> quoted\n\n```\ncode `x`\n```\n"
    )

    def test_html_is_complete_styled_document(self):
        html = self.payload(self.SAMPLE)["html"]
        low = html.lower()
        self.assertIn("<html", low)
        self.assertIn("<body", low)
        self.assertIn('<meta charset="utf-8">', low)
        self.assertIn("style=", html, "rich HTML must carry inline styles")
        self.assertIn("Title</h1>", html)
        self.assertIn("<strong", html)

    def test_rich_html_has_no_remote_or_script_loads(self):
        html = self.payload(self.SAMPLE)["html"].lower()
        for needle in ("<script", "<link", "@import", "url(", "<iframe"):
            self.assertNotIn(needle, html)

    def test_images_replaced_with_alt_text(self):
        result = self.payload("Look: ![A red barn](https://example.com/barn.png) end")
        self.assertNotIn("<img", result["html"].lower())
        self.assertNotIn("example.com/barn.png", result["html"])
        self.assertIn("A red barn", result["html"])
        self.assertIn("A red barn", result["text"])
        self.assertNotIn("![", result["text"])

    def test_text_has_markers_removed(self):
        text = self.payload(self.SAMPLE)["text"]
        for word in ("Title", "bold", "em", "del", "link", "item one", "quoted", "code `x`"):
            self.assertIn(word, text)
        self.assertNotIn("**", text)
        self.assertNotIn("~~", text)
        self.assertNotIn("# Title", text)
        self.assertNotIn("](", text)
        self.assertNotIn("```", text)
        self.assertNotIn("<", text, "plain text must not contain HTML tags")

    def test_text_unescaped_literals(self):
        text = self.payload('Say "hi" & <ok> — café ✓ ``a`b``')["text"]
        self.assertIn('"hi"', text)
        self.assertIn("& <ok>", text)
        self.assertIn("— café ✓", text)
        self.assertIn("a`b", text)
        self.assertNotIn("&quot;", text)
        self.assertNotIn("&amp;", text)

    def test_rich_html_escapes_raw_html_and_blocks_dangerous_urls(self):
        # Blank line required: a line starting with <script> opens a raw HTML
        # block (CommonMark type 1) that swallows the rest of the line, so the
        # link would otherwise be literal text rather than a link.
        html = self.payload("<script>x</script>\n\n[a](javascript:alert(1))")["html"].lower()
        self.assertNotIn("<script", html)
        self.assertNotIn("javascript:", html)


class LiteralJavascriptTextRegressionTest(_CoreTestBase):
    """URL sanitizing must only affect link/image destinations, never literal text."""

    INLINE = "Run `javascript:alert(1)` here"
    FENCED = "```\nhref = 'javascript:void(0)'\n```\n"

    def test_render_html_keeps_literal_code(self):
        self.assertIn("<code>javascript:alert(1)</code>", self.render(self.INLINE))
        self.assertIn("javascript:void(0)", self.render(self.FENCED))

    def test_rich_payload_keeps_literal_code(self):
        for md, needle in ((self.INLINE, "javascript:alert(1)"),
                           (self.FENCED, "javascript:void(0)")):
            with self.subTest(md=md):
                result = self.payload(md)
                self.assertIn(needle, result["html"])
                self.assertIn(needle, result["text"])

    def test_link_blocked_but_adjacent_code_kept(self):
        html = self.render("[a](javascript:alert(1)) and `javascript:x`")
        self.assertNotIn('href="javascript:', html.lower())
        self.assertIn("<code>javascript:x</code>", html)


if __name__ == "__main__":
    unittest.main()
