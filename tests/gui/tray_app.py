"""The app of tests/gui/tray_driver.py: a tray (and sometimes a window). One line per thing that happens."""

import asyncio
import sys

import htmldesk
from htmldesk import EventType, Tray, Window

MODE = sys.argv[1] if len(sys.argv) > 1 else "tray"


def out(*parts):
    print(*parts, flush=True)


def opened(e):
    global window
    window = Window(html="<p>from the tray</p>", title="from-tray")
    out("OPENED", window.is_open)


def close_window(e):
    window.close()
    out("CLOSED_WINDOW")


def rename(e):
    tray.tooltip = "renamed"
    tray.menu.find("Open").label = "Open_again"
    out("RENAMED")


tray = Tray("home", "Tray test", title="tray-test", wait_for_host=MODE == "wait")
tray.menu.add("Open", icon="add", on_click=opened)
tray.menu.add("Close window", on_click=close_window)
tray.menu.add("Mute", checked=False, on_click=lambda e: out("MUTE", e.checked))
tray.menu.separator()
more = tray.menu.submenu("More")
more.add("Rename", on_click=rename)
more.add("Off", enabled=False)
tray.menu.add("Quit", on_click=lambda e: htmldesk.quit())
tray.add_event_listener(EventType.CLICK, lambda e: out("CLICK", e.button))
tray.add_event_listener(EventType.DOUBLE_CLICK, lambda e: out("DOUBLE"))
tray.add_event_listener(EventType.CONTEXT_MENU, lambda e: out("MENU"))
tray.add_event_listener(EventType.WHEEL, lambda e: out("WHEEL", e.delta_x, e.delta_y))
tray.show()
out("SHOWN", tray.visible, tray.available)


async def report(window):
    await asyncio.sleep(0.5)
    out("AVAILABLE", tray.available)
    window.close()


if MODE == "window":  # no tray on this desktop: closing the window must end the program
    window = Window(html="<p>w</p>")
    htmldesk.create_task(report(window))

try:
    htmldesk.run(renderer="cpu")
except RuntimeError as error:
    out("ERROR", error)
else:
    out("RUN RETURNED", tray.visible)
