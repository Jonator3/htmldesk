"""The documentation: its code examples run, and its links are not broken."""

import re
import unittest
from pathlib import Path

from htmldesk.testing import AppTestCase

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"

from examples_loader import load_example


class FirstProgramTest(AppTestCase):
    """examples/first_app is the program of docs/first-program.md."""

    def test_the_program_works(self):
        window = load_example("first_app").Tasks()

        def add(text):
            self.click(window["text"])
            self.type(text)
            self.press("Enter")

        self.assertEqual(window["status"].inner_text, "1 tasks")
        add("  Read the docs ")
        items = window.query_selector_all("#tasks li")
        self.assertEqual([i.inner_text for i in items], ["Try htmldesk", "Read the docs"])
        self.assertEqual(window["status"].inner_text, "2 tasks")
        self.assertEqual(window["text"].value, "")
        add("   ")
        self.assertEqual(len(window.query_selector_all("#tasks li")), 2)
        self.click(items[0])
        self.assertTrue(items[0].class_list.contains("done"))


class NavigationExampleTest(AppTestCase):
    """examples/navigation: the calls the docs/frames.md guide shows."""

    size = None

    def test_python_side_navigation(self):
        window = load_example("navigation").Browser()
        self.assertEqual(sorted(window.views), ["content", "menu"])
        self.assertEqual(window.views["content"].view_name, "welcome.html")
        self.click("#go-data")
        self.assertEqual(window.views["content"].view_name, "greeting.html")
        self.assertIn("Hello Ada!", window.views["content"].element.inner_text)
        self.assertTrue(window.can_go_back("content"))
        self.click("#back")
        self.assertEqual(window.views["content"].view_name, "welcome.html")
        self.assertFalse(window["forward"].disabled)
        self.click("#go-src")
        self.assertEqual(window.views["content"].view_name, "about.html")
        self.click("#go-top")
        self.assertEqual(len(window.views), 0)
        self.assertEqual(window._view_name, "fullpage.html")
        self.click("#py-back")
        self.assertEqual(sorted(window.views), ["content", "menu"])

    def test_every_view_loads(self):
        views = (ROOT / "examples" / "navigation" / "views")
        names = [p.name for p in views.glob("*.html") if p.name not in ("greeting.html",)]
        window = load_example("navigation").Browser()
        try:
            for name in names:
                if name not in ("index.html",):
                    window.navigate(name, target="content")
        finally:
            window.close()


class AnimationExampleTest(AppTestCase):
    """examples/animation: the gallery, clicked, on the simulated clock."""

    size = None

    def setUp(self):
        self.module = load_example("animation")
        self.win = self.module.Gallery()

    def test_pictures_are_found(self):
        views = ROOT / "examples" / "animation" / "views"
        for name in ["dawn", "forest", "night"]:
            self.assertTrue((views / "img" / f"{name}.png").is_file())
        html = (views / "index.html").read_text()
        for src in re.findall(r'src="(img/[^"]+)"', html):
            self.assertTrue((views / src).is_file(), src)

    def test_crossfade_swaps_the_picture(self):
        self.click('[data-pic="night"]')
        big = self.win["big"]
        self.wait_for(lambda: big.get_attribute("src") == "img/night.png")
        self.assertEqual(self.win["caption"].inner_text, "night")
        self.wait_for(lambda: big.style.get("opacity") == "1")

    def test_a_click_during_a_fade_starts_over(self):
        self.click('[data-pic="forest"]')
        self.click('[data-pic="night"]')  # cancels the first one
        big = self.win["big"]
        self.wait_for(lambda: big.style.get("opacity") == "1" and big.get_attribute("src") == "img/night.png")
        self.assertEqual(self.win["caption"].inner_text, "night")

    def test_gear_rotates_until_stopped(self):
        self.click("#gear-toggle")
        self.assertTrue(self.win.gear.playing)
        self.assertEqual(self.win["gear-toggle"].inner_text.strip(), "Stop")
        self.advance(0.1)
        self.assertIn("rotate(", self.win["gear"].style.get("transform"))
        self.click("#gear-toggle")
        self.assertFalse(self.win.gear.playing)
        self.assertEqual(self.win["gear-toggle"].inner_text.strip(), "Rotate")

    def test_easing_buttons_fill_the_bar(self):
        names = re.findall(r'data-ease="([^"]+)"', (ROOT / "examples" / "animation" / "views" / "index.html").read_text())
        self.assertGreaterEqual(len(names), 4)
        for name in names:
            self.assertIn(name, self.module.htmldesk.animation.EASINGS)
        self.click('[data-ease="ease_in_out"]')
        fill = self.win["bar-fill"]
        self.wait_for(lambda: fill.style.get("width") == "100%", timeout=3)

    def test_ball_moves_and_stops(self):
        self.click("#ball-toggle")
        self.assertTrue(self.win.running("ball"))
        self.assertEqual(self.win["ball-toggle"].inner_text.strip(), "Stop")
        self.advance(0.3)
        self.assertIn("top", self.win["ball"].get_attribute("style"))
        self.click("#ball-toggle")
        self.assertFalse(self.win.running("ball"))

    def test_sprite_changes_the_image(self):
        self.click("#coin-toggle")
        seen = set()
        for _ in range(36):
            self.advance(1 / 60)
            seen.add(self.win["coin"].get_attribute("src"))
        self.click("#coin-toggle")
        self.assertGreaterEqual(len(seen), 3)


class LinksTest(unittest.TestCase):
    def test_docs_exist(self):
        self.assertTrue((DOCS / "index.md").is_file())

    def test_relative_links_resolve(self):
        link = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")
        bad = []
        for md in DOCS.glob("*.md"):
            for target in link.findall(md.read_text()):
                if "://" in target or target.startswith("mailto:"):
                    continue
                if not (md.parent / target).resolve().exists():
                    bad.append(f"{md.name}: {target}")
        self.assertEqual(bad, [])

    def test_every_page_is_listed_in_the_index(self):
        index = (DOCS / "index.md").read_text()
        missing = [p.name for p in DOCS.glob("*.md") if p.name != "index.md" and p.name not in index]
        self.assertEqual(missing, [])

    def test_anchor_links_point_to_headings(self):
        def slug(heading):
            text = re.sub(r"[`*_]", "", heading.strip().lower())
            return re.sub(r"[^\w\- ]", "", text).replace(" ", "-")

        bad = []
        for md in DOCS.glob("*.md"):
            for target, anchor in re.findall(r"\]\(([^)#\s]*)#([^)\s]+)\)", md.read_text()):
                page = md if not target else (md.parent / target)
                if not page.is_file() or page.suffix != ".md":
                    continue
                heads = {slug(h) for h in re.findall(r"^#+\s+(.*)$", page.read_text(), re.M)}
                if anchor not in heads:
                    bad.append(f"{md.name}: {target}#{anchor}")
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
