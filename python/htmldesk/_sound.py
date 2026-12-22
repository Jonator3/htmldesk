"""App sounds: ``Sound``, ``play_sound`` and the master volume.

The engine is in Rust (rodio): it plays on its own thread, so a busy handler does not make
the sound stutter, and several sounds can play at once.
"""

import asyncio
import sys
from pathlib import Path

from . import _app, _native
from ._native import SoundError

_app_dir = None


def set_app_dir(path):
    """The folder sounds are loaded from (relative paths start here, and files outside it are
    refused). Default: the folder of the script that was started, else the working folder."""
    global _app_dir
    folder = Path(path).expanduser().resolve()
    if not folder.is_dir():
        raise NotADirectoryError(str(folder))
    _app_dir = folder


def app_dir():
    """The folder sounds are loaded from."""
    if _app_dir is not None:
        return _app_dir
    main = getattr(sys.modules.get("__main__"), "__file__", None)
    if main:
        return Path(main).resolve().parent
    return Path.cwd().resolve()


def _resolve(path, anywhere):
    if not isinstance(path, (str, Path)):
        raise TypeError(f"the sound path must be a str or Path, not {type(path).__name__}")
    base = app_dir()
    full = (base / Path(path).expanduser()).resolve()  # an absolute path replaces `base`
    if not anywhere and not full.is_relative_to(base):
        raise ValueError(
            f"{str(path)!r} is outside the app folder ({base}); sounds are only loaded from "
            "there. Pass anywhere=True to play a file the user picked."
        )
    if not full.is_file():
        raise FileNotFoundError(str(full))
    return full


def _volume(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError("volume must be a number from 0.0 to 1.0")
    if not 0.0 <= value <= 1.0:
        raise ValueError("volume must be from 0.0 to 1.0")
    return float(value)


class Sound:
    """A sound file you can play, pause and stop::

        click = htmldesk.Sound("sounds/click.ogg")
        click.play()

        music = htmldesk.Sound("sounds/music.ogg", loop=True, volume=0.5)
        music.play(); music.pause(); music.play(); music.stop()
        await music.finished        # in an async handler: waits until it has played to the end

    Formats: Ogg Vorbis, WAV, FLAC, MP3. Files are only loaded from the app folder (see
    ``set_app_dir``); ``anywhere=True`` allows a file the user chose. A bad file raises
    ``SoundError`` (a ``RuntimeError``) here, a missing one ``FileNotFoundError``; no audio
    device raises ``SoundError`` from ``play()``.
    """

    def __init__(self, path, *, loop=False, volume=1.0, anywhere=False):
        self._path = _resolve(path, anywhere)
        self._core = _native._Sound(str(self._path), bool(loop), _volume(volume))

    @property
    def path(self):
        return self._path

    def play(self):
        """Start from the beginning, or carry on when paused. Does nothing while playing."""
        if _app.sound_hook is not None and _app.sound_hook(str(self._path)):
            return
        self._core.play()

    def pause(self):
        self._core.pause()

    def stop(self):
        """Stop; the next ``play()`` starts from the beginning."""
        self._core.stop()

    @property
    def volume(self):
        return self._core.volume

    @volume.setter
    def volume(self, value):
        self._core.volume = _volume(value)

    @property
    def looping(self):
        return self._core.looping

    @property
    def duration(self):
        """Length in seconds, or ``None`` when the file does not say."""
        return self._core.duration

    @property
    def position(self):
        """Seconds played so far."""
        return self._core.position

    @property
    def playing(self):
        return self._core.playing

    @property
    def paused(self):
        return self._core.paused

    @property
    def is_finished(self):
        """True when nothing is left to play and it is not paused (never started, stopped, or
        played to the end)."""
        return self._core.finished

    @property
    def finished(self):
        """Awaitable that completes when the sound has played to the end (or was stopped)."""
        return self._wait_finished()

    async def _wait_finished(self):
        while not self._core.finished:
            await asyncio.sleep(0.02)

    def __repr__(self):
        state = "playing" if self.playing else "paused" if self.paused else "idle"
        return f"<Sound {self._path.name} {state}>"


def play_sound(path, *, volume=1.0, loop=False, anywhere=False):
    """Play a sound file once and carry on. Returns the ``Sound`` (so it can still be stopped);
    it keeps playing when you let go of it, unless ``loop=True``."""
    sound = Sound(path, loop=loop, volume=volume, anywhere=anywhere)
    sound.play()
    return sound


def set_volume(volume):
    """Master volume for every sound, 0.0 to 1.0, also those already playing."""
    _native.set_master_volume(_volume(volume))


def get_volume():
    return _native.master_volume()


def audio_info():
    """``"device"`` when sound comes out of the speakers, ``"null"`` for the silent test device
    (``HTMLDESK_AUDIO=null``), otherwise why there is no sound."""
    return _native.audio_status()
