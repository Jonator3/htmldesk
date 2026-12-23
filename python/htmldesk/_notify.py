"""Desktop notifications: ``Notification``, ``notify()`` and what the user does with them.

The objects live here; the native side (``src/notify.rs``) talks to
``org.freedesktop.Notifications``. In headless mode nothing is sent and
:mod:`htmldesk.testing` plays the server.
"""

import enum
import html
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from . import _aio, _app, _native, _sound, _system_sounds, _theme, _tray
from ._system_sounds import SystemSound


class Urgency(enum.IntEnum):
    """How urgent a notification is. Desktops keep ``CRITICAL`` ones on screen."""

    LOW = 0
    NORMAL = 1
    CRITICAL = 2


#: Shown notifications by the server's id (this keeps them alive, like open windows).
_shown: "dict[int, Notification]" = {}
#: The stand-in server of a test session (set by :mod:`htmldesk.testing`).
_fake = None
#: There was a window or a tray while an answer was waited for.
_had_host = False

_CLOSE_REASONS = {"1": "expired", "2": "dismissed", "3": "closed"}


@dataclass
class _Spec:
    replaces: int
    app_name: str
    title: str
    body: str
    actions: "list[str]"
    urgency: int
    expire: int
    category: "str | None"
    desktop_entry: "str | None"
    sound_name: "str | None"
    suppress_sound: bool
    resident: bool
    icon: "tuple[bytes, bool] | None"


class _Server:
    """The desktop's notification server."""

    def send(self, spec):
        return _native._notify_send(spec)

    def close(self, ident):
        _native._notify_close(ident)

    def capabilities(self):
        return _native._notify_capabilities()

    def info(self):
        return _native._notify_server()


_real = _Server()


def _server():
    """``None`` when there can be no notifications."""
    if os.environ.get("HTMLDESK_NOTIFY", "").lower() in ("null", "off", "0"):
        return None
    if _app.headless:
        return _fake
    return _real


@dataclass(frozen=True)
class NotificationServer:
    name: str
    vendor: str
    version: str
    spec_version: str


def notification_capabilities():
    """What the desktop's notification server can do, as a set of names from the specification
    (``"actions"``, ``"body-markup"``, ``"persistence"``, ``"sound"``, ...). Empty without one."""
    server = _server()
    if server is None:
        return set()
    try:
        return set(server.capabilities())
    except RuntimeError:
        return set()


def notification_server():
    """The server's ``name``, ``vendor``, ``version`` and ``spec_version``, or ``None``."""
    server = _server()
    if server is None:
        return None
    try:
        return NotificationServer(*server.info())
    except RuntimeError:
        return None


def _str(value, what):
    if not isinstance(value, str):
        raise TypeError(f"{what} must be a str, not {type(value).__name__}")
    return value


def _actions(value):
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise TypeError("actions must be a dict: label -> value returned when chosen")
    for label in value:
        if not _str(label, "an action label"):
            raise ValueError("an action label must not be empty")
    return dict(value)


def _urgency(value):
    if not isinstance(value, Urgency):
        raise TypeError("urgency must be Urgency.LOW, NORMAL or CRITICAL")
    return value


def _timeout(value):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError("timeout must be a number of seconds or None")
    if not 0 <= value <= 2_000_000:
        raise ValueError("timeout must be 0 (stays) or a positive number of seconds")
    return float(value)


def _icon(value):
    """Like a tray icon, but a relative path starts at the app folder."""
    if value is not None and isinstance(value, (str, Path)) and str(value) not in _tray._icons.icon_names():
        path = Path(value).expanduser()
        if not path.is_absolute():
            value = _sound.app_dir() / path
    return _tray._icon(value)


def _sound_of(value):
    """``None``, a system sound's name, or a ``Sound`` for a file."""
    if value is True:
        return SystemSound.MESSAGE_NEW.value
    if value is False or value is None:
        return None
    if isinstance(value, SystemSound):
        return value.value
    if isinstance(value, Path) or (isinstance(value, str) and ("/" in value or "." in value)):
        return _sound.Sound(value)
    if isinstance(value, str):
        return _system_sounds._name(value)
    raise TypeError("sound must be True, False, a SystemSound, a sound name or a file")


