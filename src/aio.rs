//! asyncio support for `async def` handlers.
//!
//! The asyncio loop runs on the same thread as the window loop. It is not run in a thread of
//! its own: the window loop calls `htmldesk._aio.pump()` after every batch of events (and every
//! few milliseconds while tasks are waiting), which runs one asyncio iteration. So coroutines
//! can use elements directly, and no command queue between threads is needed.

use std::sync::atomic::{AtomicBool, Ordering};

use pyo3::prelude::*;

/// Set once any coroutine has been scheduled; until then the pump is never called.
static USED: AtomicBool = AtomicBool::new(false);
/// Something may have been scheduled since the last pump.
static DIRTY: AtomicBool = AtomicBool::new(false);
/// The last pump reported tasks or callbacks that are still waiting.
static ACTIVE: AtomicBool = AtomicBool::new(false);

pub fn mark_dirty() {
    DIRTY.store(true, Ordering::SeqCst);
}

/// Called after every Python handler: it may have woken a future or scheduled a callback.
pub fn note_handler_ran() {
    if USED.load(Ordering::SeqCst) {
        mark_dirty();
    }
}

pub fn needs_pump() -> bool {
    USED.load(Ordering::SeqCst) && (DIRTY.load(Ordering::SeqCst) || ACTIVE.load(Ordering::SeqCst))
}

/// Run a coroutine returned by an `async def` handler as an asyncio task.
pub fn spawn(py: Python<'_>, coro: &Bound<'_, PyAny>) -> PyResult<()> {
    USED.store(true, Ordering::SeqCst);
    py.import("htmldesk._aio")?.call_method1("spawn", (coro,))?;
    mark_dirty();
    Ok(())
}

/// Run one asyncio iteration. Returns whether work is still waiting (the window loop then
/// comes back soon, even when no window event arrives).
pub fn pump(py: Python<'_>) -> bool {
    DIRTY.store(false, Ordering::SeqCst);
    let active = py
        .import("htmldesk._aio")
        .and_then(|m| m.call_method0("pump"))
        .and_then(|r| r.extract::<bool>())
        .unwrap_or_else(|err| {
            err.print(py);
            false
        });
    ACTIVE.store(active, Ordering::SeqCst);
    active
}

pub fn reset() {
    DIRTY.store(false, Ordering::SeqCst);
    ACTIVE.store(false, Ordering::SeqCst);
}

/// Called from Python (`htmldesk._aio`) when it schedules something itself.
#[pyfunction]
pub fn _aio_dirty() {
    USED.store(true, Ordering::SeqCst);
    mark_dirty();
}
