# htmldesk

**Alpha.** Build desktop GUIs for Python with HTML and CSS.

Every screen is an HTML file (with Jinja templates), nested screens are `<iframe>`s, and Python functions
answer events and change the page directly. The page is drawn natively with [Blitz](https://github.com/DioxusLabs/blitz)
inside its own window: no browser, no web server, no JavaScript, and nothing is loaded from outside the app
folder. Linux only for now.

- Views are HTML files with templates, themes (light and dark), saved settings and global stylesheets
- Python event handlers (`@on`), sync or `async def`, and the full element API (`inner_text`, `class_list`, `style`, ...)
- A `<md>` tag for GitHub-flavoured markdown
- Animations from Python (`animate()`, easings, sequences), running in the native core
- Sound, dialogs, several windows
- Tests without a display (`htmldesk.testing`)
- A system tray icon with a menu built in Python ([docs/tray.md](https://github.com/Jonator3/htmldesk/blob/main/docs/tray.md))
- Desktop notifications with buttons answered in Python ([docs/notifications.md](https://github.com/Jonator3/htmldesk/blob/main/docs/notifications.md))

## Install

```bash
pip install htmldesk
```

You need Linux (Wayland or X11) and Python 3.10 or newer. The ready-made package is for x86-64 and 64-bit ARM; on other machines `pip`
builds from source, which needs Rust. Details, optional system parts and troubleshooting:
[docs/installation.md](https://github.com/Jonator3/htmldesk/blob/main/docs/installation.md).

## Usage

`views/main.html`:

```html
<h1>Hello {{ name }}</h1>
<button id="count">Clicked 0 times</button>
```

`app.py`:

```python
from pathlib import Path

import htmldesk
from htmldesk import EventType, Window, on


class Main(Window):
    def __init__(self):
        super().__init__(Path(__file__).parent / "views", "main.html",
                         title="Hello", data={"name": "Ada"})
        self.clicks = 0

    @on(EventType.CLICK, "count")                 # by element id
    def count(self, e):
        self.clicks += 1
        self["count"].inner_text = f"Clicked {self.clicks} times"


if __name__ == "__main__":
    Main()
    htmldesk.run()
```

Where to go next (all in [docs/](https://github.com/Jonator3/htmldesk/blob/main/docs/index.md)):

| | |
|---|---|
| [First program](https://github.com/Jonator3/htmldesk/blob/main/docs/first-program.md) | a task list, step by step (`examples/first_app/`) |
| [Concepts](https://github.com/Jonator3/htmldesk/blob/main/docs/concepts.md) | how views, windows, events and the DOM fit together |
| [Windows and dialogs](https://github.com/Jonator3/htmldesk/blob/main/docs/windows.md) | `Window`, `Dialog`, `run()`, window options |
| [Views and templates](https://github.com/Jonator3/htmldesk/blob/main/docs/templates.md) | templates, CSS, images, what loads from where |
| [Supported HTML and CSS](https://github.com/Jonator3/htmldesk/blob/main/docs/html-css.md) | which elements and CSS properties work, and what to use instead |
| [Default icons](https://github.com/Jonator3/htmldesk/blob/main/docs/icons.md) | the shipped icons, `htmldesk.icon()`, `{{ icons.name }}` |
| [Events](https://github.com/Jonator3/htmldesk/blob/main/docs/events.md) | `@on`, `Event` fields, async handlers, forms, drag and drop |
| [Elements and styles](https://github.com/Jonator3/htmldesk/blob/main/docs/elements.md) | the element API and `Style` |
| [Nested views and navigation](https://github.com/Jonator3/htmldesk/blob/main/docs/frames.md) | `<iframe>`, links, `navigate()`, history |
| [Markdown](https://github.com/Jonator3/htmldesk/blob/main/docs/markdown.md) | the `<md>` tag and markdown dialogs |
| [Animations](https://github.com/Jonator3/htmldesk/blob/main/docs/animation.md) | `animate()`, easings, sequences, presets |
| [Themes and settings](https://github.com/Jonator3/htmldesk/blob/main/docs/themes-settings.md) | light/dark, CSS variables, saved settings |
| [Sound](https://github.com/Jonator3/htmldesk/blob/main/docs/sound.md) | app sounds and desktop system sounds |
| [System tray](https://github.com/Jonator3/htmldesk/blob/main/docs/tray.md) | `Tray`, its menu, keeping an app running without windows |
| [Notifications](https://github.com/Jonator3/htmldesk/blob/main/docs/notifications.md) | `notify()`, `Notification`, buttons |
| [Testing your app](https://github.com/Jonator3/htmldesk/blob/main/docs/testing.md) | headless windows, simulated input and time (`htmldesk.testing`) |
| [Packaging your app](https://github.com/Jonator3/htmldesk/blob/main/docs/packaging.md) | Python package, PyInstaller, AppImage, Flatpak |
| [Roadmap](https://github.com/Jonator3/htmldesk/blob/main/docs/roadmap.md) | what exists, what is planned, known limits |

More programs to read and run are in [`examples/`](https://github.com/Jonator3/htmldesk/tree/main/examples) (`first_app`, `navigation`, `markdown`, `animation`,
`testing`).

## Development

Build from source and run the tests (Rust 1.96 or newer, [details](https://github.com/Jonator3/htmldesk/blob/main/docs/installation.md#from-source)):

```bash
git clone https://github.com/Jonator3/htmldesk.git && cd htmldesk
python -m venv .venv && source .venv/bin/activate
pip install maturin
maturin develop --release                     # after every change to Rust code (src/); Python files are used directly
python -m unittest discover -s tests          # headless tests, including the docs checks
tests/gui/run.sh                              # real windows in a virtual display (needs xvfb, xdotool, python-xlib)
```

- Dev mode (`htmldesk.run(dev=True)` or `HTMLDESK_DEV=1`), environment variables, debug helpers and the
  development examples in `examples/dev/`: [docs/development.md](https://github.com/Jonator3/htmldesk/blob/main/docs/development.md).
- Docs are part of the change: when behaviour changes, edit the matching page in `docs/` in the same commit.
  `python -m unittest tests.test_docs` fails on broken links and anchors.
- Layout: `src/` Rust core (PyO3 extension `htmldesk._native`), `python/htmldesk/` Python package,
  `docs/`, `examples/`, `tests/`. `vendor/` holds patched copies of four crates (marked `htmldesk patch` in the
  source): three of Blitz (a present mode that does not lag on window resize; a scroll thumb for `<textarea>`, keyboard
  use of controls, list markers, `<details>`, button labels, scrolled boxes and emptied elements; form field rules, placeholder and alt text; selects, sliders, bars, tooltips, captions and moving GIFs), and `alsa-sys` (loads the system's sound library on first use).
- Type stubs for the native classes are in `python/htmldesk/_native.pyi`; the package ships `py.typed`.

### Commit messages

Commits follow [Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/):

```
<type>[optional scope][!]: <description>

[optional body]

[optional footer(s)]
```

Types: `feat` (new feature), `fix` (bug fix), `docs`, `style`, `refactor`, `perf`, `test`, `build`, `ci`,
`chore`, `revert`. A breaking change is marked with `!` after the type or scope, or with a `BREAKING CHANGE:`
footer. Examples:

```
feat(animation): add pause and resume
fix(events): deliver LINK_CLICKED once per click
docs: describe the tray icon API
feat!: rename Window.show() to Window.open()
```

## License

htmldesk is free software under the [GNU General Public License, version 3 or later](https://github.com/Jonator3/htmldesk/blob/main/LICENSE) (`GPL-3.0-or-later`):
you may use, change and share it, and an application that uses htmldesk and is passed on to others must be
released under the GPL as well, with its source. The licences of the bundled third-party code (Rust crates,
fonts, highlighting data) are listed in [THIRD-PARTY-LICENSES.md](https://github.com/Jonator3/htmldesk/blob/main/THIRD-PARTY-LICENSES.md); all of them are compatible with the GPL.
