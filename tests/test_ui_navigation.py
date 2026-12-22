"""examples/navigation, clicked through: link targets, nested frames, history and navigation from Python."""

import unittest

from htmldesk import EventType
from htmldesk.testing import AppTestCase

from examples_loader import load_example

module = load_example("navigation")


class NavigationTest(AppTestCase):
    size = None

    def setUp(self):
        self.navigated = []
        self.win = module.Browser()
        self.win.add_event_listener(
            EventType.NAVIGATED,
            lambda e: self.navigated.append((e.target, e.view, e.kind, (e.data or {}).get("name", ""))),
        )

    def follow(self, selector, frame=None):
        """Click ``selector`` (in a frame, or on the page) and give the navigation it caused."""
        scope = self.win if frame is None else self.win.views[frame].element
        element = scope.query_selector(selector)
        self.assertIsNotNone(element, f"{selector} in {frame}")
        self.navigated.clear()
        self.click(element)
        self.assertEqual(len(self.navigated), 1, self.navigated)
        return self.navigated[0]

    def test_click_through(self):
        def link(view):
            return f'a[href="{view}"]'

        self.assertEqual(self.follow(link("topics.html"), "menu"), ("content", "topics.html", "navigate", ""))
        self.assertEqual(self.follow(link("topic-b.html"), "content")[:2], ("reader", "topic-b.html"))
        self.assertEqual(self.follow(link("topic-a.html"), "content")[:2], ("reader", "topic-a.html"))
        self.assertEqual(self.follow('a[target="_parent"]', "reader")[:2], ("content", "welcome.html"))
        self.assertEqual(self.follow(link("menu2.html"), "menu")[:2], ("menu", "menu2.html"))
        self.assertEqual(self.follow(link("about.html"), "menu")[:2], ("content", "about.html"))
        self.assertEqual(self.follow("#back")[1:3], ("welcome.html", "back"))
        self.assertEqual(self.follow("#forward")[1:3], ("about.html", "forward"))
        self.assertEqual(self.follow("#go-data"), ("content", "greeting.html", "navigate", "Ada"))
        # the greeting's own controller navigates its frame
        self.assertEqual(self.follow("#next", "content"), ("content", "greeting.html", "navigate", "Linus"))
        self.assertEqual(self.follow("#go-src")[:3], ("content", "about.html", "src"))
        self.assertEqual(self.follow(link("menu.html"), "menu")[:2], ("menu", "menu.html"))
        self.assertEqual(self.follow('a[target="_top"]', "menu")[:2], (None, "fullpage.html"))
        self.assertEqual(self.follow("#py-back")[1:3], ("index.html", "back"))
        self.assertEqual(self.follow(link("welcome.html"), "menu")[:2], ("content", "welcome.html"))  # still works
        self.assertEqual(self.follow("#go-top")[:2], (None, "fullpage.html"))


if __name__ == "__main__":
    unittest.main()
