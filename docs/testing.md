# Testing your app

`htmldesk.testing` runs an app **without a display** and drives it with simulated input. A headless window
is the real page, layout and event handling; only the OS window is missing. So a test runs on a server or
in CI without `xvfb`.

```python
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
        self.assertEqual(win["status"].inner_text, "1 items")

    def test_the_cleared_note_goes_away(self):
        win = Todo()
        self.add("Buy milk")
        self.click("#clear")                    # opens a dialog
        self.click(self.dialog()["btn-0"])      # "Yes"
        self.assertEqual(win["status"].inner_text, "0 items (cleared)")
        self.advance(2)                         # simulated: the test does not wait
        self.assertEqual(win["status"].inner_text, "0 items")


if __name__ == "__main__":
    unittest.main()
```

The app and the full test file are in [`examples/testing`](../examples/testing).

## Three ways to start

| Way | Use it for |
|---|---|
| `class MyTest(AppTestCase)` | `unittest` tests; the input methods are methods of the test |
| `with headless() as t:` | scripts and other test tools; `t` is a `Driver` with the same methods |
| `HTMLDESK_HEADLESS=1 python app.py` | a smoke test of an unchanged app: windows are built, `run()` returns when idle |

For pytest, add `pytest_plugins = ["htmldesk.pytest_plugin"]` to a `conftest.py` and take the fixture:

```python
def test_save(htmldesk_app):
    win = MainWindow()
    htmldesk_app.click("#save")
```

Create windows **inside** the test or the `with` block. A window shown before cannot be driven.
You do not call `htmldesk.run()` in a test: every input method returns after the handlers ran.
In headless mode `htmldesk.run()` does not block: it returns when nothing is left to do right now, and
`htmldesk.run(until=condition)` returns when `condition()` is true (it fails after 5 seconds). It raises
`RuntimeError` when there is no window and no [tray](tray.md). `until=` is only allowed in headless mode.

## What headless mode is

Every `Window` and `Dialog` gets the real document, stylesheets, templates, layout and event handling,
and all your Python code runs unchanged. What differs:

| | On screen | Headless |
|---|---|---|
| OS window | yes | none; `run()` does not block |
| Fonts | bundled and system | bundled only |
| Scale factor | from the desktop | 1 |
| Drawing | continuously | only for a screenshot, with the CPU renderer |
| Sound | played | recorded in a test session |
| Links to the outside | open the browser | recorded in a test session |
| Outside images | loaded after the user agrees | never loaded |
| Settings | the user's file | a temporary folder in a test session |

"Test session" means `AppTestCase`, `headless()` or the pytest fixture.

### `HTMLDESK_HEADLESS=1`

This switches a whole process to headless mode without a test session, to check in CI that an app starts:

```bash
HTMLDESK_HEADLESS=1 python app.py
```

Nobody sends input. Time is the real time, windows keep their own size, and `run()` returns as soon as
nothing is ready to run; it does not wait for timers or `asyncio.sleep`. Outside addresses are neither
opened nor loaded, and sound goes to the silent device unless you set `HTMLDESK_AUDIO` yourself.
**Settings are not isolated:** the app reads and writes the user's real settings file. Exceptions in
handlers are printed as usual and do not change the exit code; use a test session to fail on them.

## Input

A **target** is an element, a CSS selector (looked up in the current window) or a point `(x, y)`.
The current window (`self.window`) is the one that got the last input, or the newest one.
For an element in a frame, pass the element: `self.click(win.views["content"]["save"])`.

| Method | Does |
|---|---|
| `click`, `double_click`, `right_click` | mouse buttons on the target; `ctrl=`, `shift=`, `alt=`, `meta=` |
| `hover` / `mouse_move`, `mouse_down`, `mouse_up` | single mouse steps |
| `drag(source, to)` | press, move, release (mouse events) |
| `wheel(target, dx=0, dy=0, lines=True)` | scroll by pixels; a wheel notch is 20; `lines=False` acts like a trackpad |
| `type(text)` | key by key into the focused element (`\n` is Enter, `\t` is Tab) |
| `press(key)` | one key: a character or a DOM name such as `"Escape"`; with `ctrl=True` and so on |
| `key_down`, `key_up` | half a key press |
| `focus(target)` | focus without a click |
| `drop_files(paths, onto)`, `drop_text(text, onto)` | a drop from outside |
| `request_close(window)` | the close button; returns whether it closed |
| `resize(window, width, height)`, `set_theme(name)` | window size, app theme |

