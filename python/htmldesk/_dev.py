"""Dev-mode checks of a page's HTML (see ``htmldesk.set_dev``)."""

import re
from html.parser import HTMLParser

from . import _app

_URL_ATTRS = {"link": "href", "img": "src", "iframe": "src", "source": "src", "video": "src", "audio": "src", "image": "href"}
_OUTSIDE = re.compile(r"^\s*(?:[a-z][a-z0-9+.-]*:)?//|^\s*(?:https?|ftp|ws|wss):", re.I)
_CSS_URL = re.compile(r"""(?:url\(\s*|@import\s+)['"]?\s*((?:https?:)?//[^'")\s;]+)""", re.I)


class _Checker(HTMLParser):
    def __init__(self, where):
        super().__init__(convert_charrefs=True)
        self.where = where
        self.ids = {}
        self.in_style = False

    def warn(self, message):
        line, _ = self.getpos()
        _app.warn(f"{self.where}, line {line}: {message}")

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script":
            self.warn("<script> is ignored: there is no JavaScript. Use event listeners in Python.")
        if tag == "style":
            self.in_style = True
        for name in attrs:
            if name.startswith("on") and len(name) > 2 and name[2:].isalpha():
                self.warn(f"{name}=... is ignored: attach handlers in Python (add_event_listener / @on)")
        ident = attrs.get("id")
        if ident:
            if ident in self.ids:
                self.warn(f"duplicate id {ident!r} (first used on line {self.ids[ident]}): view[{ident!r}] finds only one")
            else:
                self.ids[ident] = self.getpos()[0]
        attr = _URL_ATTRS.get(tag)
        if attr and attrs.get(attr) and _OUTSIDE.match(attrs[attr]):
            self.warn(f"<{tag} {attr}={attrs[attr]!r}> is not loaded: outside addresses are blocked, only files from the views folder are used")
        if tag == "a" and attrs.get("href") and _OUTSIDE.match(attrs["href"]):
            self.warn(f"link to {attrs['href']!r} will not open: htmldesk does not load outside addresses")
        style = attrs.get("style")
        if style:
            self._css(style)

    def handle_endtag(self, tag):
        if tag == "style":
            self.in_style = False

    def handle_data(self, data):
        if self.in_style:
            self._css(data)

    def _css(self, css):
        for match in _CSS_URL.finditer(css):
            self.warn(f"CSS asks for {match.group(1)!r}, which is not loaded (outside addresses are blocked)")


def check(page, where):
    """Print warnings for a rendered page. Does nothing unless dev mode is on."""
    if not _app.is_dev():
        return
    checker = _Checker(where)
    try:
        checker.feed(page)
        checker.close()
    except Exception as error:  # a page the checker cannot read: the engine will cope or complain
        _app.warn(f"{where}: could not check the page ({error})")
