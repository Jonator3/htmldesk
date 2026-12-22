"""Frames, links and navigation, clicked: controllers, targets, history, NAVIGATED."""

import unittest
from pathlib import Path

from htmldesk import EventType, Frame, Window, on
from htmldesk.testing import AppTestCase

VIEWS = Path(__file__).parent / "views_frames"
lines: list[str] = []


def out(*parts):
    lines.append(" ".join(map(str, parts)))


class Home(Frame):
    def setup(self):
        out("SETUP", self.name, self.view_name)

    def teardown(self):
        out("TEARDOWN", self.name, self.view_name)

    @on(EventType.CLICK, "hb")
    def home_button(self, e):
        out("FRAME home hb")

    @on(EventType.CLICK, "hn")
    def leave(self, e):
        # the clicked button is removed by this very call: must not crash the window
        self.navigate("settings.html")

    @on(EventType.CLICK, selector="button")
    def any_button(self, e):
        out("FRAME-ANY", e.current_target.id)


class Side(Frame):
    def setup(self):
        out("SETUP", self.name, self.view_name)


class App(Window):
    controllers = {"home.html": Home, "side": Side}

    @on(EventType.CLICK, "page-btn")
    def page_button(self, e):
        out("PAGE page-btn")

    @on(EventType.CLICK, selector="button")
    def any_button(self, e):
        out("PAGE-ANY", e.current_target.id)

    @on(EventType.CLICK, "nav-btn")
    def nav(self, e):
        self.navigate("settings.html", target="side")

    @on(EventType.CLICK, "back-btn")
    def back_button(self, e):
        out("BACK", self.back("main"))

    @on(EventType.CLICK, "fwd-btn")
    def fwd_button(self, e):
        out("FORWARD", self.forward("main"))

    @on(EventType.CLICK, "src-btn")
    def src(self, e):
        self.views["main"].element.set_attribute("src", "settings.html")

    @on(EventType.CLICK, "ob", optional=True)
    def other_button(self, e):
        out("OTHER ob")


class FramesTest(AppTestCase):
    size = None

    def setUp(self):
        lines.clear()
        self.win = App(VIEWS, "main.html", title="frames", width=900, height=640)
        self.win.add_event_listener(EventType.NAVIGATED, lambda e: out("NAV", e.target, e.view, e.kind))

    def take(self, *prefixes):
        found = [x for x in lines if not prefixes or x.startswith(prefixes)]
        lines.clear()
        return found

    def frame(self, name):
        return self.win.views[name]

    def click_in(self, frame, selector):
        """Click an element of a frame."""
        element = self.frame(frame).element.query_selector(selector)
        self.assertIsNotNone(element, selector)
        self.click(element)

    def click_at(self, x, y):
        self.click((x, y))

    def test_frames_are_set_up_with_their_controllers(self):
        self.assertEqual(self.take(), ["SETUP main home.html", "SETUP side side.html"])

    def test_links_and_controllers(self):
        self.take()
        self.click_at(50, 21)                   # <a target="main"> on the page
        self.assertEqual(self.take(), ["TEARDOWN main home.html", "NAV main settings.html navigate"])
        self.click_at(55, 132)                  # a link without target inside the frame
        self.assertIn("NAV main home.html navigate", self.take())
        self.click_at(84, 92)                   # the frame's own handlers, not the page's
        self.assertEqual(self.take(), ["FRAME home hb", "FRAME-ANY hb"])

    def test_a_button_can_navigate_its_own_frame(self):
        self.take()
        self.click_at(191, 86)
        self.assertIn("NAV main settings.html navigate", self.take())
        self.click_at(55, 132)                  # the window keeps working
        self.assertIn("NAV main home.html navigate", self.take())

    def test_the_pages_handlers_only_see_the_page(self):
        self.take()
        self.click("#page-btn")
        self.assertEqual(self.take(), ["PAGE page-btn", "PAGE-ANY page-btn"])

    def test_link_into_another_frame_back_forward_and_src(self):
        self.take()
        self.click_at(488, 82)                  # link in the side frame, target="main"
        self.assertEqual(self.take("NAV"), ["NAV main settings.html navigate"])
        self.click("#back-btn")
        self.assertEqual(self.take("NAV", "BACK"), ["NAV main home.html back", "BACK True"])
        self.click("#fwd-btn")
        self.assertEqual(self.take("NAV", "FORWARD"), ["NAV main settings.html forward", "FORWARD True"])
        self.click("#nav-btn")                  # navigate(target="side") from a handler
        self.assertEqual(self.take("NAV"), ["NAV side settings.html navigate"])
        self.click("#back-btn")
        self.take()
        self.click("#src-btn")                  # set_attribute("src", ...) on the frame
        self.assertEqual(self.take("NAV"), ["NAV main settings.html src"])

    def test_blank_and_top_targets(self):
        self.take()
        self.click_at(240, 21)                  # target="_blank" does nothing
        self.assertEqual(self.take("NAV"), [])
        self.click_at(143, 21)                  # target="_top" replaces the page
        self.assertEqual(self.take("NAV"), ["NAV None other.html navigate"])
        self.click("#ob")
        self.assertEqual(self.take("OTHER"), ["OTHER ob"])
        self.click_at(60, 90)                   # back to the first view, with its frames
        self.assertEqual(self.take("NAV"), ["NAV None main.html navigate"])
        self.assertEqual(sorted(self.win.views), ["main", "side"])


if __name__ == "__main__":
    unittest.main()
