"""htmldesk.testing: headless windows, simulated input and time."""

import asyncio
import importlib.util
import inspect
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

import htmldesk
from htmldesk import Dialog, EventType, Sound, SystemSound, Window, on, testing
from htmldesk.testing import AppTestCase, headless

ROOT = Path(__file__).resolve().parent.parent

PAGE = """<!DOCTYPE html><html><head><style>
  body { margin: 0; }
  * { box-sizing: border-box; }
  button, input, textarea { position: absolute; }
  #b     { left: 20px; top: 20px; width: 100px; height: 40px; }
  #off   { left: 140px; top: 20px; width: 100px; height: 40px; }
  #text  { left: 20px; top: 80px; width: 200px; height: 30px; }
  #check { left: 20px; top: 130px; }
  #area  { left: 20px; top: 170px; width: 200px; height: 60px; }
  #hidden { display: none; }
  #under { left: 300px; top: 20px; width: 100px; height: 40px; }
  #over  { position: absolute; left: 300px; top: 20px; width: 100px; height: 40px; background: red; }
  #box   { position: absolute; left: 20px; top: 250px; width: 200px; height: 100px; overflow-y: scroll; }
  #box div { height: 40px; }
  #drop  { position: absolute; left: 300px; top: 250px; width: 100px; height: 100px; background: #ccc; }
  #form input { left: 440px; top: 20px; width: 150px; height: 30px; }
  #far   { left: 20px; top: 2000px; }
</style></head><body>
  <button id="b">press</button>
  <button id="off" disabled>off</button>
  <input id="text" type="text">
  <input id="check" type="checkbox">
  <textarea id="area"></textarea>
  <button id="hidden">hidden</button>
  <button id="under">under</button><div id="over"></div>
  <div id="box"><div>1</div><div>2</div><div>3</div><div>4</div><div>5</div><div>6</div></div>
  <div id="drop"></div>
  <form id="form"><input id="name" name="name" type="text"></form>
  <button id="far">far</button>
</body></html>"""

ELEMENT_EVENTS = [
    EventType.CLICK, EventType.DOUBLE_CLICK, EventType.CONTEXT_MENU, EventType.MOUSE_DOWN, EventType.MOUSE_UP,
    EventType.MOUSE_ENTER, EventType.MOUSE_LEAVE, EventType.MOUSE_MOVE, EventType.WHEEL, EventType.KEY_DOWN,
    EventType.KEY_UP, EventType.INPUT, EventType.CHANGE, EventType.SUBMIT, EventType.FOCUS, EventType.BLUR,
    EventType.DRAG_ENTER, EventType.DRAG_OVER, EventType.DRAG_LEAVE, EventType.DROP, EventType.SCROLL,
]


class PageCase(AppTestCase):
    def setUp(self):
        self.win = Window(html=PAGE)
        self.seen = []

    def listen(self, target, *types):
        self.win[target].add_event_listener(list(types) or ELEMENT_EVENTS, self.seen.append)

    def names(self):
        found = [e.type.name for e in self.seen]
        self.seen.clear()
        return found


