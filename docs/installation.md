# Installation

```bash
python -m venv .venv && source .venv/bin/activate     # recommended
pip install htmldesk
```

Check it, then [write your first program](first-program.md):

```bash
python -c "import htmldesk; print(htmldesk.__doc__.splitlines()[0])"
```

## Requirements

| | |
|---|---|
| OS | Linux with Wayland or X11. Tested on Arch Linux with KDE. Windows and macOS are not supported yet |
| Python | 3.10 or newer |
| Ready-made package | x86-64 or 64-bit ARM (`aarch64`) with glibc 2.28 or newer (Debian 10, Ubuntu 20.04, Fedora 29 and later). Elsewhere, such as on 32-bit ARM, `pip` [builds from source](#from-source) and needs Rust |
| System libraries | the Wayland or X11 client libraries and xkbcommon; every desktop has them |
| Sound (optional) | ALSA (`alsa-lib`, `libasound2`) and a sound device |
| Notifications (optional) | a notification server, which desktops have, and a D-Bus session |
| Tray (optional) | a desktop with a [system tray](tray.md) and a D-Bus session; GNOME needs the AppIndicator extension |
| Vulkan (optional) | a Vulkan loader and driver, only for `htmldesk.run("vulkan")` |

## Examples

The examples are in the repository, not in the package:

```bash
git clone https://github.com/Jonator3/htmldesk.git && cd htmldesk
python examples/first_app/app.py        # the program from the first-program guide
python examples/navigation/app.py       # links, frames and navigation from Python
python examples/markdown/app.py         # a markdown editor
python examples/animation/app.py        # images and animations
python examples/dev/phase3/app.py       # a tour of the DOM API, styles and sound
```

More are listed in [Development](development.md#development-examples).

## From source

To change htmldesk itself, or where there is no ready-made package. htmldesk is a Rust core (Blitz, PyO3) plus a
Python package, joined by [maturin](https://www.maturin.rs). It needs Rust 1.96 or newer, a C compiler, about 8 GB of
memory and 5-10 GB of disk space for `target/`. The first build takes several minutes.

On Arch Linux (other distributions: the same under their own names, untested):

```bash
sudo pacman -S --needed rustup base-devel git python
rustup default stable
```

```bash
git clone https://github.com/Jonator3/htmldesk.git && cd htmldesk
python -m venv .venv && source .venv/bin/activate
pip install maturin
maturin develop --release               # builds the Rust core, installs `htmldesk` into the venv
```

- Always use `--release`: debug builds of the engine are very slow to run.
- Run `maturin develop --release` again after changing Rust code (`src/`, `vendor/`). Python files under
  `python/htmldesk/` are used directly.
- Faster linking (optional): `sudo pacman -S mold`, then
  `RUSTFLAGS="-C link-arg=-fuse-ld=mold" maturin develop --release`.

## Choosing the renderer

`htmldesk.run()` draws on the CPU by default (`"auto"` means CPU: it benchmarked faster than Vulkan).
`htmldesk.run("vulkan")` uses the GPU and fails loudly if Vulkan cannot be set up; `vulkaninfo --summary` shows whether it
works on your machine. `htmldesk.run("cpu")` forces the CPU, and `htmldesk.active_renderer()` tells which one is drawing.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `pip install` starts compiling or asks for Rust | There is no ready-made package for this system, or `pip` is too old: `pip install --upgrade pip`, else see [From source](#from-source) |
| `ImportError: ... _native` | In a source checkout: run `maturin develop --release` inside the active venv |
| `error: package ... requires rustc 1.96` | `rustup update stable` |
| The build is killed or the machine freezes | Out of memory: close other programs, or `CARGO_BUILD_JOBS=2 maturin develop --release` |
| The window does not open | Check `echo $WAYLAND_DISPLAY $DISPLAY`: one of them must be set |
| No sound | See [Sound](sound.md#troubleshooting) |

Next: [write your first program](first-program.md).
