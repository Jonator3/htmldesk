"""Nested views: ``<iframe>`` as subtrees of the window's one page, links and navigation.

An ``<iframe name="main" src="home.html">`` in a view is replaced, when the page is built, by a
``<div class="htmldesk-frame" data-htmldesk-frame="main" ...>`` holding the rendered ``home.html``
(its ``<style>`` / ``<link>`` elements and the inside of its ``<body>``). Everything lives in
one document, so the styles are shared. Each frame gets a controller
(:class:`Frame`, or your own subclass) that looks things up inside its own subtree only.
"""

from __future__ import annotations

import html as _html_lib
import posixpath
import re
from collections.abc import Mapping

from . import _app, _dev, _markdown

#: Marker attribute of a frame container (the Rust side checks it when ``src`` is set).
MARK = "data-htmldesk-frame"
_VIEW = "data-htmldesk-view"
_MAX_DEPTH = 8

_IFRAME = re.compile(
    r"<iframe\b(?P<a1>[^>]*?)/>|<iframe\b(?P<a2>[^>]*)>.*?</iframe\s*>", re.I | re.S
)
_ATTR = re.compile(r"""([^\s"'<>/=]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+)))?""")


# --- helpers ------------------------------------------------------------------------------
def _attrs(text):
    found = {}
    for match in _ATTR.finditer(text):
        name = match.group(1).lower()
        value = next((g for g in match.groups()[1:] if g is not None), "")
        found.setdefault(name, _html_lib.unescape(value))
    return found


def _esc(text):
    return (
        str(text).replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;").replace(">", "&gt;")
    )


def _css_string(text):
    return str(text).replace("\\", "\\\\").replace('"', '\\"')


def resolve_view(base_view, href):
    """The view path (relative to the views folder, with ``/``) that ``href`` names when it is
    written in the view ``base_view``. ``None`` for links that are not views: outside
    addresses, ``mailto:``, ``#anchors`` and empty ones."""
    href = (href or "").strip()
    href = href.split("#", 1)[0].split("?", 1)[0]
    if not href or re.match(r"^[a-z][a-z0-9+.-]*:", href, re.I) or href.startswith("//"):
        return None
    if href.startswith("/"):
        path = posixpath.normpath(href.lstrip("/"))
    else:
        base_dir = posixpath.dirname(base_view or "")
        path = posixpath.normpath(posixpath.join(base_dir, href))
    if path == ".." or path.startswith("../"):
        raise ValueError(f"view {href!r} is outside the views folder")
    return path


def owner(element):
    """The frame container an element is inside (not counting the element itself), or ``None``
    when it belongs to the window's own page."""
    current = element.parent_element
    while current is not None:
        if current.has_attribute(MARK):
            return current
        current = current.parent_element
    return None


def _scoped_id(root_query_all, id):
    return root_query_all(f'[id="{_css_string(id)}"]')


def _split_view(html):
    """``(head pieces, body inner)`` of a rendered view: its ``<style>`` / ``<link>`` elements
    and what is inside ``<body>`` (the whole text if it has none)."""
    head_match = re.search(r"<head\b[^>]*>(.*?)</head\s*>", html, re.I | re.S)
    head = head_match.group(1) if head_match else ""
    pieces = "".join(re.findall(r"<style\b.*?</style\s*>|<link\b[^>]*>", head, re.I | re.S))
    body = re.search(r"<body\b[^>]*>(.*)</body\s*>", html, re.I | re.S)
    if body:
        inner = body.group(1)
    else:
        inner = re.sub(r"<!doctype[^>]*>", "", html, flags=re.I)
        inner = re.sub(r"<head\b.*?</head\s*>", "", inner, flags=re.I | re.S)
        inner = re.sub(r"</?html\b[^>]*>", "", inner, flags=re.I)
    return pieces, inner


# --- building the page ------------------------------------------------------------------------
def view_content(window, view, data, depth, stack):
    """The HTML that goes inside a frame showing ``view`` (nested frames already expanded)."""
    if window._views_dir is None:
        raise RuntimeError("a frame needs a views folder: this window was made from html=...")
    if depth > _MAX_DEPTH:
        raise RuntimeError(f"frames are nested more than {_MAX_DEPTH} levels deep ({' > '.join(stack)})")
    if view in stack[:-1]:
        raise RuntimeError(f"view {view!r} contains itself: {' > '.join(stack)}")
    context = window._context()
    context.update(data or {})
    html = _markdown.expand(window._templates.render(view, context))
    _dev.check(html, f"view {view!r}")
    pieces, inner = _split_view(html)
    return expand(window, pieces + inner, view, depth, stack)


