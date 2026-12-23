# System tray

An app can sit in the system tray (the panel's status area) with an icon and a menu, built in Python.
The demo is `examples/dev/phase8/app.py`.

```python
import htmldesk
from htmldesk import EventType, Window

window = Window(html="<h1>Notes</h1>", title="Notes")

tray = htmldesk.Tray("edit", tooltip="Notes")
tray.menu.add("Open", on_click=lambda e: window.show())
tray.menu.add("Quit", icon="close", on_click=lambda e: htmldesk.quit())
tray.add_event_listener(EventType.CLICK, lambda e: window.show())
tray.show()


def closing(e):
    if tray.available:          # without a tray there would be no way back
        e.prevent_default()
        window.hide()


window.add_event_listener(EventType.CLOSE_REQUESTED, closing)
htmldesk.run()
```

## The tray

`htmldesk.Tray(icon=None, tooltip="", *, title=None, icon_color=None, wait_for_host=False)`

| Argument | Meaning |
|---|---|
| `icon` | the name of a [default icon](icons.md) (`"home"`), or a PNG or SVG file. `None`: the app's icon (`htmldesk.set_icon`) |
| `tooltip` | shown when the pointer rests on the icon |
| `title` | the app's name in the panel's own lists (default: the app id or the script's name) |
| `icon_color` | replaces `currentColor` in an SVG icon. Default: dark for the light theme, light for the dark one |
| `wait_for_host` | keep `run()` going while the desktop has no tray yet (programs started at login, before the panel) |

`icon`, `tooltip` and `title` can be changed at any time, also while the tray is shown. The panel's colours
are not known to the app: if a one-colour icon is hard to see there, give `icon_color` or your own picture.

| Member | Meaning |
|---|---|
| `tray.show()` / `tray.hide()` | put the icon into the tray, take it out |
| `tray.visible` | it was shown with `show()` |
| `tray.available` | the desktop really shows it right now |
| `tray.menu` | the menu (a `Menu`) |

## The menu

`Menu.add(label, *, icon=None, enabled=True, visible=True, checked=None, on_click=None)` returns a
`MenuItem`. `label`, `icon`, `enabled`, `visible` and `checked` can be changed later; `item.remove()`
takes it out.

```python
mute = tray.menu.add("Mute", checked=False, on_click=lambda e: set_muted(e.checked))   # a check mark
tray.menu.separator()
more = tray.menu.submenu("More")                                                    # a Submenu
more.add("About", on_click=about)
```

A click on an item with `checked=True` or `False` toggles the mark before the handler runs. There are no
radio items; set `checked` on the others yourself (the demo does).

`Menu` also has `items`, `remove(item)`, `clear()` and `find(label)`, or `find("More", "About")` for an entry
in a submenu.

## Events

Handlers get a `TrayEvent` and may be `async def`.

| On | Event | When | Fields |
|---|---|---|---|
| item | `CLICK` | the entry was chosen | `e.item`, `e.checked` |
| tray | `CLICK` | the icon was clicked | `e.button` (0, or 1 for the middle button) |
| tray | `DOUBLE_CLICK` | two clicks in quick succession, after both `CLICK`s | |
| tray | `CONTEXT_MENU` | the panel is about to open the menu | |
| tray | `WHEEL` | the wheel was turned over the icon | `e.delta_x`, `e.delta_y` (down and right are positive) |

Every event also has `e.tray`, `e.target` and `e.current_target`. The panel decides which of these it
sends: most open the menu on a right click, some also on a left click.

## Lifetime

- While a tray is shown, `htmldesk.run()` keeps running with no window open. It ends with
  `htmldesk.quit()` or when the tray is hidden.
- `quit()` and the end of `run()` take every tray out of the panel.
- Closing a window destroys it. To keep it, call `e.prevent_default()` and `window.hide()` on
  `CLOSE_REQUESTED`, as above.
- On a desktop without a tray the app works without the icon: `tray.available` is false and the tray does
  not keep `run()` going. With no window either, `run()` raises `RuntimeError` (unless `wait_for_host=True`).
- On Wayland, a window shown from the tray may open behind other windows.

## Desktops

The tray uses the StatusNotifierItem protocol over D-Bus. KDE Plasma, Xfce and most bars for wlroots
compositors (Waybar, for example) show it. **GNOME needs the
[AppIndicator extension](https://extensions.gnome.org/extension/615/appindicator-support/).**

`HTMLDESK_TRAY=null` switches trays off (`available` is false). In [tests](testing.md#the-system-tray) no
panel is needed.
