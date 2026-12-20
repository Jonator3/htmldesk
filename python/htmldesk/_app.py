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


def warn(message):
    if _dev:
        import sys

        print(f"[htmldesk] warning: {message}", file=sys.stderr, flush=True)


def live_windows():
    """Windows that can still be shown (not closed)."""
    return [w for w in list(windows) if not w.closed]


def config_dir():
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / app_id
