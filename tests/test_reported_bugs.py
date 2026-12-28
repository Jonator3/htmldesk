"""Bugs reported by projects that use htmldesk."""

import tempfile
import unittest
from pathlib import Path

from htmldesk import EventType, Window
from htmldesk.testing import AppTestCase

from examples_loader import load_example

load_example("markdown")  # puts the example folder on the import path
from file_dialog import FileDialog  # noqa: E402

SCROLL_BOX = """<style>body{margin:0}</style>
<button id="above" style="position:absolute;top:20px;height:30px;width:200px">above</button>
<div id="box" style="position:absolute;top:60px;width:200px;height:100px;overflow:auto">
  <div id="content" style="width:1000px;height:1000px"></div>
</div>"""


class EmptyTextTest(AppTestCase):
    def test_empty_text_removes_the_content_from_the_layout(self):
        contents = {"text": "old", "inline child": "old <b>text</b>", "block child": "<div>old</div>",
                    "list item": "<ul><li>old</li></ul>", "button": "<button>old</button>"}
        for name, content in contents.items():
            for attribute in ("inner_text", "text_content"):
                with self.subTest(name, attribute=attribute):
                    window = Window(html=f'<div id="box">{content}</div>')
                    box = window["box"]
                    self.settle()
                    self.assertGreater(box.get_bounding_client_rect().height, 0)
                    setattr(box, attribute, "")
                    self.settle()
                    self.assertEqual(box.get_bounding_client_rect().height, 0)
                    window.close()


class ScrollContainerTest(AppTestCase):
    def setUp(self):
        self.win = Window(html=SCROLL_BOX)
        self.clicked = []
        for name in ("above", "box"):
            self.win[name].add_event_listener(EventType.CLICK, lambda e: self.clicked.append(e.target.id))

    def test_own_scroll_does_not_move_the_box(self):
        box, content = self.win["box"], self.win["content"]
        box_before = box.get_bounding_client_rect()
        content_before = content.get_bounding_client_rect()
        self.wheel(box, dx=30, dy=40, lines=False)
        self.assertEqual(box.get_bounding_client_rect(), box_before)
        content_after = content.get_bounding_client_rect()
        self.assertEqual((content_after.x, content_after.y), (content_before.x - 30, content_before.y - 40))

    def test_clipped_content_gets_no_clicks(self):
        self.win["box"].scroll_top = 80
        self.settle()
        for y in (35, 100, 300):  # above, inside and below the box
            self.click((100, y))
        self.assertEqual(self.clicked, ["above", "content"])

    def test_clipped_content_gets_no_wheel(self):
        self.wheel((100, 300), dy=40, lines=False)
        self.assertEqual(self.win["box"].scroll_top, 0)


class FileDialogScrollTest(AppTestCase):
    def test_scrolling_to_the_current_folder_again_keeps_the_place(self):
        with tempfile.TemporaryDirectory() as folder:
            for number in range(60):
                Path(folder, f"d{number:02}").mkdir()
            dialog = FileDialog(Path(folder, "d20").resolve(), "a.md")
            dialog.show(callback=lambda answer: None)
            self.settle()
            tree = dialog["fd-tree"]
            first = tree.scroll_top  # opening the dialog has scrolled there
            self.assertGreater(first, 0)
            dialog.scroll_to_current()
            self.settle()
            self.assertEqual(tree.scroll_top, first)


if __name__ == "__main__":
    unittest.main()
