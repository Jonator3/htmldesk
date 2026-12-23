//! Desktop notifications (Phase 9): a client of `org.freedesktop.Notifications`, through `zbus`.
//!
//! Python (`htmldesk._notify`) owns the `Notification` objects and calls in here to show and close
//! them; the server answers those calls at once (they are given a time limit). What the user does
//! arrives as signals on two listener threads, is queued here without touching Python, and the
//! window loop lets Python collect it (`htmldesk._notify._poll`).

use std::collections::HashMap;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;
use std::time::Duration;

use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;
use zbus::blocking::{Connection, MessageIterator, connection::Builder};
use zbus::zvariant::{Structure, Value};
use zbus::{MatchRule, message::Type};

use crate::window::{DEFAULT_ICON, builtin_icon, icon_from_bytes, wake};

const NAME: &str = "org.freedesktop.Notifications";
const PATH: &str = "/org/freedesktop/Notifications";
/// The size an SVG icon is drawn at.
const ICON_SIZE: u32 = 96;
const TIMEOUT: Duration = Duration::from_secs(5);

/// `(notification id, what happened, action key or close reason)`
type NotifyEvent = (u32, &'static str, String);

static CONNECTION: Mutex<Option<Connection>> = Mutex::new(None);
static EVENTS: Mutex<Vec<NotifyEvent>> = Mutex::new(Vec::new());
static HAS_EVENTS: AtomicBool = AtomicBool::new(false);
/// Python waits for an answer: it checks that the app still has a window or a tray.
static WAITING: AtomicBool = AtomicBool::new(false);
/// A callback waits for an answer: the window loop stays.
static KEEP: AtomicBool = AtomicBool::new(false);

fn push(id: u32, kind: &'static str, value: String) {
    EVENTS.lock().unwrap().push((id, kind, value));
    HAS_EVENTS.store(true, Ordering::SeqCst);
    wake();
}

pub fn has_events() -> bool {
    HAS_EVENTS.load(Ordering::SeqCst)
}

pub fn waiting() -> bool {
    WAITING.load(Ordering::SeqCst)
}

pub fn keeps_alive() -> bool {
    KEEP.load(Ordering::SeqCst)
}

/// What the user (or the server) did with a notification.
fn listen(messages: MessageIterator) {
    for message in messages.flatten() {
        let header = message.header();
        let body = message.body();
        match header.member().map(|m| m.as_str()) {
            Some("ActionInvoked") => {
                if let Ok((id, key)) = body.deserialize::<(u32, String)>() {
                    push(id, "action", key);
                }
            }
            Some("NotificationClosed") => {
                if let Ok((id, reason)) = body.deserialize::<(u32, u32)>() {
                    push(id, "closed", reason.to_string());
                }
            }
            _ => {}
        }
    }
}

/// The server went away (or another took over): it forgot every notification.
fn watch_owner(messages: MessageIterator) {
    for message in messages.flatten() {
        if let Ok((_, old, _)) = message.body().deserialize::<(String, String, String)>()
            && !old.is_empty()
        {
            push(0, "gone", String::new());
        }
    }
}

fn connect() -> zbus::Result<Connection> {
    let connection = Builder::session()?.method_timeout(TIMEOUT).build()?;
    // Subscribed before the first call, so no answer can be missed.
    let signals = MatchRule::builder()
        .msg_type(Type::Signal)
        .interface(NAME)?
        .path(PATH)?
        .build();
    let signals = MessageIterator::for_match_rule(signals, &connection, None)?;
    let owner = MatchRule::builder()
        .msg_type(Type::Signal)
        .sender("org.freedesktop.DBus")?
        .interface("org.freedesktop.DBus")?
        .member("NameOwnerChanged")?
        .arg(0, NAME)?
        .build();
    let owner = MessageIterator::for_match_rule(owner, &connection, None)?;
    let spawn = |name: &str, run: fn(MessageIterator), messages| {
        std::thread::Builder::new()
            .name(name.into())
            .spawn(move || run(messages))
            .map_err(|e| zbus::Error::Failure(e.to_string()))
    };
    spawn("htmldesk-notify", listen, signals)?;
    spawn("htmldesk-notify-owner", watch_owner, owner)?;
    Ok(connection)
}

fn connection() -> zbus::Result<Connection> {
    let mut slot = CONNECTION.lock().unwrap();
    if let Some(connection) = slot.as_ref() {
        return Ok(connection.clone());
    }
    let connection = connect()?;
    *slot = Some(connection.clone());
    Ok(connection)
}

/// Call a method of the server, without holding the GIL.
fn call<B, R>(py: Python<'_>, method: &str, body: B) -> PyResult<R>
where
    B: serde::Serialize + zbus::zvariant::DynamicType + Send + Sync,
    R: for<'d> zbus::zvariant::DynamicDeserialize<'d> + Send,
{
    py.detach(|| -> zbus::Result<R> {
        let reply = connection()?.call_method(Some(NAME), PATH, Some(NAME), method, &body);
        if let Err(zbus::Error::InputOutput(_)) = &reply {
            *CONNECTION.lock().unwrap() = None; // the bus is gone: connect again next time
        }
        reply?.body().deserialize::<R>()
    })
    .map_err(|e| PyRuntimeError::new_err(format!("no notification server: {e}")))
}

/// One notification as Python describes it.
#[derive(FromPyObject)]
pub struct Spec {
    replaces: u32,
    app_name: String,
    title: String,
    body: String,
    /// key, label, key, label, ...
    actions: Vec<String>,
    urgency: u8,
    /// Milliseconds; -1 is the server's default, 0 never.
    expire: i32,
    category: Option<String>,
    desktop_entry: Option<String>,
    sound_name: Option<String>,
    suppress_sound: bool,
    resident: bool,
    /// File contents and whether they are SVG; `None` is the app's icon.
    icon: Option<(Vec<u8>, bool)>,
}

/// Show a notification (or replace one); returns the server's id for it.
#[pyfunction]
pub fn _notify_send(py: Python<'_>, spec: Spec) -> PyResult<u32> {
    let icon = match &spec.icon {
        Some((bytes, svg)) => Some(std::sync::Arc::new(icon_from_bytes(
            bytes,
            *svg,
            "notification",
            ICON_SIZE,
        )?)),
        None => DEFAULT_ICON.with(|d| d.borrow().clone()).or_else(builtin_icon),
    };
    let mut hints: HashMap<&str, Value> = HashMap::new();
    hints.insert("urgency", Value::from(spec.urgency));
    if let Some(category) = spec.category {
        hints.insert("category", Value::from(category));
    }
    if let Some(entry) = spec.desktop_entry {
        hints.insert("desktop-entry", Value::from(entry));
    }
    if let Some(name) = spec.sound_name {
        hints.insert("sound-name", Value::from(name));
    }
    if spec.suppress_sound {
        hints.insert("suppress-sound", Value::from(true));
    }
    if spec.resident {
        hints.insert("resident", Value::from(true));
    }
    if let Some(icon) = icon {
        let (width, height) = (icon.width as i32, icon.height as i32);
        let data: Vec<u8> = icon.rgba.clone();
        // width, height, row stride, has alpha, bits per sample, channels, pixels
        let image = Structure::from((width, height, width * 4, true, 8i32, 4i32, data));
        hints.insert("image-data", Value::from(image));
    }
    call(
        py,
        "Notify",
        (
            spec.app_name,
            spec.replaces,
            "",
            spec.title,
            spec.body,
            spec.actions,
            hints,
            spec.expire,
        ),
    )
}

#[pyfunction]
pub fn _notify_close(py: Python<'_>, id: u32) -> PyResult<()> {
    call::<_, ()>(py, "CloseNotification", (id,))
}

#[pyfunction]
pub fn _notify_capabilities(py: Python<'_>) -> PyResult<Vec<String>> {
    call(py, "GetCapabilities", ())
}

/// name, vendor, version, specification version
#[pyfunction]
pub fn _notify_server(py: Python<'_>) -> PyResult<(String, String, String, String)> {
    call(py, "GetServerInformation", ())
}

/// What happened since the last call.
#[pyfunction]
pub fn _take_notify_events() -> Vec<NotifyEvent> {
    HAS_EVENTS.store(false, Ordering::SeqCst);
    std::mem::take(&mut *EVENTS.lock().unwrap())
}

#[pyfunction]
pub fn _notify_waiting(waiting: bool, keep: bool) {
    WAITING.store(waiting, Ordering::SeqCst);
    KEEP.store(keep, Ordering::SeqCst);
    wake();
}