class MouseTest(PageCase):
    def test_click(self):
        self.listen("b", EventType.MOUSE_DOWN, EventType.MOUSE_UP, EventType.CLICK)
        self.click("#b")
        event = self.seen[-1]
        self.assertEqual((event.client_x, event.client_y, event.button, event.is_trusted), (70, 40, 0, True))
        self.assertEqual(self.names(), ["MOUSE_DOWN", "MOUSE_UP", "CLICK"])

    def test_targets_are_elements_selectors_or_points(self):
        self.listen("b", EventType.CLICK)
        self.click(self.win["b"])
        self.click("#b")
        self.click((30, 30))
        self.assertEqual(self.names(), ["CLICK"] * 3)

    def test_two_clicks_are_not_a_double_click(self):
        self.listen("b", EventType.CLICK, EventType.DOUBLE_CLICK)
        self.click("#b")
        self.click("#b")
        self.assertEqual(self.names(), ["CLICK", "CLICK"])
        self.double_click("#b")
        self.assertEqual(self.names(), ["CLICK", "CLICK", "DOUBLE_CLICK"])

    def test_right_click(self):
        self.listen("b", EventType.CLICK, EventType.CONTEXT_MENU)
        self.right_click("#b")
        self.assertEqual(self.seen[0].button, 2)
        self.assertEqual(self.names(), ["CONTEXT_MENU"])

    def test_modifiers(self):
        self.listen("b", EventType.CLICK)
        self.click("#b", ctrl=True, shift=True)
        event = self.seen[0]
        self.assertEqual((event.ctrl_key, event.shift_key, event.alt_key, event.meta_key), (True, True, False, False))
        with self.assertRaises(TypeError):
            self.click("#b", control=True)

    def test_hover_enters_and_leaves(self):
        self.listen("b", EventType.MOUSE_ENTER, EventType.MOUSE_LEAVE)
        self.hover("#b")
        self.hover("#box")
        self.assertEqual(self.names(), ["MOUSE_ENTER", "MOUSE_LEAVE"])

    def test_down_and_up_and_drag(self):
        self.listen("b", EventType.MOUSE_DOWN, EventType.MOUSE_UP, EventType.CLICK)
        self.mouse_down("#b")
        self.assertEqual(self.names(), ["MOUSE_DOWN"])
        self.mouse_up()
        self.assertEqual(self.names(), ["MOUSE_UP", "CLICK"])
        self.win.add_event_listener(EventType.MOUSE_MOVE, self.seen.append)
        self.drag("#b", "#drop")
        self.assertGreaterEqual(len([e for e in self.seen if e.type is EventType.MOUSE_MOVE]), 5)
        self.assertEqual((self.seen[-1].client_x, self.seen[-1].client_y), (350, 300))

    def test_disabled_controls_get_nothing(self):
        self.listen("off")
        self.click("#off")
        self.assertNotIn("CLICK", self.names())

    def test_what_a_user_could_not_click_is_an_error(self):
        for selector, words in (("#hidden", "not visible"), ("#under", "covered"), ("#far", "outside")):
            with self.assertRaisesRegex(AssertionError, words):
                self.click(selector)
        with self.assertRaisesRegex(AssertionError, "no element"):
            self.click("#nope")

    def test_force_sends_the_input_to_what_is_really_there(self):
        self.listen("over", EventType.CLICK)
        self.click("#under", force=True)
        self.assertEqual(self.names(), ["CLICK"])


class KeyboardTest(PageCase):
    def test_typing_edits_like_a_user(self):
        self.listen("text", EventType.INPUT, EventType.FOCUS, EventType.CHANGE)
        self.click("#text")
        self.type("Hi 5")
        self.assertEqual(self.win["text"].value, "Hi 5")
        self.assertIs(self.focused_element == self.win["text"], True)
        self.assertEqual(self.seen[-1].value, "Hi 5")
        self.press("Backspace")
        self.assertEqual(self.win["text"].value, "Hi ")
        self.press("Tab")
        self.assertEqual(self.focused_element, self.win["check"])
        self.assertIn("CHANGE", self.names())

    def test_key_events(self):
        self.listen("text", EventType.KEY_DOWN, EventType.KEY_UP)
        self.focus("#text")
        self.press("a", ctrl=True)
        down, up = self.seen
        self.assertEqual((down.type, down.key, down.code, down.ctrl_key), (EventType.KEY_DOWN, "a", "KeyA", True))
        self.assertEqual(up.type, EventType.KEY_UP)
        self.seen.clear()
        self.key_down("Escape", repeat=True)
        self.assertEqual((self.seen[0].key, self.seen[0].repeat), ("Escape", True))

    def test_textarea_and_select_all(self):
        self.click("#area")
        self.type("one\ntwo")
        self.assertEqual(self.win["area"].value, "one\ntwo")
        self.press("a", ctrl=True)
        self.type("Z")
        self.assertEqual(self.win["area"].value, "Z")

    def test_enter_submits_the_form(self):
        self.listen("form", EventType.SUBMIT)
        self.click("#name")
        self.type("Ada")
        self.press("Enter")
        self.assertEqual(self.seen[0].form_data, {"name": "Ada"})

    def test_checkbox_toggles_on_click(self):
        self.listen("check", EventType.CHANGE)
        self.click("#check")
        self.assertTrue(self.win["check"].checked)
        self.click("#check")
        self.assertFalse(self.win["check"].checked)
        self.assertEqual(self.names(), ["CHANGE", "CHANGE"])

    def test_prevent_default_stops_the_default_action(self):
        self.win["text"].add_event_listener(EventType.KEY_DOWN, lambda e: e.prevent_default())
        self.click("#text")
        self.type("nothing")
        self.assertEqual(self.win["text"].value, "")


