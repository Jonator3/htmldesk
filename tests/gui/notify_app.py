"""The app of tests/gui/notify_driver.py: it sends notifications. One line per thing that happens."""

import asyncio
import sys

import htmldesk
from htmldesk import Notification, Urgency, Window

MODE = sys.argv[1] if len(sys.argv) > 1 else "main"


def out(*parts):
    print(*parts, flush=True)


window = Window(html="<p>w</p>", title="notify-test")


async def main():
    out("SERVER", getattr(htmldesk.notification_server(), "name", None))
    note = Notification("Title", "a < b", icon="mail", actions={"Reply": "reply", "Read": "read"},
                        default="open", urgency=Urgency.CRITICAL, timeout=0, category="im.received", sound=False)
    out("ANSWER", await note.show())
    note.on_close(lambda reason: out("REASON", reason))
    out("ANSWER", await note.show())
    out("ANSWER", await note.show())
    pending = note.show()
    note.update(body="changed")
    out("UPDATED")
    out("ANSWER", await pending)
    pending = note.show()
    note.close()
    out("ANSWER", await pending)
    htmldesk.notify("kept", resident=True, sound=False)
    htmldesk.notify("closed on quit", sound=False)
    out("LAST")
    await asyncio.sleep(1)
    htmldesk.quit()


def answered(value):
    out("ANSWER", value)
    if MODE == "hidden":
        window.show()
        out("SHOWN_AGAIN", window.is_open)
        htmldesk.call_soon_threadsafe(window.close)


async def one():
    await asyncio.sleep(0.3)
    Notification("waiting", actions={"Yes": "yes"}, sound=False).show(callback=answered)
    if MODE == "hidden":
        window.hide()
    if MODE in ("last", "last-await"):
        await asyncio.sleep(0.5)
        window.close()
        out("CLOSED_WINDOW")


async def awaiting():
    await asyncio.sleep(0.3)
    note = Notification("waiting", actions={"Yes": "yes"}, sound=False)
    asyncio.get_running_loop().call_later(0.5, window.close)
    out("ANSWER", await note.show())


htmldesk.create_task(main() if MODE == "main" else awaiting() if MODE == "await" else one())
htmldesk.run()
out("END")
