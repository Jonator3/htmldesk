# Notifications

Desktop notifications (the pop-ups in the corner and the desktop's notification list), sent and answered
from Python. The demo is `examples/dev/phase9/app.py`.

```python
import htmldesk
from htmldesk import Notification

htmldesk.notify("Export finished", "notes.pdf was saved.")      # show it and carry on

async def ask():
    note = Notification("New message from Ada", "Are we still on for tomorrow?",
                        icon="mail",
                        actions={"Reply": "reply", "Mark read": "read"},
                        default="reply")
    choice = await note.show()          # "reply", "read" or None
    if choice == "reply":
        main_window.show()
```

## A notification

`Notification(title, body="", *, icon=None, actions=None, default=None, urgency=Urgency.NORMAL,
timeout=None, sound=True, markup=False, category=None, resident=False)`

| Argument | Meaning |
|---|---|
| `icon` | the name of a [default icon](icons.md), or a PNG or SVG file (a relative path starts at the app folder). `None`: the app's icon (`htmldesk.set_icon`) |
| `actions` | the buttons: label → the value `show()` gives, in this order (like `Dialog`) |
| `default` | the value for a click on the notification itself. `None`: such a click only closes it |
| `urgency` | `Urgency.LOW`, `NORMAL` or `CRITICAL` (desktops keep critical ones on screen) |
| `timeout` | seconds; `None`: the desktop's choice, `0`: stays until closed |
| `sound` | `True` (the desktop's "new message" sound), `False`, a [`SystemSound`](sound.md), a sound name, or a sound file in the app folder |
| `markup` | the body uses the specification's small HTML subset (`<b>`, `<i>`, `<u>`, `<a href>`); a server without it gets the plain text. Without `markup` the text is shown as it is |
| `category` | a category from the specification, such as `"im.received"` |
| `resident` | it stays after a button was pressed, and after the app quits |

| Member | Meaning |
|---|---|
| `await n.show()` | show it; the chosen value, or `None` when it was closed, dismissed or expired |
| `n.show(callback=fn)` | the same from code that is not `async`: `fn(value)` is called |
| `n.update(title=None, body=None, **changes)` | replace what is shown, without a new sound. Also `icon`, `actions`, `default`, `urgency`, `timeout` |
| `n.close()` | take it away |
| `n.on_close(fn)` | `fn(reason)` when it goes: `"action"`, `"dismissed"`, `"expired"` or `"closed"` |
| `n.shown`, `n.closed` | the server has it; it was shown and is gone |

`htmldesk.notify(title, body="", **options)` shows one without waiting and returns it. Callbacks may be
`async def`. Use notifications on the GUI thread; from another thread go through
`htmldesk.call_soon_threadsafe`.

## What the desktop can do

Desktops differ. `htmldesk.notification_capabilities()` returns the server's capabilities as a set
(`"actions"`, `"body-markup"`, `"persistence"`, `"sound"`, ...) and `htmldesk.notification_server()` its
`name`, `vendor`, `version` and `spec_version` (a `NotificationServer`), or `None`.

```python
if "actions" not in htmldesk.notification_capabilities():
    ...                                  # ask in a Dialog instead
```

- Without the `actions` capability no buttons are sent.
- Without a notification server nothing is shown and nothing raises: `show()` gives `None` at once and
  dev mode says why. `HTMLDESK_NOTIFY=null` switches notifications off the same way.
- The sound is played by the server if it can, else by htmldesk. Nothing is played when the desktop has
  event sounds off. When htmldesk plays it, the desktop's do-not-disturb does not silence it.
- A one-colour default icon is drawn dark in the light theme and light in the dark one.
- `set_app_id()` sets the app's name and the `desktop-entry` hint, so the desktop can show the app's own
  name and icon when a matching `.desktop` file is installed.

## Lifetime

- Answers arrive while `htmldesk.run()` is running.
- While an answer is awaited, or a `callback` waits, `run()` keeps going as long as there is a window
  (a hidden one counts) or a [tray](tray.md). When the last one is closed, the waiting notifications are
  closed and their answer is `None`.
- When the app quits or `run()` returns, its notifications are closed. `resident=True` leaves one on the
  desktop; choosing something in it then does nothing.
- A click on a notification runs your Python code, but does not bring an open window in front of others.
  `window.show()` brings back a hidden one.

In [tests](testing.md#notifications) no server is needed.
