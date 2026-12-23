# Packaging your app

How to give a finished app to other people. The examples use this project:

```
notes/
  app.py            htmldesk.run() at the end
  views/index.html
  sounds/click.wav
```

## Before you start

- **Licence.** htmldesk is under the GPL, version 3 or later. An app that uses it and is passed on must be released
  under a compatible licence, with its source. Ship htmldesk's `LICENSE` and `THIRD-PARTY-LICENSES.md` with it; they are in
  the `htmldesk-*.dist-info/licenses` folder of the installed package, and the methods below include that folder.
- **Find files relative to the code**, not to the current folder: `Window(Path(__file__).parent / "views", ...)`.
- **Set an app id** with `htmldesk.set_app_id("org.example.notes")`, and give the `.desktop` file the same name
  (`org.example.notes.desktop`). That ties the window, its icon and [notifications](notifications.md) to the app and gives the
  [settings](themes-settings.md#settings) a folder.
- **What the user's system must have:** Linux with Wayland or X11 client libraries and xkbcommon, which every desktop
  has. Sound, tray and notifications use what the desktop offers and are optional.

| Method | The user needs | Tried |
|---|---|---|
| [Python package](#python-package) | Python 3.10 and `pip` or `pipx` | yes |
| [PyInstaller](#pyinstaller) | nothing | yes |
| [AppImage](#appimage) | nothing; one file to download | yes |
| [Flatpak](#flatpak) | Flatpak | no, a starting point |

"Tried" means: built and started on a virtual X11 display, with a view, icons, a dialog, an animation and an app sound (on the
silent device).

## Python package

Put the app into a package, with its views inside:

```
pyproject.toml
src/notes/__init__.py
src/notes/app.py         with a function main()
src/notes/views/
src/notes/sounds/
```

```toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "notes-example"
version = "1.0.0"
dependencies = ["htmldesk"]

[project.gui-scripts]
notes = "notes.app:main"

[tool.hatch.build.targets.wheel]
packages = ["src/notes"]
```

```python
def main():
    htmldesk.set_app_dir(Path(__file__).parent)      # sounds: the started script is not in this folder
    htmldesk.set_app_id("org.example.notes")
    Main()
    htmldesk.run()
```

`pipx install .` (or `pip install .`) then gives the command `notes`.

## PyInstaller

```bash
pip install pyinstaller htmldesk
pyinstaller --windowed --name notes --collect-all htmldesk \
    --add-data views:views --add-data sounds:sounds app.py
dist/notes/notes
```

- `--collect-all htmldesk` is needed: it brings the default icons and the modules the native part loads.
- `--add-data` once for each folder of your own. `Path(__file__).parent` and `htmldesk.app_dir()` point to the right place
  in the finished program.
- The result is the folder `dist/notes` (about 80 MB, Python included). With `--onefile` it is one file of about 32 MB that
  unpacks itself at every start.
- Build on the oldest system you want to support: the program needs the same or a newer glibc.

## AppImage

An AppImage is the PyInstaller folder in one file. Build that first, then:

```bash
mkdir -p Notes.AppDir
cp -r dist/notes Notes.AppDir/app
cp icon.svg Notes.AppDir/org.example.notes.svg

cat > Notes.AppDir/org.example.notes.desktop <<'EOF'
[Desktop Entry]
Type=Application
Name=Notes
Exec=notes
Icon=org.example.notes
Categories=Utility;
EOF

cat > Notes.AppDir/AppRun <<'EOF'
#!/bin/sh
exec "$(dirname "$(readlink -f "$0")")/app/notes" "$@"
EOF
chmod +x Notes.AppDir/AppRun

ARCH=x86_64 ./appimagetool-x86_64.AppImage Notes.AppDir Notes-x86_64.AppImage
```

[appimagetool](https://github.com/AppImage/appimagetool/releases) is a download. The result was about 31 MB.

## Flatpak

**Not tried yet:** a starting point. It installs the [Python package](#python-package) from above. Flatpak builds
have no network, so download the wheels first, for the Python version of the runtime:

```bash
pip wheel --wheel-dir wheels .          # your app, and htmldesk from PyPI
```

`org.example.notes.yml`:

```yaml
id: org.example.notes
runtime: org.freedesktop.Platform
runtime-version: '25.08'
sdk: org.freedesktop.Sdk
command: notes
finish-args:
  - --socket=wayland
  - --socket=fallback-x11
  - --share=ipc
  - --device=dri
  - --socket=pulseaudio                             # sound
  - --talk-name=org.freedesktop.Notifications       # notifications
  - --talk-name=org.kde.StatusNotifierWatcher       # tray
modules:
  - name: notes
    buildsystem: simple
    build-commands:
      - pip3 install --no-index --find-links=wheels --prefix=/app notes-example
      - install -Dm644 org.example.notes.desktop -t /app/share/applications
      - install -Dm644 org.example.notes.svg -t /app/share/icons/hicolor/scalable/apps
    sources:
      - type: dir
        path: .
```

```bash
flatpak-builder --user --install --force-clean build org.example.notes.yml
flatpak run org.example.notes
```

Whether the tray icon appears from inside the sandbox is open. Desktop settings such as the sound theme may not be
visible there.

## Checking the result

Start the package on another machine or in a fresh user account, away from your project folder: a missing
`--add-data` shows only there. In CI, `HTMLDESK_HEADLESS=1 ./notes` starts it without a display and returns when the first
page is built ([details](testing.md#three-ways-to-start)).

Next: [Testing your app](testing.md).
