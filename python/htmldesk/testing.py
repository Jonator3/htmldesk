"""Run an app without a display and drive it with simulated input, for tests.

    from htmldesk.testing import AppTestCase

    class MainTest(AppTestCase):
        def test_add_item(self):
            win = MainWindow()                  # a real page and real events, but no OS window
            self.click(win["new-item"])
            self.type("Buy milk")
            self.press("Enter")
            self.assertEqual(len(win.query_selector_all(".item")), 1)

Or without ``unittest``::

    with htmldesk.testing.headless() as t:
        win = MainWindow()
        t.click("#save")

Time is simulated: it only moves with :meth:`Driver.advance` (and :meth:`Driver.wait_for`).
With ``real_time=True`` the wall clock is used instead.
"""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import math
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

from . import _aio, _app, _native, _notify, _theme, _tray, animation
from . import _settings as _settings_module
from ._native import Element
from .dialog import Dialog

__all__ = ["AppTestCase", "Driver", "headless"]

_STEP = 1 / 60
_SETTLE_ROUNDS = 1000
_MODIFIER_NAMES = ("ctrl", "shift", "alt", "meta")

#: The simulated time in seconds. It never goes back, not even between tests.
_time = 1.0
#: Added to the time of input events, so that two clicks in a row are not a double click.
_gap = 0.0
#: With ``real_time``: the wall clock reading that ``_time`` was last advanced to.
_wall: float | None = None
_active: "Driver | None" = None


def _set_clock(real_time=False):
    _native._headless_set_time(_time + _gap)
    # None: the animation engine follows the wall clock
    _native._anim_set_clock(None if real_time else _time)


def _follow_wall_clock():
    """With ``real_time``: move the documents' clock on by the time that really passed."""
    global _time, _wall
    now = time.monotonic()
    if _wall is not None:
        _time += now - _wall
    _wall = now
    _set_clock(real_time=True)


def _enable_for_process():
    """``HTMLDESK_HEADLESS=1``: an unchanged app runs without a display (for smoke tests)."""
    os.environ.setdefault("HTMLDESK_AUDIO", "null")
    _app.headless = True
    _app.url_hook = lambda url: None
    _native._headless_enable(True)


def _run(until=None):
    """``htmldesk.run()`` in headless mode."""
    driver = _active
    if driver is None:
        # HTMLDESK_HEADLESS without a test session: nobody sends input, and time is the real one
        driver = Driver()
        driver.size, driver._seen, driver._current = None, [], None
        driver.real_time = True
    if not _native._headless_windows() and not _tray._shown:
        raise RuntimeError("nothing to show: create a Window before calling htmldesk.run()")
    if until is None:
        driver.settle()
    else:
        driver.wait_for(until)


class _NotificationServer:
    """Plays the desktop's notification server in a test session."""

    def __init__(self, driver):
        self.driver, self.last_id = driver, 0

    def send(self, spec):
        self._check()
        if spec.replaces:
            return spec.replaces
        self.last_id += 1
        return self.last_id

    def close(self, ident):
        self._check()

    def capabilities(self):
        self._check()
        return self.driver.notification_server_capabilities

    def info(self):
        self._check()
        return ("htmldesk-test", "htmldesk", "1", "1.2")

    def _check(self):
        if self.driver.notification_server_capabilities is None:
            raise RuntimeError("no notification server")


