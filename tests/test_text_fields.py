"""What the user can do with form fields: readonly, maxlength, numbers, disabled, placeholder,
alt text and the rules checked before a form is submitted."""

import unittest

from htmldesk import EventType, Window
from htmldesk.testing import AppTestCase


class FieldTest(AppTestCase):
    size = (400, 300)

    def open(self, body, style=""):
        window = Window(html=f"<!DOCTYPE html><html><head><style>{style}</style></head><body>{body}</body></html>")
        self.settle()
        return window

    def type_into(self, window, ident, text):
        self.click(window[ident])
        self.type(text)
        return window[ident].value


class ReadonlyTest(FieldTest):
    def test_typing_and_deleting_change_nothing(self):
        win = self.open('<input id=a value="abc" readonly><textarea id=b readonly>abc</textarea>')
        inputs = []
        for ident in "ab":
            win[ident].add_event_listener(EventType.INPUT, inputs.append)
            self.click(win[ident])
            self.press("End")
            self.type("xyz")
            self.press("Backspace")
            self.press("a", ctrl=True)
            self.press("x", ctrl=True)
            self.assertEqual(win[ident].value, "abc")
        self.assertEqual(inputs, [])

    def test_a_program_can_still_set_the_value(self):
        win = self.open('<input id=a readonly>')
        win["a"].value = "set"
        self.assertEqual(win["a"].value, "set")

    def test_removing_the_attribute_allows_typing(self):
        win = self.open('<input id=a readonly>')
        win["a"].remove_attribute("readonly")
        self.assertEqual(self.type_into(win, "a", "x"), "x")


class MaxLengthTest(FieldTest):
    def test_typing_stops_at_the_limit(self):
        win = self.open('<input id=a maxlength=3><textarea id=b maxlength=3></textarea>')
        self.assertEqual(self.type_into(win, "a", "abcd"), "abc")
        self.assertEqual(self.type_into(win, "b", "ab"), "ab")
        self.press("Enter")
        self.press("Enter")
        self.assertEqual(win["b"].value, "ab\n")

    def test_characters_count_not_bytes(self):
        win = self.open('<input id=a maxlength=3>')
        self.assertEqual(self.type_into(win, "a", "äö€ü"), "äö€")

    def test_the_selection_makes_room(self):
        win = self.open('<input id=a maxlength=3 value=abc>')
        self.click(win["a"])
        self.press("a", ctrl=True)
        self.type("xy")
        self.assertEqual(win["a"].value, "xy")


class NumberTest(FieldTest):
    def test_only_numbers_can_be_typed(self):
        win = self.open('<input id=a type=number>')
        self.assertEqual(self.type_into(win, "a", "-1a2b.5 e3"), "-12.5e3")

    def test_arrows_step_inside_the_limits(self):
        win = self.open('<input id=a type=number min=1 max=2 step=0.4>')
        values = []
        win["a"].add_event_listener(EventType.INPUT, lambda e: values.append(e.value))
        self.click(win["a"])
        for _ in range(4):
            self.press("ArrowUp")
        self.assertEqual(win["a"].value, "2")
        for _ in range(4):
            self.press("ArrowDown")
        self.assertEqual(win["a"].value, "1")
        self.assertEqual(values, ["1", "1.4", "1.8", "2", "1.6", "1.2", "1"])

    def test_readonly_does_not_step(self):
        win = self.open('<input id=a type=number value=5 readonly>')
        self.click(win["a"])
        self.press("ArrowUp")
        self.assertEqual(win["a"].value, "5")


class DisabledFieldsetTest(FieldTest):
    BODY = """<form id=f><fieldset id=s disabled><legend><input id=l name=l value=1></legend>
        <input id=a name=a value=2><button type=button id=b>b</button></fieldset>
        <input id=c name=c value=3><button id=go>go</button></form>"""

    def test_controls_inside_are_disabled(self):
        win = self.open(self.BODY, "input:disabled{width:40px} input:enabled{width:90px}")
        width = lambda ident: win[ident].get_bounding_client_rect().width
        self.assertLess(width("a"), width("l"))
        clicks = []
        win["b"].add_event_listener(EventType.CLICK, clicks.append)
        self.click(win["b"], force=True)
        self.assertEqual(clicks, [])
        self.click(win["a"], force=True)
        self.type("x")
        self.assertEqual(win["a"].value, "2")

    def test_tab_skips_them_and_the_form_leaves_them_out(self):
        win = self.open(self.BODY)
        self.click(win["l"])
        self.press("Tab")
        self.assertEqual(self.focused_element.id, "c")
        sent = []
        win["f"].add_event_listener(EventType.SUBMIT, lambda e: sent.append(e.form_data))
        self.click(win["go"])
        self.assertEqual(sorted(dict(sent[0])), ["c", "l"])

    def test_enabling_the_fieldset_again(self):
        win = self.open(self.BODY)
        win["s"].remove_attribute("disabled")
        self.settle()
        self.assertIn(self.type_into(win, "a", "x"), ("2x", "x2"))

    def test_tab_skips_a_disabled_field(self):
        win = self.open('<input id=a><input id=b disabled><input id=c>')
        self.click(win["a"])
        self.press("Tab")
        self.assertEqual(self.focused_element.id, "c")


