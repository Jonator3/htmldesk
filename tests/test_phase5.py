"""Phase 5: markdown (``<md>`` tags, ``element.markdown``, safe mode, highlighted code, ``Dialog(markdown=True)``).

Headless; tests/gui/phase5_driver.py types into a real window.
"""

import tempfile
import unittest
from pathlib import Path

import htmldesk
from htmldesk import Dialog, Window, _assets, _markdown, _native


def md(text, safe=False):
    return _native.markdown_to_html(text, safe)


class RenderTest(unittest.TestCase):
    def test_commonmark_basics(self):
        out = md("# Title\n\nSome **bold**, *italic* and `code`.\n\n- a\n- b\n")
        self.assertIn("<h1", out)
        self.assertIn("<strong>bold</strong>", out)
        self.assertIn("<em>italic</em>", out)
        self.assertIn("<code>code</code>", out)
        self.assertIn("<li>a</li>", out)

    def test_github_extensions(self):
        self.assertIn("<del>gone</del>", md("~~gone~~"))
        table = md("| a | b |\n|---|:-:|\n| 1 | 2 |\n")
        self.assertIn("<table>", table)
        self.assertIn("<th", table)
        tasks = md("- [x] done\n- [ ] open\n")
        self.assertIn('type="checkbox"', tasks)
        self.assertIn("checked", tasks)
        self.assertIn("task-list-item", tasks)
        self.assertIn('<a href="https://example.org">', md("see https://example.org now"))
        self.assertIn("footnote", md("text[^1]\n\n[^1]: the note\n"))
        alert = md("> [!WARNING]\n> careful\n")
        self.assertIn("markdown-alert-warning", alert)
        self.assertIn("Warning", alert)

    def test_headings_get_ids(self):
        self.assertIn('id="hello-world"', md("## Hello World"))

    def test_code_is_highlighted_with_classes(self):
        out = md("```rust\nfn main() {}\n```\n")
        self.assertIn('class="language-rust"', out)
        self.assertIn('<span class="', out)
        self.assertIn("storage type function rust", out)
        plain = md("```\njust text\n```\n")
        self.assertIn("just text", plain)

    def test_unknown_language_does_not_fail(self):
        self.assertIn("x = 1", md("```nosuchlang\nx = 1\n```\n"))

    def test_raw_html_is_kept_unless_safe(self):
        self.assertIn('<span style="color: red">hi</span>', md('<span style="color: red">hi</span>'))
        safe = md('<span style="color: red">hi</span> <script>x</script>', safe=True)
        self.assertNotIn("<span", safe)
        self.assertNotIn("<script>", safe)
        self.assertIn("&lt;span", safe)

    def test_safe_mode_drops_dangerous_links(self):
        self.assertNotIn("javascript:", md("[x](javascript:alert(1))", safe=True))

    def test_empty_and_odd_input(self):
        self.assertEqual(md(""), "")
        self.assertIn("&lt;", md("a < b", safe=True))
        md("\x00 weird \u2028 text \U0001f600")


class DedentTest(unittest.TestCase):
    def test_indented_block(self):
        self.assertEqual(_markdown.dedent("\n      # T\n\n      text\n    "), "# T\n\ntext")

    def test_keeps_relative_indent(self):
        self.assertEqual(_markdown.dedent("\n    - a\n      - b\n    "), "- a\n  - b")

    def test_text_starting_on_the_tag_line(self):
        self.assertEqual(_markdown.dedent("# T\n      more\n      lines"), "# T\nmore\nlines")

    def test_single_line_and_empty(self):
        self.assertEqual(_markdown.dedent("  hi  "), "hi")
        self.assertEqual(_markdown.dedent("\n   \n"), "")

    def test_tabs_and_blank_lines_inside(self):
        self.assertEqual(_markdown.dedent("\n\ta\n\n\tb\n"), "a\n\nb")