class WheelAndDropTest(PageCase):
    def test_wheel_delivers_the_delta_and_scrolls(self):
        self.listen("box", EventType.WHEEL, EventType.SCROLL)
        self.wheel("#box", dy=60)
        self.assertEqual(self.win["box"].scroll_top, 60)
        self.assertEqual((self.seen[0].delta_x, self.seen[0].delta_y), (0.0, 60.0))
        self.assertIn("SCROLL", self.names())
        self.wheel("#box", dy=-20, lines=False)
        self.assertEqual(self.win["box"].scroll_top, 40)

    def test_prevent_default_keeps_the_page_still(self):
        self.win["box"].add_event_listener(EventType.WHEEL, lambda e: e.prevent_default())
        self.wheel("#box", dy=60)
        self.assertEqual(self.win["box"].scroll_top, 0)

    def test_drop_text_and_files(self):
        self.listen("drop", EventType.DROP)
        self.drop_text("hello", "#drop")
        self.drop_files([ROOT / "README.md"], "#drop")
        text, files = self.seen
        self.assertEqual((text.text, text.data_types), ("hello", ["text/plain"]))
        self.assertEqual((files.files, files.data_types), ([ROOT / "README.md"], ["Files"]))


class SyntheticEventTest(PageCase):
    def test_dispatch_event_runs_listeners_with_the_given_fields(self):
        self.listen("b", EventType.WHEEL)
        self.win.add_event_listener(EventType.WHEEL, self.seen.append)
        self.assertTrue(self.win["b"].dispatch_event(EventType.WHEEL, delta_y=3.5, client_x=1, shift_key=True))
        first, bubbled = self.seen
        self.assertEqual((first.delta_y, first.client_x, first.shift_key, first.is_trusted), (3.5, 1.0, True, False))
        self.assertEqual(bubbled.target, self.win["b"])

    def test_no_default_action_and_prevent_default_is_reported(self):
        self.assertTrue(self.win["check"].dispatch_event(EventType.CLICK))
        self.assertFalse(self.win["check"].checked)
        self.win["check"].add_event_listener(EventType.CLICK, lambda e: e.prevent_default())
        self.assertFalse(self.win["check"].dispatch_event(EventType.CLICK))

    def test_fields_and_types_are_checked(self):
        with self.assertRaises(TypeError):
            self.win["b"].dispatch_event(EventType.CLICK, colour="red")
        with self.assertRaises(ValueError):
            self.win["b"].dispatch_event(EventType.THEME_CHANGED)
        with self.assertRaises(ValueError):
            self.win["b"].dispatch_event([EventType.CLICK, EventType.INPUT])