class Driver:
    """The simulated user of a headless app. :func:`headless` gives one; :class:`AppTestCase`
    has all its methods.

    A *target* is an element, a CSS selector (looked up in the current window) or a point
    ``(x, y)``. The current window is the one that got the last input, or the newest one.
    Input goes through the same path as real input, so focus, typing, checkboxes, forms,
    links, scrolling and ``prevent_default()`` behave as on screen.
    """

    #: Size of every window opened in a test, instead of the size it asks for (``None``: keep).
    size: tuple[int, int] | None = (800, 600)
    #: The desktop theme the app sees: ``"light"`` or ``"dark"``.
    theme = "light"
    #: Do not fail when a handler raised.
    allow_errors = False
    #: Turn dev mode on and treat its warnings as errors.
    dev = False
    #: Use the wall clock: :meth:`advance` really waits, and timers and animations run on their own.
    real_time = False
    #: What the pretended notification server can do; ``None``: there is no server.
    notification_server_capabilities: tuple[str, ...] | None = (
        "actions", "body", "body-markup", "persistence",
    )

    _started = False

    # --- session ------------------------------------------------------------------------------
    def _start(self):
        global _active, _wall
        if _active is not None:
            raise RuntimeError("a headless session is already running")
        _active = self
        #: Exceptions from handlers (and, with ``dev``, warnings).
        self.errors: list = []
        #: Sounds the app played: file paths and system sound names.
        self.sounds_played: list[str] = []
        #: Addresses the app wanted to open in the desktop's browser.
        self.opened_urls: list[str] = []
        self._current = None
        self._seen: list = []
        self._buttons = 0
        self._pointer = (0.0, 0.0)
        self._pointer_window = None
        self._tmp = Path(tempfile.mkdtemp(prefix="htmldesk-test-"))
        self._saved_env = {k: os.environ.get(k) for k in ("XDG_CONFIG_HOME", "HTMLDESK_AUDIO")}
        os.environ["XDG_CONFIG_HOME"] = str(self._tmp)
        os.environ["HTMLDESK_AUDIO"] = "null"
        self._saved_app = {
            name: getattr(_app, name)
            for name in ("headless", "error_hook", "warn_hook", "sound_hook", "url_hook", "open_hook", "app_id")
        }
        self._saved_globals = dict(_app.template_globals)
        self._saved_listeners = list(_app.listeners)
        self._saved_excepthook = sys.excepthook
        self._saved_dev = _app.is_dev()
        self._saved_theme = (_theme._system, _theme._last)
        self._saved_headless = _native._headless_enabled()
        self._saved_loop = _aio._loop
        self._saved_trays = dict(_tray._shown)
        _tray._shown.clear()
        # windows left over from before the session must not count as open ones
        self._saved_windows = list(_app.windows)
        _app.windows.clear()
        self._saved_notifications = (dict(_notify._shown), _notify._fake)
        _notify._shown.clear()
        _notify._fake = _NotificationServer(self)

        _app.headless = True
        _app.error_hook = self.errors.append
        _app.sound_hook = self._record_sound
        _app.url_hook = self.opened_urls.append
        _app.open_hook = self._opened
        # Exceptions that the engine reports (event handlers) arrive here.
        sys.excepthook = lambda kind, error, trace: self.errors.append(error)
        if self.dev:
            _app.set_dev(True)
            _app.warn_hook = lambda message: self.errors.append(AssertionError(f"dev warning: {message}"))
        _native._headless_enable(True)
        loop = asyncio.new_event_loop()
        if self.real_time:
            _wall = None
            _follow_wall_clock()
        else:
            _set_clock()
            loop.time = lambda: _time
            loop._clock_resolution = 1e-6
        _aio._loop = loop

        _theme._system = self.theme
        self._isolate_settings()
        self._started = True

    def _isolate_settings(self):
        settings = _settings_module.instance
        self._saved_settings = (
            dict(settings._values), dict(settings._stored), settings._path, list(settings._bindings),
        )
        settings._stored = {}
        settings._bindings = []
        settings._path = None if _app.app_id is None else self._tmp / _app.app_id / "settings.toml"
        for key, spec in settings._defs.items():
            default = spec["default"]
            settings._values[key] = list(default) if isinstance(default, list) else default
        _theme._last = _theme.effective()

    def _restore_settings(self):
        settings = _settings_module.instance
        values, settings._stored, settings._path, settings._bindings = self._saved_settings
        for key in settings._defs:
            if key in values:
                settings._values[key] = values[key]

    def _stop(self):
        global _active
        if not self._started:
            return
        self._started = False
        loop = _aio._loop
        try:
            _native._headless_close_all()
            tasks = asyncio.all_tasks(loop)
            for task in tasks:
                task.cancel()
            if tasks:
                loop.run_until_complete(asyncio.gather(*tasks, return_exceptions=True))
            _native._headless_close_all()
        finally:
            loop.close()
            _tray._hide_all()
            _tray._shown.update(self._saved_trays)
            shown, _notify._fake = self._saved_notifications
            _notify._shown.clear()
            _notify._shown.update(shown)
            _notify._update_waiting()
            _app.windows.clear()
            _app.windows.update(self._saved_windows)
            animation._clear()
            _native._anim_set_clock(None)
            _aio._loop = self._saved_loop
            self._restore_settings()
            _app.template_globals.clear()
            _app.template_globals.update(self._saved_globals)
            _app.listeners[:] = self._saved_listeners
            _app.set_dev(self._saved_dev)
            for name, value in self._saved_app.items():
                setattr(_app, name, value)
            sys.excepthook = self._saved_excepthook
            _theme._system, _theme._last = self._saved_theme
            _native._headless_enable(self._saved_headless)
            for name, value in self._saved_env.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value
            shutil.rmtree(self._tmp, ignore_errors=True)
            _active = None

    def check_errors(self):
        """Raise if a handler raised since the start (or since ``errors.clear()``)."""
        if self.errors and not self.allow_errors:
            first = self.errors[0]
            count = len(self.errors)
            self.errors.clear()
            raise AssertionError(f"{count} error(s) in the app, the first: {type(first).__name__}: {first}") from first

    def _record_sound(self, name):
        self.sounds_played.append(name)
        # Never audible: if the engine already plays on a real device, do not play at all.
        return _native.audio_status() == "device"

    # --- windows ------------------------------------------------------------------------------
    @property
    def windows(self):
        """The open windows, oldest first."""
        return _native._headless_windows()

    def _opened(self, window):
        """A window was shown: the newest one is the current one; the first time, it gets the
        session's size (a dialog keeps the size of its content)."""
        self._current = window
        if window not in self._seen:
            self._seen.append(window)
            if self.size is not None and not isinstance(window, Dialog):
                _native._headless_resize(window, *self.size)

    @property
    def dialogs(self):
        return [w for w in self.windows if isinstance(w, Dialog)]

    def dialog(self):
        """The newest open dialog; fails when there is none."""
        found = self.dialogs
        if not found:
            raise AssertionError("no dialog is open")
        return found[-1]

    @property
    def window(self):
        """The current window."""
        found = self.windows
        if not found:
            raise AssertionError("no window is open")
        if self._current in found and not _native._headless_blocked(self._current):
            return self._current
        free = [w for w in found if not _native._headless_blocked(w)]
        return (free or found)[-1]

    @property
    def focused_element(self):
        """The element with the keyboard focus in the current window, or ``None``."""
        return self.window.active_element

    def request_close(self, window=None):
        """Press the window's close button. Returns whether it closed."""
        closed = _native._headless_close_request(window or self.window)
        self._after_input()
        return closed

    def resize(self, window, width, height):
        _native._headless_resize(window, float(width), float(height))
        self._after_input()

    def set_theme(self, name):
        from . import set_theme

        set_theme(name)
        self._after_input()

    # --- system tray --------------------------------------------------------------------------
    @property
    def trays(self):
        """The shown trays, oldest first. No panel is involved: the test is the panel."""
        return list(_tray._shown.values())

    def tray(self):
        """The newest shown tray; fails when there is none."""
        if not _tray._shown:
            raise AssertionError("no tray is shown")
        return self.trays[-1]

    def _on_tray(self, tray):
        tray = tray if tray is not None else self.tray()
        if not tray.visible:
            raise AssertionError(f"{tray!r} is not shown")
        return tray

    def tray_click(self, tray=None, *, button=0):
        """Click the tray icon (``button=1``: the middle button)."""
        self._on_tray(tray)._clicked(button=button)
        self._after_input()

    def tray_double_click(self, tray=None):
        """Two clicks: ``CLICK``, ``CLICK``, ``DOUBLE_CLICK``."""
        tray = self._on_tray(tray)
        tray._last_click = None
        tray._clicked(0.0)
        tray._clicked(0.1)
        self._after_input()

    def tray_open_menu(self, tray=None):
        """Open the tray's menu, as the panel does on a right click (``CONTEXT_MENU``)."""
        self._on_tray(tray)._menu_opened()
        self._after_input()

    def tray_wheel(self, dx=0, dy=0, tray=None):
        """Turn the wheel over the tray icon; down and right are positive."""
        self._on_tray(tray)._wheel(float(dx), float(dy))
        self._after_input()

    def tray_select(self, *labels, tray=None):
        """Choose a menu entry by its label: ``tray_select("More", "About")``. Fails when the
        entry is missing, hidden or disabled."""
        tray = self._on_tray(tray)
        if not labels:
            raise TypeError("tray_select needs the label of an entry")
        for depth in range(1, len(labels) + 1):
            item = tray.menu.find(*labels[:depth])
            path = " > ".join(labels[:depth])
            if item is None:
                raise AssertionError(f"the tray menu has no entry {path!r}")
            if not item.visible:
                raise AssertionError(f"the menu entry {path!r} is hidden")
            if not item.enabled:
                raise AssertionError(f"the menu entry {path!r} is disabled")
        if isinstance(item, _tray.Menu):
            raise AssertionError(f"{path!r} is a submenu: name an entry in it")
        tray._choose(item)
        self._after_input()

    # --- notifications ------------------------------------------------------------------------
    @property
    def notifications(self):
        """The shown notifications, oldest first. No server is involved: the test is it."""
        return list(_notify._shown.values())

    def notification(self):
        """The newest shown notification; fails when there is none."""
        if not _notify._shown:
            raise AssertionError("no notification is shown")
        return self.notifications[-1]

    def _on_notification(self, notification):
        notification = notification if notification is not None else self.notification()
        if not notification.shown:
            raise AssertionError(f"{notification!r} is not shown")
        return notification

    def notification_click(self, notification=None):
        """Click the notification itself (its ``default``)."""
        notification = self._on_notification(notification)
        if notification.default is None:
            notification._gone("dismissed")
        else:
            notification._action("default")
        self._after_input()

    def notification_action(self, label, notification=None):
        """Press one of its buttons."""
        notification = self._on_notification(notification)
        labels = list(notification.actions)
        if label not in labels:
            raise AssertionError(f"{notification!r} has no action {label!r}: {labels}")
        if "actions" not in (self.notification_server_capabilities or ()):
            raise AssertionError("this server shows no actions")
        notification._action(str(labels.index(label)))
        self._after_input()

    def notification_dismiss(self, notification=None):
        """The user closes it."""
        self._on_notification(notification)._gone("dismissed")
        self._after_input()

    def notification_expire(self, notification=None):
        """Its time runs out."""
        self._on_notification(notification)._gone("expired")
        self._after_input()

    # --- time ---------------------------------------------------------------------------------
    def _in_loop(self):
        try:
            return asyncio.get_running_loop() is _aio.loop()
        except RuntimeError:
            return False

    def _process(self):
        """Everything that does not need asyncio: window commands, DOM events, animations."""
        if self.real_time:
            _follow_wall_clock()
        worked = _native._headless_process()
        worked |= _notify._check_host()
        _native._anim_step()
        animation._poll()
        worked |= _native._headless_process()
        return worked

    def settle(self):
        """Run until nothing is left to do at the current time. In an ``async`` test:
        ``await self.settle()``."""
        if self._in_loop():
            return self._settle_async()
        loop = _aio.loop()
        for _ in range(_SETTLE_ROUNDS):
            worked = self._process()
            _aio.pump()
            if not worked and not loop._ready:
                self._process()
                if not loop._ready:
                    return
        return None

    async def _settle_async(self):
        idle = 0
        for _ in range(_SETTLE_ROUNDS):
            worked = self._process()
            loop = _aio.loop()
            busy = worked or bool(loop._ready)
            await asyncio.sleep(0)
            idle = 0 if busy else idle + 1
            if idle >= 3:
                return

    def _pass(self, seconds):
        """``advance()`` with the wall clock."""
        end = time.monotonic() + seconds
        while True:
            self.settle()
            left = end - time.monotonic()
            if left <= 0:
                return
            time.sleep(min(_STEP, left))

    async def _pass_async(self, seconds):
        end = time.monotonic() + seconds
        while True:
            await self._settle_async()
            left = end - time.monotonic()
            if left <= 0:
                return
            await asyncio.sleep(min(_STEP, left))

    def _steps(self, seconds):
        start = _time
        count = max(1, math.ceil(seconds / _STEP - 1e-9))
        for i in range(1, count + 1):
            yield start + seconds if i == count else start + seconds * i / count

    def advance(self, seconds):
        """Let ``seconds`` of time pass: animations, ``asyncio.sleep`` and timers. The time is
        simulated, unless ``real_time`` is set; then this waits that long.
        In an ``async`` test: ``await self.advance(1)``."""
        if seconds < 0:
            raise ValueError("time cannot go back")
        if self.real_time:
            return self._pass_async(seconds) if self._in_loop() else self._pass(seconds)
        if self._in_loop():
            return self._advance_async(seconds)
        global _time
        for moment in self._steps(seconds):
            _time = moment
            _set_clock()
            self.settle()
        return None

    async def _advance_async(self, seconds):
        global _time
        for moment in self._steps(seconds):
            _time = moment
            _set_clock()
            await self._settle_async()

    def wait_for(self, condition, timeout=5.0):
        """Let time pass until ``condition()`` is true, at most ``timeout`` seconds. Real time
        passes too, for work in other threads. In an ``async`` test: ``await``."""
        if self._in_loop():
            return self._wait_async(condition, timeout)
        end = time.monotonic() + timeout
        self.settle()
        for _ in self._waits(end, timeout):
            if condition():
                return None
            if not self.real_time:
                time.sleep(_STEP)
            self.advance(_STEP)
        if condition():
            return None
        raise AssertionError(f"the condition did not become true within {timeout} s")

    async def _wait_async(self, condition, timeout):
        end = time.monotonic() + timeout
        await self._settle_async()
        for _ in self._waits(end, timeout):
            if condition():
                return
            if not self.real_time:
                time.sleep(_STEP)
            await self.advance(_STEP)
        if not condition():
            raise AssertionError(f"the condition did not become true within {timeout} s")

    def _waits(self, end, timeout):
        """One item per step of ``wait_for``: until the deadline, by the clock in use."""
        if self.real_time:
            while time.monotonic() < end:
                yield
        else:
            yield from range(math.ceil(timeout / _STEP))

    def _after_input(self):
        if self._in_loop():
            self._process()  # async handlers run at the next await
        else:
            self.settle()

    # --- targets ------------------------------------------------------------------------------
    def _window_of(self, element):
        document = element._doc_id()
        for window in self.windows:
            if window.view._doc_id() == document:
                return window
        raise AssertionError(f"{element!r} is not in an open window")

    def _locate(self, target, window=None, force=False):
        """``(window, x, y)`` of a target."""
        self._process()
        if isinstance(target, str):
            window = window or self.window
            element = window.view.query_selector(target)
            if element is None:
                raise AssertionError(f"no element matches {target!r}")
        elif isinstance(target, Element):
            element = target
            window = self._window_of(element)
        else:
            try:
                x, y = target
            except (TypeError, ValueError):
                raise TypeError("a target is an Element, a CSS selector or an (x, y) point") from None
            return window or self.window, float(x), float(y)
        rect = element.get_bounding_client_rect()
        if rect.width <= 0 or rect.height <= 0:
            raise AssertionError(f"{element!r} is not visible (it has no size)")
        x, y = rect.x + rect.width / 2, rect.y + rect.height / 2
        width, height = _native._headless_size(window)
        if not (0 <= x < width and 0 <= y < height):
            raise AssertionError(
                f"{element!r} is outside the window ({x:.0f}, {y:.0f} in {width:.0f}x{height:.0f}): "
                "scroll to it first (wheel() or scroll_top)"
            )
        if not force:
            if _native._headless_blocked(window):
                raise AssertionError(f"{element!r} is in a window that is blocked by a dialog")
            hit = _native._headless_hit(window, x, y)
            if hit is None or not (hit == element or element.contains(hit)):
                raise AssertionError(f"{element!r} is covered by {hit!r} (force=True sends the input anyway)")
        return window, x, y

    def _new_gesture(self):
        global _gap
        _gap += 1.0
        _set_clock(self.real_time)

    # --- mouse --------------------------------------------------------------------------------
    def _pointer_event(self, kind, window, x, y, button=0, mods=(False,) * 4):
        if self._pointer_window is not None and self._pointer_window is not window:
            if self._pointer_window in _native._headless_windows():
                _native._headless_pointer(self._pointer_window, "leave", *self._pointer, 0, 0, mods)
        self._pointer_window, self._pointer = window, (x, y)
        self._current = window
        if window in _native._headless_windows():
            _native._headless_pointer(window, kind, x, y, button, self._buttons, mods)

    def _press_button(self, window, x, y, button, mods):
        self._buttons |= {0: 1, 1: 4, 2: 2}[button]
        self._pointer_event("down", window, x, y, button, mods)

    def _release_button(self, window, x, y, button, mods):
        self._buttons &= ~{0: 1, 1: 4, 2: 2}[button]
        self._pointer_event("up", window, x, y, button, mods)

    def _click(self, target, button, times, window, force, modifiers):
        mods = _mods(modifiers)
        window, x, y = self._locate(target, window, force)
        self._new_gesture()
        self._pointer_event("move", window, x, y, 0, mods)
        for _ in range(times):
            self._press_button(window, x, y, button, mods)
            self._release_button(window, x, y, button, mods)
        self._after_input()

    def click(self, target, *, window=None, force=False, **modifiers):
        """Click the left button on the target (``ctrl=``, ``shift=``, ``alt=``, ``meta=``)."""
        self._click(target, 0, 1, window, force, modifiers)

    def double_click(self, target, *, window=None, force=False, **modifiers):
        self._click(target, 0, 2, window, force, modifiers)

    def right_click(self, target, *, window=None, force=False, **modifiers):
        self._click(target, 2, 1, window, force, modifiers)

    def mouse_move(self, target, *, window=None, force=False, **modifiers):
        window, x, y = self._locate(target, window, force)
        self._pointer_event("move", window, x, y, 0, _mods(modifiers))
        self._after_input()

    hover = mouse_move

    def mouse_down(self, target, *, button=0, window=None, force=False, **modifiers):
        window, x, y = self._locate(target, window, force)
        self._new_gesture()
        mods = _mods(modifiers)
        self._pointer_event("move", window, x, y, 0, mods)
        self._press_button(window, x, y, button, mods)
        self._after_input()

    def mouse_up(self, target=None, *, button=0, window=None, force=False, **modifiers):
        """Release the button, at the target or where the pointer is."""
        mods = _mods(modifiers)
        if target is None:
            window, (x, y) = self._pointer_window or self.window, self._pointer
        else:
            window, x, y = self._locate(target, window, force)
            self._pointer_event("move", window, x, y, 0, mods)
        self._release_button(window, x, y, button, mods)
        self._after_input()

    def drag(self, source, to, *, window=None, force=False):
        """Press on ``source``, move to ``to`` and release (mouse events, not a file drop)."""
        window, x, y = self._locate(source, window, force)
        _, to_x, to_y = self._locate(to, window, force=True)
        self._new_gesture()
        mods = (False,) * 4
        self._pointer_event("move", window, x, y)
        self._press_button(window, x, y, 0, mods)
        for i in range(1, 6):
            self._pointer_event("move", window, x + (to_x - x) * i / 5, y + (to_y - y) * i / 5)
        self._release_button(window, to_x, to_y, 0, mods)
        self._after_input()

    def wheel(self, target, dx=0, dy=0, *, lines=True, window=None, force=False, **modifiers):
        """Scroll over the target by ``dx`` / ``dy`` pixels (positive: right / down). A mouse
        wheel notch is 20; ``lines=False`` acts like a trackpad."""
        mods = _mods(modifiers)
        window, x, y = self._locate(target, window, force)
        self._new_gesture()
        self._pointer_event("move", window, x, y, 0, mods)
        _native._headless_wheel(window, x, y, float(dx), float(dy), bool(lines), mods)
        self._after_input()

    def drop_files(self, paths, onto, *, window=None, force=False):
        """Drag files from outside onto the target and drop them."""
        window, x, y = self._locate(onto, window, force)
        self._new_gesture()
        _native._headless_drop(window, x, y, [str(Path(p)) for p in paths], None)
        self._after_input()

    def drop_text(self, text, onto, *, window=None, force=False):
        window, x, y = self._locate(onto, window, force)
        self._new_gesture()
        _native._headless_drop(window, x, y, [], str(text))
        self._after_input()

    # --- keyboard -----------------------------------------------------------------------------
    def focus(self, target, *, window=None):
        """Give an element the keyboard focus without clicking it."""
        if isinstance(target, str):
            element = (window or self.window).view.query_selector(target)
            if element is None:
                raise AssertionError(f"no element matches {target!r}")
        else:
            element = target
        self._current = self._window_of(element)
        element.focus()
        self._after_input()

    def _key(self, down, key, mods, window, repeat=False):
        key, code, text = _key_info(key, mods)
        window = window or self.window
        if window in _native._headless_windows():
            _native._headless_key(window, down, key, code, text if down else None, mods, repeat)

    def key_down(self, key, *, repeat=False, window=None, **modifiers):
        self._process()
        self._key(True, key, _mods(modifiers), window, repeat)
        self._after_input()

    def key_up(self, key, *, window=None, **modifiers):
        self._process()
        self._key(False, key, _mods(modifiers), window)
        self._after_input()

    def press(self, key, *, window=None, **modifiers):
        """Press and release a key: a character or a DOM key name (``"Enter"``, ``"Escape"``,
        ``"Tab"``, ``"Backspace"``, ``"ArrowLeft"``, ...); ``ctrl=True`` and so on."""
        self._process()
        mods = _mods(modifiers)
        window = window or self.window
        self._key(True, key, mods, window)
        self._process()
        self._key(False, key, mods, window)
        self._after_input()

    def type(self, text, *, window=None):
        """Type text into the focused element, key by key."""
        for char in text:
            key = {"\n": "Enter", "\t": "Tab"}.get(char, char)
            self.press(key, window=window, shift=char.isalpha() and char.isupper())

    # --- looking at the result ----------------------------------------------------------------
    def screenshot(self, window=None, path=None):
        """The window as PNG bytes (CPU renderer, bundled fonts only); also saved to ``path``."""
        self._process()
        data = _native._headless_screenshot(window or self.window)
        if path is not None:
            Path(path).write_bytes(data)
        return data

    def assert_screenshot(self, window, expected, *, tolerance=0.001, slack=8):
        """Compare with a saved PNG. At most ``tolerance`` (share of all pixels) may differ by
        more than ``slack`` per colour channel. On failure ``<name>.actual.png`` and
        ``<name>.diff.png`` are written beside it. ``HTMLDESK_UPDATE_SNAPSHOTS=1`` saves the
        current picture as the expected one."""
        expected = self._snapshot_path(expected)
        actual = self.screenshot(window)
        if os.environ.get("HTMLDESK_UPDATE_SNAPSHOTS", "").lower() in ("1", "true", "yes", "on"):
            expected.parent.mkdir(parents=True, exist_ok=True)
            expected.write_bytes(actual)
            return
        if not expected.is_file():
            raise AssertionError(f"there is no snapshot {expected}: run once with HTMLDESK_UPDATE_SNAPSHOTS=1")
        share, diff = _native._compare_png(actual, expected.read_bytes(), slack)
        if share <= tolerance:
            return
        expected.with_suffix(".actual.png").write_bytes(actual)
        if diff is not None:
            expected.with_suffix(".diff.png").write_bytes(diff)
        what = "the size differs" if diff is None else f"{share:.2%} of the pixels differ"
        raise AssertionError(f"screenshot differs from {expected}: {what}")

    def _snapshot_path(self, path):
        return Path(path)


