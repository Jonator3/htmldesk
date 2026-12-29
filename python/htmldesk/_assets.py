"""The default theme, global stylesheets, and putting them into a page."""

import re
from pathlib import Path

from . import _app, _native

DEFAULT_CSS = """
:root, :root[data-theme="light"] {
  --bg: #ffffff; --fg: #1f2328; --muted: #59636e; --border: #d1d9e0;
  --surface: #f6f8fa; --hover: #eaeef2; --code-bg: #eff1f3;
  --accent: #0969da; --accent-fg: #ffffff; --danger: #d1242f;
  --warning: #9a6700; --success: #1a7f37;
}
:root[data-theme="dark"] {
  --bg: #0d1117; --fg: #e6edf3; --muted: #9198a1; --border: #3d444d;
  --surface: #151b23; --hover: #212830; --code-bg: #1c2128;
  --accent: #4493f8; --accent-fg: #0d1117; --danger: #f85149;
  --warning: #d29922; --success: #3fb950;
}
html, body { background: var(--bg); color: var(--fg); }
body { font-family: "Noto Sans", sans-serif; font-size: 14px; line-height: 1.45; }
/* The body is the page's scroller (not the viewport), so the overlay scroll indicators show.
   Padding takes the place of the default 8px body margin. */
html { height: 100%; overflow: hidden; }
body { height: 100%; margin: 0; padding: 8px; box-sizing: border-box; overflow: auto; }
/* A frame (an iframe in the view) becomes this container: a block that scrolls, with the overlay indicators. */
.htmldesk-frame { display: block; overflow: auto; box-sizing: border-box; }
a { color: var(--accent); }
hr { border: 0; border-top: 1px solid var(--border); }
code, pre, kbd, samp { font-family: "Noto Sans Mono", monospace; }
code, pre { background: var(--code-bg); border-radius: 4px; }
code { padding: 1px 4px; }
pre { padding: 8px 10px; }
button, input, textarea, select { font-family: inherit; font-size: inherit; color: var(--fg); }
button {
  background: var(--surface); border: 1px solid var(--border); border-radius: 6px;
  padding: 5px 12px;
}
button:hover { background: var(--hover); }
button:disabled, input:disabled, textarea:disabled, select:disabled { color: var(--muted); }
input:not([type=checkbox]):not([type=radio]):not([type=range]):not([type=button]):not([type=submit]):not([type=reset]),
textarea, select {
  background: var(--bg); border: 1px solid var(--border); border-radius: 6px;
  padding: 4px 8px; caret-color: var(--fg);
}
select[multiple] option:checked { background: var(--accent); color: var(--accent-fg); }
progress, meter { background: var(--hover); color: var(--accent); border-radius: 5px; }
meter:-moz-meter-optimum { color: var(--success); }
meter:-moz-meter-sub-optimum { color: var(--warning); }
meter:-moz-meter-sub-sub-optimum { color: var(--danger); }
input[type=range] { color: var(--accent); }
input[type=submit], input[type=button], input[type=reset] {
  background: var(--surface); border: 1px solid var(--border); border-radius: 6px; padding: 5px 12px;
}
input:focus, textarea:focus, select:focus { border-color: var(--accent); }
/* An outline, so that no border rule hides it */
input:user-invalid, textarea:user-invalid, select:user-invalid { outline: 2px solid var(--danger); }
/* Blitz paints checkboxes and radios in the element's `color` (it ignores accent-color), */
/* and always on a white box, so use the accent colour: visible in light and dark. */
input[type=checkbox], input[type=radio] { accent-color: var(--accent); color: var(--accent); }

/* Default icons (htmldesk.icon(), {{ icons.name }}) */
.htmldesk-icon { display: inline-block; vertical-align: middle; flex: none; }

/* Dialog (htmldesk.Dialog) */
.htmldesk-dialog { padding: 20px; }
.htmldesk-dialog-text { white-space: pre-wrap; margin-bottom: 20px; font-size: 15px; line-height: 1.4; }
/* with an icon, the icon sits left of the text */
.htmldesk-dialog-body { display: flex; gap: 14px; align-items: flex-start; }
.htmldesk-dialog-body .htmldesk-dialog-text { flex: 1; min-width: 0; }
.htmldesk-dialog-icon { flex: none; color: var(--accent); }
.htmldesk-dialog-icon .htmldesk-icon { display: block; }
.htmldesk-dialog-icon.warning { color: var(--warning); }
.htmldesk-dialog-icon.error { color: var(--danger); }
.htmldesk-dialog-icon.success { color: var(--success); }
.htmldesk-dialog-buttons { display: flex; gap: 10px; justify-content: flex-end; flex-wrap: wrap; }
.htmldesk-dialog-buttons button { padding: 7px 16px; font-size: 15px; }
.htmldesk-dialog-buttons button.default {
  background: var(--accent); color: var(--accent-fg); border-color: var(--accent);
}
"""


