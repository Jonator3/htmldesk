//! htmldesk: native core.
//!
//! Python builds on this through the `htmldesk` package; this crate is the `htmldesk._native`
//! extension module.

mod aio;
mod anim;
mod auto_renderer;
mod css;
mod document;
mod fonts;
mod headless;
mod loader;
mod markdown;
mod notify;
mod pacing;
mod pyapi;
mod resize;
mod run;
mod shared;
mod sound;
mod templates;
mod tray;
mod validation;
mod window;

use pyo3::prelude::*;

use crate::pyapi::{PyElement, PyEvent, PyView};
use crate::window::PyWindowCore;

/// `"vulkan"`, `"cpu"`, or `None` before the first window exists.
#[pyfunction]
fn active_renderer() -> Option<&'static str> {
    auto_renderer::active()
}

/// Frames drawn since the last call, as `(ms since the previous frame, ms to draw it)` pairs.
/// Used by the benchmark; also resets the log.
#[pyfunction]
fn frame_log() -> Vec<(f64, f64)> {
    run::take_frames()
}

/// Raises `ValueError` when `name: value` is not a CSS declaration Blitz understands.
#[pyfunction]
fn _check_css(name: &str, value: &str) -> PyResult<()> {
    css::check_declaration(name, value).map_err(pyo3::exceptions::PyValueError::new_err)
}

#[pymodule]
fn _native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<PyWindowCore>()?;
    m.add_class::<PyView>()?;
    m.add_class::<PyElement>()?;
    m.add_class::<PyEvent>()?;
    m.add_class::<templates::PyTemplates>()?;
    m.add(
        "TemplateError",
        m.py().get_type::<templates::TemplateError>(),
    )?;
    m.add_class::<sound::PySound>()?;
    m.add("SoundError", m.py().get_type::<sound::SoundError>())?;
    m.add_function(wrap_pyfunction!(sound::set_master_volume, m)?)?;
    m.add_function(wrap_pyfunction!(sound::master_volume, m)?)?;
    m.add_function(wrap_pyfunction!(sound::audio_status, m)?)?;
    m.add_function(wrap_pyfunction!(_check_css, m)?)?;
    m.add_function(wrap_pyfunction!(markdown::markdown_to_html, m)?)?;
    m.add_function(wrap_pyfunction!(markdown::markdown_css, m)?)?;
    m.add_function(wrap_pyfunction!(window::run, m)?)?;
    m.add_function(wrap_pyfunction!(active_renderer, m)?)?;
    m.add_function(wrap_pyfunction!(frame_log, m)?)?;
    m.add_function(wrap_pyfunction!(window::quit, m)?)?;
    m.add_function(wrap_pyfunction!(window::_wake, m)?)?;
    m.add_function(wrap_pyfunction!(window::set_app_id, m)?)?;
    m.add_function(wrap_pyfunction!(window::set_default_icon, m)?)?;
    m.add_function(wrap_pyfunction!(window::set_dev, m)?)?;
    m.add_function(wrap_pyfunction!(aio::_aio_dirty, m)?)?;
    m.add_class::<tray::PyTray>()?;
    m.add_function(wrap_pyfunction!(tray::_take_tray_events, m)?)?;
    m.add_function(wrap_pyfunction!(tray::_check_icon, m)?)?;
    m.add_function(wrap_pyfunction!(notify::_notify_send, m)?)?;
    m.add_function(wrap_pyfunction!(notify::_notify_close, m)?)?;
    m.add_function(wrap_pyfunction!(notify::_notify_capabilities, m)?)?;
    m.add_function(wrap_pyfunction!(notify::_notify_server, m)?)?;
    m.add_function(wrap_pyfunction!(notify::_take_notify_events, m)?)?;
    m.add_function(wrap_pyfunction!(notify::_notify_waiting, m)?)?;
    m.add_function(wrap_pyfunction!(headless::_headless_enable, m)?)?;
    m.add_function(wrap_pyfunction!(headless::_headless_enabled, m)?)?;
    m.add_function(wrap_pyfunction!(headless::_headless_set_time, m)?)?;
    m.add_function(wrap_pyfunction!(headless::_headless_process, m)?)?;
    m.add_function(wrap_pyfunction!(headless::_headless_windows, m)?)?;
    m.add_function(wrap_pyfunction!(headless::_headless_close_all, m)?)?;
    m.add_function(wrap_pyfunction!(headless::_headless_blocked, m)?)?;
    m.add_function(wrap_pyfunction!(headless::_headless_size, m)?)?;
    m.add_function(wrap_pyfunction!(headless::_headless_hit, m)?)?;
    m.add_function(wrap_pyfunction!(headless::_headless_pointer, m)?)?;
    m.add_function(wrap_pyfunction!(headless::_headless_wheel, m)?)?;
    m.add_function(wrap_pyfunction!(headless::_headless_key, m)?)?;
    m.add_function(wrap_pyfunction!(headless::_headless_drop, m)?)?;
    m.add_function(wrap_pyfunction!(headless::_headless_close_request, m)?)?;
    m.add_function(wrap_pyfunction!(headless::_headless_resize, m)?)?;
    m.add_function(wrap_pyfunction!(headless::_headless_screenshot, m)?)?;
    m.add_function(wrap_pyfunction!(headless::_compare_png, m)?)?;
    m.add_function(wrap_pyfunction!(anim::_anim_play, m)?)?;
    m.add_function(wrap_pyfunction!(anim::_anim_cancel, m)?)?;
    m.add_function(wrap_pyfunction!(anim::_anim_finish, m)?)?;
    m.add_function(wrap_pyfunction!(anim::_anim_step, m)?)?;
    m.add_function(wrap_pyfunction!(anim::_anim_set_clock, m)?)?;
    m.add_function(wrap_pyfunction!(anim::_anim_take_events, m)?)?;
    m.add_function(wrap_pyfunction!(anim::_anim_active, m)?)?;
    m.add_function(wrap_pyfunction!(anim::_anim_steps, m)?)?;
    m.add_function(wrap_pyfunction!(anim::_anim_clear, m)?)?;
    m.add_function(wrap_pyfunction!(anim::_anim_ease, m)?)?;
    Ok(())
}
