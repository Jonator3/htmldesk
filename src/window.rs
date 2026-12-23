//! Windows: the Python-facing window core, the registry the event loop works from, and the
//! functions `run()` / `quit()`.
//!
//! All of this lives on the main thread (the one that calls `htmldesk.run()`). Python code asks
//! for things (open a window, close one, quit) by queueing them here and waking the event loop;
//! the loop (`run.rs`) carries them out, because only code running inside the loop can create
//! or destroy winit windows.

use std::cell::{Cell, RefCell};
use std::path::PathBuf;
use std::rc::Rc;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex};

use blitz_dom::DocumentConfig;
use blitz_html::{HtmlDocument, HtmlProvider};
use blitz_shell::{BlitzShellEvent, BlitzShellProxy};
use pyo3::exceptions::{PyFileNotFoundError, PyRuntimeError, PyValueError};
use pyo3::prelude::*;

use crate::aio;
use crate::loader::LocalProvider;
use crate::pyapi::PyView;
use crate::run as event_loop;
use crate::shared::Shared;

/// A window icon: straight (not premultiplied) RGBA pixels.
pub struct IconData {
    pub rgba: Vec<u8>,
    pub width: u32,
    pub height: u32,
}

/// Where a window is in its life.
#[derive(Copy, Clone, Debug, PartialEq, Eq)]
pub enum Phase {
    /// Created, never shown.
    Created,
    /// Shown, or queued to be shown.
    Open,
    /// Was shown and has been hidden. It keeps its content and can be shown again.
    Hidden,
    /// Was shown and has been closed. A closed window cannot be reopened (see `Hidden`).
    Closed,
}

pub struct WindowState {
    pub shared: Rc<Shared>,
    pub title: RefCell<String>,
    pub width: Cell<f64>,
    pub height: Cell<f64>,
    pub min_size: Cell<Option<(f64, f64)>>,
    pub max_size: Cell<Option<(f64, f64)>>,
    pub resizable: Cell<bool>,
    pub fullscreen: Cell<bool>,
    /// This window's own icon; without one the module's default icon is used.
    pub icon: RefCell<Option<Arc<IconData>>>,
    pub phase: Cell<Phase>,
    /// The Python `Window` object, kept alive while the window is open.
    pub owner: RefCell<Option<Py<PyAny>>>,
    /// While this window is open, `modal_parent` ignores keyboard and mouse input.
    pub modal_parent: RefCell<Option<Rc<WindowState>>>,
}

#[derive(Default)]
pub struct Runtime {
    pub running: bool,
    pub pending_open: Vec<Rc<WindowState>>,
    pub pending_close: Vec<Rc<WindowState>>,
    pub pending_hide: Vec<Rc<WindowState>>,
    /// Windows whose title, size limits, icon, ... changed while they are on screen.
    pub pending_update: Vec<Rc<WindowState>>,
    pub quit: bool,
}

thread_local! {
    pub static RT: RefCell<Runtime> = RefCell::new(Runtime::default());
    /// Set with `htmldesk.set_app_id()`: Wayland app id / X11 window class.
    pub static APP_ID: RefCell<Option<String>> = const { RefCell::new(None) };
    /// Set with `htmldesk.set_icon()`: the icon of windows that have none of their own.
    pub static DEFAULT_ICON: RefCell<Option<Arc<IconData>>> = const { RefCell::new(None) };
}

static PROXY: Mutex<Option<BlitzShellProxy>> = Mutex::new(None);
static NEXT_ID: AtomicU64 = AtomicU64::new(1);

/// Sent through the proxy to make the event loop look at the queued commands.
pub struct Wake;

/// The event loop's proxy, if the loop is running (used to wake the document after a load).
pub fn proxy_waker() -> Option<BlitzShellProxy> {
    PROXY.lock().unwrap().clone()
}

pub fn set_proxy(proxy: Option<BlitzShellProxy>) {
    *PROXY.lock().unwrap() = proxy;
}

/// Wake the event loop (safe from any thread).
pub fn wake() {
    if let Some(proxy) = PROXY.lock().unwrap().as_ref() {
        proxy.send_event(BlitzShellEvent::embedder_event(Wake));
    }
}

