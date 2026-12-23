"""The default icons: the function, the template variable and the dialog icon."""

import unittest
import xml.dom.minidom

import htmldesk
from htmldesk import Dialog, SystemSound, TemplateError, Window
from htmldesk.testing import AppTestCase


class IconFunctionTest(unittest.TestCase):
    def test_every_icon_is_a_one_colour_svg(self):
        names = htmldesk.icon_names()
        self.assertEqual(len(names), 66)
        for name in names:
            svg = xml.dom.minidom.parse(str(htmldesk.icon_path(name))).documentElement
            self.assertEqual(svg.getAttribute("viewBox"), "0 0 24 24", name)
            self.assertIn('fill="currentColor"', htmldesk.icon(name))

    def test_size_and_classes(self):
        markup = htmldesk.icon("save", 32, css_class='a "b')
        self.assertIn('width="32" height="32"', markup)
        self.assertIn('class="htmldesk-icon htmldesk-icon-save a &quot;b"', markup)
        self.assertEqual(markup.__html__(), markup)

    def test_wrong_arguments(self):
        for name in ("nope", "../icons/save", ""):
            self.assertRaises(KeyError, htmldesk.icon, name)
        self.assertRaises(TypeError, htmldesk.icon, 1)
        for size in (0, -3, 1.5, True, "18"):
            self.assertRaises(ValueError, htmldesk.icon, "save", size)


class IconInPageTest(AppTestCase):
    def test_templates(self):
        window = Window(html="<div id='box'></div>")
        box = window["box"]
        box.inner_html = window.render_string('{{ icons.save }}{{ icons["chevron-left"] }}{{ icons.chevron_up }}')
        self.assertEqual(len(box.query_selector_all("svg.htmldesk-icon")), 3)
        self.assertGreater(box.query_selector(".htmldesk-icon-save").get_bounding_client_rect().width, 0)
        self.assertRaises(TemplateError, window.render_string, "{{ icons.nope }}")

    def test_app_data_wins(self):
        window = Window(html="<p></p>")
        self.assertEqual(window.render_string("{{ icons }}", {"icons": "mine"}), "mine")

    def icon_of(self, dialog):
        holder = dialog.query_selector(".htmldesk-dialog-icon")
        return None if holder is None else holder.query_selector("svg").get_attribute("class").split()[1]

    def test_dialog_icon_and_sound_match(self):
        for kwargs, icon, sound in (
            ({}, "question", SystemSound.QUESTION),
            ({"sound": SystemSound.WARNING}, "warning", SystemSound.WARNING),
            ({"icon": "error"}, "error", SystemSound.ERROR),
            ({"icon": "info"}, "info", SystemSound.INFORMATION),
            ({"icon": "save"}, "save", SystemSound.QUESTION),
            ({"sound": False}, "question", None),
            ({"icon": None}, None, SystemSound.QUESTION),
        ):
            with self.subTest(**kwargs):
                dialog = Dialog("Sure?", **kwargs)
                self.assertEqual(self.icon_of(dialog), None if icon is None else f"htmldesk-icon-{icon}")
                self.assertEqual(dialog._sound, sound)

    def test_dialog_icon_sits_left_of_the_text(self):
        dialog = Dialog("A question long enough to wrap. " * 8, icon="warning")
        dialog.show(callback=lambda value: None)
        icon = dialog.query_selector(".htmldesk-dialog-icon svg").get_bounding_client_rect()
        text = dialog["text"].get_bounding_client_rect()
        self.assertEqual(icon.width, 36)
        self.assertLessEqual(icon.x + icon.width, text.x)

    def test_unknown_dialog_icon(self):
        self.assertRaises(KeyError, Dialog, "?", icon="nope")
        self.assertRaises(TypeError, Dialog, "?", icon=3)


if __name__ == "__main__":
    unittest.main()
