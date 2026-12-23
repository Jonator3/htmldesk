# Roadmap and known limits

Status as of 2026-12-23.

## Implemented

| Phase | Contents | Page |
|---|---|---|
| 0 | Blitz window, events, text input | [Concepts](concepts.md) |
| 1 | Templates, local-only loader, themes, settings, window options, dev mode | [Views](templates.md), [Themes](themes-settings.md) |
| 2 | `Window`, `Dialog`, `@on`, async handlers, forms, drag and drop | [Windows](windows.md), [Events](events.md) |
| 3 | DOM API, `Style` and units, sound and system sounds | [Elements](elements.md), [Sound](sound.md) |
| 4 | `<iframe>` views, links with `target`, `navigate`/`back`/`forward`, controllers | [Nested views](frames.md) |
| 5 | `<md>` tag, `element.markdown`, `Dialog(markdown=True)` | [Markdown](markdown.md) |
| 6 | `animate()`, easings, sequences, parallel groups, presets (fade, slide, pop, shake, pulse) | [Animations](animation.md) |
| 7 | `htmldesk.testing`: headless windows, simulated input and time, screenshots, pytest fixture | [Testing](testing.md) |
| 8 | `Tray`: system tray icon and menu (Linux, StatusNotifierItem) | [System tray](tray.md) |
| 9 | `Notification`, `notify()`: desktop notifications with buttons answered in Python | [Notifications](notifications.md) |

## Planned

No further feature phases are planned yet. Ideas and open work:

- Dev tools: hot reload of views and CSS, an element inspector
- Native file dialogs, menus in windows
- Ready-made packages for ARM (`aarch64`)
- Later: Windows and macOS

Not available today: markdown emoji, math and mermaid, pause/resume of animations, raising an open window from a
notification.

## Known limits

- Linux only; tested on Arch with KDE (Wayland). GNOME sound behaviour is unverified.
- Blitz is a 0.3 beta: some HTML and CSS is missing, such as `<select>`, `<progress>`, `placeholder`, `:has()` and
  `filter` ([Supported HTML and CSS](html-css.md)).
- `EventType.RESIZE` is accepted but never sent.
- A running CSS `transition` or `@keyframes` animation redraws without a limit; `animate()` does not.
- A CSS `background-image` that is an SVG is drawn once and not tiled.
- `<iframe>` elements are parts of one page (shared CSS; not loaded from `inner_html`); frames have no default
  300x150 size.
- Links and forms do not navigate by `method`/`action`; `NAVIGATED` is a window event, not a module-level one.
- `renderer="auto"` means the CPU renderer for now.
- A handler that blocks freezes the window.
- The tray needs a desktop with a StatusNotifierItem tray (GNOME: an extension). Tried on KDE; other
  desktops are untested.
- Notifications are tried on KDE and with `dunst`; other desktops are untested.
- The Space key does not toggle a focused checkbox or press a focused button yet.
- Alpha: the API can still change. htmldesk is licensed under GPL-3.0-or-later (see `LICENSE`).