class TagTest(unittest.TestCase):
    def test_md_becomes_a_div(self):
        out = _markdown.expand("<body><md>\n  Hello **you**\n</md></body>")
        self.assertNotIn("<md", out)
        self.assertIn('class="markdown-body htmldesk-md"', out)
        self.assertIn("<strong>you</strong>", out)
        self.assertIn('data-htmldesk-md="Hello **you**"', out)

    def test_attributes(self):
        out = _markdown.expand('<md id="n" class="card" style="margin:0" safe target="content">[x](a.html) <b>b</b></md>')
        self.assertIn('id="n"', out)
        self.assertIn('class="markdown-body htmldesk-md card"', out)
        self.assertIn('style="margin:0"', out)
        self.assertIn('<a target="content" href="a.html">', out)
        self.assertIn("&lt;b&gt;", out)
        self.assertNotIn(" safe", out.split(">")[0])

    def test_safe_can_be_switched_off(self):
        self.assertIn("<b>b</b>", _markdown.expand('<md safe="false"><b>b</b></md>'))

    def test_two_blocks_and_surrounding_html_untouched(self):
        out = _markdown.expand("<h1>A</h1><md>one</md><p>between</p><MD>two</MD>")
        self.assertIn("<h1>A</h1>", out)
        self.assertIn("<p>between</p>", out)
        self.assertEqual(out.count("markdown-body"), 2)

    def test_comments_are_skipped(self):
        page = "<!-- an <md> tag is explained here --><md>x</md>"
        out = _markdown.expand(page)
        self.assertTrue(out.startswith("<!-- an <md> tag is explained here -->"))
        self.assertIn("<p>x</p>", out)

    def test_other_tags_starting_with_md_are_not_touched(self):
        self.assertEqual(_markdown.expand("<mdx>a</mdx>"), "<mdx>a</mdx>")

    def test_links_to_anchors_keep_no_target(self):
        out = _markdown.expand('<md target="t">## H\n\n[a](x.html)</md>')
        self.assertIn('<a target="t" href="x.html">', out)
        self.assertNotIn('target="t" href="#', out)

    def test_page_without_md_is_returned_as_is(self):
        page = "<p>no markdown</p>"
        self.assertIs(_markdown.expand(page), page)


FILES = {
    "main.html": """<!DOCTYPE html><html><head></head><body>
<md id="intro">
  # Hello {{ name }}

  Items: {% for i in items %}`{{ i }}` {% endfor %}
</md>
<iframe name="side" src="side.html"></iframe>
</body></html>""",
    "side.html": """<md id="inframe">
  ## In a frame

  **frame text**
</md>""",
    "partial.html": "<md>\n  - {{ a }}\n  - {{ b }}\n</md>",
}


