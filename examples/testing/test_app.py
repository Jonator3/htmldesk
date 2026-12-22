"""Tests of app.py: no display needed. Run with ``python -m unittest`` in this folder."""

import unittest

from htmldesk.testing import AppTestCase

from app import Todo


class TodoTest(AppTestCase):
    def add(self, text):
        self.click("#text")
        self.type(text)
        self.press("Enter")

    def test_adding(self):
        win = Todo()
        self.add("Buy milk")
        self.add("Call Ada")
        self.assertEqual([li.inner_text for li in win.query_selector_all("#items li")], ["Buy milk", "Call Ada"])
        self.assertEqual(win["status"].inner_text, "2 items")

    def test_clearing_asks_first(self):
        win = Todo()
        self.add("Buy milk")
        self.click("#clear")
        self.click(self.dialog()["btn-1"])      # "No"
        self.assertEqual(win["status"].inner_text, "1 items")

    def test_the_cleared_note_goes_away(self):
        win = Todo()
        self.add("Buy milk")
        self.click("#clear")
        self.click(self.dialog()["btn-0"])      # "Yes"
        self.assertEqual(win["status"].inner_text, "0 items (cleared)")
        self.advance(2)                         # simulated: the test does not wait
        self.assertEqual(win["status"].inner_text, "0 items")


if __name__ == "__main__":
    unittest.main()
