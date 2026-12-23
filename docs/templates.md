# Views and templates

A view is an HTML file rendered with [minijinja](https://github.com/mitsuhiko/minijinja) (Jinja syntax).

## Data

```python
Window("views", "index.html", data={"user": "Ada", "notes": notes})
```

```html
<h1>Hello {{ user }}</h1>
<ul>{% for n in notes %}<li>{{ n.title }}</li>{% endfor %}</ul>
```

Templates see, in this order of precedence: the window's `data=`, then `htmldesk.globals` (a dict of
app-wide values), plus `settings` (the saved [settings](themes-settings.md)), `theme` and `icons` (the
[default icons](icons.md)).

- **Strict:** a missing variable raises `TemplateError` naming the file and line.
- **Escaped:** `{{ text }}` is HTML-escaped. `{{ html | safe }}` opts out; use it only for markup you built.
- **Structure:** `{% extends "base.html" %}` / `{% block %}`, `{% include "part.html" %}` and macros work.
  Templates can only read files inside the views folder.
- `html="..."` strings given to `Window` are not templated.

## Partial updates

`window.render("rows.html", {"items": items})` returns a string with the same rules. Assign it to update
a part of the page:

```python
self["list"].inner_html = self.render("rows.html", {"items": items})
```

`window.reload(data)` re-renders the whole view ([Windows](windows.md#rendering-again)).

## CSS

- Write CSS in `<style>` or `<link rel="stylesheet" href="app.css">` (relative to the view).
- `htmldesk.add_stylesheet("views/app.css")` / `htmldesk.add_css(text)` add CSS to every window created
  afterwards, before the page's own CSS.
- The default stylesheet themes the form controls and defines variables (`--bg`, `--fg`, `--muted`,
  `--border`, `--surface`, `--hover`, `--accent`, `--accent-fg`, `--danger`, `--warning`, `--success`, `--code-bg`) for light and dark
  ([Themes](themes-settings.md)).
- The page body scrolls (with an overlay scroll indicator) when it is taller than the window.
- Layout is Blitz's: flexbox, grid, tables, floats and normal flow work. Features Blitz lacks, such as `<select>`,
  are ignored silently: see [Supported HTML and CSS](html-css.md).

## What loads from where

Only files inside the views folder load: CSS, images, fonts, SVG (as `<img>`, inline, CSS or `data:` URL).
Everything else (`http://`, `file:` outside the folder, ...) is blocked; dev mode prints a warning. Noto Sans
and Noto Sans Mono are bundled, so text looks the same everywhere.

Next: [Supported HTML and CSS](html-css.md).