MARKDOWN_CSS = """
/* Markdown (<md> tags, element.markdown): a compact GitHub-style look made of the theme variables. */
:root, :root[data-theme="light"] {
  --md-note: #0969da; --md-tip: #1a7f37; --md-important: #8250df; --md-warning: #9a6700; --md-caution: #d1242f;
}
:root[data-theme="dark"] {
  --md-note: #4493f8; --md-tip: #3fb950; --md-important: #ab7df8; --md-warning: #d29922; --md-caution: #f85149;
}
.markdown-body { font-size: 15px; line-height: 1.5; word-wrap: break-word; }
.markdown-body > :first-child { margin-top: 0; }
.markdown-body > :last-child { margin-bottom: 0; }
.markdown-body h1, .markdown-body h2, .markdown-body h3, .markdown-body h4, .markdown-body h5, .markdown-body h6 {
  margin-top: 24px; margin-bottom: 16px; font-weight: 600; line-height: 1.25;
}
.markdown-body h1 { font-size: 2em; padding-bottom: .3em; border-bottom: 1px solid var(--border); }
.markdown-body h2 { font-size: 1.5em; padding-bottom: .3em; border-bottom: 1px solid var(--border); }
.markdown-body h3 { font-size: 1.25em; }
.markdown-body h4 { font-size: 1em; }
.markdown-body h5 { font-size: .875em; }
.markdown-body h6 { font-size: .85em; color: var(--muted); }
.markdown-body a.anchor { display: none; }
.markdown-body p, .markdown-body blockquote, .markdown-body ul, .markdown-body ol, .markdown-body dl,
.markdown-body table, .markdown-body pre, .markdown-body details { margin-top: 0; margin-bottom: 16px; }
.markdown-body ul, .markdown-body ol { padding-left: 2em; }
.markdown-body ul ul, .markdown-body ul ol, .markdown-body ol ol, .markdown-body ol ul { margin-bottom: 0; }
.markdown-body li + li { margin-top: .25em; }
.markdown-body li > p { margin-top: 16px; margin-bottom: 0; }
.markdown-body dt { font-weight: 600; margin-top: 16px; }
.markdown-body dd { margin-left: 0; padding: 0 16px; margin-bottom: 16px; }
.markdown-body blockquote { padding: 0 1em; color: var(--muted); border-left: .25em solid var(--border); }
.markdown-body blockquote > :last-child { margin-bottom: 0; }
.markdown-body code, .markdown-body kbd { font-size: 85%; padding: .2em .4em; background: var(--code-bg); border-radius: 6px; }
.markdown-body kbd { border: 1px solid var(--border); border-bottom-width: 2px; }
.markdown-body pre { padding: 16px; overflow: auto; font-size: 85%; line-height: 1.45; background: var(--code-bg); border-radius: 6px; }
.markdown-body pre code { padding: 0; font-size: 100%; background: transparent; border-radius: 0; }
.markdown-body table { border-collapse: collapse; }
.markdown-body th, .markdown-body td { padding: 6px 13px; border: 1px solid var(--border); }
.markdown-body th { font-weight: 600; }
.markdown-body tr:nth-child(2n) { background: var(--surface); }
.markdown-body img { max-width: 100%; }
.markdown-body hr { height: .25em; padding: 0; margin: 24px 0; background: var(--border); border: 0; }
.markdown-body del { color: var(--muted); }
.markdown-body .contains-task-list { padding-left: 0; list-style: none; }
.markdown-body .task-list-item { list-style: none; }
.markdown-body .task-list-item input { margin: 0 .4em .2em 0; }
.markdown-body .footnotes { margin-top: 24px; padding-top: 16px; border-top: 1px solid var(--border); font-size: 13px; color: var(--muted); }
.markdown-body .markdown-alert { padding: 4px 16px; margin-bottom: 16px; border-left: .25em solid var(--md-alert, var(--border)); }
.markdown-body .markdown-alert > :last-child { margin-bottom: 0; }
.markdown-body .markdown-alert-title { margin: 8px 0; font-weight: 600; color: var(--md-alert, var(--fg)); }
/* external images that wait for the user's permission (allow_external_links) */
.markdown-body .htmldesk-ext-img { display: inline-flex; align-items: center; gap: 8px; max-width: 100%; padding: 6px 10px; border: 1px solid var(--md-warning, #9a6700); border-radius: 6px; background: var(--surface); }
.markdown-body .htmldesk-ext-img.loaded { display: inline; padding: 0; border: 0; background: none; }
.markdown-body .htmldesk-ext-icon { flex: none; color: var(--md-warning, #9a6700); }
.markdown-body .htmldesk-ext-text { min-width: 0; word-break: break-all; font-size: 13px; }
.markdown-body .htmldesk-ext-load { flex: none; }
.htmldesk-dialog-text.markdown-body { white-space: normal; margin-bottom: 20px; }
.markdown-body .markdown-alert-note { --md-alert: var(--md-note); }
.markdown-body .markdown-alert-tip { --md-alert: var(--md-tip); }
.markdown-body .markdown-alert-important { --md-alert: var(--md-important); }
.markdown-body .markdown-alert-warning { --md-alert: var(--md-warning); }
.markdown-body .markdown-alert-caution { --md-alert: var(--md-caution); }
"""

