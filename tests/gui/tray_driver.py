"""The system tray against a stand-in panel on a private D-Bus: this script is the panel.

Needs a display, a session bus of its own and ``dbus-fast``:

    xvfb-run -a dbus-run-session -- python tray_driver.py
"""

import asyncio
import os
import sys
from pathlib import Path

from dbus_fast import Message, MessageType
from dbus_fast.aio import MessageBus
from dbus_fast.service import PropertyAccess, ServiceInterface, dbus_property, method

APP = str(Path(__file__).with_name("tray_app.py"))
WATCHER = "org.kde.StatusNotifierWatcher"
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print("PASS" if ok else "FAIL", name, "" if ok else detail, flush=True)


class Watcher(ServiceInterface):
    def __init__(self):
        super().__init__(WATCHER)
        self.items = asyncio.Queue()

    @method()
    def RegisterStatusNotifierItem(self, service: "s"):
        self.items.put_nowait(service)

    @method()
    def RegisterStatusNotifierHost(self, service: "s"):
        pass

    @dbus_property(access=PropertyAccess.READ)
    def IsStatusNotifierHostRegistered(self) -> "b":
        return True


class App:
    async def start(self, mode="tray", env=None):
        self.process = await asyncio.create_subprocess_exec(
            sys.executable, APP, mode, stdout=asyncio.subprocess.PIPE, env={**os.environ, **(env or {})}
        )
        return self

    async def line(self, timeout=10):
        try:
            return (await asyncio.wait_for(self.process.stdout.readline(), timeout)).decode().strip()
        except asyncio.TimeoutError:
            return "(nothing)"

    async def expect(self, *lines):
        got = [await self.line() for _ in lines]
        return got == list(lines), got

    async def end(self, timeout=10):
        try:
            return await asyncio.wait_for(self.process.wait(), timeout)
        except asyncio.TimeoutError:
            self.process.kill()
            return "still running"

    async def alive_after(self, seconds=0.7):
        await asyncio.sleep(seconds)
        return self.process.returncode is None


async def call(bus, name, path, interface, member, signature="", *body):
    reply = await asyncio.wait_for(bus.call(Message(
        destination=name, path=path, interface=interface, member=member, signature=signature, body=list(body))), 10)
    if reply.message_type is MessageType.ERROR:
        raise RuntimeError(f"{member}: {reply.error_name} {reply.body}")
    return reply.body


class Item:
    def __init__(self, bus, name):
        self.bus, self.name = bus, name

    async def sni(self, member, signature="", *body):
        return await call(self.bus, self.name, "/StatusNotifierItem", "org.kde.StatusNotifierItem", member, signature, *body)

    async def prop(self, name):
        body = await call(self.bus, self.name, "/StatusNotifierItem", "org.freedesktop.DBus.Properties",
                          "Get", "ss", "org.kde.StatusNotifierItem", name)
        return body[0].value

    async def menu(self, member, signature="", *body):
        return await call(self.bus, self.name, "/MenuBar", "com.canonical.dbusmenu", member, signature, *body)

    async def layout(self):
        """``{label: (id, properties)}`` of every entry, and the top-level entries in order."""
        _, root = await self.menu("GetLayout", "iias", 0, -1, [])
        found, top = {}, []

        def walk(node, depth):
            ident, props, children = node
            props = {k: v.value for k, v in props.items()}
            if depth:
                label = props.get("label", "-")
                found[label] = (ident, props)
                if depth == 1:
                    top.append(label)
            for child in children:
                walk(child.value, depth + 1)

        walk(root, 0)
        return found, top

    async def choose(self, label):
        found, _ = await self.layout()
        await self.menu("Event", "isvu", found[label][0], "clicked", variant(), 0)


def variant():
    from dbus_fast import Variant

    return Variant("i", 0)


async def panel(bus):
    watcher = Watcher()
    bus.export("/StatusNotifierWatcher", watcher)
    await bus.request_name(WATCHER)
    return watcher