class ValidationTest(FieldTest):
    def form(self, fields, attributes=""):
        win = self.open(f"<form id=f {attributes}>{fields}<button id=go>go</button></form>")
        self.sent, self.failed = [], []
        win["f"].add_event_listener(EventType.SUBMIT, lambda e: self.sent.append(e))
        for field in win.query_selector_all("input, textarea"):
            field.add_event_listener(EventType.INVALID, lambda e: self.failed.append((e.target.id, e.reason)))
        return win

    def test_an_empty_required_field_blocks_and_gets_the_focus(self):
        win = self.form("<input id=a name=a><textarea id=b name=b required></textarea><input id=c required>")
        self.click(win["go"])
        self.assertEqual(self.sent, [])
        self.assertEqual(self.failed, [("b", "required"), ("c", "required")])
        self.assertEqual(self.focused_element.id, "b")

    def test_a_filled_form_is_sent(self):
        win = self.form("<input id=a required>")
        self.type_into(win, "a", "x")
        self.press("Enter")
        self.assertEqual(len(self.sent), 1)

    def test_novalidate(self):
        win = self.form("<input id=a required>", "novalidate")
        self.click(win["go"])
        self.assertEqual(len(self.sent), 1)

    def test_formnovalidate(self):
        win = self.form("<input id=a required><button id=skip formnovalidate>skip</button>")
        self.click(win["skip"])
        self.assertEqual(len(self.sent), 1)

    def test_numbers(self):
        win = self.form("<input id=a type=number min=2 max=4><input id=b type=number value=-> ")
        win["a"].value = "9"
        self.click(win["go"])
        self.assertEqual(self.failed, [("a", "max"), ("b", "number")])

    def test_checkbox_and_one_report_per_radio_group(self):
        win = self.form("<input id=c type=checkbox required>"
                        "<input id=r1 type=radio name=r required><input id=r2 type=radio name=r required>")
        self.click(win["go"])
        self.assertEqual(self.failed, [("c", "required"), ("r1", "required")])
        self.click(win["c"])
        self.click(win["r2"])
        self.click(win["go"])
        self.assertEqual(len(self.sent), 1)

    def test_disabled_and_readonly_fields_are_not_checked(self):
        win = self.form("<input required disabled><input required readonly>")
        self.click(win["go"])
        self.assertEqual(len(self.sent), 1)

    def test_invalid_look_appears_after_submit_and_leaves_on_input(self):
        win = self.form("<input id=a required>")
        matches = lambda: win.query_selector("#a:invalid") is not None
        self.assertFalse(matches())
        self.click(win["go"])
        self.assertTrue(matches())
        self.type("x")
        self.assertFalse(matches())


class SelectTextTest(FieldTest):
    def test_positions_count_characters(self):
        win = self.open('<textarea id=a>ä😀bc</textarea>')
        win["a"].focus()
        win["a"].select_text(1, 3)
        self.type("X")
        self.assertEqual(win["a"].value, "äXc")

    def test_an_element_without_text_is_named(self):
        win = self.open('<div id=a>x</div>')
        with self.assertRaisesRegex(ValueError, "div"):
            win["a"].select_text(0)


class FallbackTextTest(FieldTest):
    def test_placeholder_is_seen_only_while_empty_and_is_not_the_value(self):
        win = self.open('<input id=a placeholder="Name">')
        self.assertEqual(win["a"].value, "")
        empty = self.screenshot(win)
        win["a"].set_attribute("placeholder", "Other")
        self.settle()
        self.assertNotEqual(self.screenshot(win), empty)
        win["a"].value = "x"
        self.settle()
        typed = self.screenshot(win)
        win["a"].remove_attribute("placeholder")
        self.settle()
        self.assertEqual(self.screenshot(win), typed)

    def test_alt_text_gives_a_missing_picture_its_size(self):
        win = self.open('<img id=a src=none.png alt="A missing picture"><br><img id=b src=none.png>')
        self.assertGreater(win["a"].get_bounding_client_rect().width, 50)
        self.assertGreater(win["a"].get_bounding_client_rect().height, 10)
        self.assertEqual(win["b"].get_bounding_client_rect().width, 0)


if __name__ == "__main__":
    unittest.main()
