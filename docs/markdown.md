# Markdown: the `<md>` tag

A `<md>` element holds GitHub-flavoured markdown and is shown as formatted content, styled like the app
theme (light and dark). It works in views, in `html=` strings and in dialogs. Nothing is loaded from outside.

```html
<md class="intro" id="intro">
  # Hello {{ name }}

  | Key | Meaning |
  |-----|---------|
  | `a` | first   |

  > [!TIP]
  > Alerts, tables, task lists (`- [x]`), ~~strikethrough~~, footnotes and autolinks work.

  ```python
  print("highlighted code")
  ```
</md>
```

## Rules

- The common indentation of the block is removed, so you can indent the markdown with the HTML around it.
  If the text starts on the same line as `<md>`, that first line is ignored when measuring the indent.
- Jinja runs first. Autoescaping would turn `>` into `&gt;` and break quotes, so write `{{ text | safe }}` for
  markdown that comes from a variable. `html=` strings are not templated.
- `<md>` inside an HTML comment is ignored. To show the tag literally, write `&lt;md&gt;`.
- The tag becomes `<div class="markdown-body htmldesk-md ...">`. Style it with `class`, `id` and `style`.
  The source stays readable through `element.markdown`.

## Attributes

| Attribute | Effect |
|---|---|
| `safe` | raw HTML in the markdown is escaped and shown as text (`safe="false"` switches it off) |
| `target="name"` | every link that does not start with `#` gets this frame target, see [Nested views](frames.md) |
| `class`, `id`, `style` | copied to the generated `<div>` |

Raw HTML in the markdown is allowed by default. Use `safe` for any text you did not write.

## From Python

```python
preview = window["preview"]
preview.set_markdown(text)             # raw HTML allowed
preview.set_markdown(text, safe=True)  # raw HTML escaped
preview.markdown = text                # same as safe=False
preview.set_markdown(text, source_lines=True)   # every element knows its place in the text
print(preview.markdown)                # the source text, or None if the element is no markdown
```

With `source_lines=True` the elements have the attribute `data-sourcepos="3:1-5:20"`: from line 3, column 1 to line 5,
column 20, both counted from 1. Raw HTML in the text has none. `examples/markdown` uses it for *Go to source*.

`inner_html` assigned at runtime is not scanned for `<md>`: use `set_markdown` there.

```python
Dialog("**Delete this note?**\n\nThis cannot be undone.", markdown=True)
```

Dialog text is always rendered in safe mode.

## Task lists

Checkboxes of task lists (`- [ ]`, `- [x]`) can be clicked. The click changes the markdown source
(`element.markdown`, the `data-htmldesk-md` attribute) and fires `EventType.MARKDOWN_CHANGED` on the window:

```python
def toggled(e):
    e.element    # the markdown element
    e.markdown   # its new source text
    e.index      # which task (from 0), checkboxes in code blocks do not count
    e.checked

window.add_event_listener(EventType.MARKDOWN_CHANGED, toggled)
```

The normal `CHANGE` event of the checkbox still fires too (before the source is updated). Use
`MARKDOWN_CHANGED` to save the text; `examples/markdown/app.py` copies it back into the editor.

## External links and images

htmldesk never loads anything from outside by itself. The attribute **`allow_external_links`** on an element
(or on any element above it) lets its content ask for it, always with the user's consent:

```html
<md allow_external_links>
  [Rust](https://www.rust-lang.org/) and ![logo](https://example.com/logo.png)
</md>
```

- **Links** (`http:`, `https:`, `mailto:`) open a dialog that shows the real address with *Open* and *Cancel*
  (Cancel is the default). Only *Open* starts the desktop's default program.
  Without the flag, such links do nothing (dev mode prints a hint). Trusted domains (below) skip the dialog.
- **Images** with an `http(s)` address are not loaded. In their place the page shows a warning icon, the
  address and a *Load image* button. The button downloads the picture (at most 8 MB, only `image/*`, 15 s
  limit), shows it, and remembers the address for the rest of the session so a re-render shows it at once.
  A failed download is explained in place with *Try again*.
- The flag also works on plain HTML: `<div allow_external_links><a href="https://...">...</a></div>`.
  `allow_external_links="false"` on an inner element switches it off again for that part.
- Change the question by overriding `Window.confirm_external(url)` (an `async` method returning `True`/`False`)
  or the action with `Window.open_external(url)`.
