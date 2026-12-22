"""The allow_external_links flag: external links ask first, external images wait for a click."""

import asyncio
import http.server
import threading
import unittest

import htmldesk
from htmldesk.testing import AppTestCase
from htmldesk import Window, _aio, _external

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c6360f8cfc0f01f0005000201a5f645400000000049454e44ae426082"
)


class _Server(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/pic.png":
            body, kind = PNG, "image/png"
        else:
            body, kind = b"<html>no image</html>", "text/html"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class Event:
    button = 0

    def __init__(self, target):
        self.target = target
        self.prevented = False

    def prevent_default(self):
        self.prevented = True


class HelpersTest(unittest.TestCase):
    def test_external_url(self):
        self.assertEqual(_external.external_url("https://example.com/a"), "https://example.com/a")
        self.assertEqual(_external.external_url("mailto:a@b.c"), "mailto:a@b.c")
        self.assertEqual(_external.external_url("//example.com/x"), "https://example.com/x")
        for local in ("other.html", "#top", "", "../x.html", "javascript:alert(1)", "file:///etc/passwd"):
            self.assertIsNone(_external.external_url(local), local)

    def test_guard_images(self):
        html = '<p><img src="https://example.com/a.png" alt="A &amp; B"> <img src="local.png" alt="x"></p>'
        out = _external.guard_images(html)
        self.assertIn('data-src="https://example.com/a.png"', out)
        self.assertIn('data-alt="A &amp; B"', out)
        self.assertIn("htmldesk-ext-load", out)
        self.assertNotIn(' src="https://', out)
        self.assertIn('<img src="local.png" alt="x">', out)


class FlagTest(unittest.TestCase):
    def setUp(self):
        self.window = Window(html=(
            '<div id="a" allow_external_links><p id="in">x</p></div>'
            '<div id="b" allow_external_links="false"><p id="off">x</p></div>'
            '<div id="c"><p id="none">x</p></div>'
        ))

    def tearDown(self):
        self.window.close()

    def test_flag_is_inherited_and_can_be_switched_off(self):
        w = self.window
        self.assertTrue(_external.flag_on(w["in"]))
        self.assertTrue(_external.flag_on(w["a"]))
        self.assertFalse(_external.flag_on(w["off"]))
        self.assertFalse(_external.flag_on(w["none"]))

    def test_set_markdown_guards_images_only_when_flagged(self):
        w = self.window
        text = "![pic](https://example.com/p.png)"
        w["in"].set_markdown(text)
        self.assertIsNotNone(w["in"].query_selector(".htmldesk-ext-img"))
        self.assertIsNone(w["in"].query_selector("img"))
        w["none"].set_markdown(text)
        self.assertIsNone(w["none"].query_selector(".htmldesk-ext-img"))

    def test_md_tag(self):
        w = Window(html='<md id="m" allow_external_links>![p](https://example.com/p.png)</md>'
                        '<md id="n">![p](https://example.com/p.png)</md>')
        try:
            self.assertIsNotNone(w["m"].query_selector(".htmldesk-ext-img"))
            self.assertEqual(w["m"].markdown, "![p](https://example.com/p.png)")
            self.assertIsNone(w["n"].query_selector(".htmldesk-ext-img"))
        finally:
            w.close()


class LinkTest(AppTestCase):
    def setUp(self):
        self.win = Window(html=(
            '<md id="yes" allow_external_links>[go](https://example.com/page)</md>'
            '<md id="no">[go](https://example.com/page)</md>'
        ))

    def follow(self, id):
        self.click(self.win[id].query_selector("a"))

    def test_unflagged_link_does_nothing(self):
        self.follow("no")
        self.assertEqual((self.dialogs, self.opened_urls), ([], []))

    def test_flagged_link_asks_and_opens_on_yes(self):
        for button, expected in (("Open", ["https://example.com/page"]), ("Cancel", [])):
            self.opened_urls.clear()
            self.follow("yes")
            self.assertEqual(self.opened_urls, [])
            self.dialog().press_button(button)
            self.settle()
            self.assertEqual(self.opened_urls, expected)

    def test_the_dialog_shows_the_real_address_and_cancel_is_the_default(self):
        self.follow("yes")
        self.assertIn("https://example.com/page", self.dialog()["text"].inner_text)
        self.press("Enter", window=self.dialog())
        self.assertEqual((self.dialogs, self.opened_urls), ([], []))


class ImageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Server)
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        _external._loaded.clear()
        self.window = Window(html='<div id="d" allow_external_links></div>')

    def tearDown(self):
        self.window.close()

    def placeholder(self, path):
        self.window["d"].set_markdown(f"![alt text]({self.base}{path})")
        return self.window["d"].query_selector(".htmldesk-ext-img")

    def test_fetch_image(self):
        data = asyncio.run(_external.fetch_image(self.base + "/pic.png"))
        self.assertTrue(data.startswith("data:image/png;base64,"))

    def test_fetch_refuses_other_types_and_schemes(self):
        with self.assertRaises(ValueError):
            asyncio.run(_external.fetch_image(self.base + "/page.html"))
        with self.assertRaises(ValueError):
            asyncio.run(_external.fetch_image("file:///etc/passwd"))

    def test_load_button_shows_the_image_and_remembers_it(self):
        ph = self.placeholder("/pic.png")
        self.assertIsNone(ph.query_selector("img"))
        asyncio.run(_external.load_into(ph))
        img = ph.query_selector("img")
        self.assertTrue(img.get_attribute("src").startswith("data:image/png"))
        self.assertTrue(ph.class_list.contains("loaded"))
        # rendering the same markdown again shows the allowed picture at once
        again = self.placeholder("/pic.png")
        self.assertIsNotNone(again.query_selector("img"))
        self.assertIsNone(again.query_selector("button"))

    def test_a_placeholder_rendered_away_is_not_an_error(self):
        ph = self.placeholder("/pic.png")
        task = _external.load_into(ph)
        self.window["d"].set_markdown("something else")
        asyncio.run(task)  # before the fix: RuntimeError, the element has been removed

    def test_failure_is_shown_and_can_be_retried(self):
        ph = self.placeholder("/page.html")
        asyncio.run(_external.load_into(ph))
        self.assertIn("Could not load", ph.query_selector(".htmldesk-ext-text").inner_text)
        button = ph.query_selector("button")
        self.assertFalse(button.disabled)
        self.assertEqual(button.inner_text, "Try again")

