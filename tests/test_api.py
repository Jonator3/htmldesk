"""Headless tests for the parts of the API that do not need a window on screen.

    python -m unittest discover -s tests -v

Tests that need a real window (clicks, keys, dialogs on screen) are in tests/gui/.
"""

import asyncio
import contextlib
import io
import tempfile
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

from htmldesk import Dialog, EventType, Window, _theme

PAGE = """<!DOCTYPE html>
<html data-theme="light"><body>
  <div id="box" class="a b"><span id="inner">hi</span><span class="item">1</span><span class="item">2</span></div>
  <button id="btn">Go</button>
</body></html>"""


class ApiTest(unittest.TestCase):
    def setUp(self):
        desktop = unittest.mock.patch.object(_theme, "_system", "light")  # not the developer's theme
        desktop.start()
        self.addCleanup(desktop.stop)
        self.window = Window(html=PAGE, show=False)
        self.view = self.window.view

    # --- lookup ---------------------------------------------------------------------------
    def test_lookup_like_a_dict(self):
        self.assertEqual(self.view["btn"].tag_name, "BUTTON")
        self.assertEqual(self.view["btn"].id, "btn")
        self.assertIn("btn", self.view)
        self.assertNotIn("nope", self.view)
        self.assertIsNone(self.view.get("nope"))
        with self.assertRaises(KeyError):
            self.view["nope"]

    def test_query_selector(self):
        self.assertEqual(self.view.query_selector("#box").id, "box")
        self.assertIsNone(self.view.query_selector("#missing"))
        self.assertEqual(len(self.view.query_selector_all(".item")), 2)
        with self.assertRaises(ValueError):
            self.view.query_selector("###")

    # --- content --------------------------------------------------------------------------
    def test_inner_text(self):
        self.assertEqual(self.view["inner"].inner_text, "hi")
        self.view["inner"].inner_text = "changed <b>not html</b>"
        self.assertEqual(self.view["inner"].inner_text, "changed <b>not html</b>")
        self.view["inner"].inner_text = ""
        self.assertEqual(self.view["inner"].inner_text, "")

    def test_inner_html(self):
        self.view["box"].inner_html = "<p id='p1'>one</p><p>two</p>"
        self.assertIn("p1", self.view)
        self.assertEqual(self.view["box"].inner_text, "onetwo")
        self.assertIn("<p", self.view["box"].inner_html)
        self.assertIn("<div", self.view["box"].outer_html)

    def test_many_elements(self):
        self.view["box"].inner_html = "".join(f"<i>{n}</i>" for n in range(5000))
        self.assertEqual(len(self.view.query_selector_all("i")), 5000)

    # --- attributes -----------------------------------------------------------------------
    def test_attributes(self):
        btn = self.view["btn"]
        self.assertIsNone(btn.get_attribute("title"))
        self.assertFalse(btn.has_attribute("title"))
        btn.set_attribute("title", "hello")
        self.assertEqual(btn.get_attribute("title"), "hello")
        self.assertTrue(btn.has_attribute("title"))
        btn.remove_attribute("title")
        self.assertIsNone(btn.get_attribute("title"))

    def test_class_name_and_root_attribute(self):
        self.assertEqual(self.view["box"].class_name, "a b")
        self.view["box"].class_name = "c"
        self.assertEqual(self.view["box"].class_name, "c")
        root = self.view.query_selector("html")
        self.assertEqual(root.get_attribute("data-theme"), "light")
        root.set_attribute("data-theme", "dark")
        self.assertEqual(root.get_attribute("data-theme"), "dark")

    def test_removed_element_handle_raises(self):
        inner = self.view["inner"]
        self.view["box"].inner_html = ""
        with self.assertRaises(RuntimeError):
            inner.inner_text = "x"
        with self.assertRaises(RuntimeError):
            inner.inner_text

    # --- listeners ------------------------------------------------------------------------
    def test_add_and_remove_listeners(self):
        def handler(e):
            pass

        btn = self.view["btn"]
        btn.add_event_listener(EventType.CLICK, handler)
        btn.add_event_listener(EventType.CLICK, handler)  # same handler twice: no-op
        btn.add_event_listener([EventType.MOUSE_ENTER, EventType.MOUSE_LEAVE, EventType.CLICK], handler)
        btn.add_event_listener((EventType.KEY_DOWN, EventType.KEY_UP), handler, once=True)
        btn.add_event_listener({EventType.INPUT, EventType.CHANGE}, handler)
        btn.remove_event_listener([EventType.CLICK, EventType.MOUSE_ENTER], handler)
        btn.remove_event_listener(EventType.CLICK, handler)  # already removed: fine
        self.view.add_event_listener(EventType.KEY_DOWN, handler)
        self.view.remove_event_listener(EventType.KEY_DOWN, handler)

    def test_every_event_type_is_accepted(self):
        for event_type in EventType:
            self.view["btn"].add_event_listener(event_type, print)

    def test_listener_type_checks(self):
        btn = self.view["btn"]
        with self.assertRaises(TypeError):
            btn.add_event_listener("click", print)  # plain strings are rejected
        with self.assertRaises(TypeError):
            btn.add_event_listener(["click"], print)
        with self.assertRaises(TypeError):
            btn.add_event_listener(EventType.CLICK, "not callable")
        with self.assertRaises(TypeError):
            btn.add_event_listener(42, print)


