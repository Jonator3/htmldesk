# htmldesk documentation

htmldesk builds desktop GUIs from **HTML and CSS views** and **Python event handlers**. It draws with the
[Blitz](https://github.com/DioxusLabs/blitz) engine inside a native window: no browser, no JavaScript,
no web server, nothing loaded from outside the app folder.

> Status: alpha. The API can still change (see the [roadmap](roadmap.md)).

## Start here

1. [Installation](installation.md): `pip install htmldesk`, requirements, building from source.
2. [First program](first-program.md): a small task list, step by step.
3. [Concepts](concepts.md): how views, windows, events and the DOM fit together.

## Guides

| Page | Contents |
|---|---|
| [Windows and dialogs](windows.md) | `Window`, `Dialog`, `run()`, window options, lifecycle |
| [Views and templates](templates.md) | Jinja templates, data, CSS, images, what loads from where |
| [Supported HTML and CSS](html-css.md) | which elements, properties and selectors work, and what to use instead |
| [Events](events.md) | `@on`, `add_event_listener`, `Event` fields, async handlers, forms, drag and drop |
| [Elements and styles](elements.md) | reading and changing the page: the element API and `Style` |
| [Nested views and navigation](frames.md) | `<iframe>`, links, `navigate()`, history, frame controllers |
| [System tray](tray.md) | `Tray`, its menu and events, keeping an app running without windows |
| [Notifications](notifications.md) | `notify()`, `Notification`, buttons, updates, what desktops can do |
| [Markdown](markdown.md) | the `<md>` tag, `element.markdown`, markdown dialogs |
| [Animations](animation.md) | `animate()`, easings, sequences, parallel groups, presets |
| [Default icons](icons.md) | the shipped icons, `htmldesk.icon()`, `{{ icons.name }}` |
| [Images and animation loops](animation-images.md) | `<img>`, formats, hand-written animation loops |
| [Themes and settings](themes-settings.md) | light/dark, CSS variables, saved settings |
| [Sound](sound.md) | app sounds and desktop system sounds |
| [Testing your app](testing.md) | `htmldesk.testing`: headless windows, simulated input and time, screenshots |
| [Packaging your app](packaging.md) | Python package, PyInstaller, AppImage, Flatpak |
| [Development](development.md) | dev mode, environment variables, running htmldesk's own tests |
| [Roadmap](roadmap.md) | what exists, what is planned, known limits |

## Conventions

- Names follow the browser DOM in `snake_case` (`inner_text`, `class_list`, `query_selector`).
- Python code never contains HTML strings for structure you can put in a view; views never contain
  scripts or `on...=` attributes (dev mode warns about both).
- Errors are normal Python exceptions. An exception inside a handler is printed with its traceback and the
  app keeps running.
- Everything runs on one thread. A handler that blocks freezes the window: use `async def` handlers
  and `await` for waiting (see [Events](events.md#async-handlers)).

## Keeping these docs up to date

Whenever the API changes: edit the affected page in the same change, add new pages to the table above,
and update the [roadmap](roadmap.md). `python -m unittest tests.test_docs` runs the first-program example
and checks that every link, anchor and page listing in `docs/` is valid.
