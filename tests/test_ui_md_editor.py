"""examples/markdown, used like a user would: tasks, links, settings, the open and save-as dialogs."""

import os
import tempfile
import unittest
from pathlib import Path

import htmldesk
from htmldesk import EventType
from htmldesk.testing import AppTestCase

from examples_loader import load_example

module = load_example("markdown")

TEXT = ("- [ ] one\n- [x] two\n- [ ] three\n\n[web link](https://example.com/page)\n\n"
        "![pic](http://127.0.0.1:9/none.png)\n\n[next document](second.md)\n")


class EditorTest(AppTestCase):
    size = None

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve()
        (self.folder / "a_dbl.md").write_text("# double clicked\n", encoding="utf-8")
        (self.folder / "b_typed.md").write_text("# typed\n", encoding="utf-8")
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.folder)
        module.App.own_file_dialog = True
        self.addCleanup(setattr, module.App, "own_file_dialog", False)
        self.win = module.App()
        self.editor["src"].value = TEXT
        self.editor.refresh()

    @property
    def editor(self):
        return self.win.views["main"]

    def box(self, index):
        return self.editor["preview"].query_selector_all("input.task-list-item-checkbox")[index]

    def link(self, href):
        return self.editor["preview"].query_selector(f'a[href="{href}"]')

    def test_task_checkboxes_change_the_source(self):
        tasks = []
        self.win.add_event_listener(EventType.MARKDOWN_CHANGED, tasks.append)
        self.click(self.box(0))
        self.assertEqual((tasks[-1].index, tasks[-1].checked), (0, True))
        self.assertTrue(self.editor["src"].value.startswith("- [x] one\n- [x] two\n- [ ] three\n"))
        self.assertEqual(tasks[-1].markdown, self.editor["src"].value)
        self.click(self.box(1))
        self.assertEqual((tasks[-1].index, tasks[-1].checked), (1, False))
        self.assertIn("- [ ] two", self.editor["src"].value)

    def test_go_to_source(self):
        text = "# Title\n\nsame\n\n- one\n- same\n\n```python\nimport os\nsame\n```\n"
        self.editor["src"].value = text
        self.editor.refresh()
        self.editor.set_mode("preview")
        self.settle()
        self.right_click(self.editor["preview"].query_selector_all("li")[1])
        self.settle()
        self.click(self.editor["go-to-source"])
        self.settle()
        self.assertTrue(self.editor["preview-menu"].class_list.contains("hidden"))
        self.assertTrue(self.editor["src"].focused)
        self.type("X")   # replaces the selected line
        self.assertEqual(self.editor["src"].value, text.replace("- same", "X"))
        box = self.editor["preview"].query_selector("pre code").get_bounding_client_rect()
        self.assertEqual(self.editor.source_line(self.editor["preview"].query_selector("pre"), box.y + box.height * .75), 9)

    def show(self, text):
        self.editor["src"].value = text
        self.editor.refresh()
        self.settle()
        return self.editor["preview"]

    def menu_hidden(self):
        return self.editor["preview-menu"].class_list.contains("hidden")

    def test_go_to_source_in_an_empty_code_block(self):
        preview = self.show("```\n```\n")
        self.assertEqual(self.editor.source_line(preview.query_selector("pre"), 0), 0)

    def test_the_menu_stays_in_the_window(self):
        preview = self.show("word " * 2000)
        box = preview.get_bounding_client_rect()
        self.editor.clicked_line = 0
        self.editor.show_menu(box.x + box.width + 500, box.y + 5000)
        menu = self.editor["preview-menu"].get_bounding_client_rect()
        room = self.editor.query_selector(".app").get_bounding_client_rect()
        self.assertLessEqual(menu.x + menu.width, room.width)
        self.assertLessEqual(menu.y + menu.height, room.height)
        self.assertGreater(menu.width, menu.height)

    def test_escape_and_scrolling_close_the_menu(self):
        preview = self.show("line\n\n" * 200)
        paragraph = preview.query_selector("p")
        self.right_click(paragraph)
        self.assertFalse(self.menu_hidden())
        self.press("Escape")
        self.assertTrue(self.menu_hidden())
        self.right_click(paragraph)
        preview.scroll_top = 100
        self.settle()
        self.assertTrue(self.menu_hidden())

    def test_no_menu_where_there_is_no_source_line(self):
        self.right_click(self.show("<div>raw html</div>\n"))
        self.assertTrue(self.menu_hidden())

    def test_an_image_from_a_trusted_address_is_tried_without_a_click(self):
        # nothing is loaded in headless mode, so it reports that it could not
        self.wait_for(lambda: "Could not load" in self.editor["preview"].query_selector(".htmldesk-ext-text").inner_text)

    def test_an_external_link_asks_first(self):
        self.click(self.link("https://example.com/page"))
        self.press("Escape", window=self.dialog())
        self.assertEqual((self.dialogs, self.opened_urls), ([], []))
        self.click(self.link("https://example.com/page"))
        self.click(self.dialog().query_selector("#buttons button"))   # "Open"; Cancel is the default
        self.assertEqual(self.opened_urls, ["https://example.com/page"])

    def test_settings_view(self):
        self.click(self.editor["settings"])
        settings = self.editor
        self.assertEqual(settings.view_name, "settings.html")
        self.click(settings["domain"])
        self.type("Example.COM\n")
        self.assertEqual(htmldesk.get_trusted_domains(), ["example.com"])
        self.click(settings["domain"])
        self.type("not a domain")
        self.click(settings["add-domain"])
        self.assertEqual(htmldesk.get_trusted_domains(), ["example.com"])
        self.click(settings.element.query_selector(".remove-domain"))
        self.assertEqual(htmldesk.get_trusted_domains(), [])
        self.click(settings["theme-dark"])
        self.assertEqual(htmldesk.settings["theme"], "dark")
        self.click(settings["back"])
        self.assertEqual(self.editor.view_name, "editor.html")
        self.click(self.box(2))                                        # the text survived the visit
        self.assertIn("- [x] two\n- [x] three", self.editor["src"].value)

    def test_link_to_another_document_and_back(self):
        clicked = []
        self.win.add_event_listener(EventType.LINK_CLICKED, lambda e: clicked.append((e.href, e.view)))
        self.click(self.link("second.md"))
        self.assertEqual(clicked, [("second.md", "second.md")])
        self.assertEqual(self.win.doc_name, "second.md")
        self.press("ArrowLeft", alt=True)
        self.assertEqual(self.win.doc_name, "Markdown editor")

    def type_name(self, dialog, name):
        self.click(dialog["fd-name"])
        self.press("a", ctrl=True)
        self.type(name)
        self.press("Enter")

    def test_open_by_typing_and_by_double_click(self):
        self.click(self.editor["open-file"])
        self.type_name(self.dialog(), "b_typed.md")
        self.assertEqual(self.win.doc_name, "b_typed.md")
        self.press("ArrowLeft", alt=True)
        self.assertEqual(self.win.doc_name, "Markdown editor")
        self.click(self.editor["open-file"])
        self.double_click(self.dialog().query_selector('[data-file="a_dbl.md"]'))
        self.assertEqual(self.win.doc_name, "a_dbl.md")

    def test_save_as_asks_before_replacing(self):
        self.click(self.editor["save-as"])
        self.type_name(self.dialog(), "a_dbl.md")
        self.assertEqual(self.dialog().title, "Confirm Save As")
        self.press("Enter", window=self.dialog())       # the default: choose another name
        self.assertEqual((self.folder / "a_dbl.md").read_text(encoding="utf-8"), "# double clicked\n")
        self.type_name(self.dialog(), "saved")
        self.assertEqual(self.win.doc_name, "saved.md")
        self.assertEqual((self.folder / "saved.md").read_text(encoding="utf-8"), TEXT)


if __name__ == "__main__":
    unittest.main()
