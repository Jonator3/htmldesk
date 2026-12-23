"""The ``Window`` class."""

from __future__ import annotations

from pathlib import Path

from . import _aio, _app, _assets, _dev, _external, _frames, _markdown, _settings, _theme
from ._icons import template_icons
from ._events import AppEvent, EventType
from ._native import Element, TemplateError, _NativeWindow, _Templates  # noqa: F401
from ._on import bind, unbind
from ._system_sounds import SystemSound

_APP_EVENTS = (EventType.THEME_CHANGED, EventType.SETTING_CHANGED, EventType.NAVIGATED,
               EventType.MARKDOWN_CHANGED, EventType.LINK_CLICKED)


def _size(value, name):
    if value is None:
        return None
    try:
        width, height = value
        return (float(width), float(height))
    except (TypeError, ValueError):
        raise TypeError(f"{name} must be a (width, height) pair or None") from None


class Window(_NativeWindow):
    """A window showing one view.

    ``Window("views/", "main.html", title="Notes")`` renders ``views/main.html`` as a template
    (with ``data=`` plus ``htmldesk.globals`` and ``settings``); ``Window(html="<h1>Hi</h1>")``
    shows HTML from a string as it is. Windows open when :func:`htmldesk.run` starts (or at
    once if it is already running); pass ``show=False`` to create one now and open it later
    with :meth:`show`.

    Options: ``title``, ``width`` / ``height`` (starting size), ``min_size`` / ``max_size``
    (``(width, height)``), ``resizable``, ``fullscreen``, ``icon`` (a PNG or SVG file). They
    can be read and changed later as attributes, for example ``window.title = "Notes*"``.

    :meth:`hide` takes the window off the screen but keeps it (content and handlers stay, and
    it can be edited while hidden); :meth:`show` brings it back. :meth:`close` ends it for
    good. ``htmldesk.run()`` returns once no window is shown (and no async work is pending).

    Elements are reached like a dict: ``window["save"]`` (only elements of the window's own
    page: elements inside an ``<iframe>`` belong to that frame, see :attr:`views`). Methods
    decorated with :func:`htmldesk.on` in a subclass are attached automatically.

    Nested views: an ``<iframe name="main" src="home.html">`` loads that view into the page.
    ``window.navigate("settings.html", target="main")``, ``<a href=... target="main">`` and
    ``frame_element.set_attribute("src", ...)`` load another one; :meth:`back` and
    :meth:`forward` walk each frame's history; ``window.views["main"]`` is the frame's
    controller (an :class:`htmldesk.Frame`; ``controllers=`` picks your own subclass).
    """

    #: Controller classes for frames, by view file or by frame name (see ``controllers=``).
    controllers: dict = {}

    def __init__(
        self,
        views_dir=None,
        view=None,
        *,
        html=None,
        data=None,
        title="htmldesk",
        width=900,
        height=640,
        min_size=None,
        max_size=None,
        resizable=True,
        fullscreen=False,
        icon=None,
        controllers=None,
        show=True,
    ):
        if html is not None and view is not None:
            raise ValueError("give either a view name or html=..., not both")
        if html is None and views_dir is None:
            raise ValueError("nothing to show: give a views folder (and a view name) or html=...")
        if html is None and view is None:
            view = "index.html"
        if data is not None and not isinstance(data, dict):
            raise TypeError("data must be a dict")
        self._views_dir = None if views_dir is None else Path(views_dir)
        self._templates = _Templates(views_dir)
        self._view_name = view
        self._data = dict(data) if data else {}
        self._app_listeners = []
        self._root_style = ""
        self.controllers = {**type(self).controllers, **(controllers or {})}
        self._frame_ctl = {}
        self._history = {}
        self._warned_ids = set()
        self._navigated = False
        page = self._compose(html)
        self.view = self._init(
            None if views_dir is None else str(views_dir),
            page,
            str(title),
            float(width),
            float(height),
            _size(min_size, "min_size"),
            _size(max_size, "max_size"),
            bool(resizable),
            bool(fullscreen),
            None if icon is None else str(icon),
        )
        root = self.view.query_selector("html")
        self._root_style = (root.get_attribute("style") or "") if root is not None else ""
        _app.windows.add(self)
        _theme.apply_to_window(self)
        if self._view_name is not None:
            self._history[None] = _frames._History(self._view_name, self._data)
        self.view.add_event_listener(EventType.CLICK, self._link_clicked)
        self.view.add_event_listener(EventType.CHANGE, self._task_changed)
        self.view.add_event_listener(EventType.CLICK, self._external_image_clicked)
        frames = _frames.create(self)
        bind(self, self)
        _frames.start(self, frames)
        _external.autoload(self.view)
        if show:
            self.show()

    def show(self):
        """Open the window (when ``htmldesk.run()`` is running, at once; otherwise when it starts).
        A hidden window comes back; a closed one cannot be shown again."""
        super().show()
        if _app.open_hook is not None:
            _app.open_hook(self)

    # --- page building --------------------------------------------------------------------
    def _context(self, data=None):
        context = {"icons": template_icons}
        context.update(_app.template_globals)
        from ._settings import instance as settings

        context["settings"] = settings.as_dict()
        context["theme"] = _theme.effective()
        context.update(self._data if data is None else data)
        return context

    def _compose(self, html=None):
        """The finished page text: template rendered, default theme and global CSS added."""
        if html is None:
            html = self._templates.render(self._view_name, self._context())
            where = f"view {self._view_name!r}"
        else:
            where = "html=..."
        html = _markdown.expand(html)
        _dev.check(html, where)
        html = _frames.expand(self, html, self._view_name)
        return _assets.inject(html)

    def render(self, template, data=None):
        """Render a template file from the views folder to a string, with the same strict,
        auto-escaping rules as the views (``htmldesk.globals`` and ``settings`` are available
        too). Typical use: ``window["list"].inner_html = window.render("rows.html", {"items": items})``."""
        if data is not None and not isinstance(data, dict):
            raise TypeError("data must be a dict")
        context = self._context({})
        context.update(data or {})
        return _markdown.expand(self._templates.render(template, context))

    def render_string(self, source, data=None):
        """Like :meth:`render` for template text."""
        if data is not None and not isinstance(data, dict):
            raise TypeError("data must be a dict")
        context = self._context({})
        context.update(data or {})
        return _markdown.expand(self._templates.render_string(source, context))

    def reload(self, data=None):
        """Render the view's template again (with new ``data=`` if given) and replace the page.

        Listeners added with ``add_event_listener`` on elements of the old page are gone;
        ``@on`` handlers are attached again, then :meth:`on_reload` runs. Not for windows made
        from ``html=``.
        """
        if self._view_name is None:
            raise RuntimeError("this window was made from html=...: there is no template to reload")
        if data is not None:
            if not isinstance(data, dict):
                raise TypeError("data must be a dict")
            self._data = dict(data)
        self._replace_page(self._compose())
        self.on_reload()

    def _replace_page(self, page):
        """Swap the page's content for a freshly built one: frames are torn down and attached again.
        After a ``navigate`` to another view, handlers for ids the new page lacks are skipped."""
        _frames.detach(self)
        self.view.query_selector("html").inner_html = _inside_html(page)
        _theme.apply_to_window(self)
        unbind(self, self)
        frames = _frames.create(self)
        bind(self, self, strict=not self._navigated)
        _frames.start(self, frames)
        _external.autoload(self.view)

    def on_reload(self):
        """Called after :meth:`reload` has replaced the page; add your own listeners here."""

    @property
    def viewport_size(self):
        """Size of the drawing area in physical pixels, ``(width, height)`` (what is really drawn)."""
        return self.view.viewport_size

    # --- element lookup and listeners go to the window's view ----------------------------
    # Lookups see the window's own page only: elements inside an <iframe> belong to its frame.
    def _owns(self, element):
        return _frames.owner(element) is None

    def __getitem__(self, id: str) -> Element:
        if not self._frame_ctl:
            return self.view[id]
        found = self.get(id)
        if found is None:
            raise KeyError(id)
        return found

    def __contains__(self, id: str) -> bool:
        if not self._frame_ctl:
            return id in self.view
        return self.get(id) is not None

    def get(self, id: str) -> Element | None:
        found = self.view.get(id)
        if found is None or not self._frame_ctl or self._owns(found):
            return found
        for candidate in _frames._scoped_id(self.view.query_selector_all, id):
            if self._owns(candidate):
                return candidate
        return None

    def query_selector(self, selector: str) -> Element | None:
        if not self._frame_ctl:
            return self.view.query_selector(selector)
        for candidate in self.view.query_selector_all(selector):
            if self._owns(candidate):
                return candidate
        return None

    def query_selector_all(self, selector: str) -> list[Element]:
        found = self.view.query_selector_all(selector)
        if not self._frame_ctl:
            return found
        return [e for e in found if self._owns(e)]

    def create_element(self, tag: str) -> Element:
        """A new element that is not in the page yet; add it with ``append_child()`` or
        ``insert_before()`` of an element in the page."""
        return self.view.create_element(tag)

    @property
    def active_element(self) -> Element | None:
        """The element with the keyboard focus, or ``None``."""
        return self.view.active_element

    def add_event_listener(self, types, callback, once=False):
        """Listen on the whole window (events bubble up to it). ``types`` may include
        ``EventType.CLOSE_REQUESTED`` (``e.prevent_default()`` keeps the window open),
        ``THEME_CHANGED`` and ``SETTING_CHANGED``."""
        native, own = _split(types)
        if own:
            if not callable(callback):
                raise TypeError("the event handler must be callable")
            for kind in own:
                if not any(k is kind and cb is callback for k, cb, _ in self._app_listeners):
                    self._app_listeners.append((kind, callback, once))
        if native is not None:
            self.view.add_event_listener(native, callback, once)

    def remove_event_listener(self, types, callback):
        native, own = _split(types)
        if own:
            self._app_listeners = [
                (k, cb, o) for k, cb, o in self._app_listeners if not (k in own and cb is callback)
            ]
        if native is not None:
            self.view.remove_event_listener(native, callback)

    def _emit_app_event(self, event):
        for entry in list(self._app_listeners):
            kind, callback, once = entry
            if kind is event.type:
                if once and entry in self._app_listeners:
                    self._app_listeners.remove(entry)
                try:
                    _aio.call_handler(callback, event)
                except Exception:
                    _app.report_error()

    # --- nested views and navigation --------------------------------------------------------
    @property
    def views(self):
        """The frames of this window by name: ``window.views["main"]`` is the controller
        (an :class:`htmldesk.Frame`) of the ``<iframe name="main">``."""
        return _frames.FrameMap(self)

    def navigate(self, view, data=None, target=None):
        """Show another view. ``target`` is the name of a frame (or a :class:`htmldesk.Frame`);
        ``None`` replaces the whole window's page. ``data`` is the template data of the new view
        (not kept from the old one). ``view`` is a path inside the views folder.
        Raises ``TemplateError`` for a template problem and ``FileNotFoundError`` for a missing view."""
        if data is not None and not isinstance(data, dict):
            raise TypeError("data must be a dict")
        path = _frames.resolve_view("", view)
        if path is None:
            raise ValueError(f"{view!r} is not a view in the views folder")
        self._navigate_element(self._target_element(target), path, data, record=True, kind="navigate")

    def back(self, target=None):
        """Go back in the history of a frame (or of the window); ``False`` if there is nothing before."""
        return self._step(target, -1)

    def forward(self, target=None):
        """Go forward again after :meth:`back`; ``False`` if there is nothing after."""
        return self._step(target, +1)

    def can_go_back(self, target=None):
        hist = self._history.get(self._target_element(target))
        return bool(hist and hist.can_back())

    def can_go_forward(self, target=None):
        hist = self._history.get(self._target_element(target))
        return bool(hist and hist.can_forward())

    def _target_element(self, target):
        """The frame container named by ``target`` (``None`` for the whole window)."""
        if target is None or target == "_top":
            return None
        if isinstance(target, _frames.Frame):
            if target.window is not self or not target.alive:
                raise ValueError("that frame does not belong to this window (or is gone)")
            return target.element
        for element, controller in self._frame_ctl.items():
            if controller.name == target:
                return element
        raise KeyError(f"there is no frame named {target!r}")

    def _frame_stack(self, element):
        """The views the frame ``element`` sits in (outermost first), for the nesting checks."""
        stack = []
        outer = _frames.owner(element)
        while outer is not None:
            controller = self._frame_ctl.get(outer)
            if controller is not None and controller.view_name:
                stack.insert(0, controller.view_name)
            outer = _frames.owner(outer)
        if self._view_name:
            stack.insert(0, self._view_name)
        return tuple(stack)

    def _navigate_element(self, element, view, data, record, kind):
        data = dict(data or {})
        if element is None:
            if self._views_dir is None:
                raise RuntimeError("this window was made from html=...: it has no views folder to navigate in")
            if record:
                self._history.setdefault(None, _frames._History(self._view_name, self._data)).push(view, data)
            self._view_name = view
            self._data = data
            self._navigated = True
            self._replace_page(self._compose())
            controller, name = None, None
        else:
            old = self._frame_ctl.get(element)
            if record:
                hist = self._history.setdefault(
                    element, _frames._History(old.view_name if old else None, old.data if old else {})
                )
                hist.push(view, data)
            content = ""
            if view is not None:
                stack = self._frame_stack(element) + (view,)
                content = _frames.view_content(self, view, data, len(stack) - 1, stack)
            _frames.detach(self, element)
            element.set_attribute(_frames._VIEW, view or "")
            element.inner_html = content
            if view is not None:
                import posixpath

                outer = _frames.owner(element)
                base = (self._frame_ctl[outer].view_name if outer in self._frame_ctl else None) if outer is not None else self._view_name
                base_dir = posixpath.dirname(base or "") or "."
                element.set_attribute("src", posixpath.relpath(view, base_dir))
            _frames.attach(self, element, data)
            controller = self._frame_ctl.get(element)
            name = controller.name if controller else ""
        _external.autoload(self.view)
        self._emit_app_event(
            AppEvent(EventType.NAVIGATED, target=name, frame=controller, view=view, data=data, kind=kind)
        )

    def _step(self, target, delta):
        element = self._target_element(target)
        hist = self._history.get(element)
        if hist is None:
            return False
        new = hist.pos + delta
        if not 0 <= new < len(hist.entries):
            return False
        view, data = hist.entries[new]
        hist.pos = new
        self._navigate_element(element, view, data, record=False, kind="back" if delta < 0 else "forward")
        return True

    def _task_changed(self, event):
        """A task-list checkbox of a markdown element was clicked: change the markdown source to match."""
        box = event.target
        if box is None or not box.matches("input.task-list-item-checkbox"):
            return
        holder = box.closest("[data-htmldesk-md]")
        if holder is None:
            return
        boxes = holder.query_selector_all("input.task-list-item-checkbox")
        index = next((i for i, b in enumerate(boxes) if b == box), None)
        if index is None:
            return
        source = _markdown.toggle_task(holder.markdown or "", index, box.checked)
        if source is None:
            return
        holder.set_attribute("data-htmldesk-md", source)
        self._emit_app_event(AppEvent(EventType.MARKDOWN_CHANGED, element=holder, markdown=source,
                                      index=index, checked=box.checked))

    async def confirm_external(self, url):
        """Ask the user whether an external link may be opened. Override it to change the question."""
        from .dialog import Dialog

        answer = await Dialog(
            f"This link leads outside the app:\n\n{url}\n\nOpen it in your default program?",
            buttons={"Open": True, "Cancel": False},
            default="Cancel",
            title="Open external link",
            parent=self,
            sound=SystemSound.WARNING,
        ).show()
        return bool(answer)

    def open_external(self, url):
        """Open ``url`` in the desktop's default program (the browser for web addresses)."""
        if _app.url_hook is not None:
            _app.url_hook(url)
            return
        import webbrowser

        webbrowser.open(url)

    async def _external_link(self, url):
        if getattr(self, "_asking_external", False):
            return
        self._asking_external = True
        try:
            if await self.confirm_external(url):
                self.open_external(url)
        finally:
            self._asking_external = False

    def _external_image_clicked(self, event):
        """The "Load image" button of an external-image placeholder (see ``_external``)."""
        if event.target is None:
            return
        button = event.target.closest("button.htmldesk-ext-load")
        if button is None or button.disabled:
            return
        holder = button.closest(".htmldesk-ext-img")
        if holder is not None and _external.flag_on(holder):
            _aio.spawn(_external.load_into(holder))

    def _link_clicked(self, event):
        """``<a href=... target=...>``: follow links to views the way a browser does."""
        if event.button not in (0, None) or event.target is None:
            return
        link = event.target.closest("a[href]")
        if link is None:
            return
        url = _external.external_url(link.get_attribute("href"))
        if url is not None:
            event.prevent_default()
            if _external.flag_on(link):
                if _external.is_trusted_url(url):
                    self.open_external(url)
                else:
                    _aio.spawn(self._external_link(url))
            else:
                _app.warn(f"the link to {url!r} was not opened: add the attribute allow_external_links to the element that holds it")
            return
        outer = _frames.owner(link)
        base = self._view_name
        if outer is not None and outer in self._frame_ctl:
            base = self._frame_ctl[outer].view_name
        if _external.flag_on(link, _external.NO_NAVIGATION):
            event.prevent_default()
            try:
                found = _frames.resolve_view(base, link.get_attribute("href"))
            except ValueError:
                found = None
            self._emit_app_event(AppEvent(EventType.LINK_CLICKED, element=link,
                                          href=link.get_attribute("href") or "", view=found,
                                          target=(link.get_attribute("target") or "").strip()))
            return
        if self._views_dir is None:
            return
        view = _frames.resolve_view(base, link.get_attribute("href"))
        if view is None:
            return
        target = (link.get_attribute("target") or "_self").strip()
        if target == "_self":
            element = outer
        elif target == "_parent":
            element = None if outer is None else _frames.owner(outer)
        elif target == "_top":
            element = None
        elif target == "_blank":
            _app.warn(f"link to {view!r} has target=\"_blank\": there are no other windows to open it in; it is ignored")
            return
        else:
            element = self._target_element(target)
        event.prevent_default()
        self._navigate_element(element, view, None, record=True, kind="navigate")

    # --- state ----------------------------------------------------------------------------
    def set_icon(self, path):
        """Give this window its own icon (PNG or SVG file); ``None`` goes back to the default."""
        self._set_icon(None if path is None else str(path))

    def _on_closed(self):
        """Called once the window is gone, however it was closed."""


def _split(types):
    """Separate app events (kept in Python) from page events (handled by the engine)."""
    if isinstance(types, EventType):
        items = [types]
    elif isinstance(types, str):
        return types, []  # the engine rejects plain strings with a helpful error
    else:
        try:
            items = list(types)
        except TypeError:
            return types, []
    own = [t for t in items if t in _APP_EVENTS]
    rest = [t for t in items if t not in _APP_EVENTS]
    if isinstance(types, EventType):
        return (None, own) if own else (types, [])
    return (rest if rest or not own else None), own


def _inside_html(page):
    """What goes inside ``<html>`` for ``reload``: everything between the root tags."""
    import re

    match = re.search(r"<html(?:\s[^>]*)?>(.*)</html\s*>", page, re.I | re.S)
    if match:
        return match.group(1)
    return page
