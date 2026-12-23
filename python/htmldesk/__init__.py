"""htmldesk: HTML/CSS GUIs for Python, rendered natively. No JavaScript, no browser.

    import htmldesk
    from htmldesk import Window, EventType, on

    class Main(Window):
        def __init__(self):
            super().__init__("views/", "main.html", title="Notes")

        @on(EventType.CLICK, "save")
        def save(self, e):
            self["status"].inner_text = "saved"

    Main()
    htmldesk.run()

App-wide settings live on the module: :func:`set_app_id`, :func:`set_icon`, :func:`set_theme`,
:data:`settings`, :data:`globals`, :func:`add_stylesheet`, :func:`set_dev`, :func:`set_volume`.
Default icons: :func:`icon`, :func:`icon_path`, :func:`icon_names`.
Inline styles: :mod:`htmldesk.style`. Sound: :class:`Sound`, :func:`play_sound`,
:func:`play_system_sound`. Notifications: :func:`notify`, :class:`Notification`. Animation: :func:`animate`, :func:`sequence`, :func:`parallel`, :mod:`htmldesk.animation`.
"""

import os as _os
from pathlib import Path as _Path

from . import _aio, _app, _assets, _native, _notify, _theme, _tray
from . import _settings as _settings_module
from ._events import AppEvent, EventType
from ._native import Element, Event, TemplateError, View
from ._native import active_renderer, frame_log, quit as _quit, run as _run
from . import style
from ._sound import (
    Sound,
    SoundError,
    app_dir,
    audio_info,
    get_volume,
    play_sound,
    set_app_dir,
    set_volume,
)
from ._system_sounds import (
    SystemSound,
    find_system_sound,
    play_system_sound,
    system_sound_theme,
    system_sounds_enabled,
)
from ._external import (
    add_trusted_domain,
    get_trusted_domains,
    is_trusted_url,
    remove_trusted_domain,
    set_trusted_domains,
)
from . import animation
from .animation import (
    Animation,
    animate,
    call,
    cancel_animations,
    cubic_bezier,
    fade_in,
    fade_out,
    parallel,
    pop,
    pulse,
    sequence,
    shake,
    slide_in,
    slide_out,
    spring,
    steps,
    tween,
    wait,
)
from ._frames import Frame
from ._icons import icon, icon_names, icon_path
from ._notify import (
    Notification,
    NotificationServer,
    Urgency,
    notification_capabilities,
    notification_server,
    notify,
)
from ._on import bind, on
from ._tray import Menu, MenuItem, Submenu, Tray, TrayEvent
from ._window import Window
from .dialog import Dialog

create_task = _aio.spawn
call_soon_threadsafe = _aio.call_soon_threadsafe

#: Variables available in every template (and, with ``Window.render``, every partial).
globals = _app.template_globals

#: The saved settings (``settings.define(...)``, ``settings["key"]``).
settings = _settings_module.instance

add_stylesheet = _assets.add_stylesheet
add_css = _assets.add_css
set_dev = _app.set_dev
is_dev = _app.is_dev


def quit():
    """Close every window, tray and notification; :func:`run` returns."""
    _notify._close_all()
    _tray._hide_all()
    _quit()


def run(renderer="auto", *, dev=None, until=None):
    """Open the windows and run until the last one is closed or :func:`quit` is called.
    With a shown :class:`Tray` it keeps running without windows, until :func:`quit` or until the
    tray is hidden. Trays are removed when it returns.

    ``renderer``: ``"auto"`` (the CPU renderer for now: it benchmarked faster, see examples/dev/benchmark),
    ``"vulkan"`` (no fallback) or ``"cpu"``.
    ``dev=True`` turns dev mode on (see :func:`set_dev`; call that earlier to also check the
    pages of windows created before ``run()``).

    In headless mode (:mod:`htmldesk.testing`) this returns as soon as nothing is left to do, or,
    with ``until=``, once ``until()`` is true (time is simulated).
    """
    if dev is not None:
        _app.set_dev(dev)
    if _app.headless:
        from . import testing

        testing._run(until)
        return
    if until is not None:
        raise ValueError("until= works only in headless mode (htmldesk.testing)")
    try:
        _run(renderer)
    finally:
        _tray._hide_all()  # nobody would answer the menu any more
        _notify._close_all()
        animation._clear()  # animations do not outlive the window loop


