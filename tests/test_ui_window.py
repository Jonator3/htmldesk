"""The window app of tests/gui/gui_app.py, driven headless: handlers, forms, dialogs, window methods.

What needs a real OS window (window manager, close button, wake-ups) is in tests/gui/driver.py.
"""

import importlib.util
import unittest
from pathlib import Path

from htmldesk.testing import AppTestCase

spec = importlib.util.spec_from_file_location("gui_app_headless", Path(__file__).parent / "gui" / "gui_app.py")
gui_app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gui_app)


class GuiAppTest(AppTestCase):
    size = None

    def setUp(self):
        self.lines = []
        gui_app.out = lambda *parts: self.lines.append(" ".join(map(str, parts)))
        gui_app.QUIT_MODE = False
        self.win = gui_app.Main()

    def take(self, prefix=""):
        """The reported lines starting with ``prefix``; forgets all of them."""
        found = [line for line in self.lines if line.startswith(prefix)]
        self.lines.clear()
        return found

    def test_click_and_modifier_keys(self):
        self.click((510, 60))
        self.assertEqual(self.take("ON b1"), ["ON b1 False False 510 60"])
        self.click("#b1", ctrl=True)
        self.assertEqual(self.take("ON b1")[0].split()[2:4], ["True", "False"])

    def test_selector_handlers(self):
        self.click("#i1")
        self.assertEqual(self.take("ITEM"), ["ITEM i1 i1"])
        self.click("#b1")                       # adds #i2
        self.click("#i2")
        self.assertEqual(self.take("ITEM"), ["ITEM i2 i2"])

    def test_async_handler(self):
        self.click("#b2")
        self.assertEqual(self.take("ASYNC"), ["ASYNC start"])
        self.wait_for(lambda: self.lines)
        self.assertEqual(self.take("ASYNC"), ["ASYNC end async done"])

    def test_keyboard_and_value(self):
        self.click("#field")
        self.type("ab")
        self.assertEqual(self.take(), ["KEY a False", "INPUT a a", "KEY b False", "INPUT ab ab"])
        self.press("Escape")
        self.assertEqual(self.take("KEY"), ["KEY Escape False"])

    def test_double_click(self):
        self.click("#dbl")
        self.assertEqual(self.take(), [])
        self.double_click("#dbl")
        self.assertEqual(self.take(), ["DBLCLICK"])

    def test_focus_and_blur(self):
        self.click("#f1")
        self.assertEqual(self.take(), ["F1 FOCUS"])
        self.click("#f2")
        self.assertEqual(self.take(), ["F1 BLUR", "F2 FOCUS"])

    def test_change(self):
        self.click("#txt")
        self.type("hi")
        self.click("#f1")                       # leaving the field commits the value
        self.assertEqual(self.take("CHANGE"), ["CHANGE txt hi"])
        self.click("#chk")
        self.assertEqual(self.take("CHANGE"), ["CHANGE chk"])

    def test_wheel_and_scroll(self):
        self.wheel("#scroller", dy=20)
        self.assertEqual(self.take(), ["WHEEL 0.0 20.0 True False", "SCROLL"])
        self.wheel("#scroller", dy=-20)
        self.assertEqual(self.take(), ["WHEEL 0.0 -20.0 True False", "SCROLL"])

    def test_form(self):
        self.click("#who")
        self.type("Ada")
        self.click("#send")
        self.assertEqual(self.take("SUBMIT"), ['SUBMIT {"age": 3.0, "agree": false, "who": "Ada"}'])
        self.click("#agree")
        self.click("#send")
        self.assertIn('"agree": true', self.take("SUBMIT")[0])

    def test_dialog_is_modal_and_answers(self):
        self.click("#b3")
        dialog = self.dialog()
        measured = self.take("DLGH")[0].split()[1]
        self.assertEqual("x".join(str(int(v)) for v in dialog.viewport_size), measured)
        with self.assertRaisesRegex(AssertionError, "blocked"):
            self.click(self.win["b1"])
        self.click(self.win["b1"], force=True)  # as on screen: nothing arrives
        self.assertEqual(self.take(), [])
        self.press("Enter", window=dialog)      # the default button
        self.assertEqual(self.take("DIALOG"), ["DIALOG True"])
        self.click("#b1")
        self.assertEqual(len(self.take("ON b1")), 1)

    def test_dialog_escape_and_close_button_answer_none(self):
        self.click("#b3")
        self.press("Escape", window=self.dialog())
        self.assertEqual(self.take("DIALOG "), ["DIALOG None"])
        self.click("#b3")
        self.take()
        self.request_close(self.dialog())
        self.assertEqual(self.take("DIALOG "), ["DIALOG None"])

    def test_hide_show_and_title(self):
        self.click("#b5")
        self.assertEqual(self.take(), ["HIDDEN False", "SHOWN again"])
        self.assertEqual((self.windows, self.win.title), ([self.win], "renamed"))
        self.click("#i1")                       # works again, with the content changed while hidden
        self.assertEqual(self.win["i1"].inner_text, "changed while hidden")
        self.assertEqual(self.take("ITEM"), ["ITEM i1 i1"])
        self.click("#b6")
        self.assertEqual(self.win.title, "live title")

    def test_window_opened_from_a_handler(self):
        self.click("#b4")
        self.assertEqual(self.take(), ["OPENED second"])
        second = self.window
        self.assertEqual(second.title, "second")
        self.click("#q")
        self.assertEqual(self.take(), ["SECOND CLOSE"])
        self.assertEqual(self.windows, [self.win])

    def test_quit_from_a_second_window(self):
        gui_app.QUIT_MODE = True
        self.click("#b4")
        self.click("#q")
        self.assertEqual(self.take("QUIT"), ["QUIT"])
        self.assertEqual(self.windows, [])

    def test_close_request_can_be_refused_once(self):
        self.assertFalse(self.request_close())
        self.assertEqual(self.take(), ["CLOSE_REQUESTED 1"])
        self.assertTrue(self.request_close())
        self.assertEqual(self.take(), ["CLOSE_REQUESTED 2", "CLOSED"])


if __name__ == "__main__":
    unittest.main()