class DialogAndWindowTest(AppTestCase):
    def test_dialog_blocks_its_parent_and_can_be_answered(self):
        win = Window(html=PAGE)
        answers = []
        dialog = Dialog("Sure?", parent=win)
        dialog.show(callback=answers.append)
        self.assertIs(self.dialog(), dialog)
        with self.assertRaisesRegex(AssertionError, "blocked"):
            self.click(win["b"])
        clicks = []
        win["b"].add_event_listener(EventType.CLICK, clicks.append)
        self.click(win["b"], force=True)
        self.assertEqual(clicks, [])  # as on screen
        self.press("Escape")
        self.assertEqual((answers, self.dialogs), ([None], []))
        self.click(win["b"])
        self.assertEqual(len(clicks), 1)

    def test_answer_and_press_button(self):
        answers = []
        for act in (lambda d: d.answer(False), lambda d: d.press_button("Yes"), lambda d: d.answer(None)):
            dialog = Dialog("Sure?")
            dialog.show(callback=answers.append)
            act(dialog)
            self.settle()
            self.assertTrue(dialog.closed)
        self.assertEqual(answers, [False, True, None])
        dialog = Dialog("Sure?")
        with self.assertRaises(RuntimeError):
            dialog.answer(True)
        dialog.show()
        with self.assertRaises(ValueError):
            dialog.answer("maybe")
        with self.assertRaises(KeyError):
            dialog.press_button("Maybe")

    def test_no_dialog(self):
        Window(html=PAGE)
        with self.assertRaisesRegex(AssertionError, "no dialog"):
            self.dialog()

    def test_close_request_can_be_prevented(self):
        win = Window(html=PAGE)
        keep = lambda e: e.prevent_default()
        win.add_event_listener(EventType.CLOSE_REQUESTED, keep)
        self.assertFalse(self.request_close())
        self.assertFalse(win.closed)
        win.remove_event_listener(EventType.CLOSE_REQUESTED, keep)
        self.assertTrue(self.request_close())
        self.assertTrue(win.closed)

    def test_close_hide_show_and_quit(self):
        first, second = Window(html=PAGE), Window(html=PAGE)
        first.hide()
        self.settle()
        self.assertEqual(self.windows, [second])
        first.show()
        self.assertEqual(self.windows, [second, first])
        second.close()
        self.settle()
        self.assertTrue(second.closed)
        htmldesk.quit()
        self.settle()
        self.assertEqual(self.windows, [])

    def test_size_and_resize(self):
        win = Window(html=PAGE, width=300, height=200, min_size=(200, 100))
        self.assertEqual(win.viewport_size, (800, 600))
        self.assertIs(self.window, win)
        self.resize(win, 100, 400)
        self.assertEqual(win.viewport_size, (200, 400))

    def test_run_returns(self):
        with self.assertRaisesRegex(RuntimeError, "nothing to show"):
            htmldesk.run()
        win = Window(html=PAGE)
        htmldesk.run()
        later = []

        async def wait():
            await asyncio.sleep(3)
            later.append(1)

        htmldesk.create_task(wait())
        htmldesk.run(until=lambda: later)
        self.assertEqual(later, [1])
        self.assertFalse(win.closed)


class OwnSizeTest(AppTestCase):
    size = None

    def test_the_window_keeps_its_size(self):
        win = Window(html=PAGE, width=320, height=240)
        self.assertEqual(win.viewport_size, (320, 240))


class TimeTest(PageCase):
    def test_sleep_and_timers_follow_the_simulated_clock(self):
        done = []

        async def slow(event):
            await asyncio.sleep(10)
            done.append(True)

        self.win["b"].add_event_listener(EventType.CLICK, slow)
        started = time.time()
        self.click("#b")
        self.advance(9.9)
        self.assertEqual(done, [])
        self.advance(0.1)
        self.assertEqual(done, [True])
        self.assertLess(time.time() - started, 5)

    def test_animations(self):
        box = self.win["drop"]
        finished = []
        htmldesk.fade_out(box, duration=0.5, on_finish=lambda *_: finished.append(True))
        self.advance(0.25)
        middle = float(box.style.get("opacity"))
        self.assertTrue(0 < middle < 1, middle)
        self.advance(0.3)
        self.assertEqual((box.style.get("opacity"), finished), ("0", [True]))

    def test_wait_for_work_in_another_thread(self):
        done = []
        threading.Thread(target=lambda: (time.sleep(0.05), done.append(1))).start()
        self.wait_for(lambda: done)
        with self.assertRaisesRegex(AssertionError, "did not become true"):
            self.wait_for(lambda: False, timeout=0.1)


