"""The documentation: its code examples run, and its links are not broken."""

import importlib.util
import re
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"


def load_example(name):
    path = ROOT / "examples" / name / "app.py"
    spec = importlib.util.spec_from_file_location(f"example_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FirstProgramTest(unittest.TestCase):
    """examples/first_app is the program of docs/first-program.md."""

    def test_the_program_works(self):
        window = load_example("first_app").Tasks()
        try:
            self.assertEqual(window["status"].inner_text, "1 tasks")
            window["text"].value = "Read the docs"
            window.add(SimpleNamespace(form_data={"text": "  Read the docs "}))
            items = window.query_selector_all("#tasks li")
            self.assertEqual([i.inner_text for i in items], ["Try htmldesk", "Read the docs"])
            self.assertEqual(window["status"].inner_text, "2 tasks")
            self.assertEqual(window["text"].value, "")
            window.add(SimpleNamespace(form_data={"text": "   "}))
            self.assertEqual(len(window.query_selector_all("#tasks li")), 2)
            window.toggle(SimpleNamespace(current_target=items[0]))
            self.assertTrue(items[0].class_list.contains("done"))
        finally:
            window.close()


class NavigationExampleTest(unittest.TestCase):
    """examples/navigation: the calls the docs/frames.md guide shows."""

    def test_python_side_navigation(self):
        window = load_example("navigation").Browser()
        try:
            self.assertEqual(sorted(window.views), ["content", "menu"])
            self.assertEqual(window.views["content"].view_name, "welcome.html")
            window.go_data(None)
            self.assertEqual(window.views["content"].view_name, "greeting.html")
            self.assertIn("Hello Ada!", window.views["content"].element.inner_text)
            self.assertTrue(window.can_go_back("content"))
            window.back("content")
            self.assertEqual(window.views["content"].view_name, "welcome.html")
            self.assertTrue(window["forward"].disabled is False)
            window.go_src(None)
            self.assertEqual(window.views["content"].view_name, "about.html")
            window.go_top(None)
            self.assertEqual(len(window.views), 0)
            self.assertEqual(window._view_name, "fullpage.html")
            window.back()
            self.assertEqual(sorted(window.views), ["content", "menu"])
        finally:
            window.close()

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


class AnimationExampleTest(unittest.TestCase):
    """examples/animation: images and Python-driven animation."""

    def setUp(self):
        self.module = load_example("animation")
        self.window = self.module.Gallery()
        self.addCleanup(self.window.close)

    def pump_until(self, done, limit=3.0):
        from htmldesk import _aio, _native, animation

        end = time.time() + limit
        while not done() and time.time() < end:
            _native._anim_step()  # no window loop here: step the animation engine by hand
            animation._poll()
            _aio.pump()
            time.sleep(0.002)
        self.assertTrue(done(), "the animation did not finish")

    def test_pictures_are_found(self):
        views = ROOT / "examples" / "animation" / "views"
        for name in ["dawn", "forest", "night"]:
            self.assertTrue((views / "img" / f"{name}.png").is_file())
        html = (views / "index.html").read_text()
        for src in re.findall(r'src="(img/[^"]+)"', html):
            self.assertTrue((views / src).is_file(), src)

    def test_crossfade_swaps_the_picture(self):
        self.window.crossfade("night")
        big = self.window["big"]
        self.pump_until(lambda: big.get_attribute("src") == "img/night.png")
        self.assertEqual(self.window["caption"].inner_text, "night")
        self.pump_until(lambda: big.style.get("opacity") == "1")

    def test_a_click_during_a_fade_starts_over(self):
        self.window.crossfade("forest")
        self.window.crossfade("night")  # cancels the first one
        big = self.window["big"]
        self.pump_until(lambda: big.style.get("opacity") == "1" and big.get_attribute("src") == "img/night.png")
        self.assertEqual(self.window["caption"].inner_text, "night")

    def test_gear_rotates_until_stopped(self):
        self.window.toggle_gear(None)
        self.assertTrue(self.window.gear.playing)
        self.assertEqual(self.window["gear-toggle"].inner_text, "Stop")
        self.pump_until(lambda: "rotate(" in (self.window["gear"].style.get("transform") or ""), limit=1.0)
        self.window.toggle_gear(None)
        self.assertFalse(self.window.gear.playing)
        self.assertEqual(self.window["gear-toggle"].inner_text, "Rotate")

    def test_easing_buttons_fill_the_bar(self):
        names = re.findall(r'data-ease="([^"]+)"', (ROOT / "examples" / "animation" / "views" / "index.html").read_text())
        self.assertGreaterEqual(len(names), 4)
        for name in names:
            self.assertIn(name, self.module.htmldesk.animation.EASINGS)

        class Target:
            def get_attribute(self, key):
                return "ease_in_out"

        self.window.run_easing(type("E", (), {"current_target": Target()})())
        fill = self.window["bar-fill"]
        self.pump_until(lambda: fill.style.get("width") == "100%", limit=3.0)

    def test_ball_moves_and_stops(self):
        self.window.toggle_ball(None)
        self.assertTrue(self.window.running("ball"))
        self.assertEqual(self.window["ball-toggle"].inner_text, "Stop")
        end = time.time() + 0.3
        from htmldesk import _aio

        while time.time() < end:
            _aio.pump()
            time.sleep(0.002)
        self.assertIn("top", self.window["ball"].get_attribute("style"))
        self.window.toggle_ball(None)
        self.assertFalse(self.window.running("ball"))

    def test_sprite_changes_the_image(self):
        self.window.start("coin", self.window.spin_coin())
        from htmldesk import _aio

        seen = set()
        end = time.time() + 0.6
        while time.time() < end:
            _aio.pump()
            seen.add(self.window["coin"].get_attribute("src"))
            time.sleep(0.005)
        self.window.stop("coin")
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
