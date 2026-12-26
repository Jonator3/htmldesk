"""The 0.5.2 quick fixes."""

import tempfile
import unittest
from pathlib import Path

from htmldesk import Dialog, EventType, Window
from htmldesk.testing import AppTestCase

CONTROLS = """<style>body{margin:0}</style>
<form id="f"><input id="name" name="name">
<button id="b" type="button">b</button><input id="reset" type="reset"><button id="send">send</button></form>
<a id="a" href="#x">a</a><input id="c" type="checkbox"><input id="r" type="radio">
<details id="d"><summary id="s">s</summary><p>p</p></details>"""


class KeyboardActivationTest(AppTestCase):
    def setUp(self):
        self.win = Window(html=CONTROLS)
        self.clicks = []
        for name in ("b", "a", "c", "r", "s", "send", "reset"):
            self.win[name].add_event_listener(EventType.CLICK, lambda e: self.clicks.append(e.current_target.id))

    def press_on(self, name, key):
        self.clicks.clear()
        self.focus(self.win[name])
        self.press(key)
        return self.clicks

    def test_enter_and_space_press_buttons_and_summaries(self):
        for name in ("b", "s", "send", "reset"):
            for key in ("Enter", " "):
                with self.subTest(name=name, key=key):
                    self.assertEqual(self.press_on(name, key), [name])

    def test_enter_follows_links_and_space_does_not(self):
        self.assertEqual(self.press_on("a", "Enter"), ["a"])
        self.assertEqual(self.press_on("a", " "), [])

    def test_space_checks_and_enter_does_not(self):
        self.assertEqual(self.press_on("c", "Enter"), [])
        self.press_on("c", " ")
        self.assertTrue(self.win["c"].checked)
        self.press_on("c", " ")
        self.assertFalse(self.win["c"].checked)
        self.press_on("r", " ")
        self.assertTrue(self.win["r"].checked)

    def test_space_acts_on_release(self):
        self.focus(self.win["b"])
        self.key_down(" ")
        self.assertEqual(self.clicks, [])
        self.key_up(" ")
        self.assertEqual(self.clicks, ["b"])

    def test_prevent_default_stops_the_click(self):
        self.win["b"].add_event_listener(EventType.KEY_DOWN, lambda e: e.prevent_default())
        self.assertEqual(self.press_on("b", "Enter"), [])
        self.assertEqual(self.press_on("b", " "), [])

    def test_space_is_still_typed_into_fields(self):
        self.click("#name")
        self.type("a b")
        self.assertEqual(self.win["name"].value, "a b")

    def test_dialog_answers_once_with_the_focused_button(self):
        for keys, expected in ((["Enter"], "Yes"), (["Tab", "Enter"], "No"), ([" "], "Yes")):
            with self.subTest(keys=keys):
                answers = []
                dialog = Dialog("?", buttons={"yes": "Yes", "no": "No"}, sound=None)
                dialog.show(callback=answers.append)
                self.settle()
                self.focus(dialog["btn-0"])
                for key in keys:
                    self.press(key, window=dialog)
                self.settle()
                self.assertEqual(answers, [expected])


