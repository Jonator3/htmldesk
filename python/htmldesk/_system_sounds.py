"""System sounds: the desktop's own event sounds (freedesktop sound theme and naming spec).

Looked up here, played by the same engine as app sounds. Nothing is played (no error) when
the theme has no such sound, when event sounds are switched off, or when there is no audio.
"""

import configparser
import enum
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from . import _app, _native

_EXTENSIONS = (".oga", ".ogg", ".wav", ".flac")


class SystemSound(str, enum.Enum):
    """Event sounds named by the freedesktop sound naming spec."""

    BELL = "bell"
    ERROR = "dialog-error"
    WARNING = "dialog-warning"
    INFORMATION = "dialog-information"
    QUESTION = "dialog-question"
    MESSAGE_NEW = "message-new-instant"
    COMPLETE = "complete"
    ATTENTION = "window-attention"
    ALARM = "alarm-clock-elapsed"
    PHONE_INCOMING = "phone-incoming-call"
    TRASH_EMPTY = "trash-empty"
    SCREEN_CAPTURE = "screen-capture"
    DEVICE_ADDED = "device-added"
    DEVICE_REMOVED = "device-removed"
    BATTERY_LOW = "battery-low"
    POWER_PLUG = "power-plug"
    POWER_UNPLUG = "power-unplug"
    SERVICE_LOGIN = "service-login"
    SERVICE_LOGOUT = "service-logout"

    def __str__(self):
        return self.value


def _name(sound):
    if isinstance(sound, SystemSound):
        return sound.value
    if isinstance(sound, str) and sound and "/" not in sound and "." not in sound:
        return sound
    raise TypeError(
        "a system sound is a SystemSound member or a name from the freedesktop sound "
        f"naming spec such as 'bell', not {sound!r}"
    )


# --- where the sounds are -----------------------------------------------------------------------


def _search_dirs():
    override = os.environ.get("HTMLDESK_SOUND_DIRS")
    if override:
        return [Path(p) for p in override.split(os.pathsep) if p]
    home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    dirs = [home / "sounds"]
    data = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    dirs += [Path(d) / "sounds" for d in data.split(":") if d]
    return dirs


def _ini(path):
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read(path, encoding="utf-8")
    except (configparser.Error, OSError, UnicodeDecodeError):
        return None
    return parser


def _config_home():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


def _gsettings(key):
    if not shutil.which("gsettings"):
        return None
    try:
        out = subprocess.run(
            ["gsettings", "get", "org.gnome.desktop.sound", key],
            capture_output=True, text=True, timeout=1.5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip().strip("'") if out.returncode == 0 else None


def _truthy(text):
    return str(text).strip().lower() in ("1", "true", "yes", "on")


def _desktop():
    return os.environ.get("XDG_CURRENT_DESKTOP", "").upper()


_cache: dict[str, tuple[float, Any]] = {}


def _settings():
    """``(theme, enabled)`` from the desktop's settings; cached for a few seconds."""
    now = time.monotonic()
    hit = _cache.get("settings")
    if hit and now - hit[0] < 5:
        return hit[1]

    def kde():
        ini = _ini(_config_home() / "kdeglobals")
        if ini and ini.has_option("Sounds", "theme"):
            return ini.get("Sounds", "theme"), None
        return None

    def gnome():
        theme = _gsettings("theme-name")
        events = _gsettings("event-sounds")
        if theme:
            return theme, None if events is None else _truthy(events)
        return None

    def gtk():
        ini = _ini(_config_home() / "gtk-3.0" / "settings.ini")
        if ini and ini.has_section("Settings"):
            theme = ini.get("Settings", "gtk-sound-theme-name", fallback=None)
            events = ini.get("Settings", "gtk-enable-event-sounds", fallback=None)
            if theme or events is not None:
                return theme, None if events is None else _truthy(events)
        return None

    desktop = _desktop()
    if "KDE" in desktop:
        order = (kde, gtk, gnome)
    elif "GNOME" in desktop or "UNITY" in desktop or "CINNAMON" in desktop:
        order = (gnome, gtk, kde)
    else:
        order = (gtk, kde, gnome)
    theme, enabled = None, None
    for source in order:
        found = source()
        if not found:
            continue
        theme = theme or found[0]
        enabled = found[1] if enabled is None else enabled
    if "KDE" in desktop:
        # KDE has no global "event sounds" switch (it is per application in the notification
        # settings), and the GTK/GNOME flags only describe GTK apps, which are often left at
        # "off" on a Plasma desktop. Trust only an explicit HTMLDESK_SOUND_EVENTS there.
        enabled = True
    result = (theme or "freedesktop", True if enabled is None else enabled)
    _cache["settings"] = (now, result)
    return result


def system_sound_theme():
    """The sound theme the desktop uses (``HTMLDESK_SOUND_THEME`` overrides it)."""
    return os.environ.get("HTMLDESK_SOUND_THEME") or _settings()[0]


def system_sounds_enabled():
    """False when the desktop has event sounds switched off (``HTMLDESK_SOUND_EVENTS=0`` too)."""
    env = os.environ.get("HTMLDESK_SOUND_EVENTS")
    if env is not None:
        return _truthy(env)
    return _settings()[1]


def _theme_chain(first, dirs):
    """The theme and everything it inherits from, ending at ``freedesktop``."""
    chain, queue = [], [first]
    while queue:
        theme = queue.pop(0)
        if theme in chain:
            continue
        chain.append(theme)
        for base in dirs:
            ini = _ini(base / theme / "index.theme")
            if ini and ini.has_option("Sound Theme", "Inherits"):
                queue += [t.strip() for t in ini.get("Sound Theme", "Inherits").split(",") if t.strip()]
                break
    if "freedesktop" not in chain:
        chain.append("freedesktop")
    return chain


def _theme_subdirs(theme, dirs):
    for base in dirs:
        ini = _ini(base / theme / "index.theme")
        if ini and ini.has_option("Sound Theme", "Directories"):
            listed = [d.strip() for d in ini.get("Sound Theme", "Directories").split(",") if d.strip()]
            if listed:
                return listed
    return ["stereo"]


def find_system_sound(sound):
    """The file for a system sound in the current theme (or one it inherits from), or ``None``."""
    name = _name(sound)
    dirs = _search_dirs()
    names = [name]
    while "-" in names[-1]:  # message-new-instant, then message-new, then message
        names.append(names[-1].rsplit("-", 1)[0])
    for theme in _theme_chain(system_sound_theme(), dirs):
        subdirs = _theme_subdirs(theme, dirs)
        for candidate in names:
            for base in dirs:
                for sub in subdirs:
                    for ext in _EXTENSIONS:
                        path = base / theme / sub / (candidate + ext)
                        if path.is_file():
                            return path
    return None


def play_system_sound(sound, *, volume=1.0):
    """Play one of the desktop's event sounds. Returns whether a sound was started: it is
    ``False`` (and nothing breaks) when event sounds are off, the theme has no such sound, or
    there is no audio output. Dev mode says which."""
    name = _name(sound)
    if _app.sound_hook is not None and _app.sound_hook(name):
        return True
    if not system_sounds_enabled():
        _app.warn(f"system sound {name!r}: event sounds are switched off on this desktop")
        return False
    path = find_system_sound(name)
    if path is None:
        _app.warn(f"system sound {name!r}: not in the {system_sound_theme()!r} sound theme")
        return False
    try:
        core = _native._Sound(str(path), False, float(volume))
        core.play()
    except (_native.SoundError, OSError) as error:
        _app.warn(f"system sound {name!r}: {error}")
        return False
    return True