def set_app_id(app_id):
    """Name this application: the Wayland app id / X11 window class (match your ``.desktop``
    file so the desktop shows the right icon), and the folder for saved settings
    (``$XDG_CONFIG_HOME/<app id>/settings.toml``). Call it first, before ``settings.define``
    and before creating windows."""
    if not isinstance(app_id, str) or not app_id.strip() or "/" in app_id or app_id in (".", ".."):
        raise ValueError("the app id must be a non-empty name without '/', e.g. 'org.example.notes'")
    _app.app_id = app_id
    _native._set_app_id(app_id)
    settings._use_app_id()


def set_icon(path):
    """The icon of every window that has none of its own (a PNG or SVG file). ``None`` goes back to the built-in penguin."""
    _native._set_default_icon(None if path is None else str(_Path(path)))
    _tray._refresh()


def set_theme(name):
    """Switch every window to a theme: ``"light"``, ``"dark"``, ``"system"`` (follow the
    desktop) or any name your CSS defines with ``:root[data-theme="name"]``. Saved with the
    settings."""
    if not isinstance(name, str) or not name:
        raise TypeError("the theme must be a name (str)")
    settings["theme"] = name


def get_theme():
    """The theme that was set (may be ``"system"``)."""
    return settings["theme"]


def effective_theme():
    """The theme in use right now (``"system"`` resolved to light or dark)."""
    return _theme.effective()


def add_event_listener(types, callback, once=False):
    """Listen for app-wide events: ``EventType.THEME_CHANGED`` and ``EventType.SETTING_CHANGED``."""
    items = [types] if isinstance(types, EventType) else list(types)
    if not callable(callback):
        raise TypeError("the event handler must be callable")
    for kind in items:
        if kind not in (EventType.THEME_CHANGED, EventType.SETTING_CHANGED):
            raise ValueError(f"{kind} is a window or element event: use window.add_event_listener")
        if not any(k is kind and cb is callback for k, cb, _ in _app.listeners):
            _app.listeners.append((kind, callback, once))


def remove_event_listener(types, callback):
    items = [types] if isinstance(types, EventType) else list(types)
    _app.listeners[:] = [e for e in _app.listeners if not (e[0] in items and e[1] is callback)]


if _os.environ.get("HTMLDESK_HEADLESS", "").lower() in ("1", "true", "yes", "on"):
    from . import testing as _testing

    _testing._enable_for_process()

__all__ = [
    "Animation",
    "animate",
    "animation",
    "call",
    "cancel_animations",
    "cubic_bezier",
    "fade_in",
    "fade_out",
    "parallel",
    "pop",
    "pulse",
    "sequence",
    "shake",
    "slide_in",
    "slide_out",
    "spring",
    "steps",
    "tween",
    "wait",
    "Notification",
    "NotificationServer",
    "Urgency",
    "notification_capabilities",
    "notification_server",
    "notify",
    "Menu",
    "MenuItem",
    "Submenu",
    "Tray",
    "TrayEvent",
    "AppEvent",
    "Dialog",
    "Element",
    "Event",
    "EventType",
    "Frame",
    "TemplateError",
    "View",
    "Sound",
    "SoundError",
    "SystemSound",
    "Window",
    "add_css",
    "add_event_listener",
    "add_stylesheet",
    "bind",
    "call_soon_threadsafe",
    "add_trusted_domain",
    "create_task",
    "effective_theme",
    "get_theme",
    "get_trusted_domains",
    "is_trusted_url",
    "remove_trusted_domain",
    "set_trusted_domains",
    "globals",
    "icon",
    "icon_names",
    "icon_path",
    "is_dev",
    "on",
    "quit",
    "remove_event_listener",
    "run",
    "active_renderer",
    "app_dir",
    "audio_info",
    "find_system_sound",
    "frame_log",
    "get_volume",
    "play_sound",
    "play_system_sound",
    "set_app_dir",
    "set_volume",
    "style",
    "system_sound_theme",
    "system_sounds_enabled",
    "set_app_id",
    "set_dev",
    "set_icon",
    "set_theme",
    "settings",
]