class RealTimeTest(AppTestCase):
    real_time = True

    def setUp(self):
        self.win = Window(html=PAGE)

    def test_advance_waits_and_timers_fire(self):
        done = []

        async def slow(event):
            await asyncio.sleep(0.2)
            done.append(True)

        self.win["b"].add_event_listener(EventType.CLICK, slow)
        started = time.monotonic()
        self.click("#b")
        self.assertEqual(done, [])
        self.advance(0.3)
        self.assertEqual(done, [True])
        self.assertGreaterEqual(time.monotonic() - started, 0.29)

    def test_time_passes_on_its_own(self):
        done = []
        htmldesk.fade_out(self.win["drop"], duration=0.1, on_finish=lambda *_: done.append(True))
        time.sleep(0.2)
        self.settle()
        self.assertEqual((self.win["drop"].style.get("opacity"), done), ("0", [True]))

    def test_wait_for_and_input(self):
        done = []
        threading.Thread(target=lambda: (time.sleep(0.1), done.append(1))).start()
        self.wait_for(lambda: done)
        with self.assertRaisesRegex(AssertionError, "did not become true"):
            self.wait_for(lambda: False, timeout=0.1)
        clicks = []
        self.win["b"].add_event_listener([EventType.CLICK, EventType.DOUBLE_CLICK], clicks.append)
        self.click("#b")
        self.click("#b")
        self.assertEqual(len(clicks), 2)  # still not a double click
        with self.assertRaises(ValueError):
            self.advance(-1)

    async def test_async_test(self):
        started = time.monotonic()
        await asyncio.sleep(0.15)
        await self.advance(0.1)
        await self.wait_for(lambda: True)
        self.assertGreaterEqual(time.monotonic() - started, 0.24)


class RealTimeLimitTest(unittest.TestCase):
    def test_an_async_test_that_hangs_fails(self):
        class Hangs(AppTestCase):
            real_time = True
            async_timeout = 0.2

            async def test_it(self):
                await asyncio.sleep(30)

        result = unittest.TestResult()
        Hangs("test_it").run(result)
        self.assertIn("did not finish", result.failures[0][1])

    def test_headless_takes_the_option(self):
        with headless(real_time=True) as t:
            started = time.monotonic()
            t.advance(0.1)
            self.assertGreaterEqual(time.monotonic() - started, 0.09)


class DocumentationTest(unittest.TestCase):
    """Everything public in htmldesk.testing is in docs/testing.md."""

    def test_every_name_and_option_is_documented(self):
        text = (ROOT / "docs" / "testing.md").read_text(encoding="utf-8")
        names = set(testing.__all__) | {"async_timeout", "htmldesk_app"}
        for cls in (testing.Driver, AppTestCase):
            names |= {n for n in vars(cls) if not n.startswith("_")}
        names |= set(inspect.signature(headless).parameters)
        with headless() as t:
            names |= {n for n in vars(t) if not n.startswith("_")}
        self.assertEqual(sorted(n for n in names if not re.search(rf"\b{n}\b", text)), [])


