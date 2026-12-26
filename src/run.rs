//! Window + event loop startup, and the Vulkan / CPU renderer choice.

use std::collections::HashMap;
use std::rc::Rc;
use std::sync::Arc;
use std::time::{Duration, Instant};

use anyrender::WindowRenderer;
use anyrender_vello::{VelloRendererOptions, VelloWindowRenderer};
use anyrender_vello_cpu::VelloCpuWindowRenderer;
use blitz_shell::{
    BlitzApplication, BlitzShellEvent, BlitzShellProxy, View, WindowConfig,
    create_default_event_loop,
};
use blitz_traits::shell::DummyShellProvider;
use blitz_traits::time::Timestamp;
use dpi::LogicalSize;
use pyo3::Python;
use pyo3::prelude::*;
use vello::AaConfig;
use winit_core::application::ApplicationHandler;
use winit_core::event::WindowEvent;
use winit_core::event_loop::{ActiveEventLoop, ControlFlow};
use winit_core::icon::{Icon, RgbaIcon};
use winit_core::monitor::Fullscreen;
use winit_core::window::{Theme, Window, WindowAttributes, WindowId};

use crate::pacing::FramePacer;
use crate::document::GuiDocument;
use crate::window::{APP_ID, DEFAULT_ICON, Phase, RT, Wake, WindowState, notify_closed, set_proxy};
use crate::{aio, anim, notify, pyapi, tray};

#[derive(Copy, Clone, Debug, PartialEq, Eq)]
pub enum Renderer {
    /// Vulkan, and the CPU renderer if Vulkan cannot be set up.
    Auto,
    Vulkan,
    Cpu,
}

impl std::fmt::Display for Renderer {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(match self {
            Renderer::Auto => "auto",
            Renderer::Vulkan => "vulkan",
            Renderer::Cpu => "cpu",
        })
    }
}

/// What `"auto"` picks. The CPU renderer was faster than Vulkan in every benchmark so far
/// (examples/dev/benchmark, 720p and 1080p), so `"auto"` means CPU for now. Set this to `true` to
/// make `"auto"` try Vulkan first and fall back to CPU (`auto_renderer.rs`) once larger-screen
/// benchmarks show Vulkan ahead.
const AUTO_PREFERS_VULKAN: bool = false;

/// `"vulkan"` and `"cpu"` force a renderer; `"auto"` is the CPU renderer (see above).
pub fn choose_renderer(setting: &str) -> Result<Renderer, String> {
    match setting {
        "vulkan" => Ok(Renderer::Vulkan),
        "cpu" => Ok(Renderer::Cpu),
        "auto" => Ok(Renderer::Auto),
        other => Err(format!(
            "renderer must be \"auto\", \"vulkan\" or \"cpu\", got {other:?}"
        )),
    }
}

/// Run the event loop until the last window is closed (or `htmldesk.quit()`).
pub fn run(renderer: Renderer) -> Result<(), String> {
    match renderer {
        Renderer::Auto if !AUTO_PREFERS_VULKAN => {
            crate::auto_renderer::set_active("cpu");
            run_with(VelloCpuWindowRenderer::new)
        }
        Renderer::Auto | Renderer::Vulkan => {
            // Make Blitz's wgpu setup use Vulkan only (unless the user set it explicitly).
            if std::env::var_os("WGPU_BACKEND").is_none() {
                // SAFETY: called on the main thread before the event loop starts.
                unsafe { std::env::set_var("WGPU_BACKEND", "vulkan") };
            }
            if renderer == Renderer::Auto {
                run_with(|| crate::auto_renderer::AutoRenderer::new(vulkan_renderer))
            } else {
                crate::auto_renderer::set_active("vulkan");
                run_with(vulkan_renderer)
            }
        }
        Renderer::Cpu => {
            crate::auto_renderer::set_active("cpu");
            run_with(VelloCpuWindowRenderer::new)
        }
    }
}