_highlight = None


def highlight_css():
    """The colours for highlighted code, light and dark (made by the native code, once)."""
    global _highlight
    if _highlight is None:
        _highlight = _native.markdown_css()
    return _highlight


def add_stylesheet(path):
    """Add a CSS file to every window created from now on (read each time a window is made,
    so edits show up the next time). Order is kept; a page's own CSS comes after."""
    resolved = Path(path).resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"stylesheet {path!r} not found")
    _app.stylesheets.append(("file", resolved))


def add_css(text):
    """Add CSS given as text, like :func:`add_stylesheet`."""
    if not isinstance(text, str):
        raise TypeError("css must be a str")
    _app.stylesheets.append(("css", text))


def _sheets():
    out = [DEFAULT_CSS, MARKDOWN_CSS, highlight_css()]
    for kind, value in _app.stylesheets:
        if kind == "css":
            out.append(value)
        else:
            try:
                out.append(value.read_text(encoding="utf-8"))
            except OSError as error:
                _app.warn(f"global stylesheet {value} not loaded: {error}")
    return out


def global_style_tag():
    css = "\n".join(_sheets()).replace("</style", "<\\/style")
    return f"<style data-htmldesk>\n{css}\n</style>"


_HEAD = re.compile(r"<head(?:\s[^>]*)?>", re.I)
_HTML = re.compile(r"<html(?:\s[^>]*)?>", re.I)
_DOCTYPE = re.compile(r"<!doctype[^>]*>", re.I)


def inject(page):
    """Put the default theme and the global stylesheets at the start of a page's ``<head>``,
    so the page's own styles come after them and can override them."""
    tag = global_style_tag()
    for pattern in (_HEAD, _HTML, _DOCTYPE):
        match = pattern.search(page)
        if match:
            return page[: match.end()] + tag + page[match.end() :]
    return tag + page