class AsyncTest(AppTestCase):
    async def test_awaiting_a_dialog(self):
        Window(html=PAGE)
        dialog = Dialog("Sure?")
        answer = dialog.show()
        self.dialog().press_button("No")
        self.assertIs(await answer, False)
        await self.settle()
        self.assertEqual(self.dialogs, [])

    async def test_input_and_time_inside_a_coroutine(self):
        win = Window(html=PAGE)
        done = []

        async def slow(event):
            await asyncio.sleep(1)
            done.append(True)

        win["b"].add_event_listener(EventType.CLICK, slow)
        self.click("#b")
        await self.settle()
        self.assertEqual(done, [])
        await self.advance(1)
        self.assertEqual(done, [True])
        self.click("#b")
        await self.wait_for(lambda: len(done) == 2)
        await asyncio.sleep(30)  # time passes by itself while a test only waits


class RecordingTest(AppTestCase):
    def test_sounds_are_recorded(self):
        Window(html=PAGE)
        Sound(ROOT / "examples" / "dev" / "phase3" / "sounds" / "click.wav", anywhere=True).play()
        htmldesk.play_system_sound(SystemSound.WARNING)
        Dialog("Sure?").show()
        self.assertEqual(len(self.sounds_played), 3)
        self.assertTrue(self.sounds_played[0].endswith("click.wav"))

    def test_external_links_are_recorded_not_opened(self):
        win = Window(html='<div allow_external_links><a id="l" href="https://example.com/x">x</a></div>')
        self.click("#l")
        self.assertEqual(self.opened_urls, [])
        self.click(self.dialog()["btn-0"])
        self.assertEqual(self.opened_urls, ["https://example.com/x"])
        self.assertFalse(win.closed)

    def test_outside_images_are_not_loaded(self):
        win = Window(html='<md allow_external_links>![p](https://example.com/a.png)</md>')
        self.click("button.htmldesk-ext-load")
        self.wait_for(lambda: "Could not load" in win.query_selector(".htmldesk-ext-text").inner_text)


class ScreenshotTest(PageCase):
    def test_screenshot_and_compare(self):
        data = self.screenshot()
        self.assertTrue(data.startswith(b"\x89PNG"))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "page.png"
            os.environ.pop("HTMLDESK_UPDATE_SNAPSHOTS", None)
            with self.assertRaisesRegex(AssertionError, "no snapshot"):
                self.assert_screenshot(None, path)
            os.environ["HTMLDESK_UPDATE_SNAPSHOTS"] = "1"
            try:
                self.assert_screenshot(None, path)
            finally:
                del os.environ["HTMLDESK_UPDATE_SNAPSHOTS"]
            self.assert_screenshot(None, path)
            self.win["over"].set_attribute("style", "background: blue")
            with self.assertRaisesRegex(AssertionError, "pixels differ"):
                self.assert_screenshot(None, path)
            self.assertTrue(path.with_suffix(".diff.png").is_file())
            self.assertTrue(path.with_suffix(".actual.png").is_file())
            self.resize(self.win, 400, 300)
            with self.assertRaisesRegex(AssertionError, "size differs"):
                self.assert_screenshot(None, path)

    def test_the_same_page_gives_the_same_picture(self):
        first = self.screenshot()
        self.assertEqual(self.screenshot(Window(html=PAGE)), first)


