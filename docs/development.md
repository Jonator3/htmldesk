# Development and testing

## Dev mode

```python
htmldesk.run(dev=True)        # or htmldesk.set_dev(True) earlier, or HTMLDESK_DEV=1
```

It prints warnings (never raises) for: `<script>` tags, `on...=` attributes, the same `id` used twice in a
page or in two views, and blocked outside addresses (`http:` and other non-local URLs). Call
`set_dev(True)` before creating windows to also check their first pages. `htmldesk.is_dev()` tells whether dev mode is on.

## Environment variables

| Variable | Effect |
|---|---|
| `HTMLDESK_DEV=1` | dev mode |
| `HTMLDESK_AUDIO=null` | silent audio device |
| `HTMLDESK_TRAY=null` | no [system tray](tray.md) icon |
| `HTMLDESK_NOTIFY=null` | no [notifications](notifications.md) |
| `HTMLDESK_HEADLESS=1` | run without a display, see [Testing](testing.md) |
| `HTMLDESK_UPDATE_SNAPSHOTS=1` | `assert_screenshot` saves new expected pictures |
| `HTMLDESK_SOUND_THEME`, `HTMLDESK_SOUND_DIRS`, `HTMLDESK_SOUND_EVENTS=0` | [system sounds](sound.md#troubleshooting) |
| `HTMLDESK_AA`, `HTMLDESK_PRESENT` | experimental rendering switches; they will be removed |

## Debug helpers

`htmldesk.active_renderer()` names the renderer in use. `htmldesk.frame_log()` returns the frames drawn since
the last call as `(gap_ms, draw_ms)` pairs. `examples/dev/benchmark/bench.py` measures DOM and drawing speed.

## Development examples

The programs in `examples/dev/` were used to develop and check each phase:

| Folder | Shows |
|---|---|
| `phase0` | events, text input |
| `phase2` | windows, dialogs, forms, async handlers |
| `phase3` | DOM API, styles, sound |
| `phase4` | nested views |
| `phase5` | markdown |
| `phase6` | animations |
| `phase8` | system tray |
| `phase9` | notifications |
| `dragdrop_svg` | SVG and drops |
| `benchmark` | DOM and drawing speed |

The learning examples are `examples/first_app/` (the [first program](first-program.md)), `examples/navigation/`
([nested views](frames.md#example-walkthrough)), `examples/markdown/` ([markdown](markdown.md)), `examples/animation/`
([images and animation](animation-images.md), [animations](animation.md)) and `examples/testing/`
([testing](testing.md)).

## Tests

```bash
python -m unittest discover -s tests -v       # everything that runs without a display
python -m unittest tests.test_docs            # only the documentation checks
tests/gui/run.sh                              # the few checks that need real windows
```

The unit tests need no display. Those that use the app as a person would (`tests/test_ui_*.py` and others)
click and type with [htmldesk.testing](testing.md), so they also run in CI. New window behaviour is tested
there first.

`tests/gui/` holds only what needs a real window: real mouse and keyboard input, the window manager (dialog
size, the close button), timing on a real screen, wake-ups from other threads, a comparison of headless with real
windows, and the [system tray](tray.md) and [notifications](notifications.md) against stand-ins on a private D-Bus.
`tests/gui/run.sh` needs `xorg-server-xvfb`, `xdotool` and `python-xlib`
(`sudo pacman -S xorg-server-xvfb xdotool python-xlib`). The tray and notification checks also need
`pip install dbus-fast` and are skipped without it.

`tests/test_html_css.py` checks the [Supported HTML and CSS](html-css.md) page against the engine. When it fails after an
update of Blitz, something started (or stopped) working: correct the page and the test.

Type stubs for the native classes are in `python/htmldesk/_native.pyi`; the package ships `py.typed`.

## Commit messages

Commits follow [Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/):
`<type>[optional scope][!]: <description>`, then an optional body and footers. Types: `feat`, `fix`, `docs`,
`style`, `refactor`, `perf`, `test`, `build`, `ci`, `chore`, `revert`. A breaking change gets a `!` after the
type or scope, or a `BREAKING CHANGE:` footer. Example: `feat(animation): add pause and resume`.

## Writing and updating docs

Docs live in `docs/` as linked Markdown files. When you change behaviour, edit the matching page in the same
change; list new pages in [index](index.md); update the [roadmap](roadmap.md). `tests/test_docs.py` fails
on broken links, broken `#anchors`, pages missing from the index, and a first-program example that no
longer works.