def _mods(given):
    unknown = set(given) - set(_MODIFIER_NAMES)
    if unknown:
        raise TypeError(f"unknown argument(s): {', '.join(sorted(unknown))}")
    return tuple(bool(given.get(name)) for name in _MODIFIER_NAMES)


def _key_info(key, mods):
    """``(key, code, text)`` for a key name or character."""
    if key == "Space":
        key = " "
    ctrl, shift, alt, meta = mods
    if len(key) == 1:
        if shift and key.isalpha():
            key = key.upper()
        if key.isascii() and key.isalpha():
            code = f"Key{key.upper()}"
        elif key.isascii() and key.isdigit():
            code = f"Digit{key}"
        elif key == " ":
            code = "Space"
        else:
            code = "Unidentified"
        return key, code, None if ctrl or meta else key
    text = "\r" if key == "Enter" else None
    return key, key, text


@contextlib.contextmanager
def headless(*, size=(800, 600), theme="light", allow_errors=False, dev=False, real_time=False):
    """Headless mode for the ``with`` block; gives the :class:`Driver`. Windows created inside
    are headless and closed at the end; settings are fresh; sounds are recorded, not heard.
    Leaving the block fails if a handler raised."""
    driver = Driver()
    driver.size, driver.theme, driver.allow_errors, driver.dev = size, theme, allow_errors, dev
    driver.real_time = real_time
    driver._start()
    try:
        yield driver
        driver.check_errors()
    finally:
        driver._stop()