/// Tell Python a window has gone: `window._on_closed()`.
pub fn notify_closed(py: Python<'_>, state: &Rc<WindowState>) {
    state.phase.set(Phase::Closed);
    let owner = state.owner.borrow_mut().take();
    if let Some(owner) = owner
        && let Err(err) = owner.bind(py).call_method0("_on_closed")
    {
        err.print(py);
    }
    // `_on_closed` may have resolved a future (e.g. a dialog's result).
    aio::note_handler_ran();
}

// ---------------------------------------------------------------------------------------------

/// The native part of `htmldesk.Window`; the Python class derives from this.
///
/// It is created empty (`__new__` takes any arguments, because subclasses have their own
/// `__init__` signatures) and filled by `_init()`.
#[pyclass(subclass, unsendable, name = "_NativeWindow")]
pub struct PyWindowCore {
    state: RefCell<Option<Rc<WindowState>>>,
}

impl PyWindowCore {
    pub(crate) fn state(&self) -> PyResult<Rc<WindowState>> {
        self.state
            .borrow()
            .clone()
            .ok_or_else(|| PyRuntimeError::new_err("Window.__init__() was not called"))
    }
}

#[pymethods]
impl PyWindowCore {
    #[new]
    #[pyo3(signature = (*_args, **_kwargs))]
    fn new(
        _args: &Bound<'_, pyo3::types::PyTuple>,
        _kwargs: Option<&Bound<'_, pyo3::types::PyDict>>,
    ) -> Self {
        Self {
            state: RefCell::new(None),
        }
    }