class ResizeTest(AppTestCase):
    size = (320, 240)

    def setUp(self):
        self.win = Window(html='<div id="d" style="width:50%;height:20px">x</div>')
        self.sizes = []

    def note(self, event):
        self.sizes.append((event.type, event.width, event.height))

    def test_element(self):
        self.settle()
        self.win["d"].add_event_listener(EventType.RESIZE, self.note)
        self.settle()
        self.assertEqual(self.sizes, [], "adding a listener is not a resize")
        self.win["d"].style = "width:50%;height:40px"
        self.settle()
        self.assertEqual(self.sizes, [(EventType.RESIZE, self.win["d"].get_bounding_client_rect().width, 40)])

    def test_listener_added_before_the_first_layout(self):
        self.win["d"].add_event_listener(EventType.RESIZE, self.note)
        self.settle()
        self.assertEqual(self.sizes, [])

    def test_window(self):
        self.win.add_event_listener(EventType.RESIZE, self.note)
        self.settle()
        self.assertEqual(self.sizes, [])
        self.resize(self.win, 400, 300)
        self.settle()
        self.assertEqual(self.sizes, [(EventType.RESIZE, 400, 300)])

    def test_removed_listener_is_quiet_and_can_be_added_again(self):
        element, note = self.win["d"], self.note
        for height, expected in ((30, 0), (40, 1)):
            element.add_event_listener(EventType.RESIZE, note)
            self.settle()
            if not expected:
                element.remove_event_listener(EventType.RESIZE, note)
            element.style = f"width:50%;height:{height}px"
            self.settle()
            self.assertEqual(len(self.sizes), expected)


class PageTest(AppTestCase):
    def width(self, win, name):
        return win[name].get_bounding_client_rect().width

    def test_autofocus_on_open_navigate_and_in_frames(self):
        with tempfile.TemporaryDirectory() as folder:
            views = Path(folder)
            (views / "start.html").write_text('<input id="a"><input id="b" autofocus>')
            (views / "next.html").write_text('<input id="c" autofocus>')
            (views / "framed.html").write_text('<iframe name="side" src="next.html"></iframe>')
            win = Window(views, "start.html")
            self.settle()
            self.assertEqual(self.focused_element, win["b"])
            win.navigate("next.html")
            self.settle()
            self.assertEqual(self.focused_element, win["c"])
            win.navigate("framed.html")
            self.settle()
            self.assertEqual(self.focused_element, win.views["side"]["c"])

    def test_reset_and_submit_have_a_label(self):
        win = Window(html='<input id="r" type="reset"><input id="s" type="submit"><input id="v" type="reset" value="">'
                          '<input id="e" type="button">')
        self.settle()
        for name in "rs":
            self.assertGreater(self.width(win, name), self.width(win, "e") + 20)
        self.assertEqual(self.width(win, "v"), self.width(win, "e"))

    def test_closed_details_hides_loose_text(self):
        win = Window(html='<div id="w" style="width:300px"><details id="d"><summary id="s">s</summary>'
                          'loose <b>bold</b> text<br>more</details></div>')
        self.settle()
        closed = win["w"].get_bounding_client_rect().height
        self.assertEqual(closed, win["s"].get_bounding_client_rect().height)
        self.click("#s")
        self.assertGreater(win["w"].get_bounding_client_rect().height, closed)
        self.click("#s")
        self.assertEqual(win["w"].get_bounding_client_rect().height, closed)
        win["d"].set_attribute("open", "")
        self.settle()
        self.assertGreater(win["w"].get_bounding_client_rect().height, closed)

    def test_list_markers(self):
        def picture(style):
            win = Window(html=f'<ol style="list-style-type:{style}"><li>a<li>b<li>c<li>d</ol>')
            self.settle()
            data = self.screenshot(win)
            win.close()
            self.settle()
            return data

        decimal = picture("decimal")
        for same, other in (("lower-alpha", "lower-latin"), ("upper-alpha", "upper-latin")):
            self.assertEqual(picture(same), picture(other))
        for style in ("lower-roman", "upper-roman", "decimal-leading-zero", "lower-greek"):
            self.assertNotEqual(picture(style), decimal, style)
        self.assertEqual(picture("no-such-style"), decimal)

    def test_svg_text_without_a_font(self):
        def picture(font):
            win = Window(html=f'<svg width="90" height="40"><text x="5" y="20" {font}>hi</text></svg>')
            self.settle()
            data = self.screenshot(win)
            win.close()
            self.settle()
            return data

        sans = picture('font-family="sans-serif"')
        self.assertEqual(picture(""), sans)
        self.assertEqual(picture('font-family="serif"'), sans)


if __name__ == "__main__":
    unittest.main()
