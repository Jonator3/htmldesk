# Sound

Built in; needs the system's ALSA library (`libasound.so.2`, on nearly every desktop) and an audio device. The
library is loaded when the first sound is played.

## App sounds

```python
from htmldesk import Sound, play_sound
play_sound("sounds/click.wav")                      # fire and forget
s = Sound("sounds/music.ogg", loop=True, volume=0.5)
s.play(); s.pause(); s.stop()
await s.finished                                    # until it ends (never for loops)
htmldesk.set_volume(0.8)                             # master volume 0..1; get_volume()
```

- Formats: WAV, FLAC, MP3, Ogg Vorbis.
- `Sound` has `volume`, `looping`, `duration`, `position`, `playing`, `paused`, `is_finished`.
- Files load only from the **app folder** (the folder of the main script; change with
  `htmldesk.set_app_dir(path)`). `anywhere=True` opts out of that rule.
- `htmldesk.audio_info()` describes the output device. `htmldesk.app_dir()` returns the folder sounds are loaded from.
- Errors: a file that cannot be decoded and a missing audio device raise `htmldesk.SoundError` (a `RuntimeError`), a missing file `FileNotFoundError`, a path outside the app folder `ValueError`.

## System sounds

Sounds of the desktop's current freedesktop sound theme, so they match the rest of the desktop:

```python
from htmldesk import SystemSound, play_system_sound
play_system_sound(SystemSound.WARNING)
```

`SystemSound` has `BELL`, `ERROR`, `WARNING`, `INFORMATION`, `QUESTION`, `MESSAGE_NEW`, `COMPLETE`,
`ATTENTION`, `ALARM`, `PHONE_INCOMING`, `TRASH_EMPTY`, `SCREEN_CAPTURE`, `DEVICE_ADDED/REMOVED`,
`BATTERY_LOW`, `POWER_PLUG/UNPLUG`, `SERVICE_LOGIN/LOGOUT`; any freedesktop sound name (a string) also works.
`find_system_sound(name)` returns the file found, `system_sound_theme()` the theme in use,
`system_sounds_enabled()` whether the desktop has event sounds on. `Dialog(sound=...)` plays one when it opens.

## Troubleshooting

- KDE: event sounds follow *System Settings > Notifications*; the theme is read from `kdeglobals`.
  GNOME is not verified yet.
- Overrides: `HTMLDESK_SOUND_THEME=name`, `HTMLDESK_SOUND_DIRS=dir1:dir2`, `HTMLDESK_SOUND_EVENTS=0` (off).
  `HTMLDESK_AUDIO=null` uses a silent device (the tests do).

Next: [Images and animation](animation-images.md).
