"""Phase 4: nested views (``<iframe>`` as subtrees), scoped lookups, links and navigation.

Headless; the window tests (tests/gui/phase4_driver.py) click real links.
"""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import htmldesk
from htmldesk import EventType, Frame, TemplateError, Window, on
from htmldesk import _app, _frames

FILES = {
    "main.html": """<!DOCTYPE html><html><head><style>.page{color:red}</style></head><body>
<h1 id="title">Main</h1><span id="shared">page-shared</span>
<nav><a id="l-home" href="home.html" target="main">Home</a>
<a id="l-settings" href="settings.html" target="main">Settings</a></nav>
<iframe name="main" id="mainframe" src="home.html" width="300" height="100"></iframe>
<iframe name="side" src="sub/side.html"></iframe>
<p id="after">after</p></body></html>""",
    "home.html": """<html><head><style>#hi{color:blue}</style></head>
<body><h2 id="hi">Home</h2><span id="shared">home-shared</span><p class="item">one</p><p class="item">two</p></body></html>""",
    "settings.html": """<h2 id="st">Settings for {{ user }}</h2><span id="shared">settings-shared</span>
<a id="inner" href="home.html">to home</a>""",
    "sub/side.html": """<p id="sd">side</p><a id="up" href="../home.html" target="main">up</a>""",
    "outer.html": """<div id="o">outer</div><iframe name="inner" src="middle.html"></iframe>""",
    "middle.html": """<div id="m">middle</div><iframe name="leaf" src="leaf.html"></iframe>""",
    "leaf.html": """<div id="leaf-id">leaf</div>""",
    "loop_a.html": """<iframe name="x" src="loop_b.html"></iframe>""",
    "loop_b.html": """<iframe name="y" src="loop_a.html"></iframe>""",
    "broken.html": """<p>{{ missing }}</p>""",
    "sub/holder.html": """<iframe name="deep" src="side.html"></iframe>""",
    "emptyframe.html": """<iframe name="slot"></iframe><iframe name="other" src="home.html"/><p id="end">end</p>""",
}


