"""Settings: defined once, saved as TOML, readable from templates, bindable to form fields."""

import json
import os
import re
import tempfile
import traceback

from . import _aio, _app
from ._events import AppEvent, EventType

_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")
_SCALARS = (bool, int, float, str)


def _coerce(key, spec, value):
    """Check ``value`` against the definition of ``key`` and return it in its final form."""
    kind = spec["type"]
    if kind is float and isinstance(value, int) and not isinstance(value, bool):
        value = float(value)
    if kind is int and isinstance(value, float) and value.is_integer():
        value = int(value)
    ok = isinstance(value, kind) and not (kind is int and isinstance(value, bool))
    if kind is list:
        ok = isinstance(value, (list, tuple)) and all(isinstance(v, _SCALARS) for v in value)
        value = list(value) if ok else value
    if not ok:
        raise TypeError(f"setting {key!r} must be {kind.__name__}, not {type(value).__name__}")
    if kind is float and (value != value or value in (float("inf"), float("-inf"))):
        raise ValueError(f"setting {key!r} must be a finite number")
    if spec["choices"] is not None and value not in spec["choices"]:
        raise ValueError(f"setting {key!r} must be one of {spec['choices']}, not {value!r}")
    return value


def _toml_dump(values):
    lines = ["# Saved by htmldesk. Edit while the app is closed.", ""]
    for key, value in values.items():
        lines.append(f"{key} = {json.dumps(value, ensure_ascii=False)}")
    return "\n".join(lines) + "\n"


def _toml_load(text):
    """Read the flat ``key = value`` files this module writes (strings, numbers, booleans,
    arrays of those). Anything else in the file is ignored."""
    values = {}
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("["):
            continue
        key, sep, raw = line.partition("=")
        key = key.strip()
        raw = raw.strip()
        if not sep or not _KEY.match(key):
            continue
        try:
            if raw.startswith("'"):  # literal string
                value = raw[1:-1] if raw.endswith("'") and len(raw) >= 2 else raw
            else:
                value = json.loads(raw)
        except ValueError:
            _app.warn(f"settings file line {number}: cannot read {raw!r}")
            continue
        values[key] = value
    return values


