# Elements and styles

Every element has the same attributes and methods whatever its tag. Names are the browser DOM's in
`snake_case`.

## Finding elements

```python
window["save"]                    # by id; KeyError if missing
window.get("save")                # by id; None if missing
"save" in window
window.query_selector("ul > li")  # first match or None
window.query_selector_all(".row") # list
el.query_selector(...)            # same, inside one element
el.matches(".row"); el.closest(".card")
```

In a window with [frames](frames.md), these see only the window's own page; a frame controller sees only
its own view.

## Content and state

| Member | Notes |
|---|---|
| `id`, `class_name` | read/write |
| `inner_text`, `text_content` | text; setting replaces the children (escaped) |
| `markdown` | source of an `<md>` element or `set_markdown()` content (`None` otherwise); assigning renders it, see [Markdown](markdown.md) |
| `inner_html`, `outer_html` | HTML string; `inner_html` is parsed, `<iframe>` inside it is not loaded |
| `value`, `checked` | form controls; setting changes what is shown. For a `<select>` the value of the chosen option |
| `selected_index`, `selected_values` | `<select>`: position of the chosen option (`-1`: none), and the values of all chosen ones |
| `disabled` | disables a control (it no longer receives clicks); `False` does not enable a control inside a `<fieldset disabled>` |
| `get_attribute`, `set_attribute`, `has_attribute`, `remove_attribute` | any attribute |
| `tag_name` | upper-case tag name |
| `class_list` | `add`, `remove`, `toggle`, `replace`, `contains` |
| `focus()`, `blur()`, `focused` | keyboard focus; `window.active_element` is the focused one |
| `get_bounding_client_rect()` | position and size after layout |
| `select_text(start, end=None)` | select a part of the text of an input or textarea and scroll it into view; positions count the characters of `value`, without `end` only the caret moves |
| `scroll_top` | how far the content is scrolled (pixels); assign to scroll an `overflow: auto` element |
| `bind_setting(key)` | keep an input or select and a [setting](themes-settings.md#settings) in sync |

## Flags

Some behaviour is switched on with an attribute on the element (it applies to the element and everything in it):

| Attribute | Effect |
|---|---|
| `allow_external_links` | links to `http`, `https` and `mailto` ask for confirmation and then open; external images wait behind a *Load image* button, except for [trusted domains](markdown.md#trusted-domains) ([Markdown](markdown.md#external-links-and-images)). `"false"`, `"0"` or `"no"` switch it off |
| `no_navigation` | clicking a link inside does **not** change any view; the window fires `EventType.LINK_CLICKED` instead (`e.href`, `e.view`, `e.element`, `e.target`) and your code decides ([Markdown](markdown.md#links-between-documents)). `"false"`, `"0"` or `"no"` switch it off |

Set it in the view or from Python: `element.set_attribute("allow_external_links", "")`.

## Events

`add_event_listener`, `remove_event_listener` and `dispatch_event` (run the listeners without input): see
[Events](events.md#synthetic-events).

## Tree editing

`parent_element`, `children`, `first_element_child`, `last_element_child`, `next_element_sibling`,
`previous_element_sibling`, `contains(other)`, `append_child(el)`, `insert_before(new, reference)`,
`remove_child(el)`, `remove(destroy=False)`, `replace_with(el)`, `clone_node(deep=True)`;
`window.create_element("div")` makes a detached element. Cycles and elements of another window raise.
`remove()` detaches (the element can be re-added); `remove(destroy=True)` frees it for good.

Style and layout are resolved once per frame, so changing many things in one handler costs one relayout.

## Styles

`element.style` accepts a CSS string or a `Style`:

```python
from htmldesk.style import Style, percent, pixel, em

el.style = Style(width=percent(50) - pixel(10), margin_top=em(1), color="tomato")
el.style = "opacity: .5"
```

- `Style` is immutable: `Style(**props)`, `style.set(name, *values)`, `style.remove(name)`, `style | other`, `str(style)`.
  Property names are snake_case CSS names; names and values are validated by the CSS engine and invalid ones
  raise `ValueError` (typos included).
- Units: `pixel`, `percent`, `em`, `rem`, `vw`, `vh`, `deg`, `turn`, `seconds`, `ms`.
- Arithmetic makes `calc()`: `percent(50) - pixel(10)` is `calc(50% - 10px)`. `*` and `/` take plain
  numbers and fold into the units: `(percent(100) - pixel(20)) / 2` is `calc(50% - 10px)`.

For theme-wide values prefer CSS variables ([Themes](themes-settings.md)); use styles for per-element,
computed values.

Next: [Nested views and navigation](frames.md).
