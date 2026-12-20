"""``<md>`` tags: markdown written in a view, turned into HTML when the page is built.

``<md id="notes" class="intro" safe target="content"> ... </md>`` becomes
``<div id="notes" class="markdown-body htmldesk-md intro">...</div>``:

* the text is un-indented first (the common indent is removed), so an ``<md>`` block can sit
  indented inside the HTML;
* ``safe`` shows raw HTML in the text as plain text (use it for text that users write);
* ``target="name"`` gives every link the target, like ``<a target=...>``.

HTML comments are skipped, so a comment may mention the tag. A literal ``<md>`` in text must be
written ``&lt;md&gt;``.
"""

import html as _html
import re
import textwrap

from . import _external, _native

_MD = re.compile(r"<!--.*?-->|<md(?P<attrs>(?:\s[^>]*?)?)>(?P<body>.*?)</md\s*>", re.S | re.I)
_ATTR = re.compile(r"""([^\s=/>"']+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?""")


def _esc(text):
    return _html.escape(str(text), quote=True)


_TASK = re.compile(r"^(\s*(?:[-*+]|\d+[.)])\s+\[)([ xX])(\])")
_FENCE = re.compile(r"^\s*(```+|~~~+)")


def toggle_task(source, index, checked):
    """Return ``source`` with the ``index``-th task-list marker (``[ ]`` / ``[x]``) set to ``checked``.

    Markers inside fenced code blocks do not count. ``None`` if there is no such task."""
    lines = source.split("\n")
    fence = None
    count = 0
    for n, line in enumerate(lines):
        m = _FENCE.match(line)
        if m:
            if fence is None:
                fence = m.group(1)[0]
            elif m.group(1)[0] == fence:
                fence = None
            continue
        if fence is not None:
            continue
        t = _TASK.match(line)
        if t:
            if count == index:
                lines[n] = t.group(1) + ("x" if checked else " ") + t.group(3) + line[t.end():]
                return "\n".join(lines)
            count += 1
    return None


def dedent(text):
    """Remove the indentation an ``<md>`` block has because of where it sits in the HTML.

    Blank lines at the start and end are dropped. If the text starts right after the tag
    (``<md># Title``), that first line does not count when finding the common indent."""
    lines = text.split("\n")
    inline_first = bool(lines[0].strip())      # text on the same line as the tag
    if inline_first and len(lines) > 1:
        return (lines[0].strip() + "\n" + textwrap.dedent("\n".join(lines[1:]))).rstrip()
    return textwrap.dedent("\n".join(lines)).strip("\n").rstrip()


def render(text, safe=False, target=None):
    """Markdown to an HTML fragment (code highlighted). ``safe`` shows raw HTML as text."""
    out = _native.markdown_to_html(text, bool(safe))
    if target:
        out = re.sub(r'<a href="(?!#)', f'<a target="{_esc(target)}" href="', out)
    return out


def _on(value):
    return value is not None and value.strip().lower() not in ("false", "0", "no")


def _replace(match):
    if match.group("attrs") is None:      # an HTML comment: leave it alone
        return match.group(0)
    attrs = {}
    for found in _ATTR.finditer(match.group("attrs")):
        value = next((g for g in found.groups()[1:] if g is not None), "")
        attrs.setdefault(found.group(1).lower(), _html.unescape(value))
    text = dedent(match.group("body"))
    safe = _on(attrs.pop("safe", None))
    target = attrs.pop("target", None)
    external = _on(attrs.get(_external.FLAG))
    classes = "markdown-body htmldesk-md " + attrs.pop("class", "")
    extra = "".join(f' {name}="{_esc(value)}"' for name, value in attrs.items() if name != "data-htmldesk-md")
    return (
        f'<div class="{_esc(classes.strip())}"{extra} data-htmldesk-md="{_esc(text)}">'
        f"{_external.guard_images(render(text, safe, target)) if external else render(text, safe, target)}</div>"
    )


def expand(page):
    """Replace every ``<md>`` element of a page (or partial) by its rendered HTML."""
    if "<md" not in page and "<MD" not in page:
        return page
    return _MD.sub(_replace, page)