class Settings:
    """``htmldesk.settings``::

        settings.define("font_size", default=14)
        settings.define("sort", default="name", choices=["name", "date"])
        settings["font_size"] = 16            # checked, saved, windows notified
        print(settings["font_size"], settings.get("nope", 0))

    Values are saved to ``$XDG_CONFIG_HOME/<app id>/settings.toml`` (after
    :func:`htmldesk.set_app_id`). Without an app id they only live in memory.
    """

    def __init__(self):
        self._defs = {}
        self._values = {}
        self._stored = {}
        self._path = None
        self._css_vars = []  # (key, css variable, unit)
        self._bindings = []  # (element, key, handler)

    # --- definitions ----------------------------------------------------------------------
    def define(self, key, *, default, choices=None, type=None):
        """Declare a setting. ``type`` defaults to the type of ``default`` (bool, int, float,
        str or list). A value found in the settings file replaces the default if it fits."""
        if not isinstance(key, str) or not _KEY.match(key):
            raise ValueError(f"setting names are letters, digits, _ and -: {key!r}")
        if key in self._defs:
            raise KeyError(f"setting {key!r} is already defined")
        kind = type if type is not None else default.__class__
        if isinstance(default, tuple):
            kind = list
        if kind not in (bool, int, float, str, list):
            raise TypeError("a setting is a bool, int, float, str or list of those")
        spec = {"default": default, "choices": list(choices) if choices is not None else None, "type": kind}
        spec["default"] = _coerce(key, spec, default)
        self._defs[key] = spec
        self._values[key] = spec["default"]
        if key in self._stored:
            try:
                self._values[key] = _coerce(key, spec, self._stored[key])
            except (TypeError, ValueError) as error:
                _app.warn(f"saved value of setting {key!r} ignored: {error}")
        if key == "theme":
            from . import _theme

            _theme._refresh(announce=False)

    def _spec(self, key):
        try:
            return self._defs[key]
        except KeyError:
            raise KeyError(f"unknown setting {key!r}: define() it first") from None

    # --- access ---------------------------------------------------------------------------
    def __getitem__(self, key):
        self._spec(key)
        return self._values[key]

    def get(self, key, default=None):
        return self._values.get(key, default)

    def __setitem__(self, key, value):
        spec = self._spec(key)
        value = _coerce(key, spec, value)
        if value == self._values[key]:
            return
        self._values[key] = value
        self._save()
        if key == "theme":
            from . import _theme

            _theme._refresh()
        self._apply_css_vars()
        self._sync_bindings(key)
        _emit(EventType.SETTING_CHANGED, key=key, value=value)

    def reset(self, key):
        """Back to the default."""
        self[key] = self._spec(key)["default"]

    def __contains__(self, key):
        return key in self._defs

    def __iter__(self):
        return iter(self._defs)

    def __len__(self):
        return len(self._defs)

    def keys(self):
        return list(self._defs)

    def items(self):
        return list(self._values.items())

    def as_dict(self):
        """A copy of all values; templates see this as ``settings``."""
        return dict(self._values)

    # --- saving ---------------------------------------------------------------------------
    def _use_app_id(self):
        """``set_app_id()`` was called: find and read the settings file."""
        self._path = _app.config_dir() / "settings.toml"
        try:
            self._stored = _toml_load(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self._stored = {}
        except (OSError, UnicodeDecodeError) as error:
            _app.warn(f"cannot read {self._path}: {error}")
            self._stored = {}
        for key, spec in self._defs.items():
            if key in self._stored:
                try:
                    self._values[key] = _coerce(key, spec, self._stored[key])
                except (TypeError, ValueError) as error:
                    _app.warn(f"saved value of setting {key!r} ignored: {error}")
        from . import _theme

        _theme._refresh(announce=False)
        self._apply_css_vars()
        for key in list(self._defs):
            self._sync_bindings(key)

    def _save(self):
        if self._path is None:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            # Values that were stored but are not defined (yet) are kept.
            merged = {k: v for k, v in self._stored.items() if k not in self._defs}
            merged.update(self._values)
            fd, tmp = tempfile.mkstemp(dir=self._path.parent, prefix=".settings-")
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(_toml_dump(merged))
            os.replace(tmp, self._path)
        except OSError as error:
            _app.warn(f"cannot save settings to {self._path}: {error}")

    # --- CSS variables --------------------------------------------------------------------
    def css_var(self, key, variable, unit=""):
        """Make a setting available to CSS: ``settings.css_var("font_size", "--font-size", "px")``
        puts ``--font-size: 16px`` on every window's root element, kept up to date."""
        self._spec(key)
        if not variable.startswith("--"):
            raise ValueError("a CSS variable name starts with --")
        self._css_vars = [c for c in self._css_vars if c[1] != variable]
        self._css_vars.append((key, variable, unit))
        self._apply_css_vars()

    def css_text(self):
        parts = []
        for key, variable, unit in self._css_vars:
            value = self._values[key]
            if isinstance(value, bool):
                value = int(value)
            parts.append(f"{variable}: {value}{unit}")
        return "; ".join(parts)

    def _apply_css_vars(self):
        from . import _theme

        for window in _app.live_windows():
            _theme.apply_to_window(window)

    # --- two-way binding to form fields -----------------------------------------------------
    def _sync_bindings(self, key):
        alive = []
        for element, bound_key, handler in self._bindings:
            if bound_key == key:
                try:
                    _write_field(element, self._values[key])
                except RuntimeError:  # the element was removed from its page
                    continue
            alive.append((element, bound_key, handler))
        self._bindings = alive


def _field_kind(element):
    tag = element.tag_name.lower()
    kind = (element.get_attribute("type") or "text").lower()
    if tag == "input" and kind == "checkbox":
        return "checkbox"
    if tag == "input" and kind == "radio":
        return "radio"
    return "text"


def _write_field(element, value):
    kind = _field_kind(element)
    if kind == "checkbox":
        element.checked = bool(value)
    elif kind == "radio":
        element.checked = str(element.get_attribute("value") or "") == str(value)
    else:
        text = ("%g" % value) if isinstance(value, float) else str(value)
        if element.value != text:
            element.value = text


def _bind(element, key):
    """Element.bind_setting(key)."""
    from ._settings import instance as settings

    spec = settings._spec(key)
    tag = element.tag_name.lower()
    if tag not in ("input", "textarea"):
        raise TypeError(f"bind_setting needs an <input> or <textarea>, not <{tag}>")
    kind = _field_kind(element)
    wanted = spec["type"]

    def read():
        if kind == "checkbox":
            return bool(element.checked)
        if kind == "radio":
            return element.get_attribute("value") or ""
        text = element.value or ""
        if wanted is int:
            return int(float(text))
        if wanted is float:
            return float(text)
        if wanted is bool:
            return text.strip().lower() in ("1", "true", "yes", "on")
        return text

    def changed(event):
        if kind == "radio" and not element.checked:
            return
        try:
            settings[key] = read()
        except (TypeError, ValueError):
            # Half-typed or invalid input: leave the setting alone until the field is valid.
            if event.type is EventType.CHANGE:
                _write_field(element, settings[key])
        except Exception:
            traceback.print_exc()

    if kind == "checkbox":
        events = [EventType.CLICK, EventType.CHANGE]
    elif kind == "radio":
        events = [EventType.CLICK, EventType.CHANGE]
    else:
        events = [EventType.INPUT, EventType.CHANGE]
    element.add_event_listener(events, changed)
    settings._bindings.append((element, key, changed))
    _write_field(element, settings[key])


def _emit(type, **fields):
    """Tell every window and every app-level listener about an app event."""
    event = AppEvent(type, **fields)
    for window in _app.live_windows():
        window._emit_app_event(event)
    for kind, callback, once in list(_app.listeners):
        if kind is type:
            if once:
                _app.listeners.remove((kind, callback, once))
            try:
                _aio.call_handler(callback, event)
            except Exception:
                traceback.print_exc()


#: The one settings object (``htmldesk.settings``). ``theme`` is always defined: "light", "dark",
#: "system" (follow the desktop) or the name of a theme in your CSS.
instance = Settings()
instance.define("theme", default="system")
#: Domains whose external links and images need no confirmation (see ``htmldesk.add_trusted_domain``).
instance.define("trusted_domains", default=[], type=list)
