//! State shared between the window / event loop and the Python objects.
//!
//! Everything here lives on the main thread (the one that calls `App.run()`), so plain
//! `Rc` / `RefCell` are used. Making the DOM reachable from other threads (asyncio
//! handlers, background workers) is a later step and will go through a command queue.

use std::cell::{Cell, RefCell};
use std::collections::HashMap;
use std::rc::Rc;

use blitz_dom::{BaseDocument, NodeId};
use pyo3::prelude::*;

use crate::resize::ResizeWatch;

/// One registered Python event listener.
pub struct Listener {
    pub id: u64,
    pub callback: Py<PyAny>,
    /// The `EventType` member the listener was registered with (handed back as `event.type`).
    pub event_type: Py<PyAny>,
    pub once: bool,
}

/// (node, `DomEventKind` discriminant)
pub type ListenerKey = (NodeId, u8);

pub struct Shared {
    /// The document. `Rc<RefCell<BaseDocument>>` is itself a Blitz `Document`, and Blitz only
    /// borrows it for short moments, so Python callbacks may borrow it too while an event is
    /// being dispatched.
    pub doc: Rc<RefCell<BaseDocument>>,
    pub listeners: RefCell<HashMap<ListenerKey, Vec<Listener>>>,
    next_listener_id: Cell<u64>,
    pub resize: RefCell<ResizeWatch>,
    /// How many Python event handlers are running right now (they can nest).
    handler_depth: Cell<u32>,
    /// Nodes that a handler removed and wanted freed: Blitz still looks at the event's target
    /// after the handlers have run (focus, caret), so freeing happens later, see `free_removed`.
    removed: RefCell<Vec<NodeId>>,
}

impl Shared {
    pub fn new(doc: BaseDocument) -> Rc<Self> {
        Rc::new(Self {
            doc: Rc::new(RefCell::new(doc)),
            listeners: RefCell::new(HashMap::new()),
            next_listener_id: Cell::new(1),
            resize: RefCell::default(),
            handler_depth: Cell::new(0),
            removed: RefCell::new(Vec::new()),
        })
    }

    pub fn next_listener_id(&self) -> u64 {
        let id = self.next_listener_id.get();
        self.next_listener_id.set(id + 1);
        id
    }

    /// Whether any listener is registered for this kind of event on any node.
    pub fn has_listener(&self, node: NodeId, kind_id: u8) -> bool {
        self.listeners.borrow().contains_key(&(node, kind_id))
    }

    pub fn has_listeners_for(&self, kind_id: u8) -> bool {
        self.listeners
            .borrow()
            .keys()
            .any(|(_, kind)| *kind == kind_id)
    }

    /// Mark that a Python handler starts (`true`) or ends (`false`).
    pub fn handler_running(&self, running: bool) {
        let depth = self.handler_depth.get();
        self.handler_depth.set(if running { depth + 1 } else { depth.saturating_sub(1) });
    }

    pub fn in_handler(&self) -> bool {
        self.handler_depth.get() > 0
    }

    /// Remember a detached node to free later (see `free_removed`).
    pub fn defer_free(&self, node: NodeId) {
        self.removed.borrow_mut().push(node);
    }

    /// Free what handlers removed earlier. Call it where no event is being processed: at the
    /// start of the next event and once per frame.
    pub fn free_removed(&self) {
        if self.in_handler() {
            return;
        }
        let nodes: Vec<NodeId> = std::mem::take(&mut *self.removed.borrow_mut());
        if nodes.is_empty() {
            return;
        }
        let mut doc = self.doc.borrow_mut();
        let mut m = doc.mutate();
        for node in nodes {
            m.remove_and_drop_node(node);
        }
    }
}