    /// Parse the HTML and create the window state (not shown yet). Returns the window's view.
    ///
    /// `views_dir` is where `<link>` stylesheets, images and fonts are loaded from (and nothing
    /// outside it); without it the window can only use `data:` URLs.
    #[pyo3(
        name = "_init",
        signature = (views_dir, html, title, width, height, min_size, max_size, resizable, fullscreen, icon)
    )]
    #[allow(clippy::too_many_arguments)]
    fn init(
        &self,
        views_dir: Option<PathBuf>,
        html: &str,
        title: &str,
        width: f64,
        height: f64,
        min_size: Option<(f64, f64)>,
        max_size: Option<(f64, f64)>,
        resizable: bool,
        fullscreen: bool,
        icon: Option<PathBuf>,
    ) -> PyResult<PyView> {
        if self.state.borrow().is_some() {
            return Err(PyRuntimeError::new_err(
                "Window.__init__() was called twice",
            ));
        }
        let root =
            match views_dir {
                Some(dir) => Some(dir.canonicalize().map_err(|e| {
                    PyFileNotFoundError::new_err(format!("views folder {dir:?}: {e}"))
                })?),
                None => None,
            };
        let icon = icon.map(|path| load_icon(&path)).transpose()?.map(Arc::new);
        let base_url = root
            .as_deref()
            .and_then(|root| blitz_traits::net::Url::from_directory_path(root).ok())
            .map(|url| url.to_string());
        let config = DocumentConfig {
            html_parser_provider: Some(Arc::new(HtmlProvider) as _),
            net_provider: Some(Arc::new(LocalProvider::new(root))),
            base_url,
            font_ctx: Some(crate::fonts::font_context(!crate::headless::enabled())),
            ..Default::default()
        };
        let doc = HtmlDocument::from_html(html, config).into_inner();
        let shared = Shared::new(doc);
        let _id = NEXT_ID.fetch_add(1, Ordering::Relaxed);
        *self.state.borrow_mut() = Some(Rc::new(WindowState {
            shared: shared.clone(),
            title: RefCell::new(title.to_string()),
            width: Cell::new(width),
            height: Cell::new(height),
            min_size: Cell::new(min_size),
            max_size: Cell::new(max_size),
            resizable: Cell::new(resizable),
            fullscreen: Cell::new(fullscreen),
            icon: RefCell::new(icon),
            phase: Cell::new(Phase::Created),
            owner: RefCell::new(None),
            modal_parent: RefCell::new(None),
        }));
        Ok(PyView::new(shared))
    }

    /// Open the window (when `htmldesk.run()` is running, at once; otherwise when it starts).
    fn show(slf: &Bound<'_, Self>) -> PyResult<()> {
        let state = slf.borrow().state()?;
        match state.phase.get() {
            Phase::Open => return Ok(()),
            Phase::Closed => {
                return Err(PyRuntimeError::new_err(
                    "this window was closed and cannot be shown again; create a new Window",
                ));
            }
            Phase::Created | Phase::Hidden => {}
        }
        state.phase.set(Phase::Open);
        *state.owner.borrow_mut() = Some(slf.clone().into_any().unbind());
        if crate::headless::enabled() {
            crate::headless::open(state);
            return Ok(());
        }
        RT.with(|rt| rt.borrow_mut().pending_open.push(state));
        wake();
        Ok(())
    }

    /// Take the window off the screen but keep it: content, listeners and the Python object
    /// stay, and `show()` brings it back. Does nothing if it is not shown.
    fn hide(&self) -> PyResult<()> {
        let state = self.state()?;
        if state.phase.get() != Phase::Open {
            return Ok(());
        }
        state.phase.set(Phase::Hidden);
        state.owner.borrow_mut().take();
        // Still waiting to be created? Then there is nothing on screen to remove.
        let queued = RT.with(|rt| {
            let mut rt = rt.borrow_mut();
            let before = rt.pending_open.len();
            rt.pending_open.retain(|s| !Rc::ptr_eq(s, &state));
            before != rt.pending_open.len()
        });
        if !queued {
            RT.with(|rt| rt.borrow_mut().pending_hide.push(state));
            wake();
        }
        Ok(())
    }

    /// Close the window for good. Does nothing if it is not shown (a hidden window is closed too).
    fn close(slf: &Bound<'_, Self>) -> PyResult<()> {
        let py = slf.py();
        let state = slf.borrow().state()?;
        match state.phase.get() {
            Phase::Open => {}
            Phase::Hidden => {
                // Not on screen and not held by the state: tell the Python object directly.
                state.phase.set(Phase::Closed);
                let result = slf.call_method0("_on_closed");
                aio::note_handler_ran();
                result?;
                return Ok(());
            }
            _ => return Ok(()),
        }
        // Not created by the event loop yet: just take it back out of the queue.
        let queued = RT.with(|rt| {
            let mut rt = rt.borrow_mut();
            let before = rt.pending_open.len();
            rt.pending_open.retain(|s| !Rc::ptr_eq(s, &state));
            before != rt.pending_open.len()
        });
        if queued {
            notify_closed(py, &state);
        } else {
            RT.with(|rt| rt.borrow_mut().pending_close.push(state));
            wake();
        }
        Ok(())
    }

    /// True once the window has been closed for good.
    #[getter]
    fn closed(&self) -> PyResult<bool> {
        Ok(self.state()?.phase.get() == Phase::Closed)
    }

    #[getter]
    fn is_open(&self) -> PyResult<bool> {
        Ok(self.state()?.phase.get() == Phase::Open)
    }

    #[getter]
    fn title(&self) -> PyResult<String> {
        Ok(self.state()?.title.borrow().clone())
    }

    /// Change the window title (also while it is on screen).
    #[setter]
    fn set_title(&self, title: &str) -> PyResult<()> {
        let state = self.state()?;
        *state.title.borrow_mut() = title.to_string();
        update_later(state);
        Ok(())
    }

    /// Sets the size the window opens with (only meaningful before it is shown; used by
    /// `Dialog` once it has measured its content).
    fn _set_initial_size(&self, width: f64, height: f64) -> PyResult<()> {
        let state = self.state()?;
        state.width.set(width);
        state.height.set(height);
        Ok(())
    }

    /// Smallest size the user can resize the window to, `(width, height)` or `None`.
    #[getter]
    fn min_size(&self) -> PyResult<Option<(f64, f64)>> {
        Ok(self.state()?.min_size.get())
    }

    #[setter]
    fn set_min_size(&self, size: Option<(f64, f64)>) -> PyResult<()> {
        let state = self.state()?;
        state.min_size.set(size);
        update_later(state);
        Ok(())
    }

    /// Largest size the user can resize the window to, `(width, height)` or `None`.
    #[getter]
    fn max_size(&self) -> PyResult<Option<(f64, f64)>> {
        Ok(self.state()?.max_size.get())
    }

    #[setter]
    fn set_max_size(&self, size: Option<(f64, f64)>) -> PyResult<()> {
        let state = self.state()?;
        state.max_size.set(size);
        update_later(state);
        Ok(())
    }

    /// Whether the user can resize the window.
    #[getter]
    fn resizable(&self) -> PyResult<bool> {
        Ok(self.state()?.resizable.get())
    }

    #[setter]
    fn set_resizable(&self, resizable: bool) -> PyResult<()> {
        let state = self.state()?;
        state.resizable.set(resizable);
        update_later(state);
        Ok(())
    }

    #[getter]
    fn fullscreen(&self) -> PyResult<bool> {
        Ok(self.state()?.fullscreen.get())
    }

    #[setter]
    fn set_fullscreen(&self, fullscreen: bool) -> PyResult<()> {
        let state = self.state()?;
        state.fullscreen.set(fullscreen);
        update_later(state);
        Ok(())
    }

    /// Set (a path to a PNG or SVG file) or remove (`None`) this window's own icon; without
    /// one the window uses the icon from `htmldesk.set_icon()`.
    #[pyo3(name = "_set_icon")]
    fn set_icon(&self, path: Option<PathBuf>) -> PyResult<()> {
        let state = self.state()?;
        let icon = path.map(|p| load_icon(&p)).transpose()?.map(Arc::new);
        *state.icon.borrow_mut() = icon;
        update_later(state);
        Ok(())
    }

    /// While this window is open, `parent` ignores keyboard and mouse input.
    #[pyo3(name = "_set_modal_parent")]
    fn set_modal_parent(&self, parent: PyRef<'_, PyWindowCore>) -> PyResult<()> {
        *self.state()?.modal_parent.borrow_mut() = Some(parent.state()?);
        Ok(())
    }
}

