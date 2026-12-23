"""The system tray (Phase 8), headless: the menu, its events, and the demo.

The D-Bus side is checked against a stand-in panel by tests/gui/tray_driver.py.
"""

import os
import unittest
from unittest import mock

import htmldesk
from htmldesk import Dialog, EventType, Menu, Submenu, Tray, Window
from htmldesk.testing import AppTestCase, headless

from examples_loader import load_example


class TrayTest(AppTestCase):
    def setUp(self):
        self.events = []
        self.icon = Tray("home", "tip")

    def record(self, event):
        self.events.append((event.type.name, event.target))

    def test_show_and_hide(self):
        self.assertFalse(self.icon.visible or self.icon.available)
        self.assertEqual(self.trays, [])
        self.icon.show()
        self.icon.show()
        self.assertEqual(self.trays, [self.icon])
        self.assertTrue(self.icon.visible and self.icon.available)
        self.icon.hide()
        self.icon.hide()
        self.assertEqual(self.trays, [])
        with self.assertRaisesRegex(AssertionError, "no tray"):
            self.tray()
        with self.assertRaisesRegex(AssertionError, "not shown"):
            self.tray_click(self.icon)

    def test_clicks_double_click_menu_and_wheel(self):
        self.icon.add_event_listener(
            [EventType.CLICK, EventType.DOUBLE_CLICK, EventType.CONTEXT_MENU, EventType.WHEEL], self.record)
        got = []
        self.icon.add_event_listener(EventType.WHEEL, lambda e: got.append((e.delta_x, e.delta_y)))
        self.icon.add_event_listener(EventType.CLICK, lambda e: got.append(e.button), once=True)
        self.icon.show()
        self.tray_click()
        self.tray_click()                       # two separate clicks are not a double click
        self.tray_click(button=1)
        self.tray_double_click()
        self.tray_open_menu()
        self.tray_wheel(dy=120)
        self.assertEqual([name for name, _ in self.events],
                         ["CLICK", "CLICK", "CLICK", "CLICK", "CLICK", "DOUBLE_CLICK", "CONTEXT_MENU", "WHEEL"])
        self.assertEqual({target for _, target in self.events}, {self.icon})
        self.assertEqual(got, [0, (0.0, 120.0)])

    def test_menu_items_checks_and_submenus(self):
        first = self.icon.menu.add("Open", icon="add", on_click=self.record)
        mute = self.icon.menu.add("Mute", checked=False, on_click=lambda e: self.events.append(e.checked))
        line = self.icon.menu.separator()
        more = self.icon.menu.submenu("More")
        about = more.add("About", on_click=self.record)
        self.icon.show()
        self.assertEqual(self.icon.menu.items, [first, mute, line, more])
        self.assertIsInstance(more, Submenu)
        self.assertIsInstance(more, Menu)
        self.assertIs(self.icon.menu.find("More", "About"), about)
        self.assertIsNone(self.icon.menu.find("Open", "About"))

        self.tray_select("Open")
        self.tray_select("Mute")
        self.tray_select("Mute")
        self.tray_select("More", "About")
        self.assertEqual(self.events, [("CLICK", first), True, False, ("CLICK", about)])
        self.assertFalse(mute.checked)

        first.enabled = False
        with self.assertRaisesRegex(AssertionError, "disabled"):
            self.tray_select("Open")
        more.visible = False
        with self.assertRaisesRegex(AssertionError, "hidden"):
            self.tray_select("More", "About")
        with self.assertRaisesRegex(AssertionError, "no entry"):
            self.tray_select("Nothing")
        more.visible = True
        with self.assertRaisesRegex(AssertionError, "submenu"):
            self.tray_select("More")
        about.remove()
        self.assertEqual(more.items, [])
        self.icon.menu.clear()
        self.assertEqual(self.icon.menu.items, [])

    def test_bad_arguments(self):
        with self.assertRaises(FileNotFoundError):
            Tray("no-such-icon")
        with self.assertRaises(TypeError):
            Tray(5)
        with self.assertRaises(TypeError):
            Tray(tooltip=None)
        with self.assertRaises(ValueError):
            Tray(__file__)                                   # not a picture
        with self.assertRaises(TypeError):
            self.icon.menu.add(None)
        with self.assertRaises(ValueError):
            self.icon.add_event_listener(EventType.KEY_DOWN, self.record)
        with self.assertRaises(ValueError):
            self.icon.menu.submenu("s").add_event_listener(EventType.CLICK, self.record)
        with self.assertRaises(TypeError):
            self.icon.add_event_listener(EventType.CLICK, None)

    def test_the_icon_follows_the_theme(self):
        self.icon.menu.add("Open", icon="add")

        def colors():
            spec = self.icon._spec()
            return spec.icon[0] + spec.menu[0].icon[0]

        self.assertIn(b"#232629", colors())
        self.assertNotIn(b"currentColor", colors())
        self.set_theme("dark")
        self.assertIn(b"#eff0f1", colors())
        self.assertIn(b"#ff0000", Tray("home", icon_color="#ff0000")._spec().icon[0])

    def test_async_handlers_and_errors(self):
        async def open_dialog(event):
            answer = await Dialog("Sure?").show()
            self.events.append(answer)

        self.icon.menu.add("Ask", on_click=open_dialog)
        self.icon.menu.add("Break", on_click=lambda e: 1 / 0)
        self.icon.show()
        self.tray_select("Ask")                  # a dialog needs no window behind it
        self.dialog().press_button("Yes")
        self.settle()
        self.assertEqual(self.events, [True])
        self.tray_select("Break")
        self.assertIsInstance(self.errors[0], ZeroDivisionError)
        self.errors.clear()

    def test_quit_removes_the_tray(self):
        self.icon.menu.add("Quit", on_click=lambda e: htmldesk.quit())
        window = Window(html="<p>x</p>")
        self.icon.show()
        self.tray_select("Quit")
        self.assertEqual((self.trays, window.closed), ([], True))

    def test_a_tray_alone_is_enough_for_run(self):
        self.icon.show()
        htmldesk.run()                           # headless: returns when idle
        self.icon.hide()
        with self.assertRaisesRegex(RuntimeError, "nothing to show"):
            htmldesk.run()