def expand(window, html, base_view, depth=0, stack=()):
    """Replace every ``<iframe>`` in ``html`` (written in view ``base_view``) by a frame container."""

    def replace(match):
        attrs = _attrs(match.group("a1") if match.group("a1") is not None else match.group("a2"))
        src = attrs.pop("src", None)
        view = resolve_view(base_view, src) if src else None
        if src and view is None:
            _app.warn(f"<iframe src={src!r}> in {base_view or 'the page'} is not a view and is not loaded")
        name = attrs.get("name") or attrs.get("id") or ""
        content = ""
        if view is not None:
            content = view_content(window, view, {}, depth + 1, stack + (view,))
        return container(attrs, name, view, base_view, content)

    return _IFRAME.sub(replace, html)


def container(attrs, name, view, base_view, content):
    """The ``<div>`` that stands in for an iframe. ``width`` / ``height`` attributes become CSS."""
    attrs = dict(attrs)
    style = attrs.pop("style", "")
    for dim in ("width", "height"):
        value = attrs.pop(dim, None)
        if value:
            value = value.strip()
            style += f";{dim}:{value}{'px' if value.isdigit() else ''}"
    classes = ("htmldesk-frame " + attrs.pop("class", "")).strip()
    attrs.pop(MARK, None)
    attrs.pop(_VIEW, None)
    parts = [f'class="{_esc(classes)}"', f'{MARK}="{_esc(name)}"', f'{_VIEW}="{_esc(view or "")}"']
    if style.strip(";"):
        parts.append(f'style="{_esc(style.strip(";"))}"')
    if view is not None:
        base_dir = posixpath.dirname(base_view or "") or "."
        parts.append(f'src="{_esc(posixpath.relpath(view, base_dir))}"')
    for key, value in attrs.items():
        parts.append(f'{_esc(key)}="{_esc(value)}"')
    return f"<div {' '.join(parts)}>{content}</div>"


# --- controllers --------------------------------------------------------------------------------
class Frame:
    """The controller of one frame (an ``<iframe>``): look things up inside it, listen to it.

    Subclass it and give the class to the window (``Window(..., controllers={"sidebar.html":
    Sidebar})``, or ``controllers={"sidebar": Sidebar}`` by frame name). ``@on`` handlers work
    as in a window and only see this frame's own elements. :meth:`setup` runs once the view is
    in the page, :meth:`teardown` before it is replaced.

    ``frame["id"]``, ``get``, ``in``, ``query_selector`` and ``query_selector_all`` search only
    inside the frame, not in the page around it and not in frames inside it.
    """

    def __init__(self, window, element, name, view_name, data):
        self.window = window
        self.element = element
        self.name = name
        self.view_name = view_name
        self.data = dict(data or {})
        self.alive = True
        self._listeners = []

    # hooks
    def setup(self):
        """Called after the view has been loaded into the frame."""

    def teardown(self):
        """Called before the frame's view is replaced (or its page goes away)."""

    # scoped lookup
    def _owns(self, element):
        return owner(element) == self.element

    def _own_all(self, found):
        return [e for e in found if self._owns(e)]

    def __getitem__(self, id):
        found = self.get(id)
        if found is None:
            raise KeyError(id)
        return found

    def get(self, id):
        for candidate in self._own_all(_scoped_id(self.element.query_selector_all, id)):
            return candidate
        return None

    def __contains__(self, id):
        return self.get(id) is not None

    def query_selector(self, selector):
        for found in self.element.query_selector_all(selector):
            if self._owns(found):
                return found
        return None

    def query_selector_all(self, selector):
        return self._own_all(self.element.query_selector_all(selector))

    def add_event_listener(self, types, callback, once=False):
        """Listen on the frame (events from inside it bubble up to it)."""
        self.element.add_event_listener(types, callback, once)
        self._listeners.append((types, callback))

    def remove_event_listener(self, types, callback):
        self.element.remove_event_listener(types, callback)
        self._listeners = [(t, c) for t, c in self._listeners if not (t == types and c is callback)]

    # templates and navigation
    def render(self, template, data=None):
        return self.window.render(template, data)

    def navigate(self, view, data=None):
        """Load another view into this frame."""
        self.window.navigate(view, data, target=self)

    def back(self):
        return self.window.back(self)

    def forward(self):
        return self.window.forward(self)

    @property
    def parent_frame(self):
        """The frame this one is inside, or ``None`` when it sits in the window's own page."""
        outer = owner(self.element)
        return None if outer is None else self.window._frame_ctl.get(outer)

    @property
    def views(self):
        """The frames directly inside this one, by name."""
        return FrameMap(self.window, self.element)

    def _teardown(self):
        if not self.alive:
            return
        self.alive = False
        try:
            self.teardown()
        finally:
            for types, callback in self._listeners:
                try:
                    self.element.remove_event_listener(types, callback)
                except Exception:
                    pass
            self._listeners = []

    def __repr__(self):
        return f"<Frame {self.name!r} view={self.view_name!r}>"


