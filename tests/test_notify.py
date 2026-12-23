"""Notifications (Phase 9), headless: the API, what the user does, and the demo.

The D-Bus side is checked against a stand-in server by tests/gui/notify_driver.py.
"""

import os
import unittest
from unittest import mock

import htmldesk
from htmldesk import Notification, SystemSound, Urgency, Window
from htmldesk import _notify
from htmldesk.testing import AppTestCase, headless

from examples_loader import load_example


class NotifyTest(AppTestCase):
    def setUp(self):
        self.win = Window(html="<p>app</p>")

    def spec(self, notification):
        return notification._spec(set(self.notification_server_capabilities), True)[0]

    def test_show_and_answers(self):
        got = []
        note = Notification("Hi", "there", actions={"Reply": "reply", "Read": 2}, default="open")
        self.assertFalse(note.shown or note.closed)
        for act, value, reason in (
            (lambda: self.notification_action("Read"), 2, "action"),
            (self.notification_click, "open", "action"),
            (self.notification_dismiss, None, "dismissed"),
            (self.notification_expire, None, "expired"),
            (note.close, None, "closed"),
        ):
            reasons = []
            note._close_listeners.clear()
            note.on_close(reasons.append)
            note.show(callback=got.append)
            self.assertTrue(note.shown and not note.closed)
            self.assertIs(self.notification(), note)
            act()
            self.assertEqual((got[-1], reasons), (value, [reason]))
            self.assertTrue(note.closed and not note.shown)
            self.assertEqual(self.notifications, [])
        self.assertEqual(len(got), 5)

    async def test_await(self):
        note = Notification("Question", actions={"Yes": True})
        task = htmldesk.create_task(self.answer_later())
        self.assertIs(await note.show(), True)
        await task

    async def answer_later(self):
        while not self.notifications:
            await __import__("asyncio").sleep(0.01)
        self.notification_action("Yes")

    def test_click_without_default(self):
        got = []
        Notification("a").show(callback=got.append)
        self.notification_click()
        self.assertEqual(got, [None])

    def test_async_callbacks_and_errors(self):
        got = []

        async def answer(value):
            got.append(value)

        Notification("a", actions={"x": 1}).show(callback=answer)
        self.notification_action("x")
        self.assertEqual(got, [1])
        Notification("b").show(callback=lambda value: 1 / 0)
        self.notification_dismiss()
        self.assertIsInstance(self.errors[0], ZeroDivisionError)
        self.errors.clear()

    def test_update_and_show_again_replace(self):
        note = htmldesk.notify("Copy", "0%", timeout=0)
        ident = note._id
        note.update(body="50%", urgency=Urgency.LOW)
        note.update(title="Done", actions={"Open": "open"})
        note.show(callback=lambda value: None)
        self.assertEqual(self.notifications, [note])
        self.assertEqual((note._id, note.title, note.body, note.urgency), (ident, "Done", "50%", Urgency.LOW))
        self.assertEqual(self.spec(note).replaces, ident)
        note.close()
        note.close()
        note.update(body="not shown")
        self.assertEqual(self.notifications, [])
        with self.assertRaisesRegex(TypeError, "cannot change sound"):
            note.update(sound=False)
        with self.assertRaisesRegex(AssertionError, "no notification"):
            self.notification_click()

    def test_resident_stays_after_an_action(self):
        got = []
        note = Notification("Player", actions={"Next": "next"}, resident=True)
        note.show(callback=got.append)
        self.notification_action("Next")
        self.notification_action("Next")
        self.assertEqual(got, ["next"])
        self.assertTrue(note.shown)

    def test_what_is_sent(self):
        htmldesk.set_app_id("org.example.test")
        note = Notification("T", "1 < 2 & <b>x</b>", icon="mail", actions={"A": 1, "B": 2}, default=0,
                            urgency=Urgency.CRITICAL, timeout=1.5, category="im.received")
        spec = self.spec(note)
        self.assertEqual(spec.actions, ["default", "Open", "0", "A", "1", "B"])
        self.assertEqual((spec.urgency, spec.expire, spec.category), (2, 1500, "im.received"))
        self.assertEqual((spec.app_name, spec.desktop_entry), ("org.example.test", "org.example.test"))
        self.assertEqual(spec.body, "1 &lt; 2 &amp; &lt;b&gt;x&lt;/b&gt;")
        self.assertNotIn(b"currentColor", spec.icon[0])
        self.assertIsNone(self.spec(Notification("T")).icon)
        self.assertEqual(self.spec(Notification("T")).expire, -1)
        markup = Notification("T", "<b>a &amp; b</b>", markup=True)
        self.assertEqual(self.spec(markup).body, "<b>a &amp; b</b>")
        self.notification_server_capabilities = ("body",)
        self.assertEqual(self.spec(markup).body, "a & b")
        self.assertEqual(self.spec(note).body, "1 < 2 & <b>x</b>")
        self.assertEqual(self.spec(note).actions, [])
        note.show(callback=lambda v: None)
        with self.assertRaisesRegex(AssertionError, "shows no actions"):
            self.notification_action("A")

    def test_sound(self):
        with mock.patch.dict(os.environ, {"HTMLDESK_SOUND_EVENTS": "1"}):
            htmldesk.notify("a")
            htmldesk.notify("b", sound=SystemSound.COMPLETE)
            htmldesk.notify("c", sound=False).update(body="x")
            self.assertEqual(self.sounds_played, ["message-new-instant", "complete"])
            # a server that plays sounds itself gets the name, and the app stays quiet
            self.notification_server_capabilities = ("actions", "sound")
            spec, play = Notification("d")._spec({"sound"}, True)
            self.assertEqual((spec.sound_name, spec.suppress_sound, play), ("message-new-instant", False, None))
        with mock.patch.dict(os.environ, {"HTMLDESK_SOUND_EVENTS": "0"}):
            spec, play = Notification("e")._spec({"sound"}, True)
            self.assertEqual((spec.sound_name, spec.suppress_sound, play), (None, True, None))

    def test_bad_arguments(self):
        for kwargs, error in (
            ({"title": 1}, TypeError),
            ({"body": None}, TypeError),
            ({"actions": ["a"]}, TypeError),
            ({"actions": {"": 1}}, ValueError),
            ({"urgency": 1}, TypeError),
            ({"timeout": -1}, ValueError),
            ({"timeout": "1"}, TypeError),
            ({"sound": 3}, TypeError),
            ({"sound": "no/such.ogg"}, (FileNotFoundError, ValueError)),
            ({"icon": "no-such.png"}, FileNotFoundError),
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(error):
                Notification(**{"title": "t", **kwargs})
        with self.assertRaises(TypeError):
            Notification("t").show(callback=3)
        with self.assertRaises(TypeError):
            Notification("t").on_close(3)

    def test_server_information(self):
        self.assertEqual(htmldesk.notification_server().name, "htmldesk-test")
        self.assertIn("actions", htmldesk.notification_capabilities())

    def test_no_server(self):
        for case in ("none", "off"):
            with self.subTest(case=case):
                got = []
                self.notification_server_capabilities = None if case == "none" else ("actions",)
                env = {"HTMLDESK_NOTIFY": "null"} if case == "off" else {}
                with mock.patch.dict(os.environ, env):
                    note = htmldesk.notify("x")
                    self.assertFalse(note.shown)
                    note.show(callback=got.append)
                    self.assertEqual(got, [None])
                    self.assertIsNone(htmldesk.notification_server())
                    self.assertEqual(htmldesk.notification_capabilities(), set())

    def test_closing_the_last_window_ends_the_wait(self):
        got = []
        note = Notification("x", actions={"a": 1})
        note.show(callback=got.append)
        self.settle()
        self.win.hide()
        self.settle()
        self.assertTrue(note.shown)  # a hidden window can come back
        self.win.close()
        self.settle()
        self.assertEqual(got, [None])
        self.assertTrue(note.closed)

    def test_quit_closes_all_but_leaves_resident(self):
        first, second = htmldesk.notify("a"), htmldesk.notify("b", resident=True)
        with mock.patch.object(_notify._fake, "close") as close:
            htmldesk.quit()
        close.assert_called_once_with(1)
        self.assertTrue(first.closed and second.closed)


class SessionTest(unittest.TestCase):
    def test_notifications_end_with_the_session(self):
        with headless() as t:
            htmldesk.notify("a")
            self.assertEqual(len(t.notifications), 1)
        with headless() as t:
            self.assertEqual(t.notifications, [])
        self.assertIsNone(_notify._fake)


class DemoTest(AppTestCase):
    def setUp(self):
        self.win = load_example("dev", "phase9").Main()

    def log(self):
        return [item.inner_text for item in self.win.query_selector_all("#log li")]

    def test_buttons(self):
        self.click(self.win["simple"])
        self.click(self.win["ask"])
        self.notification_action("Reply")
        self.click(self.win["critical"])
        self.assertIs(self.notification().urgency, Urgency.CRITICAL)
        self.notification_dismiss()
        self.assertEqual(self.log(), ["notified", "answer: reply", "warning closed"])

    def test_progress(self):
        self.click(self.win["progress"])
        note = self.notification()
        self.advance(4)
        self.assertEqual((note.title, note.body), ("Files copied", "100%"))
        self.click(self.win["close"])
        self.assertEqual(self.log(), ["copy done", "copy closed: closed", "closed"])


if __name__ == "__main__":
    unittest.main()
