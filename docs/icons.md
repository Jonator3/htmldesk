# Default icons

htmldesk ships 66 icons. Each is one colour and is put into the page as inline SVG, so it follows the
text colour and the theme.

## In views

```html
<button id="save">{{ icons.save }} Save</button>
<button id="back">{{ icons["chevron-left"] }}</button>    <!-- or icons.chevron_left -->
```

They are 18 px. Change the size in CSS; every icon has the classes `htmldesk-icon` and
`htmldesk-icon-<name>`:

```css
.htmldesk-icon-save { width: 24px; height: 24px; }
```

## In Python

```python
button.inner_html = htmldesk.icon("save") + " Save"    # inline SVG, 18 px
htmldesk.icon("warning", 32, css_class="big")          # size in pixels, extra classes
htmldesk.icon_names()                                  # every name
htmldesk.icon_path("settings")                         # the SVG file, for set_icon() or Window(icon=...)
```

As a window icon (or in `<img>`) the icon is black: `currentColor` only follows the text colour inline.
Views given as `html="..."` strings are not templated, so use `htmldesk.icon()` there.

[Dialogs](windows.md#dialog) show one next to their text.

## Names

`add`, `back`, `both`, `calendar`, `check`, `chevron-down`, `chevron-left`, `chevron-right`, `chevron-up`, `clock`, `close`, `copy`, `cut`, `dark`, `delete`, `down`, `download`, `edit`, `error`, `external-link`, `file`, `filter`, `folder`, `forward`, `fullscreen`, `heart`, `hide`, `home`, `info`, `light`, `link`, `lock`, `mail`, `markdown`, `menu`, `more`, `mute`, `new`, `next`, `notification`, `open`, `paste`, `pause`, `play`, `preview`, `previous`, `print`, `question`, `redo`, `refresh`, `remove`, `save`, `search`, `settings`, `show`, `sound`, `source`, `star`, `stop`, `success`, `undo`, `unlock`, `up`, `upload`, `user`, `warning`