class AppTestCase(Driver, unittest.TestCase):
    """A ``unittest.TestCase`` that runs headless, with the methods of :class:`Driver`. Class
    attributes ``size``, ``theme``, ``allow_errors``, ``dev`` and ``real_time`` set it up. ``async def`` test
    methods run on the app's loop. A test fails when a handler raised."""

    #: How much time an ``async`` test may take (simulated, or real with ``real_time``).
    async_timeout = 60.0

    def _callSetUp(self):
        self._start()
        self.addCleanup(self._finish)
        super()._callSetUp()

    def _finish(self):
        try:
            self.check_errors()
        finally:
            self._stop()

    def _callTestMethod(self, method):
        if not inspect.iscoroutinefunction(method):
            return super()._callTestMethod(method)
        global _time
        loop = _aio.loop()
        task = loop.create_task(method())
        start = time.monotonic() if self.real_time else _time
        while not task.done():
            self._process()
            _aio.pump()
            if not task.done() and not loop._ready:
                # waiting for a timer or a thread
                if not self.real_time:
                    _time += _STEP
                    _set_clock()
                time.sleep(0.0005)
                if (time.monotonic() if self.real_time else _time) - start > self.async_timeout:
                    task.cancel()
                    _aio.pump()
                    raise AssertionError(f"the test did not finish within {self.async_timeout} s")
        task.result()
        self.settle()
        return None

    def _snapshot_path(self, path):
        """Relative paths start at the folder of the test file."""
        module = sys.modules.get(type(self).__module__)
        base = Path(module.__file__).parent if getattr(module, "__file__", None) else Path.cwd()
        return base / path