class WindowTest(unittest.TestCase):
    def test_window_forwards_lookups(self):
        window = Window(html=PAGE, show=False)
        self.assertEqual(window["btn"].id, "btn")
        self.assertIn("btn", window)
        self.assertIsNone(window.get("nope"))
        self.assertEqual(len(window.query_selector_all(".item")), 2)
        window["btn"].inner_text = "x"
        self.assertEqual(window.view["btn"].inner_text, "x")

    def test_constructor_arguments(self):
        with self.assertRaises(ValueError):
            Window(show=False)  # nothing to show
        with self.assertRaises(ValueError):
            Window("views", "a.html", html="<p>x</p>", show=False)  # both

    def test_open_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "views"
            root.mkdir()
            (root / "ok.html").write_text(PAGE)
            (root / "index.html").write_text("<p id='home'>home</p>")
            (Path(tmp) / "secret.html").write_text(PAGE)
            self.assertIn("btn", Window(root, "ok.html", show=False))
            self.assertIn("home", Window(root, show=False))  # defaults to index.html
            with self.assertRaises(FileNotFoundError):
                Window(root, "missing.html", show=False)
            with self.assertRaises(ValueError):  # outside the views folder
                Window(root, "../secret.html", show=False)
        with self.assertRaises(FileNotFoundError):
            Window("/no/such/folder", "x.html", show=False)

    def test_lifecycle(self):
        closed = []

        class Mine(Window):
            def _on_closed(self):
                closed.append(self.title)

        window = Mine(html="<p>x</p>", title="t", show=False)
        self.assertFalse(window.is_open)
        window.close()  # not open: nothing happens
        self.assertEqual(closed, [])
        window.show()
        window.show()  # twice is fine
        self.assertTrue(window.is_open)
        window.close()  # still queued (htmldesk.run() is not running): just removed
        window.close()
        self.assertFalse(window.is_open)
        self.assertEqual(closed, ["t"])  # told exactly once
        with self.assertRaises(RuntimeError):
            window.show()  # closed windows cannot be reopened

    def test_title_setter(self):
        window = Window(html="<p>x</p>", title="first", show=False)
        self.assertEqual(window.title, "first")
        window.title = "second"
        self.assertEqual(window.title, "second")
        with self.assertRaises(TypeError):
            window.title = 5
        window.show()
        window.title = "while queued to open"
        self.assertEqual(window.title, "while queued to open")
        window.close()
        window.title = "after closing"  # harmless
        self.assertEqual(window.title, "after closing")

    def test_hide_and_show(self):
        closed = []

        class Mine(Window):
            def _on_closed(self):
                closed.append(1)

        window = Mine(html="<p id='p'>x</p>", show=False)
        window.hide()  # never shown: nothing happens
        self.assertFalse(window.is_open)
        window.show()
        self.assertTrue(window.is_open)
        window.hide()
        self.assertFalse(window.is_open)
        window["p"].inner_text = "still editable while hidden"
        window.hide()  # twice is fine
        window.show()
        self.assertTrue(window.is_open)
        self.assertEqual(window["p"].inner_text, "still editable while hidden")
        window.hide()
        self.assertEqual(closed, [])  # hiding is not closing
        window.close()  # a hidden window can be closed for good
        self.assertEqual(closed, [1])
        with self.assertRaises(RuntimeError):
            window.show()

    def test_run_errors(self):
        import htmldesk

        with self.assertRaises(ValueError):
            htmldesk.run(renderer="gpu")
        with self.assertRaises(RuntimeError):
            htmldesk.run()  # no window created

    def test_close_requested_listener_is_accepted(self):
        window = Window(html="<p>x</p>", show=False)
        window.add_event_listener(EventType.CLOSE_REQUESTED, lambda e: e.prevent_default())
        window.add_event_listener([EventType.CLOSE_REQUESTED, EventType.KEY_DOWN], print)