fn run_with<R>(make_renderer: impl Fn() -> R + 'static) -> Result<(), String>
where
    R: WindowRenderer + 'static,
{
    let event_loop = create_default_event_loop();
    let (proxy, receiver) = BlitzShellProxy::new(event_loop.create_proxy());
    set_proxy(Some(proxy.clone()));
    let app = GuiApp {
        inner: BlitzApplication::new(proxy, receiver),
        make_renderer: Box::new(make_renderer),
        states: HashMap::new(),
        surfaces_ready: false,
        pacer: FramePacer::default(),
    };
    event_loop
        .run_app(Box::new(app))
        .map_err(|e| format!("event loop error: {e}"))
}

/// The attributes a window is created with: title, size, limits, icon, app id.
fn window_attributes(state: &WindowState) -> WindowAttributes {
    let mut attributes = WindowAttributes::default()
        .with_title(state.title.borrow().clone())
        .with_surface_size(LogicalSize::new(state.width.get(), state.height.get()))
        .with_resizable(state.resizable.get());
    if let Some((w, h)) = state.min_size.get() {
        attributes = attributes.with_min_surface_size(LogicalSize::new(w, h));
    }
    if let Some((w, h)) = state.max_size.get() {
        attributes = attributes.with_max_surface_size(LogicalSize::new(w, h));
    }
    if state.fullscreen.get() {
        attributes = attributes.with_fullscreen(Some(Fullscreen::Borderless(None)));
    }
    if let Some(icon) = window_icon(state) {
        attributes = attributes.with_window_icon(Some(icon));
    }
    if let Some(id) = APP_ID.with(|a| a.borrow().clone()) {
        attributes = if uses_wayland() {
            attributes.with_platform_attributes(Box::new(
                winit_wayland::WindowAttributesWayland::default().with_name(id.clone(), id),
            ))
        } else {
            attributes.with_platform_attributes(Box::new(
                winit_x11::WindowAttributesX11::default().with_name(id.clone(), id),
            ))
        };
    }
    attributes
}

/// winit picks Wayland when a Wayland session is there (unless told otherwise).
fn uses_wayland() -> bool {
    let forced_x11 =
        std::env::var("WINIT_UNIX_BACKEND").is_ok_and(|v| v.eq_ignore_ascii_case("x11"));
    !forced_x11
        && (std::env::var_os("WAYLAND_DISPLAY").is_some()
            || std::env::var_os("WAYLAND_SOCKET").is_some())
}

/// The window's own icon, else the module's default one.
fn window_icon(state: &WindowState) -> Option<Icon> {
    let data = state
        .icon
        .borrow()
        .clone()
        .or_else(|| DEFAULT_ICON.with(|d| d.borrow().clone()))
        .or_else(crate::window::builtin_icon)?;
    let rgba = RgbaIcon::new(data.rgba.clone(), data.width, data.height).ok()?;
    Some(Icon::from(rgba))
}

/// Push changed options (title, limits, icon, ...) to a window that is on screen.
fn apply_options(window: &dyn Window, state: &WindowState) {
    window.set_title(&state.title.borrow());
    window.set_min_surface_size(
        state
            .min_size
            .get()
            .map(|(w, h)| LogicalSize::new(w, h).into()),
    );
    window.set_max_surface_size(
        state
            .max_size
            .get()
            .map(|(w, h)| LogicalSize::new(w, h).into()),
    );
    window.set_resizable(state.resizable.get());
    window.set_fullscreen(
        state
            .fullscreen
            .get()
            .then_some(Fullscreen::Borderless(None)),
    );
    window.set_window_icon(window_icon(state));
}

/// Tell Python the desktop's light/dark preference (used when the theme is "system").
fn system_theme_changed(theme: Theme) {
    let name = match theme {
        Theme::Light => "light",
        Theme::Dark => "dark",
    };
    Python::attach(|py| {
        let result = py
            .import("htmldesk._theme")
            .and_then(|m| m.call_method1("_system_changed", (name,)));
        if let Err(err) = result {
            err.print(py);
        }
        aio::note_handler_ran();
    });
}

/// How often the loop wakes up to run asyncio while coroutines are waiting.
const ASYNC_TICK: Duration = Duration::from_millis(8);

/// Blitz's application, plus: windows that Python opens and closes while running, close
/// requests that Python can veto, modal windows, and asyncio.
struct GuiApp<R: WindowRenderer> {
    inner: BlitzApplication<R>,
    make_renderer: Box<dyn Fn() -> R>,
    states: HashMap<WindowId, Rc<WindowState>>,
    /// Windows can only be created once the event loop allows surfaces.
    surfaces_ready: bool,
    pacer: FramePacer,
}

impl<R: WindowRenderer + 'static> GuiApp<R> {
    fn open_pending(&mut self, el: &dyn ActiveEventLoop) {
        if !self.surfaces_ready {
            return;
        }
        let pending = RT.with(|rt| std::mem::take(&mut rt.borrow_mut().pending_open));
        for state in pending {
            // Skip windows that were hidden again, or that are already on screen (hidden and
            // shown again before the loop got to look).
            if state.phase.get() != Phase::Open
                || self.states.values().any(|s| Rc::ptr_eq(s, &state))
            {
                continue;
            }
            let attributes = window_attributes(&state);
            // A window shown again after `hide()` reuses its document, but the new window's
            // clock starts at zero: move the document onto it, or Blitz panics.
            state
                .shared
                .doc
                .borrow_mut()
                .rebase_clock(Timestamp::from_duration(Duration::ZERO));
            let document = GuiDocument::new(state.shared.clone());
            let config = WindowConfig::with_attributes(
                Box::new(document),
                (self.make_renderer)(),
                attributes,
            );
            let mut view = View::init(config, el, &self.inner.proxy);
            view.resume();
            let id = view.window_id();
            let theme = view.window.theme();
            self.inner.windows.insert(id, view);
            self.states.insert(id, state);
            if let Some(theme) = theme {
                system_theme_changed(theme);
            }
        }
    }

    /// Remove a window (the user closed it, or Python did) and tell Python.
    fn finish_close(&mut self, el: &dyn ActiveEventLoop, id: WindowId) {
        // The document keeps its shell provider, and that holds the winit window. Python can
        // keep the document alive for as long as it likes, so let go of the window here, or it
        // would stay on screen after being closed.
        if let Some(state) = self.states.get(&id) {
            state
                .shared
                .doc
                .borrow_mut()
                .set_shell_provider(Arc::new(DummyShellProvider));
        }
        // Drop the window before anything else, see https://github.com/rust-windowing/winit/issues/4135
        drop(self.inner.windows.remove(&id));
        self.pacer.forget(id);
        if let Some(state) = self.states.remove(&id) {
            Python::attach(|py| notify_closed(py, &state));
        }
        self.exit_if_empty(el);
    }

    /// Take a window off the screen but keep its state, so it can be shown again.
    fn finish_hide(&mut self, el: &dyn ActiveEventLoop, state: &Rc<WindowState>) {
        let id = self
            .states
            .iter()
            .find(|(_, s)| Rc::ptr_eq(s, state))
            .map(|(id, _)| *id);
        let Some(id) = id else { return };
        // Come back at the size the user gave it.
        if let Some(view) = self.inner.windows.get(&id) {
            let window = &view.window;
            let size = window
                .surface_size()
                .to_logical::<f64>(window.scale_factor());
            state.width.set(size.width);
            state.height.set(size.height);
        }
        state
            .shared
            .doc
            .borrow_mut()
            .set_shell_provider(Arc::new(DummyShellProvider));
        drop(self.inner.windows.remove(&id));
        self.pacer.forget(id);
        self.states.remove(&id);
        self.exit_if_empty(el);
    }

    fn exit_if_empty(&self, el: &dyn ActiveEventLoop) {
        let none_queued = RT.with(|rt| rt.borrow().pending_open.is_empty());
        // With asyncio work pending (a timer that will show a window again, say) keep going,
        // and also while a tray is shown (its menu can open windows).
        if self.inner.windows.is_empty()
            && none_queued
            && !aio::needs_pump()
            && !tray::keeps_alive()
            && !notify::keeps_alive()
        {
            el.exit();
        }
    }

    /// Carry out what Python queued: open, close, quit.
    fn process_commands(&mut self, el: &dyn ActiveEventLoop) {
        self.open_pending(el);
        let to_close = RT.with(|rt| std::mem::take(&mut rt.borrow_mut().pending_close));
        for state in to_close {
            let id = self
                .states
                .iter()
                .find(|(_, s)| Rc::ptr_eq(s, &state))
                .map(|(id, _)| *id);
            if let Some(id) = id {
                self.finish_close(el, id);
            }
        }
        let to_hide = RT.with(|rt| std::mem::take(&mut rt.borrow_mut().pending_hide));
        for state in to_hide {
            // Shown again before the loop got here: leave it.
            if state.phase.get() == Phase::Hidden {
                self.finish_hide(el, &state);
            }
        }
        let updated = RT.with(|rt| std::mem::take(&mut rt.borrow_mut().pending_update));
        for state in updated {
            let id = self
                .states
                .iter()
                .find(|(_, s)| Rc::ptr_eq(s, &state))
                .map(|(id, _)| *id);
            if let Some(view) = id.and_then(|id| self.inner.windows.get(&id)) {
                apply_options(view.window.as_ref(), &state);
            }
        }
        if RT.with(|rt| std::mem::take(&mut rt.borrow_mut().quit)) {
            el.exit();
        }
    }

    /// Whether an open window has asked (through a dialog) for this one to ignore input.
    fn is_blocked(&self, state: &Rc<WindowState>) -> bool {
        self.states.values().any(|child| {
            child.phase.get() == Phase::Open
                && child
                    .modal_parent
                    .borrow()
                    .as_ref()
                    .is_some_and(|parent| Rc::ptr_eq(parent, state))
        })
    }
}