async def with_panel(bus):
    watcher = await panel(bus)
    app = await App().start()
    ok, got = await app.expect("SHOWN True True")
    check("the tray is shown and available", ok, got)
    name = await asyncio.wait_for(watcher.items.get(), 10)
    item = Item(bus, name)
    check("without a window run() keeps going", await app.alive_after())

    check("title", await item.prop("Title") == "tray-test")
    check("tooltip", (await item.prop("ToolTip"))[2] == "Tray test")
    pixmaps = await item.prop("IconPixmap")
    check("an icon in several sizes", [p[0] for p in pixmaps] == [22, 32, 48, 64], [p[0] for p in pixmaps])
    check("the icon has visible pixels", any(pixmaps[0][2][0::4]))

    found, top = await item.layout()
    check("the menu entries in order", top == ["Open", "Close window", "Mute", "-", "More", "Quit"], top)
    check("a menu icon", found["Open"][1].get("icon-data", b"")[:4] == b"\x89PNG")
    check("a check mark", found["Mute"][1].get("toggle-type") == "checkmark" and found["Mute"][1].get("toggle-state") == 0)
    check("a separator", found["-"][1].get("type") == "separator")
    check("a disabled entry in a submenu", found["Off"][1].get("enabled") is False)

    await item.sni("Activate", "ii", 0, 0)
    ok, got = await app.expect("CLICK 0")
    check("a click", ok, got)
    await asyncio.sleep(0.6)
    await item.sni("Activate", "ii", 0, 0)
    await item.sni("Activate", "ii", 0, 0)
    ok, got = await app.expect("CLICK 0", "CLICK 0", "DOUBLE")
    check("a double click", ok, got)
    await item.sni("SecondaryActivate", "ii", 0, 0)
    ok, got = await app.expect("CLICK 1")
    check("a middle click", ok, got)
    await item.sni("Scroll", "is", 120, "vertical")
    ok, got = await app.expect("WHEEL 0.0 -120.0")
    check("the wheel turned up", ok, got)
    await item.menu("AboutToShow", "i", 0)
    ok, got = await app.expect("MENU")
    check("opening the menu", ok, got)

    await item.choose("Mute")
    ok, got = await app.expect("MUTE True")
    check("choosing a checkable entry", ok, got)
    await asyncio.sleep(0.2)
    found, _ = await item.layout()
    check("its check mark is set", found["Mute"][1].get("toggle-state") == 1, found["Mute"])

    await item.choose("Open")
    ok, got = await app.expect("OPENED True")
    check("the menu opens a window", ok, got)
    await asyncio.sleep(0.5)
    await item.choose("Close window")
    ok, got = await app.expect("CLOSED_WINDOW")
    check("and closes it", ok, got)
    check("the app stays with only the tray", await app.alive_after())

    await item.choose("Rename")
    ok, got = await app.expect("RENAMED")
    check("an entry in a submenu", ok, got)
    await asyncio.sleep(0.2)
    found, _ = await item.layout()
    check("a changed label (underscore escaped)", "Open__again" in found, list(found))
    check("a changed tooltip", (await item.prop("ToolTip"))[2] == "renamed")

    await bus.release_name(WATCHER)
    check("the app stays while the panel restarts", await app.alive_after())
    await bus.request_name(WATCHER)
    again = await asyncio.wait_for(watcher.items.get(), 10)
    check("and registers again", again == name, again)

    await item.choose("Quit")
    ok, got = await app.expect("RUN RETURNED False")
    check("quit() removes the tray and run() returns", ok, got)
    check("the process exited cleanly", await app.end() == 0)
    await bus.release_name(WATCHER)
    bus.unexport("/StatusNotifierWatcher")


async def without_panel(bus):
    app = await App().start("window")
    ok, got = await app.expect("SHOWN True False", "AVAILABLE False", "RUN RETURNED False")
    check("no panel: closing the window ends the program", ok, got)
    await app.end()

    app = await App().start()
    ok, got = await app.expect("SHOWN True False")
    line = await app.line()
    check("no panel and no window: run() says so", ok and line.startswith("ERROR nothing to show"), [got, line])
    await app.end()

    app = await App().start("wait")
    ok, got = await app.expect("SHOWN True False")
    check("wait_for_host: it waits", ok and await app.alive_after(), got)
    watcher = await panel(bus)
    name = await asyncio.wait_for(watcher.items.get(), 10)
    check("and appears when the panel comes", bool(name))
    await asyncio.sleep(0.3)
    await Item(bus, name).choose("Quit")
    ok, got = await app.expect("RUN RETURNED False")
    check("and quits from it", ok, got)
    await app.end()
    await bus.release_name(WATCHER)

    app = await App().start("window", env={"DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent"})
    ok, got = await app.expect("SHOWN True False", "AVAILABLE False", "RUN RETURNED False")
    check("no D-Bus at all: the app works without a tray", ok, got)
    check("and exits cleanly", await app.end() == 0)


async def main():
    bus = await MessageBus().connect()
    await with_panel(bus)
    await without_panel(bus)
    print(f"{sum(results)} of {len(results)} checks passed")
    sys.exit(0 if all(results) else 1)


asyncio.run(main())