class PageTest(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        for name, text in FILES.items():
            (Path(self._dir.name) / name).write_text(text, encoding="utf-8")
        self.window = Window(self._dir.name, "main.html", show=False, data={"name": "Ada", "items": [1, 2]})
        self.addCleanup(self.window.close)

    def test_md_in_a_view_is_rendered_after_the_template(self):
        intro = self.window["intro"]
        self.assertIn("Hello Ada", intro.inner_text)
        self.assertIn("<code>1</code>", intro.inner_html)
        self.assertEqual(intro.get_attribute("class"), "markdown-body htmldesk-md")
        self.assertEqual(self.window.query_selector("#intro h1").inner_text, "Hello Ada")

    def test_md_in_a_frame_view(self):
        frame = self.window.views["side"]
        self.assertIn("frame text", frame["inframe"].inner_text)
        self.assertIsNone(self.window.get("inframe"))

    def test_render_partials_expand_md(self):
        html = self.window.render("partial.html", {"a": "x", "b": "y"})
        self.assertIn("<li>x</li>", html)
        self.assertNotIn("<md", html)
        self.assertIn("<li>q</li>", self.window.render_string("<md>- q</md>"))

    def test_html_string_windows_work_too(self):
        w = Window(html="<md id='m'>a *b*</md>", show=False)
        self.addCleanup(w.close)
        self.assertIn("<em>b</em>", w["m"].inner_html)

    def test_autoescaped_markdown_variable_needs_safe_filter(self):
        (Path(self._dir.name) / "var.html").write_text("<md id='m'>{{ text | safe }}</md><md id='e'>{{ text }}</md>")
        w = Window(self._dir.name, "var.html", data={"text": "> quote"}, show=False)
        self.addCleanup(w.close)
        self.assertIn("<blockquote>", w["m"].inner_html)
        self.assertNotIn("<blockquote>", w["e"].inner_html)   # auto-escaped: the > is no longer a quote marker


class ElementTest(unittest.TestCase):
    def setUp(self):
        self.window = Window(html='<div id="a" class="box">old</div><p id="b">x</p>', show=False)
        self.addCleanup(self.window.close)

    def test_assigning_markdown(self):
        el = self.window["a"]
        self.assertIsNone(el.markdown)
        el.markdown = "# Hi\n\n*there*"
        self.assertEqual(el.markdown, "# Hi\n\n*there*")
        self.assertEqual(el.query_selector("h1").inner_text, "Hi")
        self.assertIn("<em>there</em>", el.inner_html)
        self.assertEqual(el.class_name, "box markdown-body")
        el.markdown = "again"
        self.assertEqual(el.class_name, "box markdown-body")
        self.assertEqual(el.inner_text.strip(), "again")

    def test_set_markdown_safe(self):
        el = self.window["b"]
        el.set_markdown("<b>x</b>", safe=True)
        self.assertIsNone(el.query_selector("b"))
        el.set_markdown("<b>x</b>")
        self.assertIsNotNone(el.query_selector("b"))

    def test_markdown_is_removed_with_inner_html(self):
        el = self.window["a"]
        el.markdown = "x"
        el.inner_html = "plain"
        self.assertEqual(el.inner_text, "plain")


class DialogTest(unittest.TestCase):
    def test_markdown_dialog_renders_text(self):
        d = Dialog("**Really?**\n\n- one\n- two", markdown=True)
        self.addCleanup(d.close)
        self.assertEqual(d["text"].query_selector("strong").inner_text, "Really?")
        self.assertEqual(len(d["text"].query_selector_all("li")), 2)
        self.assertIn("markdown-body", d["text"].class_name)

    def test_markdown_dialog_escapes_raw_html(self):
        d = Dialog("<b>no</b> and <script>x</script>", markdown=True)
        self.addCleanup(d.close)
        self.assertIsNone(d["text"].query_selector("b"))
        self.assertIsNone(d["text"].query_selector("script"))

    def test_plain_dialog_is_unchanged(self):
        d = Dialog("**not markdown**")
        self.addCleanup(d.close)
        self.assertEqual(d["text"].inner_text, "**not markdown**")
        self.assertIsNone(d["text"].query_selector("strong"))

    def test_markdown_dialog_height_follows_content(self):
        short = Dialog("hi", markdown=True)
        long = Dialog("\n".join(f"- line {i}" for i in range(12)), markdown=True)
        self.addCleanup(short.close)
        self.addCleanup(long.close)
        self.assertGreater(long._measured_size[1], short._measured_size[1] + 100)


class CssTest(unittest.TestCase):
    def test_stylesheet_has_markdown_and_both_highlight_themes(self):
        css = "\n".join(_assets._sheets())
        self.assertIn(".markdown-body", css)
        self.assertIn(':root[data-theme="light"] .markdown-body', css)
        self.assertIn(':root[data-theme="dark"] .markdown-body', css)
        self.assertIn(".keyword", css)
        self.assertNotIn("/*\n *", _assets.highlight_css())

    def test_pages_carry_the_markdown_css(self):
        w = Window(html="<p>x</p>", show=False)
        self.addCleanup(w.close)
        self.assertIn(".markdown-body", w.view.query_selector("style").inner_text)


class TextareaTest(unittest.TestCase):
    def test_value_of_a_textarea_set_before_layout_is_its_text(self):
        w = Window(html='<textarea id="t"></textarea>', show=False)
        self.addCleanup(w.close)
        w["t"].value = "one\ntwo"
        self.assertEqual(w["t"].value, "one\ntwo")
        self.assertEqual(w["t"].inner_text, "one\ntwo")


if __name__ == "__main__":
    unittest.main()


class SampleTest(unittest.TestCase):
    """examples/markdown/sample.md claims to use every supported feature."""

    def test_sample_renders_every_feature(self):
        from pathlib import Path

        text = (Path(__file__).parent.parent / "examples" / "markdown" / "sample.md").read_text(encoding="utf-8")
        html = _native.markdown_to_html(text)
        for needle in ("<h1", "<h6", "<em>", "<strong>", "<del>", "<table", "<dl", "<kbd>", "<details", "footnote",
                       "markdown-alert-note", "markdown-alert-tip", "markdown-alert-important",
                       "markdown-alert-warning", "markdown-alert-caution", "<blockquote", "<hr", "<ol", "<ul",
                       'type="checkbox"', "<pre", "<code>", "<a href"):
            self.assertIn(needle, html, needle)


class TaskListTest(unittest.TestCase):
    TEXT = "- [ ] a\n- [x] b\n\n```\n- [ ] not a task\n```\n\n1. [ ] c\n"

    def test_checkboxes_are_enabled(self):
        html = _native.markdown_to_html(self.TEXT)
        self.assertEqual(html.count("task-list-item-checkbox"), 3)
        self.assertNotIn("disabled", html)

    def test_toggle_task(self):
        t = _markdown.toggle_task
        self.assertEqual(t(self.TEXT, 0, True).splitlines()[0], "- [x] a")
        self.assertEqual(t(self.TEXT, 1, False).splitlines()[1], "- [ ] b")
        self.assertIn("1. [x] c", t(self.TEXT, 2, True))      # code fences are skipped
        self.assertIn("- [ ] not a task", t(self.TEXT, 2, True))
        self.assertIsNone(t(self.TEXT, 3, True))

    def test_click_changes_source_and_fires_event(self):
        window = Window(html="<div id='m'></div>")
        window["m"].set_markdown(self.TEXT)
        seen = []
        window.add_event_listener(htmldesk.EventType.MARKDOWN_CHANGED, seen.append)
        box = window["m"].query_selector_all("input.task-list-item-checkbox")[0]
        box.checked = True
        window._task_changed(type("E", (), {"target": box})())
        self.assertEqual(window["m"].markdown.splitlines()[0], "- [x] a")
        self.assertEqual((seen[0].index, seen[0].checked), (0, True))
        self.assertEqual(seen[0].markdown, window["m"].markdown)
        window.close()