/// Tell the event loop that something about an open window changed (title, limits, icon, ...).
fn update_later(state: Rc<WindowState>) {
    if state.phase.get() == Phase::Open {
        RT.with(|rt| rt.borrow_mut().pending_update.push(state));
        wake();
    }
}

/// Load a window icon from a PNG or SVG file. (`.ico` and others are not supported.)
pub fn load_icon(path: &std::path::Path) -> PyResult<IconData> {
    let bytes = std::fs::read(path)
        .map_err(|e| PyFileNotFoundError::new_err(format!("icon {path:?}: {e}")))?;
    let is_svg = path
        .extension()
        .and_then(|e| e.to_str())
        .is_some_and(|e| e.eq_ignore_ascii_case("svg"));
    icon_from_bytes(&bytes, is_svg, &format!("{path:?}"), 128)
}

/// The built-in penguin (drawn with AIdraw), used when no icon was set.
const BUILTIN_ICON_SVG: &str = r##"<svg viewBox="0 0 512 512" width="512" height="512" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <linearGradient id="blend0" gradientUnits="userSpaceOnUse" x1="0" y1="40" x2="0" y2="480">
      <stop offset="0" stop-color="#334155"/>
      <stop offset="1" stop-color="#0f172a"/>
    </linearGradient>
  </defs>
  <g>
    <path fill="#f59e0b" fill-rule="evenodd" d="
        M 150 452
        C 130 452 118 476 132 486
        C 160 496 210 492 236 480
        C 240 462 220 448 196 448
        Z
        M 380 486
        C 394 476 382 452 362 452
        L 316 448
        C 292 448 272 462 276 480
        C 302 492 352 496 380 486
        Z"/>
    <path fill="#1e293b" fill-rule="evenodd" d="
        M 104 230
        C 60 280 54 350 80 388
        C 100 372 122 330 132 280
        Z
        M 432 388
        C 458 350 452 280 408 230
        L 380 280
        C 390 330 412 372 432 388
        Z"/>
    <path fill="url(#blend0)" fill-rule="evenodd" d="
        M 256 36
        C 168 36 128 110 124 190
        C 118 300 96 380 130 438
        C 160 478 352 478 382 438
        C 416 380 394 300 388 190
        C 384 110 344 36 256 36
        Z"/>
    <path fill="#f8fafc" fill-rule="evenodd" d="
        M 256 180
        C 200 180 164 230 164 300
        C 164 380 190 440 256 446
        C 322 440 348 380 348 300
        C 348 230 312 180 256 180
        Z"/>
    <path fill="#f8fafc" fill-rule="evenodd" d="
        M 256 115.1938
        A 42 42 0 0 0 216 86
        A 42 42 0 0 0 174.2238 123.6699
        A 42 42 0 0 0 207.3859 169.1071
        A 42 42 0 0 0 256 140.8062
        A 42 42 0 0 0 304.6141 169.1071
        A 42 42 0 0 0 337.7762 123.6699
        A 42 42 0 0 0 296 86
        A 42 42 0 0 0 256 115.1938
        Z"/>
    <path fill="#0f172a" fill-rule="evenodd" d="
        M 222 113
        A 13 13 0 0 0 209 126
        A 13 13 0 0 0 222 139
        A 13 13 0 0 0 235 126
        A 13 13 0 0 0 222 113
        Z
        M 290 113
        A 13 13 0 0 0 277 126
        A 13 13 0 0 0 290 139
        A 13 13 0 0 0 303 126
        A 13 13 0 0 0 290 113
        Z"/>
    <path fill="#ffffff" fill-rule="evenodd" d="
        M 227 116.5
        A 4.5 4.5 0 0 0 222.5 121
        A 4.5 4.5 0 0 0 227 125.5
        A 4.5 4.5 0 0 0 231.5 121
        A 4.5 4.5 0 0 0 227 116.5
        Z
        M 295 116.5
        A 4.5 4.5 0 0 0 290.5 121
        A 4.5 4.5 0 0 0 295 125.5
        A 4.5 4.5 0 0 0 299.5 121
        A 4.5 4.5 0 0 0 295 116.5
        Z"/>
    <path fill="#f59e0b" fill-rule="evenodd" d="
        M 280 150
        C 272 144 240 144 232 150
        C 228 160 242 182 256 188
        C 270 182 284 160 280 150
        Z"/>
  </g>
