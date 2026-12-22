"""examples/dev/phase5 (the <md> demo), driven: live preview, safe mode, theme button, markdown dialog."""

import unittest

from htmldesk import EventType
from htmldesk.testing import AppTestCase

from examples_loader import load_example

module = load_example("dev", "phase5")


class MarkdownDemoTest(AppTestCase):
    size = None

    def setUp(self):
        self.win = module.Demo()

    @property
    def frame(self):
        return self.win.views["main"]

    def open_editor(self):
        self.click('a[href="editor.html"]')
        self.assertEqual(self.frame.view_name, "editor.html")

    def test_the_md_block_of_the_view_is_rendered(self):
        about = self.frame["intro"]
        self.assertEqual(about.query_selector("h2").inner_text, "Markdown in htmldesk (Phase 5)")
        self.assertEqual((len(about.query_selector_all("table")), len(about.query_selector_all("pre"))), (1, 1))

    def test_typing_updates_the_preview(self):
        self.open_editor()
        self.assertIn("Live preview", self.frame["preview"].inner_text)
        self.click(self.frame["src"])
        self.press("End", ctrl=True)
        self.type("ZZ9")
        self.assertIn("ZZ9", self.frame["preview"].inner_text)

    def test_safe_mode_shows_raw_html_as_text(self):
        self.open_editor()
        self.assertNotIn("<span", self.frame["preview"].inner_text)
        self.click(self.frame["safe"])
        self.assertIn("<span", self.frame["preview"].inner_text)

    def test_theme_button_and_markdown_dialog(self):
        themes = []
        self.win.add_event_listener(EventType.THEME_CHANGED, lambda e: themes.append(e.theme))
        self.click("#theme")
        self.assertEqual(themes, ["dark"])
        self.click("#dialog")
        self.assertEqual(len(self.dialogs), 1)
        self.press("Escape", window=self.dialog())
        self.assertEqual(self.dialogs, [])


if __name__ == "__main__":
    unittest.main()