class OnDecoratorTest(unittest.TestCase):
    def test_argument_rules(self):
        from htmldesk import on

        with self.assertRaises(TypeError):
            on(EventType.CLICK)  # neither id nor selector
        with self.assertRaises(TypeError):
            on(EventType.CLICK, "a", selector=".b")  # both
        with self.assertRaises(TypeError):
            on(EventType.CLICK, "a")("not callable")

    def test_methods_are_bound_to_the_window(self):
        from htmldesk import on

        class Mine(Window):
            @on(EventType.CLICK, "btn")
            def clicked(self, e):
                pass

            @on([EventType.MOUSE_ENTER, EventType.MOUSE_LEAVE], selector=".item")
            def hover(self, e):
                pass

        Mine(html=PAGE, show=False)  # registers without errors

    def test_missing_id_is_reported_early(self):
        from htmldesk import on

        class Broken(Window):
            @on(EventType.CLICK, "does-not-exist")
            def clicked(self, e):
                pass

        with self.assertRaises(KeyError):
            Broken(html=PAGE, show=False)

    def test_bind_other_objects(self):
        from htmldesk import bind, on

        class Controller:
            @on(EventType.CLICK, "btn")
            def clicked(self, e):
                pass

        window = Window(html=PAGE, show=False)
        controller = bind(Controller(), window)
        self.assertIsInstance(controller, Controller)


class ElementExtrasTest(unittest.TestCase):
    def test_matches_and_closest(self):
        window = Window(html=PAGE, show=False)
        inner = window["inner"]
        self.assertTrue(inner.matches("span"))
        self.assertTrue(inner.matches("#box > #inner"))
        self.assertFalse(inner.matches(".item"))
        self.assertEqual(inner.closest("div").id, "box")
        self.assertEqual(inner.closest("span").id, "inner")  # itself counts
        self.assertIsNone(inner.closest(".nothing"))
        with self.assertRaises(ValueError):
            inner.matches("###")

    def test_value_and_checked(self):
        window = Window(
            html='<input id="a" value="7"><input id="b" type="checkbox" checked>'
            '<input id="c" type="checkbox"><p id="d">x</p>',
            show=False,
        )
        self.assertEqual(window["a"].value, "7")
        self.assertIsNone(window["d"].value)
        self.assertTrue(window["b"].checked)
        self.assertFalse(window["c"].checked)
        self.assertIsNone(window["d"].checked)


class AsyncTest(unittest.TestCase):
    def pump_until(self, done, limit=2.0):
        from htmldesk import _aio

        end = time.time() + limit
        while not done() and time.time() < end:
            _aio.pump()
            time.sleep(0.002)
        self.assertTrue(done(), "the coroutine did not finish")

    def test_coroutines_run_on_the_pumped_loop(self):
        import htmldesk

        seen = []

        async def work():
            seen.append("start")
            await asyncio.sleep(0.01)
            seen.append("end")
            return 42

        task = htmldesk.create_task(work())
        self.pump_until(task.done)
        self.assertEqual(seen, ["start", "end"])
        self.assertEqual(task.result(), 42)

    def test_errors_are_printed_and_do_not_stop_the_loop(self):
        import htmldesk

        async def bad():
            raise ValueError("boom")

        async def good():
            return "fine"

        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            bad_task = htmldesk.create_task(bad())
            good_task = htmldesk.create_task(good())
            self.pump_until(lambda: bad_task.done() and good_task.done())
            self.pump_until(lambda: "ValueError" in stderr.getvalue())  # the report comes a tick later
        self.assertIn("ValueError: boom", stderr.getvalue())
        self.assertEqual(good_task.result(), "fine")

    def test_call_soon_threadsafe(self):
        import htmldesk

        seen = []
        thread = threading.Thread(target=lambda: htmldesk.call_soon_threadsafe(seen.append, 1))
        thread.start()
        thread.join()
        self.pump_until(lambda: seen == [1])