impl<R: WindowRenderer + 'static> ApplicationHandler for GuiApp<R> {
    fn can_create_surfaces(&mut self, el: &dyn ActiveEventLoop) {
        self.inner.can_create_surfaces(el);
        self.surfaces_ready = true;
        self.process_commands(el);
    }

    fn destroy_surfaces(&mut self, el: &dyn ActiveEventLoop) {
        self.inner.destroy_surfaces(el);
    }

    fn resumed(&mut self, el: &dyn ActiveEventLoop) {
        self.inner.resumed(el);
    }

    fn suspended(&mut self, el: &dyn ActiveEventLoop) {
        self.inner.suspended(el);
    }

    fn window_event(&mut self, el: &dyn ActiveEventLoop, id: WindowId, event: WindowEvent) {
        if let Some(state) = self.states.get(&id).cloned() {
            if let WindowEvent::ThemeChanged(theme) = &event {
                system_theme_changed(*theme);
            }
            if matches!(event, WindowEvent::CloseRequested) {
                // Python listeners may keep the window open with `e.prevent_default()`.
                let prevented =
                    Python::attach(|py| pyapi::dispatch_close_requested(py, &state.shared));
                if !prevented {
                    self.finish_close(el, id);
                }
                return;
            }
            // A window with an open dialog ignores keyboard and mouse input, but still
            // resizes and repaints.
            let passes = matches!(
                event,
                WindowEvent::SurfaceResized(_)
                    | WindowEvent::ScaleFactorChanged { .. }
                    | WindowEvent::RedrawRequested
                    | WindowEvent::ThemeChanged(_)
            );
            if !passes && self.is_blocked(&state) {
                return;
            }
        }
        let is_redraw = matches!(event, WindowEvent::RedrawRequested);
        let started = Instant::now();
        if is_redraw && let Some(state) = self.states.get(&id) {
            let animating = state.shared.doc.borrow().is_animating();
            if !self.pacer.admit(id, animating, started) {
                return;
            }
        }
        self.inner.window_event(el, id, event);
        if is_redraw {
            note_frame(started);
        }
    }

    fn proxy_wake_up(&mut self, el: &dyn ActiveEventLoop) {
        // Our own wake-up events carry nothing but "look at the queue"; the rest is Blitz's.
        while let Ok(event) = self.inner.event_queue.try_recv() {
            match event {
                BlitzShellEvent::Embedder(data) if data.downcast_ref::<Wake>().is_some() => {}
                other => self.inner.handle_blitz_shell_event(el, other),
            }
        }
        self.process_commands(el);
    }

    fn about_to_wait(&mut self, el: &dyn ActiveEventLoop) {
        self.inner.about_to_wait(el);
        // What the user did in the tray. Before the commands: a handler may queue some.
        if tray::has_events() {
            Python::attach(|py| {
                let result = py.import("htmldesk._tray").and_then(|m| m.call_method0("_poll"));
                if let Err(err) = result {
                    err.print(py);
                }
            });
            aio::note_handler_ran();
        }
        // What the user did with notifications, and: is there still a window to answer to?
        if notify::has_events() || notify::waiting() {
            Python::attach(|py| {
                let result = py.import("htmldesk._notify").and_then(|m| {
                    if notify::has_events() {
                        m.call_method0("_poll")?;
                    }
                    m.call_method0("_check_host")?.is_truthy()
                });
                match result {
                    Ok(true) => aio::note_handler_ran(),
                    Ok(false) => {}
                    Err(err) => err.print(py),
                }
            });
        }
        self.process_commands(el);
        // Animations step here, without the GIL; Python only hears about what needs it (finished animations,
        // `call()` nodes, errors), and that may wake coroutines, so it comes before the asyncio pump.
        let animating = anim::tick();
        if anim::has_events() {
            Python::attach(|py| {
                let result = py.import("htmldesk.animation").and_then(|m| m.call_method0("_poll"));
                if let Err(err) = result {
                    err.print(py);
                }
            });
            aio::note_handler_ran();
        }
        let mut wake = animating.map(|wait| Instant::now() + wait);
        let windows = &self.inner.windows;
        let held = self.pacer.release(Instant::now(), |id| {
            if let Some(view) = windows.get(&id) {
                view.window.request_redraw();
            }
        });
        wake = [wake, held].into_iter().flatten().min();
        if aio::needs_pump() && Python::attach(aio::pump) {
            // Coroutines are waiting (timers, I/O): come back soon even without window events.
            let tick = Instant::now() + ASYNC_TICK;
            wake = Some(wake.map_or(tick, |w| w.min(tick)));
        }
        // A handler or coroutine may have started an animation just now.
        if wake.is_none() && anim::tick_pending() {
            wake = Some(Instant::now());
        }
        if let Some(at) = wake {
            el.set_control_flow(ControlFlow::WaitUntil(at));
        }
        // Everything was hidden or closed and nothing is left to bring a window back.
        self.exit_if_empty(el);
    }
}

