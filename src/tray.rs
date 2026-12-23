//! The system tray (Phase 8): a StatusNotifierItem with a D-Bus menu, through `ksni`.
//!
//! Python (`htmldesk._tray`) owns the menu and the handlers and describes the whole tray each time
//! something changes. `ksni` runs on its own thread; what the user does is queued here without
//! touching Python, and the window loop lets Python collect it (`htmldesk._tray._poll`).

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, Weak};

use ksni::blocking::{Handle, TrayMethods};
use ksni::menu::{CheckmarkItem, StandardItem, SubMenu};
use ksni::{MenuItem, OfflineReason, Orientation};
use pyo3::exceptions::{PyRuntimeError, PyValueError};
use pyo3::prelude::*;

use crate::window::{DEFAULT_ICON, IconData, builtin_icon, icon_from_bytes, wake};

/// `(tray key, what happened, menu item id, value)`
type TrayEvent = (u64, &'static str, u32, i32);

static EVENTS: Mutex<Vec<TrayEvent>> = Mutex::new(Vec::new());
static HAS_EVENTS: AtomicBool = AtomicBool::new(false);
/// Every tray's flags, to decide whether the window loop must stay.
static TRAYS: Mutex<Vec<Weak<Flags>>> = Mutex::new(Vec::new());

/// Sizes an SVG tray icon is drawn at; the panel picks one.
const ICON_SIZES: [u32; 4] = [22, 32, 48, 64];
const MENU_ICON_SIZE: u32 = 32;

#[derive(Default)]
struct Flags {
    shown: AtomicBool,
    /// A panel with a tray is there now.
    online: AtomicBool,
    /// ... or was there at some time: it may be restarting, so the app stays.
    seen: AtomicBool,
    /// The app wants to wait for a panel that is not there yet.
    wait: AtomicBool,
}

fn push(key: u64, kind: &'static str, item: u32, value: i32) {
    EVENTS.lock().unwrap().push((key, kind, item, value));
    HAS_EVENTS.store(true, Ordering::SeqCst);
    wake();
}

pub fn has_events() -> bool {
    HAS_EVENTS.load(Ordering::SeqCst)
}

/// Whether a shown tray keeps `htmldesk.run()` going without windows.
pub fn keeps_alive() -> bool {
    TRAYS.lock().unwrap().iter().filter_map(Weak::upgrade).any(|f| {
        f.shown.load(Ordering::SeqCst)
            && (f.seen.load(Ordering::SeqCst) || f.wait.load(Ordering::SeqCst))
    })
}

/// One menu entry as Python describes it.
#[derive(FromPyObject)]
struct Node {
    id: u32,
    /// `"item"`, `"separator"` or `"submenu"`
    kind: String,
    label: String,
    enabled: bool,
    visible: bool,
    checked: Option<bool>,
    /// File contents and whether they are SVG.
    icon: Option<(Vec<u8>, bool)>,
    children: Vec<Node>,
}

#[derive(FromPyObject)]
struct Spec {
    title: String,
    tooltip: String,
    icon: Option<(Vec<u8>, bool)>,
    menu: Vec<Node>,
}

enum Entry {
    Separator { visible: bool },
    Item { id: u32, label: String, enabled: bool, visible: bool, checked: Option<bool>, png: Vec<u8> },
    Submenu { label: String, enabled: bool, visible: bool, png: Vec<u8>, children: Vec<Entry> },
}

struct Sni {
    key: u64,
    id: String,
    title: String,
    tooltip: String,
    icons: Vec<ksni::Icon>,
    menu: Vec<Entry>,
    flags: Arc<Flags>,
}

impl ksni::Tray for Sni {
    fn id(&self) -> String {
        self.id.clone()
    }

    fn title(&self) -> String {
        self.title.clone()
    }

    fn icon_pixmap(&self) -> Vec<ksni::Icon> {
        self.icons.clone()
    }

    fn tool_tip(&self) -> ksni::ToolTip {
        ksni::ToolTip {
            title: self.tooltip.clone(),
            ..Default::default()
        }
    }

    fn activate(&mut self, _x: i32, _y: i32) {
        push(self.key, "activate", 0, 0);
    }

    fn secondary_activate(&mut self, _x: i32, _y: i32) {
        push(self.key, "secondary", 0, 0);
    }

    fn scroll(&mut self, delta: i32, orientation: Orientation) {
        let kind = match orientation {
            Orientation::Horizontal => "scroll_x",
            Orientation::Vertical => "scroll_y",
        };
        push(self.key, kind, 0, delta);
    }

    fn menu_about_to_show(&mut self) {
        push(self.key, "menu", 0, 0);
    }

    fn menu(&self) -> Vec<MenuItem<Self>> {
        build(&self.menu)
    }

    fn watcher_online(&self) {
        self.flags.online.store(true, Ordering::SeqCst);
        self.flags.seen.store(true, Ordering::SeqCst);
        wake();
    }

    fn watcher_offline(&self, _reason: OfflineReason) -> bool {
        self.flags.online.store(false, Ordering::SeqCst);
        true // stay: the panel may come (back)
    }
}

/// In a label an underscore marks the access key; show it as it is.
fn plain(label: &str) -> String {
    label.replace('_', "__")
}

fn build(entries: &[Entry]) -> Vec<MenuItem<Sni>> {
    entries
        .iter()
        .map(|entry| match entry {
            Entry::Separator { visible } => {
                if *visible {
                    MenuItem::Separator
                } else {
                    StandardItem {
                        visible: false,
                        ..Default::default()
                    }
                    .into()
                }
            }
            Entry::Item { id, label, enabled, visible, checked, png } => {
                let id = *id;
                let activate = Box::new(move |tray: &mut Sni| push(tray.key, "item", id, 0));
                match checked {
                    Some(checked) => CheckmarkItem {
                        label: plain(label),
                        enabled: *enabled,
                        visible: *visible,
                        checked: *checked,
                        icon_data: png.clone(),
                        activate,
                        ..Default::default()
                    }
                    .into(),
                    None => StandardItem {
                        label: plain(label),
                        enabled: *enabled,
                        visible: *visible,
                        icon_data: png.clone(),
                        activate,
                        ..Default::default()
                    }
                    .into(),
                }
            }
            Entry::Submenu { label, enabled, visible, png, children } => SubMenu {
                label: plain(label),
                enabled: *enabled,
                visible: *visible,
                icon_data: png.clone(),
                submenu: build(children),
                ..Default::default()
            }
            .into(),
        })
        .collect()
}

fn png(data: &IconData) -> PyResult<Vec<u8>> {
    let image = image::RgbaImage::from_raw(data.width, data.height, data.rgba.clone())
        .ok_or_else(|| PyRuntimeError::new_err("bad icon size"))?;
    let mut out = std::io::Cursor::new(Vec::new());
    image
        .write_to(&mut out, image::ImageFormat::Png)
        .map_err(|e| PyRuntimeError::new_err(format!("could not encode an icon: {e}")))?;
    Ok(out.into_inner())
}

fn entries(nodes: Vec<Node>) -> PyResult<Vec<Entry>> {
    nodes
        .into_iter()
        .map(|node| {
            let png = match &node.icon {
                Some((bytes, svg)) => png(&icon_from_bytes(bytes, *svg, "menu", MENU_ICON_SIZE)?)?,
                None => Vec::new(),
            };
            Ok(match node.kind.as_str() {
                "separator" => Entry::Separator { visible: node.visible },
                "item" => Entry::Item {
                    id: node.id,
                    label: node.label,
                    enabled: node.enabled,
                    visible: node.visible,
                    checked: node.checked,
                    png,
                },
                "submenu" => Entry::Submenu {
                    label: node.label,
                    enabled: node.enabled,
                    visible: node.visible,
                    png,
                    children: entries(node.children)?,
                },
                other => return Err(PyValueError::new_err(format!("unknown menu entry {other:?}"))),
            })
        })
        .collect()
}

/// StatusNotifierItem wants ARGB bytes.
fn pixmap(data: &IconData) -> ksni::Icon {
    let mut argb = Vec::with_capacity(data.rgba.len());
    for p in data.rgba.chunks_exact(4) {
        argb.extend_from_slice(&[p[3], p[0], p[1], p[2]]);
    }
    ksni::Icon {
        width: data.width as i32,
        height: data.height as i32,
        data: argb,
    }
}

/// The tray's own icon, else the one from `set_icon()`, else the built-in penguin.
fn tray_icons(icon: &Option<(Vec<u8>, bool)>) -> PyResult<Vec<ksni::Icon>> {
    match icon {
        Some((bytes, true)) => ICON_SIZES
            .iter()
            .map(|&size| icon_from_bytes(bytes, true, "tray", size).map(|d| pixmap(&d)))
            .collect(),
        Some((bytes, false)) => Ok(vec![pixmap(&icon_from_bytes(bytes, false, "tray", 0)?)]),
        None => Ok(DEFAULT_ICON
            .with(|d| d.borrow().clone())
            .or_else(builtin_icon)
            .map(|data| vec![pixmap(&data)])
            .unwrap_or_default()),
    }
}

/// The native side of one `htmldesk.Tray`.
#[pyclass(unsendable, name = "_Tray")]
pub struct PyTray {
    key: u64,
    id: String,
    flags: Arc<Flags>,
    handle: Option<Handle<Sni>>,
}

#[pymethods]
impl PyTray {
    #[new]
    fn new(key: u64, id: String) -> Self {
        let flags = Arc::new(Flags::default());
        let mut trays = TRAYS.lock().unwrap();
        trays.retain(|t| t.strong_count() > 0);
        trays.push(Arc::downgrade(&flags));
        Self { key, id, flags, handle: None }
    }

    /// Put the tray on the panel, or update it. Raises `RuntimeError` without a D-Bus session.
    fn show(&mut self, spec: Spec, wait_for_host: bool) -> PyResult<()> {
        let icons = tray_icons(&spec.icon)?;
        let menu = entries(spec.menu)?;
        self.flags.wait.store(wait_for_host, Ordering::SeqCst);
        if let Some(handle) = &self.handle {
            handle.update(move |tray| {
                tray.title = spec.title;
                tray.tooltip = spec.tooltip;
                tray.icons = icons;
                tray.menu = menu;
            });
            return Ok(());
        }
        // `watcher_offline` is called during `spawn` when there is no tray yet.
        self.flags.online.store(true, Ordering::SeqCst);
        let tray = Sni {
            key: self.key,
            id: self.id.clone(),
            title: spec.title,
            tooltip: spec.tooltip,
            icons,
            menu,
            flags: self.flags.clone(),
        };
        match tray.assume_sni_available(true).spawn() {
            Ok(handle) => self.handle = Some(handle),
            Err(err) => {
                self.flags.online.store(false, Ordering::SeqCst);
                self.flags.wait.store(false, Ordering::SeqCst);
                return Err(PyRuntimeError::new_err(format!("no system tray: {err}")));
            }
        }
        if self.flags.online.load(Ordering::SeqCst) {
            self.flags.seen.store(true, Ordering::SeqCst);
        }
        self.flags.shown.store(true, Ordering::SeqCst);
        wake();
        Ok(())
    }

    fn hide(&mut self) {
        self.flags.shown.store(false, Ordering::SeqCst);
        self.flags.online.store(false, Ordering::SeqCst);
        self.flags.seen.store(false, Ordering::SeqCst);
        if let Some(handle) = self.handle.take() {
            handle.shutdown().wait();
        }
        wake();
    }

    /// Whether a panel shows the tray right now.
    fn available(&self) -> bool {
        self.handle.is_some() && self.flags.online.load(Ordering::SeqCst)
    }
}

/// What happened since the last call.
#[pyfunction]
pub fn _take_tray_events() -> Vec<(u64, &'static str, u32, i32)> {
    HAS_EVENTS.store(false, Ordering::SeqCst);
    std::mem::take(&mut *EVENTS.lock().unwrap())
}

/// Raise now if a file is not a usable icon (also in headless mode).
#[pyfunction]
pub fn _check_icon(data: &[u8], svg: bool) -> PyResult<()> {
    icon_from_bytes(data, svg, "tray", MENU_ICON_SIZE).map(|_| ())
}