class TrustedDomainsTest(unittest.TestCase):
    def setUp(self):
        self.saved = htmldesk.get_trusted_domains()
        htmldesk.set_trusted_domains([])

    def tearDown(self):
        htmldesk.set_trusted_domains(self.saved)

    def test_builtin(self):
        self.assertEqual(htmldesk.get_trusted_domains(), [])
        self.assertEqual(htmldesk.get_trusted_domains(True), ["localhost", "127.0.0.1"])
        for url in ("http://localhost:8000/a", "https://localhost/", "http://127.0.0.1/x", "https://127.0.0.1:9/y"):
            self.assertTrue(htmldesk.is_trusted_url(url), url)
        self.assertFalse(htmldesk.is_trusted_url("ftp://localhost/"))
        self.assertFalse(htmldesk.is_trusted_url("http://localhost.evil.com/"))

    def test_edit(self):
        self.assertEqual(htmldesk.add_trusted_domain(" https://Example.COM/path "), "example.com")
        htmldesk.add_trusted_domain("example.com")
        htmldesk.add_trusted_domain("localhost")
        self.assertEqual(htmldesk.get_trusted_domains(), ["example.com"])
        self.assertTrue(htmldesk.remove_trusted_domain("EXAMPLE.com"))
        self.assertFalse(htmldesk.remove_trusted_domain("example.com"))
        self.assertFalse(htmldesk.remove_trusted_domain("localhost"))
        htmldesk.set_trusted_domains(["a.org", "b.org", "a.org", "localhost"])
        self.assertEqual(htmldesk.get_trusted_domains(), ["a.org", "b.org"])
        with self.assertRaises(ValueError):
            htmldesk.set_trusted_domains(["c.org", "not a domain"])
        self.assertEqual(htmldesk.get_trusted_domains(), ["a.org", "b.org"])
        for bad in ("", "a b", "user@host.com", "-x.com", "*"):
            with self.assertRaises(ValueError, msg=bad):
                htmldesk.add_trusted_domain(bad)

    def test_https_only_and_matching(self):
        htmldesk.add_trusted_domain("example.com")
        htmldesk.add_trusted_domain("*.docs.rs")
        yes = ["https://example.com/a", "https://EXAMPLE.com:8443/b", "https://x.docs.rs/y", "https://a.b.docs.rs"]
        no = ["http://example.com/a", "https://www.example.com", "https://docs.rs", "https://example.com.evil.com",
              "https://example.com@evil.com", "https://evil.com\\@example.com", "mailto:me@example.com", "", None,
              "https://example.com/a b"]
        for url in yes:
            self.assertTrue(htmldesk.is_trusted_url(url), url)
        for url in no:
            self.assertFalse(htmldesk.is_trusted_url(url), url)

    def test_saved_with_settings(self):
        htmldesk.add_trusted_domain("example.org")
        self.assertEqual(htmldesk.settings["trusted_domains"], ["example.org"])

    def test_trusted_image_marked_and_loaded(self):
        server = http.server.HTTPServer(("127.0.0.1", 0), _Server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/pic.png"
        _external._loaded.clear()
        try:
            self.assertIn('data-auto="1"', _external.guard_images(f'<img src="{url}">'))
            self.assertNotIn("data-auto", _external.guard_images('<img src="http://example.com/a.png">'))
            w = Window(html='<div id="x" allow_external_links></div>')
            w["x"].inner_html = _external.guard_images(f'<img src="{url}">')
            spawned = []
            real = _aio.spawn
            _aio.spawn = spawned.append
            try:
                _external.autoload(w["x"])
                self.assertEqual(len(spawned), 1)
                _external.autoload(w["x"])                # marker removed: not started twice
                self.assertEqual(len(spawned), 1)
            finally:
                _aio.spawn = real
                for coro in spawned:
                    coro.close()
            w.close()
        finally:
            server.shutdown()
            _external._loaded.clear()



class ClickedLinkTest(AppTestCase):
    """Clicks on links and image placeholders."""

    def test_the_load_button_only_works_inside_a_flagged_element(self):
        window = Window(html='<div id="x"><span class="htmldesk-ext-img" data-src="http://example.com/a.png">'
                             '<span class="htmldesk-ext-text">warning</span>'
                             '<button class="htmldesk-ext-load">Load image</button></span></div>')
        text = window.query_selector(".htmldesk-ext-text")
        self.click("button")
        self.assertEqual(text.inner_text, "warning")        # no flag: a faked placeholder does nothing
        window["x"].set_attribute("allow_external_links", "")
        self.click("button")
        self.wait_for(lambda: "Could not load" in text.inner_text)   # tried (nothing is loaded headless)

    def test_a_trusted_domain_skips_the_dialog(self):
        htmldesk.add_trusted_domain("example.com")
        Window(html='<div id="x" allow_external_links><a id="a" href="https://example.com/p">t</a> '
                    '<a id="b" href="https://other.org/p">t</a></div>')
        self.click("#a")
        self.assertEqual((self.opened_urls, self.dialogs), (["https://example.com/p"], []))
        self.click("#b")
        self.assertEqual(self.opened_urls, ["https://example.com/p"])
        self.assertEqual(len(self.dialogs), 1)              # the question for the other domain

    def test_no_navigation_gives_an_event_instead(self):
        window = Window(html='<div id="x" no_navigation><a id="a" href="docs/other.md#s" target="main">one</a> '
                             '<a id="b" href="#top">two</a> <a id="e" href="https://example.com/">three</a></div>')
        got = []
        window.add_event_listener(htmldesk.EventType.LINK_CLICKED,
                                  lambda e: got.append((e.href, e.view, e.target, e.element.id)))
        self.click("#a")
        self.click("#b")
        self.assertEqual(got, [("docs/other.md#s", "docs/other.md", "main", "a"), ("#top", None, "", "b")])
        self.click("#e")                                    # external links still use allow_external_links
        self.assertEqual((len(got), self.dialogs, self.opened_urls), (2, [], []))

    def test_no_navigation_can_be_switched_off_again(self):
        window = Window(html='<div no_navigation="false"><a id="c" href="#c">t</a></div>')
        got = []
        window.add_event_listener(htmldesk.EventType.LINK_CLICKED, got.append)
        self.click("#c")
        self.assertEqual(got, [])


class RoundTripTest(unittest.TestCase):
    def test_reopen(self):
        self.assertEqual(_external.reopen('<h2><a href="#x" class="anchor" />Text</h2><br/><img src="a"/>'),
                         '<h2><a href="#x" class="anchor"></a>Text</h2><br/><img src="a"/>')

    def test_headings_survive_the_image_guard(self):
        w = Window(html='<div id="x" allow_external_links></div>')
        text = "# One\n\n## Two\n\n![pic](http://example.com/a.png)\n\n## Three\n\ntext\n"
        w["x"].set_markdown(text)
        self.assertEqual(len(w["x"].query_selector_all("h2")), 2)
        self.assertEqual(w["x"].query_selector_all("h2")[1].inner_text.strip(), "Three")
        self.assertEqual(len(w["x"].query_selector_all(".htmldesk-ext-img")), 1)
        w.close()


if __name__ == "__main__":
    unittest.main()