class ErrorAndIsolationTest(unittest.TestCase):
    def test_errors_of_handlers_fail_the_block(self):
        def boom(event):
            raise KeyError("boom")

        async def boom_later(event):
            raise ValueError("later")

        for handler, name in ((boom, "KeyError"), (boom_later, "ValueError")):
            with self.assertRaisesRegex(AssertionError, name):
                with headless() as t:
                    win = Window(html=PAGE)
                    win["b"].add_event_listener(EventType.CLICK, handler)
                    t.click("#b")
                    self.assertEqual(len(t.errors), 1)

    def test_a_failing_handler_fails_an_app_test(self):
        class Broken(AppTestCase):
            def test_it(self):
                win = Window(html=PAGE)
                win["b"].add_event_listener(EventType.CLICK, lambda e: 1 / 0)
                self.click("#b")

        result = unittest.TestResult()
        Broken("test_it").run(result)
        self.assertEqual(len(result.errors) + len(result.failures), 1)
        self.assertIn("ZeroDivisionError", (result.errors + result.failures)[0][1])

    def test_allow_errors(self):
        with headless(allow_errors=True) as t:
            win = Window(html=PAGE)
            win["b"].add_event_listener(EventType.CLICK, lambda e: 1 / 0)
            t.click("#b")
            self.assertIsInstance(t.errors[0], ZeroDivisionError)

    def test_dev_mode_turns_warnings_into_failures(self):
        with self.assertRaisesRegex(AssertionError, "dev warning"):
            with headless(dev=True):
                Window(html="<script>1</script><p>x</p>")
        self.assertFalse(htmldesk.is_dev())

    def test_settings_theme_and_globals_are_fresh_each_time(self):
        before = (htmldesk.get_theme(), dict(htmldesk.globals), sys.excepthook, os.environ.get("XDG_CONFIG_HOME"))
        for _ in range(2):
            with headless(theme="dark") as t:
                self.assertEqual((htmldesk.get_theme(), htmldesk.effective_theme()), ("system", "dark"))
                win = Window(html=PAGE)
                changed = []
                win.add_event_listener(EventType.THEME_CHANGED, changed.append)
                t.set_theme("light")
                self.assertEqual(win.query_selector("html").get_attribute("data-theme"), "light")
                self.assertEqual(len(changed), 1)
                htmldesk.globals["x"] = 1
        after = (htmldesk.get_theme(), dict(htmldesk.globals), sys.excepthook, os.environ.get("XDG_CONFIG_HOME"))
        self.assertEqual(after, before)
        self.assertTrue(win.closed)

    def test_only_one_session(self):
        with headless():
            with self.assertRaises(RuntimeError):
                testing.Driver()._start()

    def test_a_window_made_before_is_not_headless(self):
        outside = Window(html=PAGE, show=False)
        try:
            with headless() as t:
                with self.assertRaisesRegex(AssertionError, "not in an open window"):
                    t.click(outside["b"])
        finally:
            outside.close()


class SubclassHandlersTest(AppTestCase):
    def test_on_decorator(self):
        class App(Window):
            clicks = 0

            @on(EventType.CLICK, "b")
            def pressed(self, event):
                self.clicks += 1

        win = App(html=PAGE)
        self.click("#b")
        self.assertEqual(win.clicks, 1)


class ProcessTest(unittest.TestCase):
    def run_python(self, *args, **env):
        path = os.pathsep.join(p for p in (str(Path(htmldesk.__file__).parent.parent), os.environ.get("PYTHONPATH")) if p)
        clean = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
        return subprocess.run([sys.executable, *args], capture_output=True, text=True, timeout=120,
                              env={**clean, "PYTHONPATH": path, **env})

    def test_an_unchanged_app_runs_with_the_environment_switch(self):
        done = self.run_python(str(ROOT / "examples" / "testing" / "app.py"), HTMLDESK_HEADLESS="1")
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_the_example_of_the_docs_passes(self):
        done = self.run_python("-m", "unittest", "discover", "-s", str(ROOT / "examples" / "testing"))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("Ran 3 tests", done.stderr)

    @unittest.skipUnless(importlib.util.find_spec("pytest"), "pytest is not installed")
    def test_pytest_fixture(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "conftest.py").write_text('pytest_plugins = ["htmldesk.pytest_plugin"]\n')
            Path(folder, "test_it.py").write_text(
                "from htmldesk import Window\n\n"
                "def test_it(htmldesk_app):\n"
                "    Window(html='<input id=a type=text>')\n"
                "    htmldesk_app.click('#a')\n"
                "    htmldesk_app.type('x')\n"
                "    assert htmldesk_app.window['a'].value == 'x'\n"
            )
            done = self.run_python("-m", "pytest", "-q", "-p", "no:cacheprovider", folder)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