Input goes through the same path as real input: focus moves, checkboxes toggle, forms submit, `prevent_default()`
works, and `event.is_trusted` is `True`. Clicking something a user could not click is an error: the element
has no size, is outside the window, is covered, or its window is blocked by a dialog. `force=True` sends the
input to that point anyway, to whatever is really there.

To run listeners without any of that, use [`element.dispatch_event()`](events.md#synthetic-events).

## The system tray

No panel is needed (and none is used): the test plays its part.

| Method | Does |
|---|---|
| `trays`, `tray()` | the shown trays; the newest one (fails when there is none) |
| `tray_click(tray=None, button=0)` | click the icon; `button=1` is the middle button |
| `tray_double_click(tray=None)` | two clicks and `DOUBLE_CLICK` |
| `tray_open_menu(tray=None)` | what a right click does: `CONTEXT_MENU` |
| `tray_wheel(dx=0, dy=0, tray=None)` | turn the wheel over the icon |
| `tray_select(*labels, tray=None)` | choose a menu entry: `tray_select("More", "About")` |

`tray_select` fails when the entry is missing, hidden or disabled. See [System tray](tray.md).

## Notifications

No notification server is needed (and none is used): the test plays its part.

| Method | Does |
|---|---|
| `notifications`, `notification()` | the shown notifications; the newest one (fails when there is none) |
| `notification_click(n=None)` | click the notification itself |
| `notification_action(label, n=None)` | press one of its buttons |
| `notification_dismiss(n=None)`, `notification_expire(n=None)` | the user closes it; its time runs out |

`notification_server_capabilities` is what the pretended server can do; set it to `None` for a desktop
without one. Sounds are recorded in `sounds_played`. See [Notifications](notifications.md).

## Time

In a test session time is simulated and only moves when you say so. This covers `asyncio.sleep`, loop timers
and animations, so a test of a ten second delay takes no ten seconds and gives the same result every time.

| Method | Does |
|---|---|
| `advance(seconds)` | let that much time pass |
| `settle()` | finish everything that is due now |
| `wait_for(condition, timeout=5)` | advance until `condition()` is true; also lets real time pass, for threads |

`time.sleep`, `time.time` and `time.monotonic` are not changed: code that measures time with them does not
follow the simulated clock. Use [real time](#real-time) for such code.

`async def` test methods run on the app's loop; there, `await` the three methods above. While such a test
only waits, time passes by itself (at most `async_timeout`, 60 simulated seconds).

```python
class AskTest(AppTestCase):
    async def test_answer(self):
        Todo()
        answer = Dialog("Really?").show()
        self.dialog().press_button("No")
        self.assertIs(await answer, False)
```

### Real time

```python
class VideoTest(AppTestCase):
    real_time = True

with headless(real_time=True) as t:
    ...
```

With `real_time` the wall clock is used: timers and animations run on their own, also while your test is
busy or sleeps; `advance(seconds)` really waits that long; `async_timeout` counts real seconds. Input does
not change. Use it for code that reads `time.monotonic()` itself or works with threads or processes that
keep their own time. Such tests are slower and can depend on how busy the machine is, so keep the default
where you can.

## Looking at the app

- `self.windows`, `self.window`, `self.dialogs`, `self.dialog()`, `self.focused_element`, `window.closed`
- `dialog.press_button("Yes")` or `dialog.answer(value)` answers a dialog without a click
- `self.sounds_played`: files and system sounds the app played (nothing is audible)
- `self.opened_urls`: addresses the app wanted to open in the browser (none is opened)
- `self.errors`: exceptions from handlers

A test **fails when a handler raised**, although the app itself would keep running. Set `allow_errors = True`
to switch that off. With `dev = True`, dev mode warnings fail the test too.

## Settings of a test

Class attributes of `AppTestCase`, or arguments of `headless()`:

| Name | Default | Meaning |
|---|---|---|
| `size` | `(800, 600)` | size of every window; `None` keeps the size the window asks for. Dialogs size themselves |
| `theme` | `"light"` | the desktop theme the app sees |
| `allow_errors` | `False` | |
| `dev` | `False` | |
| `real_time` | `False` | wall clock instead of simulated time |

`async_timeout` (default `60.0`) is a class attribute of `AppTestCase` only.

Each test starts clean: default settings in a temporary folder, fresh template globals and app listeners, no
windows. Module-level state of your own code is not reset. Outside addresses are never loaded.

## Screenshots

```python
png = self.screenshot(window, "out.png")                     # bytes, and saved
self.assert_screenshot(window, "expected.png", tolerance=0.001)
```

`assert_screenshot` compares with a saved picture (path relative to the test file). On a difference it writes
`expected.actual.png` and `expected.diff.png`. Run once with `HTMLDESK_UPDATE_SNAPSHOTS=1` to create or renew
the expected pictures. Headless windows use only the bundled fonts and the CPU renderer, so pictures do not
depend on the machine's fonts or graphics card; a new htmldesk version may still change them.

## Reference

`htmldesk.testing` exports `AppTestCase`, `Driver` and `headless`.

```python
headless(*, size=(800, 600), theme="light", allow_errors=False, dev=False, real_time=False)  # -> Driver
```

`AppTestCase` is a `unittest.TestCase` with all methods of `Driver`. It starts the session before `setUp`,
so you may create windows there and need not call `super().setUp()`.

**Driver attributes**

| Name | Value |
|---|---|
| `windows`, `dialogs` | open windows (hidden and closed ones are not listed), oldest first |
| `window` | the current window; `AssertionError` when none is open |
| `focused_element` | focused element of the current window, or `None` |
| `errors`, `sounds_played`, `opened_urls` | what was collected since the start |

**Driver methods.** `target` is an element, a selector or `(x, y)`. `**mods` are `ctrl`, `shift`, `alt`, `meta`.

| Method | Notes |
|---|---|
| `click(target, *, window=None, force=False, **mods)` | also `double_click`, `right_click` |
| `mouse_move(target, *, window=None, force=False, **mods)` | `hover` is the same |
| `mouse_down(target, *, button=0, window=None, force=False, **mods)` | button: 0 left, 1 middle, 2 right |
| `mouse_up(target=None, *, button=0, window=None, force=False, **mods)` | without target: where the pointer is |
| `drag(source, to, *, window=None, force=False)` | |
| `wheel(target, dx=0, dy=0, *, lines=True, window=None, force=False, **mods)` | positive: right, down |
| `drop_files(paths, onto, *, window=None, force=False)` | |
| `drop_text(text, onto, *, window=None, force=False)` | |
| `focus(target, *, window=None)` | element or selector |
| `type(text, *, window=None)` | |
| `press(key, *, window=None, **mods)` | |
| `key_down(key, *, repeat=False, window=None, **mods)` | also `key_up(key, *, window=None, **mods)` |
| `request_close(window=None)` | returns `True` when it closed |
| `resize(window, width, height)` | respects the window's minimum and maximum size |
| `set_theme(name)` | like `htmldesk.set_theme` |
| `dialog()` | newest open dialog; `AssertionError` when there is none |
| `advance(seconds)`, `settle()`, `wait_for(condition, timeout=5.0)` | see [Time](#time); `await` them in `async` tests |
| `screenshot(window=None, path=None)` | PNG `bytes` |
| `assert_screenshot(window, expected, *, tolerance=0.001, slack=8)` | `tolerance`: share of pixels that may differ; `slack`: allowed difference per colour channel |
| `check_errors()` | raise now if a handler raised; also clears `errors` |

The pytest fixture `htmldesk_app` is a `Driver` with the default settings. For other settings write your
own fixture around `headless()`.

## Not covered

- What the desktop does: window decorations, placement, focus between applications, native file choosers.
- Scale factors other than 1, input methods (IME).
- The renderer used on screen: screenshots always come from the CPU renderer.
- `EventType.RESIZE` is never sent, on screen or headless.
- As on screen, the Space key does not yet toggle a focused checkbox.
