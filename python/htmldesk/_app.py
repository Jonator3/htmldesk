"""State shared by every window: the module-level settings of ``htmldesk``."""

import os
import weakref
from pathlib import Path
from typing import Any

from . import _native

#: Variables every template can use (``htmldesk.globals``).
template_globals: dict[str, Any] = {}

#: All windows that have not been closed (weak: closing or dropping a window removes it).
windows: weakref.WeakSet[Any] = weakref.WeakSet()

#: Global stylesheets in order: ("file", path) or ("css", text).
stylesheets: list[tuple[str, Any]] = []

#: Listeners for app-wide events (``htmldesk.add_event_listener``): (type, callback, once).
listeners: list[tuple[Any, Any, bool]] = []

#: Headless mode (``htmldesk.testing``), and what it takes over from the real app.
headless = False
error_hook: Any = None  # error -> None: collects errors of handlers instead of only printing them
warn_hook: Any = None  # message -> None
sound_hook: Any = None  # name or path -> True when the sound must not be played
open_hook: Any = None  # window -> None: after show() opened it (headless testing)
url_hook: Any = None  # url -> None: instead of opening the desktop's browser

app_id = None
_dev = os.environ.get("HTMLDESK_DEV", "").lower() in ("1", "true", "yes", "on")
_native._set_dev(_dev)


def set_dev(on=True):
    """Dev mode: warnings for things that will not work (``<script>``, outside URLs, duplicate
    ids, files outside the views folder). Call it before creating windows. The environment
    variable ``HTMLDESK_DEV=1`` turns it on without a code change."""
    global _dev
    _dev = bool(on)
    _native._set_dev(_dev)


def is_dev():
    return _dev


def report_error(error=None):
    """An exception in a handler or callback: print it and keep running. Without an argument,
    call it inside ``except``."""
    import sys
    import traceback

    if error_hook is not None:
        error_hook(sys.exc_info()[1] if error is None else error)
    elif error is None:
        traceback.print_exc()
    else:
        traceback.print_exception(type(error), error, error.__traceback__)


def warn(message):
    if warn_hook is not None:
        warn_hook(message)
    if _dev:
        import sys

        print(f"[htmldesk] warning: {message}", file=sys.stderr, flush=True)


def live_windows():
    """Windows that can still be shown (not closed)."""
    return [w for w in list(windows) if not w.closed]


def config_dir():
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / app_id