class Notification:
    """A desktop notification::

        n = Notification("New message", "Are we still on?", actions={"Reply": "reply"})
        choice = await n.show()          # "reply", or None (closed, expired, dismissed)

    ``actions`` maps each button's label to the value ``show()`` gives for it. ``default`` is the
    value for a click on the notification itself. ``timeout`` is in seconds (``None``: the
    desktop's choice, 0: stays until closed). ``icon`` is a default icon's name or a PNG / SVG
    file in the app folder (``None``: the app's icon). ``sound`` is ``True`` (the desktop's "new
    message" sound), ``False``, a ``SystemSound``, a sound name or a sound file.

    Use it on the GUI thread (from other threads: ``htmldesk.call_soon_threadsafe``).
    """

    def __init__(
        self,
        title,
        body="",
        *,
        icon=None,
        actions=None,
        default=None,
        urgency=Urgency.NORMAL,
        timeout=None,
        sound=True,
        markup=False,
        category=None,
        resident=False,
    ):
        self._title = _str(title, "the title")
        self._body = _str(body, "the body")
        self._icon = _icon(icon)
        self._actions = _actions(actions)
        self._default = default
        self._urgency = _urgency(urgency)
        self._timeout = _timeout(timeout)
        self._sound = _sound_of(sound)
        self._markup = bool(markup)
        self._category = None if category is None else _str(category, "category")
        self._resident = bool(resident)
        self._id = None
        self._closed = False
        self._answered = True
        self._future = None
        self._callback = None
        self._close_listeners = []

    def __repr__(self):
        state = "shown" if self.shown else "closed" if self.closed else "new"
        return f"<Notification {self._title!r} {state}>"

    title = property(lambda self: self._title)
    body = property(lambda self: self._body)
    icon = property(lambda self: None if self._icon is None else self._icon.source)
    actions = property(lambda self: dict(self._actions))
    default = property(lambda self: self._default)
    urgency = property(lambda self: self._urgency)
    timeout = property(lambda self: self._timeout)
    resident = property(lambda self: self._resident)

    @property
    def shown(self):
        """The server has it (on screen or in the desktop's notification list)."""
        return self._id is not None

    @property
    def closed(self):
        """It was shown and is gone."""
        return self._closed

    def on_close(self, callback):
        """Call ``callback(reason)`` when it goes: ``"action"``, ``"dismissed"``, ``"expired"``
        or ``"closed"`` (by the app)."""
        if not callable(callback):
            raise TypeError("callback must be callable")
        self._close_listeners.append(callback)

    def show(self, callback=None):
        """Show it. ``await n.show()`` gives the chosen action's value, or ``None``.

        From code that is not ``async``, pass ``callback=fn``: ``fn(value)`` is called when it is
        answered or gone. Shown again while still there, it is replaced, not doubled.
        Without a notification server the answer is ``None`` at once.
        """
        if callback is not None and not callable(callback):
            raise TypeError("callback must be callable")
        if self._answered:
            self._answered, self._future, self._callback = False, None, None
        if callback is not None:
            self._callback = callback
        elif self._future is None:
            self._future = _aio.loop().create_future()
        future = self._future
        self._send(sound=True)
        if callback is None:
            return future
        return None

    def update(self, title=None, body=None, **changes):
        """Change the text (or ``icon``, ``actions``, ``default``, ``urgency``, ``timeout``);
        a shown notification is replaced, without a new sound."""
        allowed = {"icon": _icon, "actions": _actions, "default": lambda v: v,
                   "urgency": _urgency, "timeout": _timeout}
        unknown = set(changes) - set(allowed)
        if unknown:
            raise TypeError(f"update() cannot change {', '.join(sorted(unknown))}")
        values = {name: allowed[name](value) for name, value in changes.items()}
        if title is not None:
            values["title"] = _str(title, "the title")
        if body is not None:
            values["body"] = _str(body, "the body")
        for name, value in values.items():
            setattr(self, f"_{name}", value)
        if self._id is not None:
            self._send(sound=False)

    def close(self):
        """Take it away. ``show()``'s answer is ``None``."""
        if self._id is None:
            return
        server = _server()
        if server is not None:
            try:
                server.close(self._id)
            except RuntimeError as error:
                _app.warn(str(error))
        self._gone("closed")

    # --- sending --------------------------------------------------------------------------
    def _text(self, capabilities):
        if "body-markup" in capabilities:
            return self._body if self._markup else html.escape(self._body, quote=False)
        if self._markup:  # this server would show the tags
            return html.unescape(re.sub(r"<[^<>]*>", "", self._body))
        return self._body

    def _spec(self, capabilities, sound):
        actions = []
        if "actions" in capabilities:
            if self._default is not None:
                actions += ["default", "Open"]
            for index, label in enumerate(self._actions):
                actions += [str(index), label]
        sound_name, play = None, None
        if sound and self._sound is not None and _system_sounds.system_sounds_enabled():
            if isinstance(self._sound, str) and "sound" in capabilities:
                sound_name = self._sound
            else:
                play = self._sound
        color = "#eff0f1" if _theme.effective() == "dark" else "#232629"
        spec = _Spec(
            replaces=self._id or 0,
            app_name=_app.app_id or Path(sys.argv[0] or "python").stem or "python",
            title=self._title,
            body=self._text(capabilities),
            actions=actions,
            urgency=int(self._urgency),
            expire=-1 if self._timeout is None else round(self._timeout * 1000),
            category=self._category,
            desktop_entry=_app.app_id,
            sound_name=sound_name,
            suppress_sound=sound_name is None,
            resident=self._resident,
            icon=None if self._icon is None else self._icon.load(color),
        )
        return spec, play

    def _send(self, sound):
        server = _server()
        if server is None:
            self._unavailable("notifications are switched off or there is no server")
            return
        capabilities = notification_capabilities()
        spec, play = self._spec(capabilities, sound)
        try:
            ident = server.send(spec)
        except RuntimeError as error:
            self._unavailable(str(error))
            return
        if self._id is not None and self._id != ident:
            _shown.pop(self._id, None)
        self._id, self._closed = ident, False
        _shown[ident] = self
        _play(play)
        _update_waiting()

    def _unavailable(self, why):
        _app.warn(f"the notification {self._title!r} was not shown: {why}")
        if self._id is not None:
            _shown.pop(self._id, None)
            self._id = None
        self._answer(None)
        _update_waiting()

    # --- what happened ----------------------------------------------------------------------
    def _answer(self, value):
        if self._answered:
            return
        self._answered = True
        if self._future is not None and not self._future.done():
            self._future.set_result(value)
        if self._callback is not None:
            try:
                _aio.call_handler(self._callback, value)
            except Exception:
                _app.report_error()

    def _gone(self, reason, value=None):
        if self._id is None:
            return
        _shown.pop(self._id, None)
        self._id, self._closed = None, True
        self._answer(value)
        for callback in list(self._close_listeners):
            try:
                _aio.call_handler(callback, reason)
            except Exception:
                _app.report_error()
        _update_waiting()

    def _action(self, key):
        if key == "default":
            value = self._default
        else:
            values = list(self._actions.values())
            if not key.isdigit() or int(key) >= len(values):
                return
            value = values[int(key)]
        if self._resident:  # it stays on the desktop; only the first choice answers
            self._answer(value)
            _update_waiting()
        else:
            self._gone("action", value)


