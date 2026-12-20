//! Resource loading for views: CSS, images, SVG, fonts.
//!
//! This replaces Blitz's network provider. It never touches the network: `file:` URLs are read
//! from the views folder and nothing outside it, `data:` URLs are decoded in place, and every
//! other scheme (`http:`, `https:`, ...) is refused.

use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};

use blitz_traits::net::{Bytes, NetHandler, NetProvider, NetWaker, Request, Url};

use crate::window::proxy_waker;

/// Dev mode: print a warning when something is refused or missing.
pub static DEV: AtomicBool = AtomicBool::new(false);

pub fn dev() -> bool {
    DEV.load(Ordering::Relaxed)
}

pub fn warn(message: &str) {
    if dev() {
        eprintln!("[htmldesk] warning: {message}");
    }
}

pub struct LocalProvider {
    /// The views folder (canonical), or `None` for windows made from a string: no files then.
    root: Option<PathBuf>,
}

impl LocalProvider {
    pub fn new(root: Option<PathBuf>) -> Self {
        Self { root }
    }

    fn read(&self, url: &Url) -> Result<Vec<u8>, String> {
        match url.scheme() {
            "data" => {
                let parsed = data_url::DataUrl::process(url.as_str())
                    .map_err(|e| format!("bad data: URL ({e:?})"))?;
                let (bytes, _) = parsed
                    .decode_to_vec()
                    .map_err(|e| format!("bad data: URL ({e:?})"))?;
                Ok(bytes)
            }
            "file" => {
                let root = self
                    .root
                    .as_deref()
                    .ok_or("this window has no views folder, so it cannot load files")?;
                let path = url
                    .to_file_path()
                    .map_err(|_| format!("{url} is not a usable file path"))?;
                read_inside(root, &path)
            }
            other => Err(format!(
                "{url} was not loaded: {other}: addresses are blocked, only files from the views folder are used"
            )),
        }
    }
}

/// Read `path`, but only if it is inside `root` (symlinks and `..` are resolved first).
pub fn read_inside(root: &Path, path: &Path) -> Result<Vec<u8>, String> {
    let real = path
        .canonicalize()
        .map_err(|e| format!("{}: {e}", path.display()))?;
    if !real.starts_with(root) {
        return Err(format!(
            "{} is outside the views folder and was not loaded",
            path.display()
        ));
    }
    std::fs::read(&real).map_err(|e| format!("{}: {e}", real.display()))
}

impl NetProvider for LocalProvider {
    fn fetch(&self, doc_id: usize, request: Request, handler: Box<dyn NetHandler>) {
        let url = request.url;
        match self.read(&url) {
            Ok(bytes) => handler.bytes(url.to_string(), Bytes::from(bytes)),
            Err(message) => {
                warn(&message);
                handler.error(url.to_string(), message);
            }
        }
        // The document looks at what arrived the next time the loop runs.
        if let Some(waker) = proxy_waker() {
            waker.wake(doc_id);
        }
    }
}