class DialogTest(unittest.TestCase):
    def test_default_buttons(self):
        dialog = Dialog("Sure?")
        self.assertEqual(dialog["btn-0"].inner_text, "Yes")
        self.assertEqual(dialog["btn-1"].inner_text, "No")
        self.assertNotIn("btn-2", dialog)
        self.assertEqual(dialog["text"].inner_text, "Sure?")
        self.assertEqual(dialog["btn-0"].class_name, "default")

    def test_text_and_labels_are_escaped(self):
        dialog = Dialog("<b>bold</b> & more", buttons={"<i>x</i>": 1})
        self.assertEqual(dialog["text"].inner_text, "<b>bold</b> & more")
        self.assertEqual(dialog["btn-0"].inner_text, "<i>x</i>")

    def test_default_button_by_index_and_key(self):
        buttons = {"Save": "s", "Discard": "d", "Cancel": None}
        self.assertEqual(Dialog("?", buttons, default=2)["btn-2"].class_name, "default")
        self.assertEqual(Dialog("?", buttons, default="Discard")["btn-1"].class_name, "default")
        self.assertEqual(Dialog("?", buttons)["btn-0"].class_name, "default")  # first by default
        with self.assertRaises(IndexError):
            Dialog("?", buttons, default=3)
        with self.assertRaises(KeyError):
            Dialog("?", buttons, default="Nope")
        with self.assertRaises(TypeError):
            Dialog("?", buttons, default=1.5)
        with self.assertRaises(TypeError):
            Dialog("?", buttons, default=True)

    def test_height_is_measured_from_the_layout(self):
        one = Dialog("Sure?").view.content_height(420.0)
        five = Dialog("a\nb\nc\nd\ne").view.content_height(420.0)
        self.assertGreater(five, one + 4 * 15)  # four more text lines
        long = Dialog("word " * 120).view.content_height(420.0)
        self.assertGreater(long, five)  # wrapping adds lines
        narrow = Dialog("word " * 20, width=200).view.content_height(200.0)
        wide = Dialog("word " * 20, width=600).view.content_height(600.0)
        self.assertGreater(narrow, wide)
        buttons = {f"Button number {i}": i for i in range(8)}
        many = Dialog("?", buttons).view.content_height(420.0)
        self.assertGreater(many, Dialog("?").view.content_height(420.0) + 30)  # extra rows
        # measuring leaves the document usable and gives the same answer again
        dialog = Dialog("Sure?")
        self.assertEqual(dialog.view.content_height(420.0), dialog.view.content_height(420.0))
        self.assertEqual(dialog["text"].inner_text, "Sure?")

    def test_width_is_measured_from_the_content(self):
        def width_of(text, buttons=None):
            dialog = Dialog(text, buttons)
            return dialog._measured_size[0]

        short = width_of("Hi")
        longer = width_of("a longer question, is that really what you want to do?")
        self.assertEqual(short, 260)  # the minimum
        self.assertGreater(longer, short)
        self.assertEqual(width_of("word " * 200), 560)  # the maximum; the text wraps
        many = width_of("?", {f"Button number {i}": i for i in range(8)})
        self.assertEqual(many, 560)
        self.assertEqual(Dialog("Hi", width=333)._measured_size[0], 333)  # explicit wins

    def test_explicit_height_is_not_measured(self):
        dialog = Dialog("Sure?", height=300)
        self.assertEqual(dialog.view.content_height(420.0) < 300, True)

    def test_argument_errors(self):
        with self.assertRaises(TypeError):
            Dialog(5)
        with self.assertRaises(TypeError):
            Dialog("?", buttons=["Yes", "No"])
        with self.assertRaises(ValueError):
            Dialog("?", buttons={})
        with self.assertRaises(TypeError):
            Dialog("?", buttons={1: "x"})
        with self.assertRaises(TypeError):
            Dialog("?", parent="window")
        with self.assertRaises(TypeError):
            Dialog("?").show(callback="no")

    def test_callback_gets_the_pressed_value(self):
        for index, expected in ((0, "save"), (1, "discard"), (2, None)):
            dialog = Dialog("?", {"Save": "save", "Discard": "discard", "Cancel": None})
            answers = []
            self.assertIsNone(dialog.show(callback=answers.append))
            self.assertTrue(dialog.is_open)
            dialog._pressed(dialog._values[index], None)
            self.assertEqual(answers, [expected])
            self.assertFalse(dialog.is_open)

    def test_escape_enter_and_closing(self):
        class Key:
            def __init__(self, key):
                self.key = key

        escape, enter, closed = [], [], []
        dialog = Dialog("?")
        dialog.show(callback=escape.append)
        dialog._on_key(Key("Escape"))
        self.assertEqual(escape, [None])

        dialog = Dialog("?", default=1)  # No
        dialog.show(callback=enter.append)
        dialog._on_key(Key("a"))  # other keys do nothing
        self.assertTrue(dialog.is_open)
        dialog._on_key(Key("Enter"))
        self.assertEqual(enter, [False])

        dialog = Dialog("?")
        dialog.show(callback=closed.append)
        dialog.close()  # the window's close button
        self.assertEqual(closed, [None])

    def test_answered_once(self):
        answers = []
        dialog = Dialog("?")
        dialog.show(callback=answers.append)
        dialog._pressed(True, None)
        dialog._pressed(False, None)
        dialog.close()
        self.assertEqual(answers, [True])

    def test_await_show(self):
        from htmldesk import _aio

        async def ask(value):
            dialog = Dialog("?")
            future = dialog.show()
            dialog._pressed(value, None)  # what a click on the button does
            return await future

        yes = _aio.spawn(ask(True))
        deadline = time.time() + 2
        while not yes.done() and time.time() < deadline:
            _aio.pump()
        self.assertIs(yes.result(), True)

    def test_modal_parent_is_accepted(self):
        parent = Window(html="<p>x</p>", show=False)
        dialog = Dialog("?", parent=parent)
        dialog.show(callback=print)
        dialog.close()


if __name__ == "__main__":
    unittest.main()
