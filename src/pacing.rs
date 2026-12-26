//! Limits the frames of CSS animations: the engine asks for the next frame as soon as one is drawn,
//! which keeps a processor core busy.

use std::collections::{HashMap, HashSet};
use std::time::{Duration, Instant};

use winit_core::window::WindowId;

const FRAME: Duration = Duration::from_nanos(1_000_000_000 / 60);
/// A display's own 60 Hz frames jitter; holding an early one back would halve the frame rate.
const SLACK: Duration = Duration::from_millis(2);

#[derive(Default)]
pub struct FramePacer {
    due: HashMap<WindowId, Instant>,
    held: HashSet<WindowId>,
}

impl FramePacer {
    /// Whether to draw now. A held frame is asked for again by `release`.
    pub fn admit(&mut self, id: WindowId, animating: bool, now: Instant) -> bool {
        let due = self.due.get(&id).copied().unwrap_or(now);
        if animating && now + SLACK < due {
            self.held.insert(id);
            return false;
        }
        self.held.remove(&id);
        self.due.insert(id, (due + FRAME).max(now + FRAME - SLACK));
        true
    }

    /// Ask for the held frames that are due. Returns when the next one will be.
    pub fn release(&mut self, now: Instant, mut redraw: impl FnMut(WindowId)) -> Option<Instant> {
        let due = &self.due;
        self.held.retain(|id| {
            let waiting = due.get(id).is_some_and(|at| *at > now + SLACK);
            if !waiting {
                redraw(*id);
            }
            waiting
        });
        self.held.iter().filter_map(|id| due.get(id).copied()).min()
    }

    pub fn forget(&mut self, id: WindowId) {
        self.due.remove(&id);
        self.held.remove(&id);
    }
}
