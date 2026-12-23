"""Notifications against a stand-in server on a private D-Bus: this script is the server.

Needs a display, a session bus of its own and ``dbus-fast``:

    xvfb-run -a dbus-run-session -- python notify_driver.py
"""

import asyncio
import os
import sys
from pathlib import Path

from dbus_fast.aio import MessageBus
from dbus_fast.service import ServiceInterface, method, signal

APP = str(Path(__file__).with_name("notify_app.py"))
NAME = "org.freedesktop.Notifications"
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print("PASS" if ok else "FAIL", name, "" if ok else detail, flush=True)


class Server(ServiceInterface):
    def __init__(self):
        super().__init__(NAME)
        self.sent = asyncio.Queue()
        self.closed = []
        self.last = 0

    @method()
    def Notify(self, app: "s", replaces: "u", icon: "s", summary: "s", body: "s",
               actions: "as", hints: "a{sv}", expire: "i") -> "u":
        if not replaces:
            self.last += 1
        ident = replaces or self.last
        self.sent.put_nowait(dict(id=ident, app=app, replaces=replaces, summary=summary, body=body,
                                  actions=actions, hints={k: v.value for k, v in hints.items()}, expire=expire))
        return ident

    @method()
    def CloseNotification(self, ident: "u"):
        self.closed.append(ident)
        self.NotificationClosed(ident, 3)

    @method()
    def GetCapabilities(self) -> "as":
        return ["actions", "body", "body-markup"]

    @method()
    def GetServerInformation(self) -> "ssss":
        return ["stand-in", "test", "1", "1.2"]

    @signal()
    def NotificationClosed(self, ident: "u", reason: "u") -> "uu":
        return [ident, reason]

    @signal()
    def ActionInvoked(self, ident: "u", key: "s") -> "us":
        return [ident, key]

    async def next(self):
        return await asyncio.wait_for(self.sent.get(), 10)


class App:
    async def start(self, mode="main", env=None):
        self.process = await asyncio.create_subprocess_exec(
            sys.executable, APP, mode, stdout=asyncio.subprocess.PIPE, env={**os.environ, **(env or {})}
        )
        return self

    async def expect(self, name, *lines):
        got = []
        for _ in lines:
            try:
                got.append((await asyncio.wait_for(self.process.stdout.readline(), 10)).decode().strip())
            except asyncio.TimeoutError:
                got.append("(nothing)")
        check(name, got == list(lines), got)

    async def end(self):
        try:
            return await asyncio.wait_for(self.process.wait(), 10)
        except asyncio.TimeoutError:
            self.process.kill()
            return "still running"


async def serve():
    bus = await MessageBus().connect()
    server = Server()
    bus.export("/org/freedesktop/Notifications", server)
    await bus.request_name(NAME)
    return bus, server


async def main_flow():
    bus, server = await serve()
    app = await App().start()
    await app.expect("server information", "SERVER stand-in")

    first = await server.next()
    ident = first["id"]
    hints = first["hints"]
    check("text", (first["summary"], first["body"]) == ("Title", "a &lt; b"), first)
    check("actions", first["actions"] == ["default", "Open", "0", "Reply", "1", "Read"], first["actions"])
    check("expire and app name", first["expire"] == 0 and first["app"] == "notify_app", first)
    check("hints", (hints.get("urgency"), hints.get("category"), hints.get("suppress-sound"))
          == (2, "im.received", True) and "resident" not in hints, sorted(hints))
    width, height, stride, alpha, bits, channels, data = hints["image-data"]
    check("icon pixels", (width, height, stride, alpha, bits, channels) == (96, 96, 384, True, 8, 4)
          and len(data) == 96 * 96 * 4 and any(data), (width, height, len(data)))

    server.ActionInvoked(ident + 100, "0")  # somebody else's
    server.ActionInvoked(ident, "1")
    server.NotificationClosed(ident, 2)
    await app.expect("an action answers", "ANSWER read")

    note = await server.next()
    server.ActionInvoked(note["id"], "default")
    await app.expect("a click on it answers with the default", "REASON action", "ANSWER open")

    note = await server.next()
    server.NotificationClosed(note["id"], 1)
    await app.expect("expired", "REASON expired", "ANSWER None")

    note = await server.next()
    update = await server.next()
    check("update replaces", update["replaces"] == note["id"] and update["body"] == "changed", update)
    await app.expect("updated", "UPDATED")
    server.NotificationClosed(note["id"], 2)
    await app.expect("dismissed", "REASON dismissed", "ANSWER None")

    note = await server.next()
    await app.expect("close()", "REASON closed", "ANSWER None")
    check("the server was told", server.closed == [note["id"]], server.closed)

    kept, other = await server.next(), await server.next()
    check("resident hint", kept["hints"].get("resident") is True, kept)
    await app.expect("quit", "LAST", "END")
    check("exit status", await app.end() == 0)
    check("quit closes, resident stays", server.closed[1:] == [other["id"]], server.closed)

    # --- lifetime -----------------------------------------------------------------------------
    server.closed.clear()
    app = await App().start("last")
    note = await server.next()
    await app.expect("last window closed: no more waiting", "CLOSED_WINDOW", "ANSWER None", "END")
    check("... ends the program", await app.end() == 0)
    check("... and closes it", server.closed == [note["id"]], server.closed)

    app = await App().start("await")
    note = await server.next()
    await app.expect("last window closed while awaiting", "ANSWER None", "END")
    check("... ends too", await app.end() == 0)

    app = await App().start("hidden")
    note = await server.next()
    await asyncio.sleep(1)
    check("a hidden window keeps waiting", app.process.returncode is None)
    server.ActionInvoked(note["id"], "0")
    await app.expect("answer brings the window back", "ANSWER yes", "SHOWN_AGAIN True", "END")
    check("... then ends", await app.end() == 0)

    app = await App().start("hidden")
    await server.next()
    await asyncio.sleep(0.5)
    bus.disconnect()  # the server goes away
    await app.expect("server gone: the answer is None", "ANSWER None", "SHOWN_AGAIN True", "END")
    check("... then ends too", await app.end() == 0)


async def without_server():
    # The name is taken but nothing answers. (Left free, D-Bus might start an installed daemon.)
    bus = await MessageBus().connect()
    await bus.request_name(NAME)
    app = await App().start("main")
    await app.expect("no working server: None at once", "SERVER None", "ANSWER None")
    app.process.kill()
    await app.process.wait()
    bus.disconnect()
    await bus.wait_for_disconnect()

    for name, env in (("switched off", {"HTMLDESK_NOTIFY": "null"}),
                      ("no session bus", {"DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent"})):
        app = await App().start("main", env)
        await app.expect(name, "SERVER None", "ANSWER None")
        app.process.kill()
        await app.process.wait()


async def main():
    await without_server()
    await main_flow()
    print(f"{sum(results)} of {len(results)} checks passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
