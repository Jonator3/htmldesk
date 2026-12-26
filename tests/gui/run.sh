#!/bin/bash
# Runs the window tests in a virtual display. Needs: xvfb (xvfb-run), xdotool, python-xlib, and the htmldesk
# package importable (e.g. an activated venv with `maturin develop`). The tray and notification checks also need dbus-fast.
cd "$(dirname "$0")"
xvfb-run -a -s "-screen 0 1100x800x24" "${PYTHON:-python3}" driver.py || exit 1
xvfb-run -a -s "-screen 0 1100x800x24" "${PYTHON:-python3}" driver.py quit || exit 1
xvfb-run -a -s "-screen 0 1100x900x24" "${PYTHON:-python3}" phase6_driver.py || exit 1
xvfb-run -a -s "-screen 0 1100x800x24" "${PYTHON:-python3}" headless_driver.py || exit 1
if "${PYTHON:-python3}" -c "import dbus_fast" 2>/dev/null; then
    xvfb-run -a dbus-run-session -- "${PYTHON:-python3}" tray_driver.py || exit 1
    xvfb-run -a dbus-run-session -- "${PYTHON:-python3}" notify_driver.py || exit 1
else
    echo "skipped tray_driver.py and notify_driver.py (need: pip install dbus-fast)"
fi
xvfb-run -a -s "-screen 0 1100x800x24" "${PYTHON:-python3}" frames_driver.py || exit 1
exec xvfb-run -a -s "-screen 0 1200x800x24" "${PYTHON:-python3}" sync_driver.py
