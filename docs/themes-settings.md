# Themes and settings

## Themes

A theme is the value of `data-theme` on `<html>`. The default stylesheet defines CSS variables for
`light` and `dark` and styles the form controls with them:

`--bg --fg --muted --border --surface --hover --accent --accent-fg --danger --warning --success --code-bg`

```css
.card { background: var(--surface); border: 1px solid var(--border); color: var(--fg); }
```

```python
htmldesk.set_theme("dark")        # "light", "dark", "system" (follow the desktop) or your own name
htmldesk.get_theme()              # what was set (may be "system")
htmldesk.effective_theme()        # what is in use now ("system" resolved)
```

- The app starts in the theme saved in the settings; with no saved value it follows the desktop (dark or light).
- Your own theme: define `:root[data-theme="solarized"] { --bg: ...; }` in a stylesheet
  ([`add_stylesheet`](templates.md#css)) and call `set_theme("solarized")`.
- `EventType.THEME_CHANGED` (`e.theme`) fires on windows and via `htmldesk.add_event_listener`.
- Templates can read `theme`.

## Settings

Saved values for the whole app, stored as TOML in `$XDG_CONFIG_HOME/<app id>/settings.toml`.

```python
htmldesk.set_app_id("org.example.notes")                 # first: names the app and the settings folder
htmldesk.settings.define("font_size", default=14)        # also: choices=[...], type=int
htmldesk.settings["font_size"] = 16                      # validated, saved, fires SETTING_CHANGED
htmldesk.settings.css_var("font_size", "--font-size", "px")   # setting -> CSS variable on <html>
window["size"].bind_setting("font_size")                # <input> and the setting follow each other
```

| Call | |
|---|---|
| `settings.define(key, *, default, choices=None, type=None)` | declare a setting (call before use) |
| `settings[key]`, `settings.get(key, default)`, `key in settings` | read |
| `settings[key] = value`, `settings.reset(key)` | write; resets to the default |
| `keys()`, `items()`, `as_dict()`, `len()`, iteration | inspect |
| `settings.css_var(key, "--name", unit="")` | expose as a CSS variable |

Without `set_app_id()` settings live only for the session. `settings["theme"]` exists by default.
`bind_setting` works with text and number inputs, checkboxes and radios (Blitz has no `<select>` yet).
`EventType.SETTING_CHANGED` carries `e.key` and `e.value`. Templates can read `settings`.

## App identity

`htmldesk.set_app_id("org.example.notes")` is the Wayland app id / X11 window class: match it to your
`.desktop` file so the desktop shows the right icon. `htmldesk.set_icon("icon.svg")` sets the icon of windows
without their own (PNG or SVG; the default is a built-in penguin; `set_icon(None)` restores it).

Next: [Sound](sound.md).