def notify(title, body="", **options):
    """Show a notification and carry on; takes :class:`Notification`'s options and returns it."""
    notification = Notification(title, body, **options)
    notification._send(sound=True)
    return notification


def _play(sound):
    if sound is None:
        return
    if isinstance(sound, str):
        _system_sounds.play_system_sound(sound)
        return
    try:
        sound.play()
    except _sound.SoundError as error:
        _app.warn(f"the notification sound was not played: {error}")


def _update_waiting():
    open_ = [n for n in _shown.values() if not n._answered]
    _native._notify_waiting(bool(open_), any(n._callback is not None for n in open_))


def _check_host():
    """With the last window and tray gone, nobody can act on an answer: close what waits.
    Returns whether something was closed."""
    global _had_host
    waiting = [n for n in _shown.values() if not n._answered]
    if not waiting:
        _had_host = False
        return False
    if _app.live_windows() or _tray._shown:
        _had_host = True
        return False
    if not _had_host:
        return False
    _had_host = False
    for notification in waiting:
        notification.close()
    return True


def _dispatch(ident, kind, value):
    if kind == "gone":  # the server restarted or ended
        for notification in list(_shown.values()):
            notification._gone("closed")
        return
    notification = _shown.get(ident)
    if notification is None:
        return  # another app's, or one that is gone already
    if kind == "action":
        notification._action(value)
    elif kind == "closed":
        notification._gone(_CLOSE_REASONS.get(value, "closed"))


def _poll():
    """Called by the window loop when something happened to a notification."""
    for event in _native._take_notify_events():
        try:
            _dispatch(*event)
        except Exception:
            _app.report_error()


def _close_all():
    """The app ends: close its notifications; ``resident`` ones are left on the desktop."""
    for notification in list(_shown.values()):
        if notification._resident:
            notification._gone("closed")
        else:
            notification.close()
