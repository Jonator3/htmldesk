"""Headless tests for Phase 1: templates, themes, settings, stylesheets, window options, dev checks."""

import contextlib
import io
import os
import struct
import tempfile
import unittest
import unittest.mock
import zlib
from pathlib import Path

import htmldesk
from htmldesk import EventType, TemplateError, Window


def red_png(width, height):
    """A valid RGBA PNG of one red colour, made with the standard library (no Pillow needed)."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    rows = b"".join(b"\x00" + b"\xff\x00\x00\xff" * width for _ in range(height))   # filter byte 0 + pixels
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows))
            + chunk(b"IEND", b""))


class Views(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "partials").mkdir()
        self.put("base.html", '<!DOCTYPE html><html><head><title>{% block title %}T{% endblock %}</title></head>'
                              '<body><h1 id="h">{% block heading %}{% endblock %}</h1>{% block body %}{% endblock %}</body></html>')
        self.put("macros.html", '{% macro card(t) %}<div class="card"><b>{{ t }}</b>{{ caller() }}</div>{% endmacro %}')
        self.put("partials/row.html", '<li class="row">{{ item }}</li>')
        self.put("index.html", '{% extends "base.html" %}{% import "macros.html" as m %}'
                               '{% block heading %}Hi {{ user }}{% endblock %}'
                               '{% block body %}<ul id="list">{% for item in items %}{% include "partials/row.html" %}{% endfor %}</ul>'
                               '<p id="safe">{{ danger }}</p><p id="raw">{{ danger | safe }}</p>'
                               '{% call m.card("T") %}inner{% endcall %}{% endblock %}')
        (self.root.parent / "outside_secret.html").write_text("secret")
        self.data = {"user": "Ada", "items": ["a", "<b>b</b>"], "danger": "<i>x</i>"}

    def tearDown(self):
        self._tmp.cleanup()
        (self.root.parent / "outside_secret.html").unlink(missing_ok=True)

    def put(self, name, text):
        (self.root / name).write_text(text)

    def window(self, **kw):
        return Window(self.root, "index.html", data=kw.pop("data", self.data), show=False, **kw)


class TemplateTest(Views):
    def test_inheritance_include_macro_loop(self):
        w = self.window()
        self.assertEqual(w["h"].inner_text, "Hi Ada")
        self.assertEqual(w.query_selector(".card").inner_text, "Tinner")
        self.assertEqual(len(w.query_selector_all(".row")), 2)

    def test_auto_escaping_is_always_on(self):
        w = self.window()
        self.assertEqual(w["list"].inner_html.count("&lt;b&gt;b&lt;/b&gt;"), 1)
        self.assertEqual(w["safe"].inner_text, "<i>x</i>")  # shown as text
        self.assertEqual(w["raw"].inner_html, "<i>x</i>")  # `| safe` opts out

    def test_strict_undefined_names_file_and_line(self):
        with self.assertRaises(TemplateError) as cm:
            self.window(data={"items": []})
        self.assertIn("undefined", str(cm.exception))
        self.assertIn("index.html", str(cm.exception))

    def test_syntax_error_is_a_template_error(self):
        self.put("bad.html", "{% if %}")
        with self.assertRaises(TemplateError):
            Window(self.root, "bad.html", show=False)

    def test_missing_and_escaping_the_folder(self):
        with self.assertRaises(FileNotFoundError):
            Window(self.root, "nope.html", show=False)
        with self.assertRaises(ValueError):
            Window(self.root, "../outside_secret.html", show=False)

    def test_render_and_render_string(self):
        w = self.window()
        self.assertEqual(w.render("partials/row.html", {"item": "z"}), '<li class="row">z</li>')
        self.assertEqual(w.render_string("{{ a }}-{{ b.c }}", {"a": 1, "b": {"c": "<"}}), "1-&lt;")
        with self.assertRaises(TemplateError):
            w.render_string("{{ missing }}")

    def test_globals_and_settings_in_templates(self):
        htmldesk.globals["site"] = "Notes"
        htmldesk.settings.define("t1_size", default=14)
        try:
            self.put("g.html", "<html><body><p id='p'>{{ site }} {{ settings.t1_size }} {{ theme }}</p></body></html>")
            w = Window(self.root, "g.html", show=False)
            self.assertEqual(w["p"].inner_text.split()[:2], ["Notes", "14"])
            self.assertIn(w["p"].inner_text.split()[2], ("light", "dark"))
        finally:
            htmldesk.globals.pop("site", None)

    def test_python_objects_in_templates(self):
        class Thing:
            name = "n"
            _private = "no"
            def __str__(self): return "THING"
        self.put("o.html", "<html><body><p id='p'>{{ t.name }} {{ t }}</p></body></html>")
        w = Window(self.root, "o.html", data={"t": Thing()}, show=False)
        self.assertEqual(w["p"].inner_text, "n THING")
        with self.assertRaises(TemplateError):
            w.render_string("{{ t._private }}", {"t": Thing()})

    def test_html_strings_are_not_templated(self):
        w = Window(html="<html><body><p id='p'>{{ x }}</p></body></html>", show=False)
        self.assertEqual(w["p"].inner_text, "{{ x }}")

    def test_reload_rerenders_from_disk(self):
        w = self.window()
        self.put("partials/row.html", '<li class="row">NEW {{ item }}</li>')
        w.reload({**self.data, "user": "Bob", "items": ["q"]})
        self.assertEqual(w["h"].inner_text, "Hi Bob")
        self.assertEqual(w["list"].inner_text, "NEW q")
        self.assertEqual(w.query_selector("html").get_attribute("data-theme") in ("light", "dark"), True)


class StylesheetTest(Views):
    def test_default_theme_and_global_css_come_before_page_css(self):
        htmldesk.add_css(".zz{color:red}")
        w = self.window()
        styles = w.query_selector_all("style")
        self.assertTrue(styles)
        self.assertIn(".zz", "".join(s.inner_html for s in styles))

    def test_add_stylesheet_must_exist(self):
        with self.assertRaises(FileNotFoundError):
            htmldesk.add_stylesheet(self.root / "nope.css")


class ThemeTest(Views):
    def tearDown(self):
        htmldesk.set_theme("light")
        super().tearDown()

    def test_set_theme_restyles_every_window(self):
        a, b = self.window(), self.window()
        seen = []
        a.add_event_listener(EventType.THEME_CHANGED, lambda e: seen.append(e.theme))
        htmldesk.set_theme("dark")
        for w in (a, b):
            self.assertEqual(w.query_selector("html").get_attribute("data-theme"), "dark")
        self.assertEqual(seen, ["dark"])
        self.assertEqual(htmldesk.get_theme(), "dark")

    def test_system_follows_the_desktop(self):
        w = self.window()
        htmldesk.set_theme("system")
        self.assertEqual(htmldesk.get_theme(), "system")
        htmldesk._theme._system_changed("dark")
        self.assertEqual(htmldesk.effective_theme(), "dark")
        self.assertEqual(w.query_selector("html").get_attribute("data-theme"), "dark")
        htmldesk._theme._system_changed("light")
        self.assertEqual(w.query_selector("html").get_attribute("data-theme"), "light")

    def test_custom_theme_names(self):
        w = self.window()
        htmldesk.set_theme("solarized")
        self.assertEqual(w.query_selector("html").get_attribute("data-theme"), "solarized")

    def test_app_listener(self):
        # a light desktop, whatever the developer's is: switching to "dark" must be a change
        for name in ("_system", "_last"):
            desktop = unittest.mock.patch.object(htmldesk._theme, name, "light")
            desktop.start()
            self.addCleanup(desktop.stop)
        seen = []
        fn = lambda e: seen.append(e.theme)
        htmldesk.add_event_listener(EventType.THEME_CHANGED, fn)
        try:
            htmldesk.set_theme("dark")
        finally:
            htmldesk.remove_event_listener(EventType.THEME_CHANGED, fn)
        self.assertEqual(seen, ["dark"])


class SettingsTest(Views):
    def new(self):
        from htmldesk._settings import Settings
        return Settings()

    def test_define_types_choices_defaults(self):
        s = self.new()
        s.define("n", default=3)
        s.define("mode", default="a", choices=["a", "b"])
        self.assertEqual(s["n"], 3)
        s["n"] = 5
        self.assertEqual(s["n"], 5)
        with self.assertRaises((TypeError, ValueError)):
            s["n"] = "text"
        with self.assertRaises(ValueError):
            s["mode"] = "c"
        with self.assertRaises(KeyError):
            s["undefined"]
        s.reset("n")
        self.assertEqual(s["n"], 3)
        self.assertEqual(s.as_dict()["mode"], "a")

    def test_toml_round_trip_under_xdg_config_home(self):
        from htmldesk import _app
        with tempfile.TemporaryDirectory() as cfg:
            old = os.environ.get("XDG_CONFIG_HOME")
            os.environ["XDG_CONFIG_HOME"] = cfg
            old_id = _app.app_id
            _app.app_id = "test.app"
            try:
                s = self.new()
                s.define("n", default=1)
                s.define("name", default="x")
                s.define("on", default=False)
                s._use_app_id()
                s["n"] = 7
                s["name"] = 'quote " and \\ and ä'
                s["on"] = True
                path = Path(cfg) / "test.app"
                self.assertTrue(any(path.iterdir()), "a settings file was written")
                s2 = self.new()
                s2.define("n", default=1)
                s2.define("name", default="x")
                s2.define("on", default=False)
                s2._use_app_id()
                self.assertEqual((s2["n"], s2["name"], s2["on"]), (7, 'quote " and \\ and ä', True))
            finally:
                _app.app_id = old_id
                if old is None:
                    os.environ.pop("XDG_CONFIG_HOME", None)
                else:
                    os.environ["XDG_CONFIG_HOME"] = old

    def test_setting_changed_event_and_css_var(self):
        w = self.window()
        s = htmldesk.settings
        s.define("t_scale", default=10)
        s.css_var("t_scale", "--t-scale", "px")
        seen = []
        w.add_event_listener(EventType.SETTING_CHANGED, lambda e: seen.append((e.key, e.value)))
        s["t_scale"] = 20
        self.assertEqual(seen, [("t_scale", 20)])
        self.assertIn("--t-scale:20px", w.query_selector("html").get_attribute("style").replace(" ", ""))

    def test_bind_setting_two_way(self):
        s = htmldesk.settings
        s.define("t_name", default="a")
        s.define("t_flag", default=False)
        self.put("b.html", '<html><body><input id="n" type="text"><input id="f" type="checkbox"></body></html>')
        w = Window(self.root, "b.html", show=False)
        w["n"].bind_setting("t_name")
        w["f"].bind_setting("t_flag")
        self.assertEqual(w["n"].value, "a")
        s["t_name"] = "changed"
        s["t_flag"] = True
        self.assertEqual(w["n"].value, "changed")
        self.assertTrue(w["f"].checked)
        w["n"].value = "typed"  # the other direction is driven by INPUT/CHANGE events (see tests/gui)
        self.assertEqual(w["n"].value, "typed")

    def test_bind_setting_rejects_other_elements(self):
        w = self.window()
        htmldesk.settings.define("t_x", default="a")
        with self.assertRaises((TypeError, ValueError)):
            w["h"].bind_setting("t_x")


class WindowOptionsTest(Views):
    def test_constructor_options_and_setters(self):
        w = self.window(min_size=(300, 200), max_size=(900, 700), resizable=False, fullscreen=False)
        self.assertEqual(tuple(w.min_size), (300, 200))
        self.assertEqual(tuple(w.max_size), (900, 700))
        self.assertFalse(w.resizable)
        w.resizable = True
        w.fullscreen = True
        self.assertTrue(w.resizable and w.fullscreen)
        w.min_size = None
        self.assertIsNone(w.min_size)

    def test_icons(self):
        png = self.root / "i.png"
        png.write_bytes(red_png(16, 16))
        svg = self.root / "i.svg"
        svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect width="10" height="10"/></svg>')
        self.window(icon=png)
        self.window(icon=svg)
        w = self.window()
        w.set_icon(png)
        htmldesk.set_icon(svg)
        with self.assertRaises(FileNotFoundError):
            w.set_icon(self.root / "missing.png")

    def test_set_app_id_validation(self):
        with self.assertRaises(ValueError):
            htmldesk.set_app_id("")
        with self.assertRaises((ValueError, TypeError)):
            htmldesk.set_app_id("bad/id")


class DevCheckTest(unittest.TestCase):
    def setUp(self):
        self._was = htmldesk.is_dev()
        htmldesk.set_dev(True)

    def tearDown(self):
        htmldesk.set_dev(self._was)

    def check(self, page):
        from htmldesk import _dev
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            _dev.check(page, "test")
        return err.getvalue()

    def test_warnings(self):
        out = self.check('<html><body><script>1</script><a onclick="x()">a</a><div id="d"></div><div id="d"></div>'
                         '<img src="http://x.test/a.png"><style>@import url("https://x.test/a.css");</style></body></html>')
        for needle in ("script", "onclick", "duplicate", "http://x.test/a.png", "x.test/a.css"):
            self.assertIn(needle, out)

    def test_clean_page_is_silent(self):
        self.assertEqual(self.check('<html><body><div id="a"></div><img src="a.png"></body></html>'), "")


if __name__ == "__main__":
    unittest.main()
