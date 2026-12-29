# Events

## `@on`

```python
@on(EventType.CLICK, "save")                      # the element with id="save"
def save(self, e): ...

@on([EventType.INPUT, EventType.CHANGE], "name")  # several event types
@on(EventType.CLICK, selector=".row")             # a CSS selector, also matches elements added later
@on(EventType.CLICK, "tab", once=True)            # only the first time
@on(EventType.CLICK, "help", optional=True)       # skip silently on pages without #help
```

- Exactly one of an id or `selector=`. A missing id raises `KeyError` when the window is created.
- Handlers may be plain functions or `async def` ([below](#async-handlers)).
- In a selector handler `e.current_target` is the matched element, `e.target` the exact element hit.
- `@on` works on `Window` subclasses and on [`Frame`](frames.md#controllers) subclasses. For other objects:
  `htmldesk.bind(obj, view)`.

## Without decorators

```python
element.add_event_listener(EventType.CLICK, callback, once=False)
element.remove_event_listener(EventType.CLICK, callback)
window.add_event_listener([EventType.KEY_DOWN], callback)     # whole window (events bubble up to it)
```

Events bubble from the target up through its ancestors, like in a browser; `e.stop_propagation()` and
`e.stop_immediate_propagation()` work. `FOCUS` and `BLUR` do not bubble: listen on the element itself.
Clicks on a disabled control never reach listeners. `RESIZE` does not bubble.

The keyboard works controls as in a browser and sends `CLICK`: Enter presses buttons, links and `<summary>`; Space,
on release, presses buttons and `<summary>` and ticks checkboxes and radio buttons.

## Event types

| Group | Types |
|---|---|
| Mouse | `CLICK`, `DOUBLE_CLICK`, `CONTEXT_MENU`, `MOUSE_DOWN`, `MOUSE_UP`, `MOUSE_MOVE`, `MOUSE_ENTER`, `MOUSE_LEAVE`, `WHEEL` |
| Keyboard | `KEY_DOWN`, `KEY_UP` |
| Forms | `INPUT`, `CHANGE`, `SUBMIT`, `INVALID`, `FOCUS`, `BLUR` |
| Drag and drop | `DRAG_ENTER`, `DRAG_OVER`, `DRAG_LEAVE`, `DROP` |
| Page | `SCROLL`, `RESIZE` (on an element: its size changed; on a window: the window's did) |
| Window | `CLOSE_REQUESTED` (`e.prevent_default()` keeps it open) |
| App (listen on a window, or module-level `htmldesk.add_event_listener`) | `THEME_CHANGED`, `SETTING_CHANGED`, `NAVIGATED`, `MARKDOWN_CHANGED`, `LINK_CLICKED` |

## The `Event` object

| Field | Meaning |
|---|---|
| `type`, `target`, `current_target` | event type, element hit, element the listener is on (or matched) |
| `is_trusted` | `False` for events made with `dispatch_event()` |
| `key`, `code`, `repeat` | keyboard events |
| `button`, `client_x`, `client_y` | mouse events |
| `delta_x`, `delta_y` | `WHEEL`: how far the wheel turned, in pixels (a wheel notch is a "line" of 20 pixels), positive = down / right like `deltaY` in a browser; also `client_x`, `client_y` and the modifier keys. A trackpad reports its own pixel amounts. `None` on other events |
| `shift_key`, `ctrl_key`, `alt_key`, `meta_key` | modifier keys |
| `value` | the control's text for `INPUT` / `CHANGE` / `INVALID` |
| `reason` | `INVALID`: `"required"`, `"number"`, `"min"`, `"max"` or `"format"` |
| `width`, `height` | `RESIZE`: the new size in pixels, border included |
| `form_data` | for `SUBMIT`: dict of typed values: text `str`, checkbox `bool` (or its `value`), number/range `float`, `<select>` `str` (`multiple`: always a `list`), repeated names `list`, file `pathlib.Path` |
| `files`, `text`, `data_types` | drag and drop; `files` is a list of `pathlib.Path`, filled from `DROP` on |
| `prevent_default()` | cancel the default action (for example keep a window open); `default_prevented` tells whether that happened |

A `DROP` listener on an element (or an ancestor) makes it accept drops. Submitting a form never navigates.

App events have an `AppEvent` object: `THEME_CHANGED` has `theme`; `SETTING_CHANGED` has `key`, `value`;
`NAVIGATED` is described in [Nested views](frames.md#the-navigated-event). `MARKDOWN_CHANGED` is described in [Markdown](markdown.md#task-lists), `LINK_CLICKED` in [Markdown](markdown.md#links-between-documents).

## Form rules

Before `SUBMIT`, htmldesk checks `required`, the format of number, `color`, `date` and `time` fields, and `min` and `max` of numbers. If a field fails:

- `SUBMIT` is not sent.
- Each failing field gets `INVALID` (it does not bubble), a radio group only once.
- The first one gets the focus. The fields match `:invalid` until the user changes them.

`<form novalidate>` or `<button formnovalidate>` skips the check. Disabled and `readonly` fields are not checked.
`dispatch_event(EventType.SUBMIT)` checks nothing.

A `<select>` sends `INPUT` and `CHANGE` when a choice is made. A slider sends `INPUT` while it moves and `CHANGE`
when it is let go.

## Synthetic events

```python
element.dispatch_event(EventType.CLICK)
element.dispatch_event(EventType.WHEEL, delta_y=40, shift_key=True)   # False if a listener prevented it
```

Runs the listeners of the element and its ancestors, like `dispatchEvent` in a browser. It does **no default
action** (a checkbox does not toggle, a form is not submitted) and `event.is_trusted` is `False`. The keyword
arguments are fields of `Event`: `client_x`, `client_y`, `button`, `delta_x`, `delta_y`, `width`, `height`, `key`, `code`, `value`,
`repeat`, `shift_key`, `ctrl_key`, `alt_key`, `meta_key`, `form_data`, `files`, `text`, `data_types`. Window and
app events (`CLOSE_REQUESTED`, `THEME_CHANGED`, ...) cannot be dispatched. To act like a user, see
[Testing](testing.md).

## Async handlers

```python
@on(EventType.CLICK, "load")
async def load(self, e):
    self["status"].inner_text = "loading..."
    data = await fetch()                       # your own coroutine; the window stays responsive
    self["status"].inner_text = f"{len(data)} rows"
```

asyncio runs inside the window loop, so no separate loop is needed. `htmldesk.create_task(coro)` starts a
background task; `htmldesk.call_soon_threadsafe(fn)` lets other threads schedule work on the UI thread.
**Never touch elements from another thread directly.** A handler that blocks (a long `time.sleep`, a slow
request) freezes the window: use `await asyncio.sleep(...)` or run blocking work in a thread and report back
with `call_soon_threadsafe`.

Uncaught exceptions in a handler are printed with their traceback; the app keeps running.

Next: [Elements and styles](elements.md).