</svg>"##;

/// The built-in penguin icon, rendered once.
pub fn builtin_icon() -> Option<Arc<IconData>> {
    static ICON: std::sync::OnceLock<Option<Arc<IconData>>> = std::sync::OnceLock::new();
    ICON.get_or_init(|| {
        icon_from_bytes(BUILTIN_ICON_SVG.as_bytes(), true, "built-in icon", 128)
            .ok()
            .map(Arc::new)
    })
    .clone()
}

/// `size`: the width and height an SVG is drawn at (a PNG keeps its own).
pub fn icon_from_bytes(bytes: &[u8], is_svg: bool, path: &str, size: u32) -> PyResult<IconData> {
    if is_svg {
        let tree = resvg::usvg::Tree::from_data(
            bytes,
            &resvg::usvg::Options::default(),
            &resvg::usvg::Resolvers::default(),
        )
        .map_err(|e| PyValueError::new_err(format!("icon {path}: not a valid SVG ({e})")))?;
        let mut pixmap = resvg::tiny_skia::Pixmap::new(size, size).expect("non-zero size");
        let drawn = tree.size();
        let scale = (size as f32 / drawn.width()).min(size as f32 / drawn.height());
        let dx = (size as f32 - drawn.width() * scale) / 2.0;
        let dy = (size as f32 - drawn.height() * scale) / 2.0;
        resvg::render(
            &tree,
            resvg::tiny_skia::Transform::from_scale(scale, scale).post_translate(dx, dy),
            &mut pixmap.as_mut(),
        );
        // tiny-skia holds premultiplied colour; the window system wants straight alpha.
        let mut rgba = pixmap.take();
        for pixel in rgba.chunks_exact_mut(4) {
            let alpha = pixel[3] as u32;
            if alpha != 0 && alpha != 255 {
                for channel in &mut pixel[..3] {
                    *channel = ((*channel as u32 * 255 + alpha / 2) / alpha).min(255) as u8;
                }
            }
        }
        Ok(IconData {
            rgba,
            width: size,
            height: size,
        })
    } else {
        let image = image::load_from_memory_with_format(bytes, image::ImageFormat::Png)
            .map_err(|e| {
                PyValueError::new_err(format!("icon {path}: not a PNG or SVG file ({e})"))
            })?
            .into_rgba8();
        let (width, height) = image.dimensions();
        Ok(IconData {
            rgba: image.into_raw(),
            width,
            height,
        })
    }
}

