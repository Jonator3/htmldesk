# Concepts

## The pieces

| Piece | What it is |
|---|---|
| **View** | An HTML file (a Jinja template) in your *views folder*. Structure and style only |
| **Window** | A native window showing one view. Subclass it; its methods are your handlers |
| **Element** | One node of the page, reached from Python: `window["save"]` |
| **Event** | Something the user did (click, key, submit, drop). Delivered to Python functions |
| **Frame** | An `<iframe>` that loads another view into the page, with its own controller class |
| **App-wide state** | On the module: `htmldesk.settings`, `htmldesk.globals`, themes, stylesheets, `htmldesk.run()` |

## How a program flows

```
Window("views", "main.html", data=...)   -> template rendered, page built, window created
@on(EventType.CLICK, "save")             -> handler attached to #save
htmldesk.run()                            -> windows open; the event loop runs
  user clicks #save -> your handler runs -> it changes elements (inner_text, class_list, ...)
  -> the window redraws                  -> run() returns when the last window closes
                                            (with a tray icon: on htmldesk.quit())
```

There is no data binding: the page changes only when your code changes it. For bigger updates, render a
partial template and assign it: `window["list"].inner_html = window.render("rows.html", {"items": items})`.

## Rules to remember

- **One thread.** Handlers run on the window's thread; keep them short or make them `async`.
- **Ids are the handles.** `window["id"]` raises `KeyError` for a missing id (it catches typos);
  `window.get("id")` returns `None` instead.
- **No scripts in views.** `<script>` and `on...=` attributes do nothing; dev mode warns about them.
- **Only local files.** Views, CSS, images, fonts and SVG load from the views folder; every other address
  is blocked ([details](templates.md#what-loads-from-where)).
- **Strict templates.** A missing variable is a `TemplateError` naming file and line. Output is
  HTML-escaped unless you write `| safe`.
- **Frames share one page.** Nested views are parts of the window's single document, so CSS is shared and
  lookups are scoped per view ([details](frames.md)).

## Project layout

```
myapp/
  app.py            Window subclasses, handlers, htmldesk.run()
  views/            *.html templates (index.html, partials, nested views)
    app.css         optional, added with htmldesk.add_stylesheet()
  sounds/           optional, loaded from the app folder
```

Next: [Windows and dialogs](windows.md).