- `set_markdown()` on an element that has the flag (or is inside one) guards its images the same way.
  Images in HTML you insert with `inner_html` are not guarded.

### Trusted domains

Addresses on a trusted domain skip the question: a link opens at once, an image loads without the button
(the flag `allow_external_links` is still needed). `localhost` and `127.0.0.1` are always trusted, over
`http` or `https`. Every other domain must be added and is only trusted for `https` addresses.

```python
htmldesk.add_trusted_domain("example.com")      # that host only -> "example.com"
htmldesk.add_trusted_domain("*.docs.rs")        # its subdomains, not docs.rs itself
htmldesk.remove_trusted_domain("example.com")   # True if it was in the list
htmldesk.set_trusted_domains(["example.com"])   # replace the whole list
htmldesk.get_trusted_domains()                  # your entries
htmldesk.get_trusted_domains(include_builtin=True)   # with localhost and 127.0.0.1 in front
htmldesk.is_trusted_url("https://example.com/a")     # True
```

Input is normalised (`"https://Example.COM/x"` becomes `"example.com"`); something that is not a domain
raises `ValueError`. Addresses with user info (`https://example.com@evil.org`) or blanks are never trusted.
The list is the setting `trusted_domains`: it is saved with the other settings once `set_app_id()` was called
and fires `SETTING_CHANGED`. Trusted images are loaded when the page appears or the markdown is rendered;
HTML put in with `inner_html` is not scanned until the next view change.
`examples/markdown` edits the list in its settings view.

## Links between documents

The attribute **`no_navigation`** on an element (or above it) stops links inside from changing the view.
A click fires `EventType.LINK_CLICKED` on the window instead, and the app decides what it means. That is
how a markdown viewer can follow links from one `.md` file to the next, like these docs:

```html
<div id="page" no_navigation allow_external_links></div>
```

```python
def on_link(e):
    # e.element: the <a>; e.href: as written ("other.md#intro"); e.view: the path it names relative to the
    # views folder ("other.md"), None for "#anchors"; e.target: the target attribute ("" if none)
    name = e.href.split("#")[0]
    if name.endswith(".md"):
        show(Path(base, name))

window.add_event_listener(EventType.LINK_CLICKED, on_link)
```

- The default action is always cancelled, also for `#anchors`, `target="_top"` and links to views.
- Links to outside addresses are not affected: they still follow `allow_external_links` (the question,
  the trusted domains).
- `no_navigation="false"` on an inner element turns it off again for that part.
- The preview of `examples/markdown` uses it: a link to a `.md` file opens that file in the editor (the
  current one is saved first), *Alt+Left* or the back button return. Links are relative to the open file.

## Supported markdown

CommonMark plus tables, strikethrough, task lists, autolinks, footnotes, alerts (`[!NOTE]`, `[!TIP]`,
`[!IMPORTANT]`, `[!WARNING]`, `[!CAUTION]`), description lists and heading ids. Fenced code is highlighted
with a light and a dark colour scheme that follow the app theme ([Themes](themes-settings.md)).

Not available: emoji shortcodes, math, mermaid diagrams, scrolling to `#anchor` links (they do nothing).

## Examples

`examples/markdown/app.py [file.md]`: a live editor (follows links between `.md` files; an Open button (loads a file; Alt+Left comes back) and a Save as button (writes the text to a new file and carries on syncing with that one). Both use the desktop's file dialog through `kdialog` or `zenity`, else the in-app dialog in `file_dialog.py` (folder tree, the files of the chosen folder, a name field, an `OverwriteDialog` before replacing a file (names the file and folder, size and date of the existing file, size of the new content; the default answer is "Choose another name"); the button sits next to the name field, closing the window cancels, double-clicking a file in the open dialog opens it); `--own-file-dialog` forces the in-app one; opens the given markdown file, or the feature sample; with a file, edits are saved to it about 0.4 s after the last key, and changes made by other programs are loaded into the editor, polled every 0.4 s; the disk version wins over unsaved keystrokes) whose sample (`sample.md`) uses every supported feature, with Source / Both / Preview buttons and a settings view (theme, font size, start layout, safe mode, trusted domains) built with frames and `bind_setting()`.

`examples/dev/phase5/app.py`: an about page written as `<md>`, a live editor (textarea next to a preview),
a markdown dialog and a theme switch.
