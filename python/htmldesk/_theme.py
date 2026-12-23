"""Themes: ``data-theme`` on every window's root element, switched live.

Colours and looks live in CSS custom properties that the stylesheet sets per theme (see the
default theme in ``_assets.py`` and ``htmldesk.add_stylesheet``), so changing the theme is one
attribute change per window, with no reload.
"""

from . import _app
from ._events import EventType

#: What the desktop prefers (``"light"`` / ``"dark"``), or None if it does not say.
_system = None


_detected: list[str | None] = []


def _detect_system():
    """The desktop's light/dark preference read from its settings (``None`` if unknown).

    Used until the window system reports one: winit does not always know it at start-up
    (KDE on Wayland), and it reports only changes after that. Order: the XDG desktop portal
    (KDE, GNOME and others), KDE's own colour scheme, GNOME's setting, the GTK theme name.
    """
    if _detected:
        return _detected[0]
    import configparser
    import os
    import re
    import subprocess
    from pathlib import Path

    def run(*cmd):
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=1).stdout
        except (OSError, subprocess.SubprocessError):
            return ""

    result = None
    out = run("gdbus", "call", "--session", "--dest", "org.freedesktop.portal.Desktop",
              "--object-path", "/org/freedesktop/portal/desktop",
              "--method", "org.freedesktop.portal.Settings.Read",
              "org.freedesktop.appearance", "color-scheme")
    match = re.search(r"uint32 (\d)", out)
    if match and match.group(1) != "0":           # 1 dark, 2 light, 0 no preference
        result = "dark" if match.group(1) == "1" else "light"
    if result is None:
        home = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        ini = configparser.ConfigParser(strict=False, interpolation=None)
        try:
            ini.read(home / "kdeglobals", encoding="utf-8")
            scheme = ini.get("General", "ColorScheme", fallback="")
            if scheme:
                result = "dark" if "dark" in scheme.lower() else "light"
            else:
                bg = ini.get("Colors:Window", "BackgroundNormal", fallback="")
                parts = [int(x) for x in bg.split(",")[:3]]
                if len(parts) == 3:
                    result = "dark" if sum(parts) / 3 < 128 else "light"
        except (configparser.Error, ValueError, OSError):
            pass
    if result is None:
        out = run("gsettings", "get", "org.gnome.desktop.interface", "color-scheme")
        if "prefer-dark" in out:
            result = "dark"
        elif "prefer-light" in out or "default" in out:
            result = "light"
    _detected.append(result)
    return result


def effective():
    """The theme name in effect: the ``theme`` setting, with ``"system"`` resolved."""
    from ._settings import instance as settings

    name = settings["theme"]
    if name == "system":
        return _system or _detect_system() or "light"
    return name


def apply_to_window(window):
    """Put the current theme and settings-based CSS variables on a window's root element."""
    try:
        root = window.view.query_selector("html")
        if root is None:
            return
        if root.get_attribute("data-theme") != effective():
            root.set_attribute("data-theme", effective())
        from ._settings import instance as settings

        style = "; ".join(p for p in (window._root_style, settings.css_text()) if p)
        if (root.get_attribute("style") or "") != style:
            if style:
                root.set_attribute("style", style)
            else:
                root.remove_attribute("style")
    except RuntimeError:
        pass  # the window's page is being replaced


_last = None


def _refresh(announce=True):
    """The theme setting or the system preference changed: restyle every window."""
    global _last
    now = effective()
    for window in _app.live_windows():
        apply_to_window(window)
    if now != _last:
        from . import _tray

        _tray._refresh()  # the colour of the default icons
    if announce and now != _last:
        from . import _settings

        _settings._emit(EventType.THEME_CHANGED, theme=now)
    _last = now


def _system_changed(name):
    """Called by the window loop when the desktop's light/dark preference is (or becomes) known."""
    global _system
    if name not in ("light", "dark") or name == _system:
        return
    _system = name
    from ._settings import instance as settings

    if settings["theme"] == "system":
        _refresh()
