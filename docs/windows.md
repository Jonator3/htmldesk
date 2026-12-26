# Windows and dialogs

## Window

```python
Window(views_dir=None, view=None, *, html=None, data=None, title="htmldesk", width=900, height=640,
       min_size=None, max_size=None, resizable=True, fullscreen=False, icon=None,
       controllers=None, show=True)
```

- `Window("views", "main.html", data={...})` renders `views/main.html` as a [template](templates.md).
  `view` defaults to `index.html`.
- `Window(html="<h1>Hi</h1>")` shows an HTML string as it is (not templated, no `reload()`).
- Give exactly one of a view name or `html=`. `data` must be a dict.
- `title`, `width`, `height` (starting size), `min_size` / `max_size` (`(w, h)`), `resizable`, `fullscreen`
  and `icon` (PNG or SVG) can be read and changed later as attributes: `window.title = "Notes*"`.
  `window.set_icon(path)` changes the icon.
- Any number of windows can exist, also created while the app runs. Subclass `Window` and decorate methods
  with [`@on`](events.md#on); they attach automatically.
- `controllers=` picks [frame controller classes](frames.md#controllers).

### Lifecycle

| Call | Effect |
|---|---|
| `Window(..., show=False)` | Created and editable, but not on screen |
| `window.show()` / `window.hide()` | Put on / take off the screen; content and handlers stay |
| `window.close()` | Ends it for good |
| `window.is_open` / `window.closed` | `is_open` is true while the window is on screen; `closed` is true once it was closed for good (a hidden window is neither) |
| `htmldesk.run(renderer="auto", *, dev=None, until=None)` | Opens the windows, runs until none is shown (and no async work is pending). `until=` and not blocking: only in [headless mode](testing.md) |
| `htmldesk.quit()` | Ends `run()` |
| `htmldesk.Tray(...)` | a [system tray](tray.md) icon; while one is shown, `run()` keeps going without windows |
| `htmldesk.notify(...)`, `htmldesk.Notification(...)` | [desktop notifications](notifications.md) |

Listen for `EventType.CLOSE_REQUESTED` on the window to react to the close button;
`e.prevent_default()` keeps the window open:

```python
# in a Window subclass's __init__ (after super().__init__): keep the window open
self.add_event_listener(EventType.CLOSE_REQUESTED, lambda e: e.prevent_default())
```

### Reading and changing the page

`window["id"]`, `id in window`, `window.get("id")`, `window.query_selector(css)`,
`window.query_selector_all(css)`, `window.create_element(tag)`, `window.active_element`,
`window.viewport_size`. See [Elements and styles](elements.md).

### Rendering again

- `window.render("rows.html", data)` and `window.render_string(text, data)` return strings (same strict rules
  as views).
- `window.reload(data=None)` renders the view again and replaces the page. Listeners added with
  `add_event_listener` on the old elements are gone; `@on` handlers are attached again and
  `window.on_reload()` runs (override it to re-add your own).

## Dialog

```python
answer = await Dialog("Delete this note?").show()                 # Yes -> True, No -> False
choice = await Dialog("Save changes?",
                      buttons={"Save": "save", "Discard": "discard", "Cancel": None},
                      default="Cancel", parent=window).show()
```

```python
Dialog(text, buttons=None, default=0, *, title=None, parent=None, markdown=False,
       width=None, height=None, sound=True, icon=True)
```

- `buttons` maps each label to the value `show()` returns (any object). Default: Yes (`True`) / No (`False`).
- `default` is the highlighted button, by index or label; Enter presses it, unless another button has the focus. Escape or closing the window
  returns `None`.
- `dialog.answer(value)` answers an open dialog from Python and `dialog.press_button("Yes")` presses a button by
  its label. `RuntimeError` when it is not open.
- `parent=window` makes it modal: the parent ignores mouse and keyboard until the dialog is answered.
- The size is measured from the content (width 260-560 px, then the height at that width); `width=` /
  `height=` fix either.
- `icon` is the [default icon](icons.md) shown left of the text (`"info"`, `"warning"`, `"error"`,
  `"question"`, ...) or `None`. `True` (the default) picks the one matching `sound`, else `"question"`.
- `sound=True` plays the desktop sound matching `icon` (else the question sound); pass a
  [`SystemSound`](sound.md#system-sounds) or `False`.
- `show()` returns a future to `await`. In synchronous code use `dialog.show(callback=fn)`; `fn(result)` is
  called and `show()` returns `None`.
- `markdown=True` renders the text as safe markdown ([Markdown](markdown.md)).

Next: [Views and templates](templates.md).
