//! Headless mode (`htmldesk.testing`): windows have a real document, layout and event driver,
//! but no winit window. Python drives time and injects input; nothing here blocks.
//!
//! Input goes through the same `GuiDocument` / Blitz event driver as real input does.

use std::cell::{Cell, RefCell};
use std::path::PathBuf;
use std::rc::Rc;
use std::time::Duration;

use anyrender_vello_cpu::VelloCpuImageRenderer;
use blitz_dom::Document;
use blitz_traits::events::{
    BlitzDataTransfer, BlitzDragDataStoreMode, BlitzDragEvent, BlitzKeyEvent, BlitzPointerEvent,
    BlitzPointerId, BlitzWheelDelta, BlitzWheelEvent, BlitzWheelPhase, BlitzWheelSource, KeyState,
    MouseEventButton, MouseEventButtons, PointerCoords, PointerDetails, UiEvent, UiEventData,
};
use blitz_traits::shell::{ColorScheme, Viewport};
use blitz_traits::time::Timestamp;
use keyboard_types::{Code, Key, Location, Modifiers};
use pyo3::exceptions::{PyRuntimeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyBytes;

use crate::document::GuiDocument;
use crate::pyapi::{self, PyElement};
use crate::window::{Phase, PyWindowCore, RT, WindowState, notify_closed};

thread_local! {
    static ENABLED: Cell<bool> = const { Cell::new(false) };
    /// The open headless windows, in the order they were opened.
    static WINDOWS: RefCell<Vec<Rc<WindowState>>> = const { RefCell::new(Vec::new()) };
    /// The clock of the documents (seconds). It only ever moves forward.
    static CLOCK: Cell<f64> = const { Cell::new(0.0) };
}

pub fn enabled() -> bool {
    ENABLED.with(Cell::get)
}

fn now() -> Timestamp {
    Timestamp::from_duration(Duration::from_secs_f64(CLOCK.with(Cell::get)))
}

fn set_viewport(state: &WindowState) {
    let mut doc = state.shared.doc.borrow_mut();
    doc.set_viewport(Viewport::new(
        state.width.get().max(1.0).round() as u32,
        state.height.get().max(1.0).round() as u32,
        1.0,
        ColorScheme::Light,
    ));
}

/// `show()` in headless mode.
pub fn open(state: Rc<WindowState>) {
    if WINDOWS.with(|w| w.borrow().iter().any(|s| Rc::ptr_eq(s, &state))) {
        return;
    }
    state.shared.doc.borrow_mut().rebase_clock(now());
    set_viewport(&state);
    layout(&state);
    WINDOWS.with(|w| w.borrow_mut().push(state));
}

fn layout(state: &WindowState) {
    state.shared.doc.borrow_mut().resolve_frame(now());
}

fn remove(state: &Rc<WindowState>) {
    WINDOWS.with(|w| w.borrow_mut().retain(|s| !Rc::ptr_eq(s, state)));
}

fn windows() -> Vec<Rc<WindowState>> {
    WINDOWS.with(|w| w.borrow().clone())
}

fn blocked(state: &Rc<WindowState>) -> bool {
    windows().iter().any(|child| {
        child.phase.get() == Phase::Open
            && child
                .modal_parent
                .borrow()
                .as_ref()
                .is_some_and(|parent| Rc::ptr_eq(parent, state))
    })
}

/// The window's state, which must be an open headless window.
fn headless_state(window: &PyRef<'_, PyWindowCore>) -> PyResult<Rc<WindowState>> {
    let state = window.state()?;
    if !windows().iter().any(|s| Rc::ptr_eq(s, &state)) {
        return Err(PyRuntimeError::new_err(
            "this is not an open headless window (it is closed or hidden, or it was shown before headless mode)",
        ));
    }
    Ok(state)
}

/// Carry out what Python queued (close, hide, quit). Returns whether there was anything.
fn commands(py: Python<'_>) -> bool {
    let (to_close, to_hide, quit, updated) = RT.with(|rt| {
        let mut rt = rt.borrow_mut();
        (
            std::mem::take(&mut rt.pending_close),
            std::mem::take(&mut rt.pending_hide),
            std::mem::take(&mut rt.quit),
            std::mem::take(&mut rt.pending_update),
        )
    });
    let mut worked = !to_close.is_empty() || !to_hide.is_empty() || quit;
    for state in to_close {
        remove(&state);
        notify_closed(py, &state);
    }
    for state in to_hide {
        if state.phase.get() == Phase::Hidden {
            remove(&state);
        }
    }
    drop(updated); // title, limits, icon: nothing to do without a real window
    if quit {
        for state in windows() {
            remove(&state);
            notify_closed(py, &state);
            worked = true;
        }
    }
    worked
}

/// Run queued commands, deliver queued DOM events (focus, scroll, resize) and lay out.
#[pyfunction]
pub fn _headless_process(py: Python<'_>) -> bool {
    let mut worked = commands(py);
    for state in windows() {
        let mut document = GuiDocument::new(state.shared.clone());
        worked |= document.poll(None);
        layout(&state);
        worked |= document.poll(None);
    }
    worked
}

#[pyfunction]
pub fn _headless_enable(on: bool) {
    ENABLED.with(|e| e.set(on));
}

#[pyfunction]
pub fn _headless_enabled() -> bool {
    enabled()
}

/// Move the documents' clock (seconds). Earlier times are ignored.
#[pyfunction]
pub fn _headless_set_time(seconds: f64) {
    CLOCK.with(|c| c.set(c.get().max(seconds)));
}

/// The Python `Window` objects of the open headless windows, oldest first.
#[pyfunction]
pub fn _headless_windows(py: Python<'_>) -> Vec<Py<PyAny>> {
    windows()
        .iter()
        .filter_map(|s| s.owner.borrow().as_ref().map(|o| o.clone_ref(py)))
        .collect()
}

#[pyfunction]
pub fn _headless_close_all(py: Python<'_>) {
    commands(py);
    for state in windows() {
        remove(&state);
        notify_closed(py, &state);
    }
    commands(py);
}

#[pyfunction]
pub fn _headless_blocked(window: PyRef<'_, PyWindowCore>) -> PyResult<bool> {
    Ok(blocked(&headless_state(&window)?))
}

#[pyfunction]
pub fn _headless_size(window: PyRef<'_, PyWindowCore>) -> PyResult<(f64, f64)> {
    let state = headless_state(&window)?;
    Ok((state.width.get(), state.height.get()))
}

/// The element at a point of the window, or `None`.
#[pyfunction]
pub fn _headless_hit(
    window: PyRef<'_, PyWindowCore>,
    x: f32,
    y: f32,
) -> PyResult<Option<PyElement>> {
    let state = headless_state(&window)?;
    layout(&state);
    let doc = state.shared.doc.borrow();
    let scroll = doc.viewport_scroll();
    let mut node = doc
        .hit(x + scroll.x as f32, y + scroll.y as f32)
        .map(|h| h.node_id);
    // Text and layout boxes are not elements: walk up to one.
    while let Some(id) = node {
        let Some(n) = doc.get_node(id) else {
            node = None;
            break;
        };
        if n.element_data().is_some() && !n.is_anonymous() {
            break;
        }
        node = n.parent;
    }
    Ok(node.map(|id| PyElement::new(state.shared.clone(), id)))
}

// ---------------------------------------------------------------------------------------------
// Input
// ---------------------------------------------------------------------------------------------

fn modifiers(ctrl: bool, shift: bool, alt: bool, meta: bool) -> Modifiers {
    let mut mods = Modifiers::empty();
    mods.set(Modifiers::CONTROL, ctrl);
    mods.set(Modifiers::SHIFT, shift);
    mods.set(Modifiers::ALT, alt);
    mods.set(Modifiers::META, meta);
    mods
}

type Mods = (bool, bool, bool, bool);

fn coords(state: &WindowState, x: f32, y: f32) -> PointerCoords {
    let scroll = state.shared.doc.borrow().viewport_scroll();
    PointerCoords {
        page_x: x + scroll.x as f32,
        page_y: y + scroll.y as f32,
        screen_x: x,
        screen_y: y,
        client_x: x,
        client_y: y,
    }
}

fn button(number: u8) -> MouseEventButton {
    match number {
        1 => MouseEventButton::Auxiliary,
        2 => MouseEventButton::Secondary,
        3 => MouseEventButton::Fourth,
        4 => MouseEventButton::Fifth,
        _ => MouseEventButton::Main,
    }
}

/// Lay out, hand one event to the document, and deliver what it queued. A window blocked by a
/// dialog gets nothing, as on screen.
fn send(state: &Rc<WindowState>, data: UiEventData) {
    if blocked(state) {
        return;
    }
    layout(state);
    let mut document = GuiDocument::new(state.shared.clone());
    document.handle_ui_event(UiEvent::new(data, now()));
    document.poll(None);
}

/// `kind`: "move", "down", "up" or "leave". `held` is the mask of pressed buttons.
#[pyfunction]
pub fn _headless_pointer(
    window: PyRef<'_, PyWindowCore>,
    kind: &str,
    x: f32,
    y: f32,
    button_number: u8,
    held: u8,
    mods: Mods,
) -> PyResult<()> {
    let state = headless_state(&window)?;
    drop(window);
    let event = BlitzPointerEvent {
        id: BlitzPointerId::mouse(),
        is_primary: true,
        coords: coords(&state, x, y),
        button: button(button_number),
        buttons: MouseEventButtons::from_bits_truncate(held),
        mods: modifiers(mods.0, mods.1, mods.2, mods.3),
        details: PointerDetails::default(),
        element: Default::default(),
        active_pointers: Default::default(),
    };
    let data = match kind {
        "move" => UiEventData::PointerMove(event),
        "down" => UiEventData::PointerDown(event),
        "up" => UiEventData::PointerUp(event),
        "leave" => UiEventData::PointerLeave(event),
        other => return Err(PyValueError::new_err(format!("unknown pointer event {other:?}"))),
    };
    send(&state, data);
    Ok(())
}

/// `dx` / `dy` in pixels, positive = right / down (as `e.delta_y`). `lines`: from a wheel
/// (notches of 20 pixels); otherwise from a trackpad.
#[pyfunction]
pub fn _headless_wheel(
    window: PyRef<'_, PyWindowCore>,
    x: f32,
    y: f32,
    dx: f64,
    dy: f64,
    lines: bool,
    mods: Mods,
) -> PyResult<()> {
    let state = headless_state(&window)?;
    drop(window);
    // Winit counts positive as up / left.
    let delta = if lines {
        BlitzWheelDelta::Lines((0.0 - dx) / 20.0, (0.0 - dy) / 20.0)
    } else {
        BlitzWheelDelta::Pixels(0.0 - dx, 0.0 - dy)
    };
    let event = BlitzWheelEvent {
        delta,
        phase: BlitzWheelPhase::Moved,
        source: if lines { BlitzWheelSource::Wheel } else { BlitzWheelSource::Finger },
        coords: coords(&state, x, y),
        buttons: MouseEventButtons::None,
        mods: modifiers(mods.0, mods.1, mods.2, mods.3),
        element: Default::default(),
    };
    send(&state, UiEventData::Wheel(event));
    Ok(())
}

/// `key` and `code` are the DOM names (`"a"`, `"Enter"`, `"KeyA"`); `text` what the key types.
#[pyfunction]
pub fn _headless_key(
    window: PyRef<'_, PyWindowCore>,
    down: bool,
    key: &str,
    code: &str,
    text: Option<&str>,
    mods: Mods,
    repeat: bool,
) -> PyResult<()> {
    let state = headless_state(&window)?;
    drop(window);
    let key: Key = key
        .parse()
        .map_err(|_| PyValueError::new_err(format!("unknown key name {key:?}")))?;
    let event = BlitzKeyEvent {
        key,
        code: code.parse().unwrap_or(Code::Unidentified),
        modifiers: modifiers(mods.0, mods.1, mods.2, mods.3),
        location: Location::Standard,
        is_auto_repeating: repeat,
        is_composing: false,
        state: if down { KeyState::Pressed } else { KeyState::Released },
        text: text.map(Into::into),
    };
    send(
        &state,
        if down { UiEventData::KeyDown(event) } else { UiEventData::KeyUp(event) },
    );
    Ok(())
}

/// Drag files and / or text onto a point and drop them there.
#[pyfunction]
pub fn _headless_drop(
    window: PyRef<'_, PyWindowCore>,
    x: f32,
    y: f32,
    files: Vec<PathBuf>,
    text: Option<&str>,
) -> PyResult<()> {
    let state = headless_state(&window)?;
    drop(window);
    let mut transfer = BlitzDataTransfer::new();
    transfer.set_mode(BlitzDragDataStoreMode::ReadWrite);
    if let Some(text) = text {
        transfer
            .set_data("text/plain", text)
            .map_err(PyValueError::new_err)?;
    }
    for path in files {
        transfer.add_file(path);
    }
    transfer.set_mode(BlitzDragDataStoreMode::Protected);
    let event = BlitzDragEvent::new(coords(&state, x, y), transfer);
    send(&state, UiEventData::DragOver(event.clone()));
    event
        .data_transfer
        .borrow_mut()
        .set_mode(BlitzDragDataStoreMode::ReadOnly);
    send(&state, UiEventData::Drop(event));
    Ok(())
}

/// The window's close button. Returns whether it was closed (no listener prevented it).
#[pyfunction]
pub fn _headless_close_request(py: Python<'_>, window: PyRef<'_, PyWindowCore>) -> PyResult<bool> {
    let state = headless_state(&window)?;
    drop(window);
    if pyapi::dispatch_close_requested(py, &state.shared) {
        return Ok(false);
    }
    remove(&state);
    notify_closed(py, &state);
    Ok(true)
}

#[pyfunction]
pub fn _headless_resize(window: PyRef<'_, PyWindowCore>, width: f64, height: f64) -> PyResult<()> {
    let state = headless_state(&window)?;
    let (mut width, mut height) = (width, height);
    if let Some((w, h)) = state.min_size.get() {
        (width, height) = (width.max(w), height.max(h));
    }
    if let Some((w, h)) = state.max_size.get() {
        (width, height) = (width.min(w), height.min(h));
    }
    state.width.set(width);
    state.height.set(height);
    set_viewport(&state);
    layout(&state);
    GuiDocument::new(state.shared.clone()).poll(None);
    Ok(())
}

// ---------------------------------------------------------------------------------------------
// Screenshots
// ---------------------------------------------------------------------------------------------

fn encode_png(py: Python<'_>, image: image::RgbaImage) -> PyResult<Py<PyBytes>> {
    let mut out = std::io::Cursor::new(Vec::new());
    image
        .write_to(&mut out, image::ImageFormat::Png)
        .map_err(|e| PyRuntimeError::new_err(format!("could not write the PNG: {e}")))?;
    Ok(PyBytes::new(py, out.get_ref()).unbind())
}

/// The window drawn with the CPU renderer, on white, as PNG bytes.
#[pyfunction]
pub fn _headless_screenshot(
    py: Python<'_>,
    window: PyRef<'_, PyWindowCore>,
) -> PyResult<Py<PyBytes>> {
    let state = headless_state(&window)?;
    drop(window);
    layout(&state);
    let width = state.width.get().max(1.0).round() as u32;
    let height = state.height.get().max(1.0).round() as u32;
    let mut pixels = {
        let mut doc = state.shared.doc.borrow_mut();
        anyrender::render_to_buffer::<VelloCpuImageRenderer, _>(
            |scene| blitz_paint::paint_scene(scene, &mut doc, 1.0, width, height, 0, 0),
            width,
            height,
        )
    };
    // The buffer is premultiplied: put it on a white page.
    for pixel in pixels.chunks_exact_mut(4) {
        let rest = 255 - pixel[3];
        for channel in &mut pixel[..3] {
            *channel = channel.saturating_add(rest);
        }
        pixel[3] = 255;
    }
    let image = image::RgbaImage::from_raw(width, height, pixels)
        .ok_or_else(|| PyRuntimeError::new_err("the renderer returned too few pixels"))?;
    encode_png(py, image)
}

/// Compare two PNGs: `(share of pixels that differ, a PNG marking them in red)`. A pixel differs
/// when a channel is off by more than `slack`. Different sizes count as completely different.
#[pyfunction]
pub fn _compare_png(
    py: Python<'_>,
    actual: &[u8],
    expected: &[u8],
    slack: u8,
) -> PyResult<(f64, Option<Py<PyBytes>>)> {
    let load = |bytes: &[u8]| {
        image::load_from_memory_with_format(bytes, image::ImageFormat::Png)
            .map(|i| i.into_rgba8())
            .map_err(|e| PyValueError::new_err(format!("not a PNG: {e}")))
    };
    let (actual, expected) = (load(actual)?, load(expected)?);
    if actual.dimensions() != expected.dimensions() {
        return Ok((1.0, None));
    }
    let mut diff = actual.clone();
    let mut count = 0u64;
    for (out, other) in diff.pixels_mut().zip(expected.pixels()) {
        if out.0.iter().zip(other.0).any(|(a, b)| a.abs_diff(b) > slack) {
            count += 1;
            out.0 = [255, 0, 0, 255];
        } else {
            for channel in &mut out.0[..3] {
                *channel = 170 + *channel / 3;
            }
        }
    }
    let total = u64::from(actual.width()) * u64::from(actual.height());
    Ok((count as f64 / total.max(1) as f64, Some(encode_png(py, diff)?)))
}

