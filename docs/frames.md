# Nested views and navigation

An `<iframe>` loads another view into the page, so a window can be built from parts: a sidebar, a content
area, a panel. Each frame has its own controller class, its own scoped lookups and its own history.

```html
<nav><a href="notes.html" target="content">Notes</a> <a href="about.html" target="content">About</a></nav>
<iframe name="content" src="home.html"></iframe>
```

Runnable example with every kind of link and every Python call below: `python examples/navigation/app.py`
(a menu frame, a content frame with a nested frame, buttons for `navigate()`, `src`, `back()`/`forward()`, and a log of
`NAVIGATED` events). The larger demo is `examples/dev/phase4/app.py`.

## What a frame is

htmldesk does **not** use browser-style sub-documents. When the page is built, each `<iframe>` becomes

```html
<div class="htmldesk-frame" name="content" data-htmldesk-view="home.html">...the view's content...</div>
```

holding the view's `<style>`/`<link>` elements and the inside of its `<body>`. Consequences:

- **Styles are shared** by the whole window. Style frames with `.htmldesk-frame`, `[name=content]` or an id,
  **not** `iframe { ... }`. Give views distinct class names, or scope their CSS.
- `width` and `height` attributes become CSS. A frame is a block with `overflow: auto` (it scrolls, with the
  scroll indicator); give it a size, or let it grow with its content.
- Frames nest (up to 8 levels); a view that contains itself raises `RuntimeError`.
- `<iframe>` in HTML you insert later with `inner_html` is **not** loaded. Use `navigate()` or `src` on a
  frame that is already there.
- Frames get their `src` resolved relative to the view they are written in.

## Example walkthrough

`examples/navigation/` ties it together:

| In the example | Shows |
|---|---|
| `menu.html`: `<a href="welcome.html" target="content">` | a link into a named frame |
| `menu.html`: `<a href="menu2.html">` (no target) | a link that replaces its own frame |
| `menu.html`: `<a href="fullpage.html" target="_top">` | a link that replaces the whole window |
| `topics.html`: nested `<iframe name="reader">` with `target="reader"` links | frames inside frames |
| `topic-a.html`: `target="_parent"` | loading into the frame around this one |
| `app.py`: `self.navigate("greeting.html", {"name": ...}, target="content")` | Python navigation with template data |
| `app.py`: `self.views["content"].element.set_attribute("src", ...)` | the same through the `src` attribute |
| `app.py`: `Greeting(Frame)` with `self.navigate(...)` | a frame navigating itself from its own handler |
| `app.py`: `back("content")`, `can_go_back(...)`, `self.back()` | per-frame and whole-window history |
| `app.py`: `add_event_listener(EventType.NAVIGATED, ...)` | reacting to every navigation |

## Scoped lookups

- `window["id"]`, `get`, `in`, `query_selector[_all]` see only the window's own page, not frame content.
- Inside a frame controller, `self["id"]` sees only that frame's view (not frames nested in it).
- `@on` handlers see only their own scope too, so the same id in two views is fine for Python. CSS `#id`
  would match both: dev mode warns when an id is used in two views.

## Links

`<a href="x.html" target="...">` follows browser rules:

| `target` | Loads into |
|---|---|
| none or `_self` | the frame the link is in (the whole window if it is not in a frame) |
| `name` | the frame with that `name` (`KeyError` if there is none) |
| `_top` | the whole window |
| `_parent` | the enclosing frame (or the window) |
| `_blank` | ignored (dev warning) |

`href` is relative to the view the link is written in. Other addresses (`http:`, `mailto:`, `#anchor`) do
nothing, unless an element has [`allow_external_links`](markdown.md#external-links-and-images). Only the primary mouse button follows a link.

## Navigating from Python

```python
window.navigate("settings.html", {"user": "Ada"}, target="content")   # target=None: the whole window
window.back("content"); window.forward("content")
window.can_go_back("content"); window.can_go_forward("content")
frame_element.set_attribute("src", "about.html")                      # same as a link
window.views["content"].view_name                                     # what it shows now
```

- `target` is a frame name, a `Frame` controller, or `None`/`"_top"` for the window.
- **Data is not carried over.** Each `navigate` gets exactly the `data` you pass (`{}` if omitted), so a
  template that needs a key fails with `TemplateError` unless you pass it. `back()`/`forward()` restore the
  data of the entry they return to.
- Every frame has its own history (the window has one too). A new navigation drops the forward entries.
- If the template fails or the file is missing, nothing changes and the error is raised.
- Setting `src` to the view already shown does nothing.

## Controllers

`htmldesk.Frame` is the controller class of a frame. Subclass it for logic that belongs to one view:

```python
class Notes(Frame):
    def setup(self):                          # after the view is loaded
        self.clicks = 0

    @on(EventType.CLICK, selector="[data-note]")
    def open_note(self, e):
        self.navigate("note.html", {"note": ...})   # replaces this frame's view

    def teardown(self): ...                   # before the view is replaced or the window goes away

class Main(Window):
    controllers = {"notes.html": Notes, "side": Side}    # by view file, or by frame name (name wins)
```

`Window(..., controllers={...})` is merged over the class attribute. A value must be a `Frame` subclass
(`TypeError` otherwise); frames without an entry get a plain `Frame`. A new controller is created every time
a view is loaded.

| Member | |
|---|---|
| `window`, `element`, `name`, `view_name`, `data` | the owning window, the frame's element, its name, the view shown, its data |
| `["id"]`, `get`, `in`, `query_selector[_all]`, `add_event_listener` | scoped to the frame (listeners are removed at teardown) |
| `navigate(view, data=None)`, `back()`, `forward()` | this frame's navigation |
| `parent_frame`, `views` | the enclosing frame (`None` at top level); the frames directly inside |
| `alive` | `False` after teardown |
| `setup()`, `teardown()` | hooks; teardown runs inner frames first |

`window.views` maps every frame name to its controller (`window.views["content"]`).

### `@on` after navigation

A window's `@on` handlers belong to its first page. After `navigate()` to a page that lacks some ids,
those handlers are skipped (dev warning) instead of raising. Mark handlers for ids that only some pages
have with `optional=True`. Controllers chosen by frame name are bound the same lenient way; a controller
chosen by view file is strict.

### The `NAVIGATED` event

```python
window.add_event_listener(EventType.NAVIGATED, lambda e: print(e.target, e.view, e.kind))
```

Fields: `target` (frame name, `""` for an unnamed frame, `None` for the whole window), `frame` (the new
controller, `None` for the window), `view`, `data`, `kind` (`"navigate"`, `"src"`, `"back"` or `"forward"`).
It fires after the new controller's `setup()`.

Next: [Themes and settings](themes-settings.md).
