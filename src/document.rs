//! A Blitz `Document` that hands DOM events to Python listeners.

use std::rc::Rc;
use std::task::Context as TaskContext;

use blitz_dom::{
    DocGuard, DocGuardMut, Document, EventDriver, EventHandler, ScrollBehavior,
    ScrollLogicalPosition,
};
use blitz_traits::events::{DomEvent, DomEventData, DomEventKind, EventState, UiEvent};
use blitz_traits::node_id::NodeId;
use pyo3::prelude::*;

use crate::validation;
use crate::pyapi;
use crate::shared::Shared;

pub struct GuiDocument {
    shared: Rc<Shared>,
}

impl GuiDocument {
    pub fn new(shared: Rc<Shared>) -> Self {
        Self { shared }
    }
}

impl Document for GuiDocument {
    fn inner(&self) -> DocGuard<'_> {
        DocGuard::RefCell(self.shared.doc.borrow())
    }

    fn inner_mut(&mut self) -> DocGuardMut<'_> {
        DocGuardMut::RefCell(self.shared.doc.borrow_mut())
    }

    fn handle_ui_event(&mut self, event: UiEvent) {
        self.shared.free_removed();
        let handler = PyEventHandler {
            shared: self.shared.clone(),
        };
        // `Rc<RefCell<BaseDocument>>` implements `Document`; the driver only borrows it briefly.
        let mut doc = self.shared.doc.clone();
        EventDriver::new(&mut doc, handler).handle_ui_event(event);
    }

    fn poll(&mut self, task_context: Option<TaskContext>) -> bool {
        let _ = task_context;
        self.shared.free_removed();
        if !self.shared.doc.borrow().has_pending_events() {
            return false;
        }
        let handler = PyEventHandler {
            shared: self.shared.clone(),
        };
        let mut doc = self.shared.doc.clone();
        EventDriver::new(&mut doc, handler).flush_pending_events();
        true
    }
}

struct PyEventHandler {
    shared: Rc<Shared>,
}

impl PyEventHandler {
    /// Whether any node on the event's path is a button, input or textarea that is disabled.
    fn in_disabled_control(&self, chain: &[NodeId]) -> bool {
        let doc = self.shared.doc.borrow();
        chain.iter().any(|&id| {
            doc.get_node(id).is_some_and(|n| {
                n.element_data().is_some_and(|e| e.can_be_disabled()) && n.is_disabled()
            })
        })
    }

    /// Check the form's rules. A form that breaks one is not submitted: the first such field
    /// gets the focus and every one of them an `INVALID` event.
    fn rejects(&self, form: NodeId, submitter: Option<NodeId>) -> bool {
        let failures = validation::check(&mut self.shared.doc.borrow_mut(), form, submitter);
        let Some(first) = failures.first().map(|f| f.node) else {
            return false;
        };
        {
            let mut doc = self.shared.doc.borrow_mut();
            doc.set_focus_to(first);
            doc.scroll_into_view(
                first,
                ScrollBehavior::Instant,
                ScrollLogicalPosition::Nearest,
                ScrollLogicalPosition::Nearest,
            );
            doc.shell_provider.request_redraw();
        }
        self.shared.handler_running(true);
        Python::attach(|py| {
            for failure in failures {
                pyapi::dispatch_invalid(py, &self.shared, failure);
            }
        });
        self.shared.handler_running(false);
        true
    }
}

impl EventHandler for PyEventHandler {
    fn handle_event(
        &mut self,
        chain: &[NodeId],
        event: &mut DomEvent,
        _doc: &mut dyn Document,
        event_state: &mut EventState,
    ) {
        let mut kind_id = event.data.kind().discriminant();
        let mut chain = chain.to_vec();
        match event.data {
            DomEventData::Resize(r) => {
                let size = (r.border_box_width, r.border_box_height);
                if !self.shared.resize.borrow_mut().is_change(event.target, size) {
                    return;
                }
            }
            // The engine sends it to the document node, where Python cannot listen
            DomEventData::WindowResize(_) => {
                event.target = self.shared.doc.borrow().root_element().id;
                chain = vec![event.target];
                kind_id = DomEventKind::Resize.discriminant();
            }
            DomEventData::Submit(ref submit) => {
                if self.rejects(event.target, submit.submitter) {
                    event_state.prevent_default();
                    return;
                }
            }
            DomEventData::Input(_) | DomEventData::Change(_) => {
                validation::clear(&mut self.shared.doc.borrow_mut(), event.target);
            }
            _ => {}
        }
        let chain = chain.as_slice();
        // A drop is accepted when a `dragover` is cancelled. To keep drop zones simple, an
        // element (or an ancestor) with a DROP listener accepts drops without any extra code.
        if matches!(event.data, DomEventData::DragOver(_)) {
            let drop_kind = DomEventKind::Drop.discriminant();
            if chain.iter().any(|n| self.shared.has_listener(*n, drop_kind)) {
                event_state.prevent_default();
            }
        }
        // Like a browser: mouse presses and clicks on a disabled form control (or inside one)
        // are not delivered to anyone.
        if matches!(
            event.data,
            DomEventData::Click(_)
                | DomEventData::DoubleClick(_)
                | DomEventData::ContextMenu(_)
                | DomEventData::MouseDown(_)
                | DomEventData::MouseUp(_)
        ) && self.in_disabled_control(chain)
        {
            return;
        }
        if !self.shared.has_listeners_for(kind_id) {
            return;
        }
        self.shared.handler_running(true);
        Python::attach(|py| {
            pyapi::dispatch(py, &self.shared, chain, event, event_state, kind_id);
        });
        self.shared.handler_running(false);
    }
}