impl<R: WindowRenderer> Drop for GuiApp<R> {
    /// The loop ended (`htmldesk.quit()`, or an error): windows that are still open are gone.
    fn drop(&mut self) {
        let states: Vec<_> = self.states.drain().map(|(_, s)| s).collect();
        if !states.is_empty() {
            Python::attach(|py| {
                for state in states {
                    notify_closed(py, &state);
                }
            });
        }
    }
}

/// Antialiasing for the Vulkan renderer. Vello's default (16x multisampling) is by far the
/// slowest mode and made live window resizing lag; `Area` is the cheap, accurate one.
/// `HTMLDESK_AA=area|msaa8|msaa16` overrides it (prototype switch for comparing modes).
fn vulkan_renderer() -> VelloWindowRenderer {
    let aa = match std::env::var("HTMLDESK_AA").as_deref() {
        Ok("msaa8") => AaConfig::Msaa8,
        Ok("msaa16") => AaConfig::Msaa16,
        _ => AaConfig::Area,
    };
    VelloWindowRenderer::with_options(VelloRendererOptions::new().antialiasing_method(aa))
}

// ---------------------------------------------------------------------------------------------
// Frame log (for the benchmark)
// ---------------------------------------------------------------------------------------------

thread_local! {
    /// `(milliseconds since the previous frame started, milliseconds this frame took)`
    static FRAMES: std::cell::RefCell<(Option<Instant>, Vec<(f64, f64)>)> =
        const { std::cell::RefCell::new((None, Vec::new())) };
}

fn note_frame(started: Instant) {
    FRAMES.with(|f| {
        let mut f = f.borrow_mut();
        let since_last = f.0.map(|t| started.duration_since(t).as_secs_f64() * 1000.0);
        f.0 = Some(started);
        if let Some(gap) = since_last {
            if f.1.len() < 200_000 {
                f.1.push((gap, started.elapsed().as_secs_f64() * 1000.0));
            }
        }
    });
}

/// The frames drawn since the last call: `(gap to the previous frame, time to draw it)` in ms.
pub fn take_frames() -> Vec<(f64, f64)> {
    FRAMES.with(|f| {
        let mut f = f.borrow_mut();
        f.0 = None;
        std::mem::take(&mut f.1)
    })
}