class SessionTest(unittest.TestCase):
    def test_trays_end_with_the_session(self):
        with headless():
            tray = Tray()
            tray.show()
        self.assertFalse(tray.visible)

    def test_it_can_be_switched_off(self):
        with mock.patch.dict(os.environ, {"HTMLDESK_TRAY": "null"}):
            tray = Tray()
            with mock.patch.object(htmldesk._app, "headless", False):
                tray.show()
                self.assertEqual((tray.visible, tray.available), (True, False))
                tray.hide()


class DemoTest(AppTestCase):
    """examples/dev/phase8."""

    size = None

    def setUp(self):
        self.win = load_example("dev", "phase8").Main()

    def log(self):
        return [li.inner_text for li in self.win.query_selector_all("#log li")]

    def test_hide_to_tray_and_back(self):
        self.assertFalse(self.request_close())           # stays in the tray
        self.assertEqual(self.windows, [])
        self.assertIsNotNone(self.tray().menu.find("Show window"))
        self.tray_click()
        self.assertEqual(self.windows, [self.win])
        self.tray_select("Hide window")
        self.assertEqual(self.windows, [])
        self.tray_select("Show window")
        self.assertEqual(self.windows, [self.win])

    def test_status_volume_and_quit(self):
        self.tray_select("Status", "Busy")
        self.assertEqual((self.win["status"].inner_text, self.tray().icon, self.tray().tooltip),
                         ("Busy", "clock", "Tray demo: Busy"))
        self.click('button[data-state="Away"]')
        status = self.tray().menu.find("Status")
        self.assertEqual([i.checked for i in status.items], [False, False, True])
        self.tray_wheel(dy=-120)
        self.assertEqual(self.win["volume"].inner_text, "55%")
        self.tray_select("Mute")
        self.assertIn("mute: True", self.log())
        self.tray_select("Quit")
        self.assertEqual((self.trays, self.windows), ([], []))


if __name__ == "__main__":
    unittest.main()
