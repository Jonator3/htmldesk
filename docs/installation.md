# Installation

htmldesk is built from source: a Rust core (Blitz, PyO3) plus a Python package, joined by
[maturin](https://www.maturin.rs). There is no PyPI package yet; the source is at
[github.com/Jonator3/htmldesk](https://github.com/Jonator3/htmldesk).

## Requirements

| | |
|---|---|
| OS | Linux (Wayland or X11). Tested on Arch Linux with KDE. Windows and macOS are not supported yet |
| Python | 3.10 or newer |
| Rust | 1.96 or newer (`rustc --version`) |
| Resources | first build: several minutes, about 8 GB RAM, 5-10 GB disk for `target/` |
| Audio (optional) | ALSA (`alsa-lib`, `libasound2`), not needed for building. Without it or a sound device everything else works |
| Notifications (optional) | a notification server, which desktops have, and a D-Bus session |
| Tray (optional) | a desktop with a [system tray](tray.md) and a D-Bus session; GNOME needs the AppIndicator extension |

## Arch Linux

```bash
sudo pacman -S --needed rustup base-devel git python \
  wayland libxkbcommon libx11 libxcursor libxrandr libxi \
  fontconfig vulkan-icd-loader mesa vulkan-radeon vulkan-tools \
  alsa-lib
# use vulkan-intel or nvidia-utils instead of vulkan-radeon for other GPUs

rustup default stable
```

Other distributions need the same libraries under their own names (Wayland, xkbcommon, X11 client
libraries, fontconfig, ALSA, a Vulkan loader). They are untested.

## Build and install

```bash
git clone https://github.com/Jonator3/htmldesk.git && cd htmldesk   # or: cd to your copy of the project
python -m venv .venv                    # once
source .venv/bin/activate
pip install maturin
maturin develop --release               # builds the Rust core, installs `htmldesk` into the venv
```

- Always use `--release`: debug builds of the engine are very slow to run.
- Run `maturin develop --release` again after changing Rust code (`src/`). Python files under
  `python/htmldesk/` are used directly.
- Faster linking (optional): `sudo pacman -S mold`, then
  `RUSTFLAGS="-C link-arg=-fuse-ld=mold" maturin develop --release`.

## Check it works

```bash
python -c "import htmldesk; print(htmldesk.__doc__.splitlines()[0])"
python examples/first_app/app.py        # the program from the first-program guide
python examples/dev/phase3/app.py           # a tour of the DOM API, styles and sound
python examples/navigation/app.py           # links, frames and navigation from Python
python examples/dev/phase4/app.py           # the larger nested-views demo
python examples/animation/app.py            # images and animations
python examples/dev/phase6/app.py           # the animation demo: presets, easing race, sequences
```

## Choosing the renderer

`htmldesk.run()` draws on the CPU by default (`"auto"` means CPU: it benchmarked faster than Vulkan).
`htmldesk.run("vulkan")` uses the GPU and fails loudly if Vulkan cannot be set up; `htmldesk.run("cpu")`
forces the CPU. `htmldesk.active_renderer()` tells which one is drawing. To make `"auto"` try Vulkan first again (it then falls back to the CPU if Vulkan fails, with a line on stderr), set `AUTO_PREFERS_VULKAN` to `true` in `src/run.rs` and rebuild. `vulkaninfo --summary` shows whether
Vulkan works on your machine.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `ImportError: ... _native` | The Rust core is not built for this Python: run `maturin develop --release` inside the active venv |
| `error: package ... requires rustc 1.96` | `rustup update stable` |
| Build is killed or the machine freezes | Out of memory: close other programs, or `CARGO_BUILD_JOBS=2 maturin develop --release` |
| Window does not open under Wayland/X11 | Check `echo $WAYLAND_DISPLAY $DISPLAY`; `htmldesk.run("cpu")` rules out GPU problems |
| No sound | See [Sound](sound.md#troubleshooting) |

Next: [write your first program](first-program.md).