class FrameMap(Mapping):
    """``window.views``: the frame controllers by frame name."""

    def __init__(self, window, within=None):
        self._window = window
        self._within = within

    def _all(self):
        window = self._window
        found = {}
        for element, controller in window._frame_ctl.items():
            if not controller.name or controller.name in found:
                continue
            if self._within is None or owner(element) == self._within:
                found[controller.name] = controller
        return found

    def __getitem__(self, name):
        return self._all()[name]

    def __iter__(self):
        return iter(self._all())

    def __len__(self):
        return len(self._all())

    def __repr__(self):
        return f"<views {list(self._all())}>"


# --- attaching controllers to the frames of a page ---------------------------------------------------
def controller_class(window, name, view):
    table = window.controllers
    for key in (name, view):
        if key and key in table:
            return table[key]
    return Frame


def make_controller(window, element, data):
    name = element.get_attribute(MARK) or ""
    view = element.get_attribute(_VIEW) or None
    cls = controller_class(window, name, view)
    if not (isinstance(cls, type) and issubclass(cls, Frame)):
        raise TypeError(f"the controller for frame {name or view!r} must be a subclass of htmldesk.Frame")
    controller = cls(window, element, name, view, data)
    # A controller picked by frame name serves whatever view the frame shows later, so
    # ids it expects may be missing: skip those handlers instead of failing the navigation.
    controller._strict = not (name and name in window.controllers)
    window._frame_ctl[element] = controller
    return controller


def create(window, root=None, data=None):
    """Make the controllers of the frames of the page (or inside ``root``, which is one too if it
    is a frame itself) and register them, so lookups know the page has frames. Nothing runs
    yet: :func:`start` binds their ``@on`` handlers and calls ``setup()``."""
    found = []
    if root is not None and root.has_attribute(MARK):
        found.append(root)
    scope = window.view if root is None else root
    found.extend(scope.query_selector_all(f"[{MARK}]"))
    created = []
    for element in found:
        if element in window._frame_ctl:
            continue
        own = data if (root is not None and element == root) else None
        created.append(make_controller(window, element, own))
    return created


def start(window, created):
    from ._on import bind

    for controller in created:
        bind(controller, controller, getattr(controller, "_strict", True))
    for controller in created:
        key = controller.element
        if key not in window._history:
            window._history[key] = _History(controller.view_name, controller.data)
        controller.setup()
    _check_ids(window)


def attach(window, root=None, data=None):
    """:func:`create` and :func:`start` in one go (for a frame that is loaded into a running window)."""
    created = create(window, root, data)
    start(window, created)
    return created


def detach(window, root=None):
    """Tear down the controllers of the frames inside ``root`` (and ``root`` itself), inner first."""
    from ._on import unbind

    victims = [c for e, c in window._frame_ctl.items() if root is None or e == root or _inside(e, root)]
    for controller in reversed(victims):
        controller._teardown()
        unbind(controller, controller)
        window._frame_ctl.pop(controller.element, None)
        if root is None:
            window._history.pop(controller.element, None)


def _inside(element, root):
    current = element.parent_element
    while current is not None:
        if current == root:
            return True
        current = current.parent_element
    return False


def _check_ids(window):
    """Dev mode: the frames share one page, so the same id in two views clashes."""
    if not _app.is_dev():
        return
    seen = {}
    for element in window.view.query_selector_all("[id]"):
        ident = element.id
        scope = owner(element)
        label = "the page" if scope is None else f"frame {scope.get_attribute(MARK) or '?'}"
        if ident in seen and seen[ident] != label:
            key = (ident, seen[ident], label)
            if key not in window._warned_ids:
                window._warned_ids.add(key)
                _app.warn(
                    f"id {ident!r} is used in {seen[ident]} and in {label}: they share one page, "
                    "so CSS '#{0}' hits both; use frame[...] to look it up inside one frame".format(ident)
                )
        seen.setdefault(ident, label)


class _History:
    """The back/forward list of one frame (or of the window's own page)."""

    def __init__(self, view, data):
        self.entries = [(view, dict(data or {}))]
        self.pos = 0

    def push(self, view, data):
        del self.entries[self.pos + 1 :]
        self.entries.append((view, dict(data or {})))
        self.pos = len(self.entries) - 1

    def can_back(self):
        return self.pos > 0

    def can_forward(self):
        return self.pos < len(self.entries) - 1


# --- ``src`` set on a frame element -----------------------------------------------------------------
def _src_changed(element):
    """Called by the engine when ``set_attribute("src", ...)`` is used on a frame container."""
    window = None
    for candidate in list(_app.windows):
        if candidate.view._doc_id() == element._doc_id():
            window = candidate
            break
    if window is None:
        return
    outer = owner(element)
    base = window._frame_ctl[outer].view_name if outer is not None and outer in window._frame_ctl else window._view_name
    view = resolve_view(base, element.get_attribute("src"))
    if view is None or view == (element.get_attribute(_VIEW) or None):
        return
    window._navigate_element(element, view, None, record=True, kind="src")
