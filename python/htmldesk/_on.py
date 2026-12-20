"""``@on`` decorators and ``bind()``."""

from . import _app
from ._events import EventType


def _as_list(types):
    return [types] if isinstance(types, EventType) else list(types)


def on(types, id=None, *, selector=None, once=False, optional=False):
    """Mark a method as a handler: ``@on(EventType.CLICK, "save")``.

    Give the element ``id``, or a CSS ``selector`` (which also matches elements that are
    added later). ``types`` is one ``EventType`` or a list of them. The handler is attached
    when the window is created (or by :func:`bind`).

    A missing id raises ``KeyError`` (it catches typos). ``optional=True`` attaches the
    handler only on pages that have the element, for a window that shows several views.
    """
    if (id is None) == (selector is None):
        raise TypeError("@on needs exactly one of: an element id, or selector=...")
    kinds = _as_list(types)

    def decorate(fn):
        if not callable(fn):
            raise TypeError("@on must decorate a function or method")
        fn.__dict__.setdefault("_htmldesk_on", []).append((kinds, id, selector, once, optional))
        return fn

    return decorate


class _Delegated:
    """The event handed to a selector handler: ``current_target`` is the matched element."""

    __slots__ = ("_event", "current_target")

    def __init__(self, event, current_target):
        self._event = event
        self.current_target = current_target

    def __getattr__(self, name):
        return getattr(self._event, name)


def _register(view, handler, kinds, id, selector, once, strict=True, optional=False):
    """Attach one handler. Returns the delegating listener for selector handlers (else None)."""
    if id is not None:
        if id not in view:
            if optional:
                return None
            if not strict:
                _app.warn(f"@on: no element with id {id!r} on this page: {getattr(handler, '__qualname__', handler)} is not attached")
                return None
            raise KeyError(f"@on: there is no element with id {id!r}")
        view[id].add_event_listener(kinds, handler, once=once)
        return None

    owns = getattr(view, "_owns", None)  # a window or frame only sees its own elements

    def delegate(event):
        target = event.target
        try:
            if target is None or (owns is not None and not owns(target)):
                return None
            match = target.closest(selector)
            if match is None or (owns is not None and not owns(match)):
                return None
        except RuntimeError:  # an earlier handler removed the element (e.g. a link that navigated)
            return None
        if once:
            view.remove_event_listener(kinds, delegate)
        return handler(_Delegated(event, match))

    view.add_event_listener(kinds, delegate)
    return (kinds, delegate)


def bind(obj, view, strict=True):
    """Attach every ``@on``-decorated method of ``obj`` to ``view`` (a Window or a View).

    ``Window`` subclasses are bound automatically; use this for any other object. A handler
    for an id that is not there raises ``KeyError``, unless ``strict`` is false (then it is
    skipped, with a warning in dev mode: used after navigating to a different view).
    """
    done = set()
    for cls in type(obj).__mro__:
        for name, member in vars(cls).items():
            if name in done:
                continue
            done.add(name)
            registrations = getattr(member, "_htmldesk_on", None)
            if not registrations:
                continue
            handler = getattr(obj, name)
            for kinds, id, selector, once, optional in registrations:
                delegate = _register(view, handler, kinds, id, selector, once, strict, optional)
                if delegate is not None:
                    try:
                        obj.__dict__.setdefault("_htmldesk_delegates", []).append(delegate)
                    except AttributeError:
                        pass
    return obj


def unbind(obj, view):
    """Remove the selector listeners that :func:`bind` added for ``obj`` (used when the page
    is replaced, so that binding again does not run a handler twice)."""
    delegates = obj.__dict__.pop("_htmldesk_delegates", [])
    for kinds, delegate in delegates:
        try:
            view.remove_event_listener(kinds, delegate)
        except Exception:
            pass