class FramesTestCase(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.root = Path(self._dir.name)
        for name, text in FILES.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def window(self, view="main.html", **kw):
        win = Window(self.root, view, show=False, **kw)
        self.addCleanup(win.close)
        return win


class LoadingTest(FramesTestCase):
    def test_frames_are_loaded_into_the_page(self):
        w = self.window()
        self.assertEqual(sorted(w.views), ["main", "side"])
        self.assertEqual(w.views["main"].view_name, "home.html")
        self.assertEqual(w.views["side"].view_name, "sub/side.html")
        self.assertIsInstance(w.views["main"], Frame)

    def test_the_iframe_becomes_a_container(self):
        w = self.window()
        el = w.views["main"].element
        self.assertEqual(el.tag_name, "DIV")
        self.assertTrue(el.class_list.contains("htmldesk-frame"))
        self.assertEqual(el.get_attribute("data-htmldesk-frame"), "main")
        self.assertEqual(el.get_attribute("data-htmldesk-view"), "home.html")
        self.assertEqual(el.get_attribute("src"), "home.html")
        self.assertEqual(w["mainframe"], el)  # it keeps its id
        self.assertNotIn("<iframe", w.view.query_selector("body").outer_html.lower())

    def test_width_and_height_attributes_become_css(self):
        w = self.window()
        style = w.views["main"].element.get_attribute("style")
        self.assertIn("width:300px", style)
        self.assertIn("height:100px", style)

    def test_a_frame_has_the_layout_size_it_was_given(self):
        w = self.window()
        rect = w.views["main"].element.get_bounding_client_rect()
        self.assertEqual((rect.width, rect.height), (300, 100))

    def test_the_view_content_is_in_the_frame_with_its_styles(self):
        w = self.window()
        frame = w.views["main"]
        self.assertEqual(frame["hi"].inner_text, "Home")
        self.assertIn("#hi{color:blue}", frame.element.inner_html)
        self.assertNotIn("<html", frame.element.inner_html.lower())
        self.assertNotIn("<body", frame.element.inner_html.lower())

    def test_src_is_relative_to_the_containing_view(self):
        w = self.window()
        self.assertEqual(w.views["side"]["sd"].inner_text, "side")
        self.assertEqual(w.views["side"].element.get_attribute("src"), "sub/side.html")

    def test_nested_frames(self):
        w = self.window("outer.html")
        self.assertEqual(sorted(w.views), ["inner", "leaf"])
        inner, leaf = w.views["inner"], w.views["leaf"]
        self.assertEqual(leaf.parent_frame, inner)
        self.assertIsNone(inner.parent_frame)
        self.assertEqual(list(inner.views), ["leaf"])
        self.assertEqual(list(leaf.views), [])
        self.assertEqual(leaf["leaf-id"].inner_text, "leaf")

    def test_a_frame_without_src_is_empty(self):
        w = self.window("emptyframe.html")
        slot = w.views["slot"]
        self.assertIsNone(slot.view_name)
        self.assertEqual(slot.element.inner_html, "")
        self.assertEqual(w.views["other"].view_name, "home.html")  # <iframe .../> self-closing
        self.assertEqual(w["end"].inner_text, "end")

    def test_a_view_that_contains_itself_is_an_error(self):
        with self.assertRaisesRegex(RuntimeError, "contains itself"):
            Window(self.root, "loop_a.html", show=False)

    def test_template_error_in_a_frame_view(self):
        (self.root / "page.html").write_text('<iframe name="b" src="broken.html"></iframe>')
        with self.assertRaises(TemplateError):
            Window(self.root, "page.html", show=False)

    def test_missing_frame_view(self):
        (self.root / "page.html").write_text('<iframe name="b" src="nope.html"></iframe>')
        with self.assertRaises(FileNotFoundError):
            Window(self.root, "page.html", show=False)

    def test_view_outside_the_views_folder(self):
        (self.root / "page.html").write_text('<iframe name="b" src="../secret.html"></iframe>')
        with self.assertRaises(ValueError):
            Window(self.root, "page.html", show=False)

    def test_outside_addresses_are_not_loaded(self):
        (self.root / "page.html").write_text('<iframe name="b" src="https://example.com/x"></iframe><p id="p">p</p>')
        with mock.patch.object(_app, "warn") as warn:
            w = self.window("page.html")
        self.assertEqual(w.views["b"].view_name, None)
        self.assertTrue(any("not a view" in str(c) for c in warn.call_args_list))

    def test_html_windows_can_have_empty_frames_only(self):
        w = Window(html='<iframe name="a"></iframe>', show=False)
        self.addCleanup(w.close)
        self.assertEqual(list(w.views), ["a"])
        with self.assertRaisesRegex(RuntimeError, "views folder"):
            Window(html='<iframe name="a" src="x.html"></iframe>', show=False)

    def test_template_context_reaches_frame_views(self):
        (self.root / "page.html").write_text('<iframe name="s" src="settings.html"></iframe>')
        w = Window(self.root, "page.html", data={"user": "Ada"}, show=False)
        self.addCleanup(w.close)
        self.assertEqual(w.views["s"]["st"].inner_text, "Settings for Ada")


class ScopeTest(FramesTestCase):
    def test_the_window_sees_only_its_own_page(self):
        w = self.window()
        self.assertEqual(w["title"].inner_text, "Main")
        self.assertIn("title", w)
        self.assertNotIn("hi", w)
        self.assertNotIn("sd", w)
        self.assertIsNone(w.get("hi"))
        with self.assertRaises(KeyError):
            w["hi"]

    def test_the_same_id_in_page_and_frames_resolves_per_scope(self):
        w = self.window()
        self.assertEqual(w["shared"].inner_text, "page-shared")
        self.assertEqual(w.views["main"]["shared"].inner_text, "home-shared")
        w.navigate("settings.html", {"user": "x"}, target="main")
        self.assertEqual(w.views["main"]["shared"].inner_text, "settings-shared")
        self.assertEqual(w["shared"].inner_text, "page-shared")

    def test_a_page_id_found_after_a_frame_with_the_same_id(self):
        # the frame comes first in the document, the page's own element later
        (self.root / "page.html").write_text(
            '<iframe name="f" src="home.html"></iframe><b id="shared">mine</b>'
        )
        w = self.window("page.html")
        self.assertEqual(w["shared"].inner_text, "mine")
        self.assertEqual(w.views["f"]["shared"].inner_text, "home-shared")

    def test_frame_lookups_do_not_see_the_page_or_nested_frames(self):
        w = self.window("outer.html")
        inner = w.views["inner"]
        self.assertIn("m", inner)
        self.assertNotIn("o", inner)
        self.assertNotIn("leaf-id", inner)
        self.assertIn("leaf-id", w.views["leaf"])
        with self.assertRaises(KeyError):
            inner["o"]

    def test_query_selector_is_scoped_too(self):
        w = self.window()
        main = w.views["main"]
        self.assertEqual([e.inner_text for e in main.query_selector_all(".item")], ["one", "two"])
        self.assertEqual(main.query_selector(".item").inner_text, "one")
        self.assertEqual(w.query_selector_all(".item"), [])
        self.assertIsNone(w.query_selector(".item"))
        self.assertEqual(w.query_selector("h1").inner_text, "Main")
        self.assertEqual(len(w.query_selector_all("span")), 1)  # the page's own, not the frames'

    def test_element_query_selector(self):
        w = self.window()
        found = w.views["main"].element.query_selector_all("p")
        self.assertEqual(len(found), 2)
        self.assertIsNone(w["title"].query_selector("p"))
        self.assertEqual(w["after"].inner_text, "after")
        with self.assertRaises(ValueError):
            w["title"].query_selector("<<")

    def test_on_handlers_only_see_their_own_scope(self):
        class Good(Frame):
            @on(EventType.CLICK, "hi")
            def hi(self, e):
                pass

        class Bad(Frame):
            @on(EventType.CLICK, "title")  # an id of the page, not of this frame
            def hi(self, e):
                pass

        w = self.window(controllers={"home.html": Good})
        self.assertIsInstance(w.views["main"], Good)
        with self.assertRaises(KeyError):
            self.window(controllers={"home.html": Bad})

        class PageOnly(Window):
            @on(EventType.CLICK, "hi")  # lives in a frame
            def hi(self, e):
                pass

        with self.assertRaises(KeyError):
            PageOnly(self.root, "main.html", show=False)

    def test_duplicate_ids_across_views_warn_in_dev_mode(self):
        htmldesk.set_dev(True)
        self.addCleanup(htmldesk.set_dev, False)
        with mock.patch.object(_app, "warn") as warn:
            self.window()
        text = " ".join(str(c) for c in warn.call_args_list)
        self.assertIn("'shared'", text)
        self.assertIn("share one page", text)


class NavigationTest(FramesTestCase):
    def test_navigate_a_frame(self):
        w = self.window()
        w.navigate("settings.html", {"user": "Ada"}, target="main")
        frame = w.views["main"]
        self.assertEqual(frame.view_name, "settings.html")
        self.assertEqual(frame["st"].inner_text, "Settings for Ada")
        self.assertEqual(frame.data, {"user": "Ada"})
        self.assertNotIn("hi", frame)
        self.assertEqual(frame.element.get_attribute("src"), "settings.html")
        self.assertEqual(w.views["side"].view_name, "sub/side.html")  # others untouched

    def test_navigate_with_a_frame_object_and_from_the_frame(self):
        w = self.window()
        w.navigate("settings.html", {"user": "a"}, target=w.views["main"])
        self.assertEqual(w.views["main"].view_name, "settings.html")
        w.views["main"].navigate("home.html")
        self.assertEqual(w.views["main"].view_name, "home.html")

    def test_data_is_not_kept_between_views(self):
        w = self.window()
        w.navigate("settings.html", {"user": "Ada"}, target="main")
        w.navigate("home.html", target="main")
        self.assertEqual(w.views["main"].data, {})
        with self.assertRaises(TemplateError):  # the template needs user and none was given
            w.navigate("settings.html", target="main")

    def test_a_failed_navigation_changes_nothing_in_the_page(self):
        w = self.window()
        with self.assertRaises(TemplateError):
            w.navigate("settings.html", target="main")  # no user
        self.assertEqual(w.views["main"].view_name, "home.html")
        self.assertEqual(w.views["main"]["hi"].inner_text, "Home")

    def test_history_back_and_forward_per_frame(self):
        w = self.window()
        self.assertFalse(w.can_go_back("main"))
        self.assertFalse(w.back("main"))
        w.navigate("settings.html", {"user": "a"}, target="main")
        w.navigate("home.html", target="main")
        w.navigate("sub/side.html", target="side")  # another frame has its own history
        self.assertTrue(w.can_go_back("main"))
        self.assertTrue(w.back("main"))
        self.assertEqual(w.views["main"].view_name, "settings.html")
        self.assertEqual(w.views["main"].data, {"user": "a"})  # the data comes back too
        self.assertEqual(w.views["main"]["st"].inner_text, "Settings for a")
        self.assertTrue(w.back("main"))
        self.assertEqual(w.views["main"].view_name, "home.html")
        self.assertFalse(w.back("main"))
        self.assertTrue(w.can_go_forward("main"))
        self.assertTrue(w.forward("main"))
        self.assertEqual(w.views["main"].view_name, "settings.html")
        self.assertEqual(w.views["side"].view_name, "sub/side.html")
        self.assertTrue(w.can_go_back("side"))  # side has its own entries

    def test_navigating_after_back_drops_the_forward_entries(self):
        w = self.window()
        w.navigate("settings.html", {"user": "a"}, target="main")
        w.back("main")
        w.navigate("sub/side.html", target="main")
        self.assertFalse(w.can_go_forward("main"))
        w.back("main")
        self.assertEqual(w.views["main"].view_name, "home.html")

    def test_frame_methods_back_and_forward(self):
        w = self.window()
        main = w.views["main"]
        main.navigate("settings.html", {"user": "a"})
        self.assertTrue(w.views["main"].back())
        self.assertTrue(w.views["main"].forward())
        self.assertEqual(w.views["main"].view_name, "settings.html")

    def test_navigate_the_whole_window(self):
        w = self.window()
        w.navigate("settings.html", {"user": "Zed"})
        self.assertEqual(w["st"].inner_text, "Settings for Zed")
        self.assertEqual(list(w.views), [])  # the new page has no frames
        self.assertNotIn("title", w)
        self.assertTrue(w.can_go_back())
        self.assertTrue(w.back())
        self.assertEqual(sorted(w.views), ["main", "side"])
        self.assertEqual(w["title"].inner_text, "Main")
        self.assertTrue(w.forward())
        self.assertEqual(w["st"].inner_text, "Settings for Zed")

    def test_errors(self):
        w = self.window()
        with self.assertRaises(KeyError):
            w.navigate("home.html", target="nope")
        with self.assertRaises(TypeError):
            w.navigate("home.html", data=[1], target="main")
        with self.assertRaises(ValueError):
            w.navigate("../x.html", target="main")
        with self.assertRaises(ValueError):
            w.navigate("https://example.com/", target="main")
        with self.assertRaises(FileNotFoundError):
            w.navigate("nope.html", target="main")
        other = self.window()
        with self.assertRaises(ValueError):
            w.navigate("home.html", target=other.views["main"])
        html = Window(html="<p>x</p>", show=False)
        self.addCleanup(html.close)
        with self.assertRaises(RuntimeError):
            html.navigate("home.html")

    def test_navigating_a_frame_with_frames_in_it(self):
        w = self.window()
        w.navigate("middle.html", target="main")
        self.assertEqual(sorted(w.views), ["leaf", "main", "side"])
        self.assertEqual(w.views["leaf"].parent_frame, w.views["main"])
        w.navigate("home.html", target="main")
        self.assertEqual(sorted(w.views), ["main", "side"])  # the leaf frame is gone

    def test_navigating_into_a_cycle_is_an_error(self):
        (self.root / "self.html").write_text('<iframe name="again" src="self.html"></iframe>')
        w = self.window()
        with self.assertRaisesRegex(RuntimeError, "contains itself"):
            w.navigate("self.html", target="main")
        self.assertEqual(w.views["main"].view_name, "home.html")

    def test_setting_src_on_a_frame_loads_the_view(self):
        w = self.window()
        before = w.views["main"]
        before.element.set_attribute("src", "sub/side.html")
        self.assertNotEqual(w.views["main"], before)
        self.assertFalse(before.alive)
        self.assertEqual(w.views["main"].view_name, "sub/side.html")
        self.assertEqual(w.back("main"), True)  # and it is in the history
        self.assertEqual(w.views["main"].view_name, "home.html")

    def test_setting_the_same_src_again_does_nothing(self):
        w = self.window()
        before = w.views["main"]
        before.element.set_attribute("src", "home.html")
        self.assertIs(w.views["main"], before)
        self.assertTrue(before.alive)

    def test_src_on_an_ordinary_element_is_not_special(self):
        w = Window(html='<img id="i" src="x.png"><iframe name="f"></iframe>', show=False)
        self.addCleanup(w.close)
        w["i"].set_attribute("src", "y.png")  # must not try to load a view
        self.assertEqual(w["i"].get_attribute("src"), "y.png")

    def test_src_relative_inside_a_subfolder_view(self):
        w = self.window("sub/holder.html")
        deep = w.views["deep"]
        self.assertEqual(deep.view_name, "sub/side.html")
        self.assertEqual(deep.element.get_attribute("src"), "side.html")
        deep.element.set_attribute("src", "../home.html")  # relative to sub/holder.html
        self.assertEqual(w.views["deep"].view_name, "home.html")
        self.assertEqual(w.views["deep"].element.get_attribute("src"), "../home.html")

    def test_reload_attaches_the_frames_again(self):
        w = self.window()
        old = w.views["main"]
        w.reload()
        self.assertFalse(old.alive)
        self.assertEqual(sorted(w.views), ["main", "side"])
        self.assertTrue(w.views["main"].alive)


class EventsTest(FramesTestCase):
    def test_navigated_event_for_a_frame(self):
        w = self.window()
        seen = []
        w.add_event_listener(EventType.NAVIGATED, seen.append)
        w.navigate("settings.html", {"user": "a"}, target="main")
        w.back("main")
        e1, e2 = seen
        self.assertIs(e1.type, EventType.NAVIGATED)
        self.assertEqual((e1.target, e1.view, e1.kind), ("main", "settings.html", "navigate"))
        self.assertEqual(e1.data, {"user": "a"})
        self.assertIsInstance(e1.frame, Frame)
        self.assertEqual(e1.frame.view_name, "settings.html")
        self.assertEqual((e2.target, e2.view, e2.kind), ("main", "home.html", "back"))

    def test_navigated_event_for_the_window(self):
        w = self.window()
        seen = []
        w.add_event_listener(EventType.NAVIGATED, seen.append)
        w.navigate("settings.html", {"user": "a"})
        self.assertEqual(len(seen), 1)
        self.assertIsNone(seen[0].target)
        self.assertIsNone(seen[0].frame)
        self.assertEqual(seen[0].view, "settings.html")

    def test_the_event_comes_after_setup(self):
        calls = []

        class Settings(Frame):
            def setup(self):
                calls.append("setup")

        w = self.window(controllers={"settings.html": Settings})
        w.add_event_listener(EventType.NAVIGATED, lambda e: calls.append("event"))
        w.navigate("settings.html", {"user": "a"}, target="main")
        self.assertEqual(calls, ["setup", "event"])


class ControllerTest(FramesTestCase):
    def test_controllers_by_view_and_by_name(self):
        class A(Frame):
            pass

        class B(Frame):
            pass

        w = self.window(controllers={"home.html": A, "side": B})
        self.assertIsInstance(w.views["main"], A)
        self.assertIsInstance(w.views["side"], B)

    def test_the_name_wins_over_the_view(self):
        class A(Frame):
            pass

        class B(Frame):
            pass

        w = self.window(controllers={"home.html": A, "main": B})
        self.assertIsInstance(w.views["main"], B)

    def test_class_attribute_controllers_on_a_window_subclass(self):
        class Home(Frame):
            pass

        class App(Window):
            controllers = {"home.html": Home}

        w = App(self.root, "main.html", show=False)
        self.addCleanup(w.close)
        self.assertIsInstance(w.views["main"], Home)

    def test_a_controller_must_be_a_frame_subclass(self):
        with self.assertRaises(TypeError):
            self.window(controllers={"home.html": dict})

    def test_setup_and_teardown(self):
        calls = []

        class Home(Frame):
            def setup(self):
                calls.append(("setup", self.view_name, self["hi"].inner_text))

            def teardown(self):
                calls.append(("teardown", self.view_name))

        w = self.window(controllers={"home.html": Home})
        self.assertEqual(calls, [("setup", "home.html", "Home")])
        w.navigate("settings.html", {"user": "a"}, target="main")
        self.assertEqual(calls[1:], [("teardown", "home.html")])
        w.navigate("home.html", target="main")
        self.assertEqual(len(calls), 3)
        w.navigate("settings.html", {"user": "a"})  # whole window: the frame goes away
        self.assertEqual(calls[-1], ("teardown", "home.html"))

    def test_teardown_removes_frame_listeners(self):
        class Home(Frame):
            def setup(self):
                self.add_event_listener(EventType.CLICK, self.on_click)

            def on_click(self, e):
                pass

        w = self.window(controllers={"home.html": Home})
        frame = w.views["main"]
        self.assertEqual(len(frame._listeners), 1)
        w.navigate("settings.html", {"user": "a"}, target="main")
        self.assertEqual(frame._listeners, [])

    def test_nested_teardown_is_inner_first(self):
        order = []

        class Mid(Frame):
            def teardown(self):
                order.append("mid")

        class Leaf(Frame):
            def teardown(self):
                order.append("leaf")

        w = self.window("outer.html", controllers={"middle.html": Mid, "leaf": Leaf})
        w.navigate("home.html", target="inner")
        self.assertEqual(order, ["leaf", "mid"])

    def test_old_controller_is_marked_dead(self):
        w = self.window()
        old = w.views["main"]
        w.navigate("settings.html", {"user": "a"}, target="main")
        self.assertFalse(old.alive)
        self.assertTrue(w.views["main"].alive)

    def test_frame_render(self):
        w = self.window()
        self.assertEqual(w.views["main"].render("settings.html", {"user": "Q"}).count("Settings for Q"), 1)


class HelpersTest(unittest.TestCase):
    def test_resolve_view(self):
        r = _frames.resolve_view
        self.assertEqual(r("main.html", "home.html"), "home.html")
        self.assertEqual(r("sub/a.html", "b.html"), "sub/b.html")
        self.assertEqual(r("sub/a.html", "../b.html"), "b.html")
        self.assertEqual(r("sub/a.html", "/x/y.html"), "x/y.html")
        self.assertEqual(r(None, "./x.html"), "x.html")
        self.assertEqual(r("a.html", "b.html#top"), "b.html")
        self.assertEqual(r("a.html", "b.html?x=1"), "b.html")
        for none in ("", "#top", "https://x.org/", "mailto:a@b.c", "//host/x", "file:///etc/passwd", None):
            self.assertIsNone(r("a.html", none), none)
        with self.assertRaises(ValueError):
            r("a.html", "../../x.html")

    def test_attribute_parsing(self):
        got = _frames._attrs(""" name="a b" src='x.html' hidden width=300 """)
        self.assertEqual(got, {"name": "a b", "src": "x.html", "hidden": "", "width": "300"})

    def test_attribute_values_are_escaped(self):
        html = _frames.expand(
            type("W", (), {"_views_dir": None})(), '<iframe name="a&quot;b" class="c"></iframe>', None
        )
        self.assertIn('data-htmldesk-frame="a&quot;b"', html)
        self.assertIn('class="htmldesk-frame c"', html)


if __name__ == "__main__":
    unittest.main()
