"""asyncio support: ``async def`` handlers run on this loop.

The loop is not run by ``asyncio.run()``. The window loop calls :func:`pump` after every batch
of events (and every few milliseconds while tasks are waiting), and each call runs one asyncio
iteration on the same thread. So coroutines can use elements directly, with no locks.
"""

import asyncio
import traceback

from . import _native

_loop = None


def loop():
    """The asyncio loop that runs handler coroutines (created on first use)."""
    global _loop
    if _loop is None:
        _loop = asyncio.new_event_loop()
    return _loop


def _report(task):
    # Same rule as for sync handlers: print the traceback and keep running.
    if task.cancelled():
        return
    error = task.exception()
    if error is not None:
        traceback.print_exception(type(error), error, error.__traceback__)


def spawn(coro):
    """Run a coroutine as a task. Used for ``async def`` handlers; also public as
    ``htmldesk.create_task()``."""
    task = loop().create_task(coro)
    task.add_done_callback(_report)
    _native._aio_dirty()
    return task


def call_soon_threadsafe(callback, *args):
    """Run ``callback(*args)`` on the GUI thread. Safe to call from any thread."""
    loop().call_soon_threadsafe(callback, *args)
    _native._aio_dirty()
    _native._wake()


def _has_work(lp):
    return bool(lp._ready) or bool(lp._scheduled) or bool(asyncio.all_tasks(lp))


def pump():
    """Run one iteration of the loop. Returns whether work is still waiting."""
    lp = _loop
    if lp is None:
        return False
    lp.call_soon(lp.stop)
    lp.run_forever()
    return _has_work(lp)


def call_handler(callback, event):
    """Call a Python event handler; an ``async def`` handler becomes a task."""
    import inspect

    result = callback(event)
    if inspect.iscoroutine(result):
        spawn(result)