/// `htmldesk.set_app_id()`: Wayland app id (matches the `.desktop` file) and X11 window class.
#[pyfunction]
#[pyo3(name = "_set_app_id")]
pub fn set_app_id(id: &str) {
    APP_ID.with(|a| *a.borrow_mut() = Some(id.to_string()));
}

/// `htmldesk.set_icon()`: the icon of every window that has none of its own.
#[pyfunction]
#[pyo3(name = "_set_default_icon")]
pub fn set_default_icon(path: Option<PathBuf>) -> PyResult<()> {
    let icon = path.map(|p| load_icon(&p)).transpose()?.map(Arc::new);
    DEFAULT_ICON.with(|d| *d.borrow_mut() = icon);
    Ok(())
}

/// `htmldesk.set_dev()`.
#[pyfunction]
#[pyo3(name = "_set_dev")]
pub fn set_dev(on: bool) {
    crate::loader::DEV.store(on, Ordering::Relaxed);
}

// ---------------------------------------------------------------------------------------------

/// Open the queued windows and run until the last one is closed (or `quit()`).
#[pyfunction]
#[pyo3(signature = (renderer="auto"))]
pub fn run(py: Python<'_>, renderer: &str) -> PyResult<()> {
    let choice = event_loop::choose_renderer(renderer).map_err(PyValueError::new_err)?;
    RT.with(|rt| {
        let mut rt = rt.borrow_mut();
        if rt.running {
            return Err(PyRuntimeError::new_err("htmldesk.run() is already running"));
        }
        if rt.pending_open.is_empty() && !crate::tray::keeps_alive() {
            return Err(PyRuntimeError::new_err(
                "nothing to show: create a Window (or show a Tray; without a system tray on this \
                 desktop a Tray alone does not count) before calling htmldesk.run()",
            ));
        }
        rt.running = true;
        rt.quit = false;
        Ok(())
    })?;

    // Let Ctrl+C end the program even while the window loop is running.
    let signal = py.import("signal")?;
    signal.call_method1(
        "signal",
        (signal.getattr("SIGINT")?, signal.getattr("SIG_DFL")?),
    )?;
    eprintln!("[htmldesk] renderer: {choice}");

    // Release the GIL while the event loop runs; callbacks take it again as needed.
    // `Python::detach` keeps PyO3's own GIL bookkeeping correct (releasing it by hand
    // makes later `Python::attach` calls assume the GIL is still held and crash).
    // It needs a `Send` closure; the loop state is not `Send`, but `detach` runs the closure
    // on this same thread, so nothing ever moves between threads.
    let outcome = py.detach(move || {
        // A panic must not skip re-attaching, so catch it inside the closure.
        std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| event_loop::run(choice)))
    });

    set_proxy(None);
    aio::reset();
    RT.with(|rt| {
        let mut rt = rt.borrow_mut();
        rt.running = false;
        rt.quit = false;
        rt.pending_close.clear();
        rt.pending_hide.clear();
        rt.pending_update.clear();
        // Windows that never got created go back to "not shown".
        for state in rt.pending_open.drain(..) {
            state.phase.set(Phase::Created);
            state.owner.borrow_mut().take();
        }
    });
    match outcome {
        Ok(result) => result.map_err(PyRuntimeError::new_err),
        Err(_) => Err(PyRuntimeError::new_err(
            "the window system failed unexpectedly (see the message above)",
        )),
    }
}

/// Close every window; `htmldesk.run()` returns.
#[pyfunction]
pub fn quit() {
    RT.with(|rt| rt.borrow_mut().quit = true);
    wake();
}

/// For other Python threads: make the event loop run pending asyncio callbacks.
#[pyfunction]
pub fn _wake() {
    aio::mark_dirty();
    wake();
}
