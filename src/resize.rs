//! `RESIZE` listeners: the engine only reports the sizes of elements it was asked to observe.
//! The root element is not observed, it stands for the window (see `document.rs`).

use std::collections::HashMap;

use blitz_dom::{BaseDocument, NodeId};

type Size = (f32, f32);

enum Watched {
    /// Nothing reported yet. Holds the size the element had when the listener was added.
    Unreported(Option<Size>),
    Reported,
}

#[derive(Default)]
pub struct ResizeWatch {
    nodes: HashMap<NodeId, Watched>,
}

impl ResizeWatch {
    pub fn watch(&mut self, doc: &mut BaseDocument, node: NodeId) {
        if node == doc.root_element().id || self.nodes.contains_key(&node) {
            return;
        }
        let size = doc
            .get_node(node)
            .map(|n| (n.final_layout().size.width, n.final_layout().size.height))
            .filter(|size| *size != (0.0, 0.0));
        self.nodes.insert(node, Watched::Unreported(size));
        doc.observe_resize(node);
        // Without a new frame the engine would report the size only after it has changed
        doc.shell_provider.request_redraw();
    }

    pub fn unwatch(&mut self, doc: &mut BaseDocument, node: NodeId) {
        if self.nodes.remove(&node).is_some() {
            doc.unobserve_resize(node);
        }
    }

    /// The engine's first report only repeats the current size: listeners must not get it.
    pub fn is_change(&mut self, node: NodeId, size: Size) -> bool {
        match self.nodes.get_mut(&node) {
            Some(watched) => match std::mem::replace(watched, Watched::Reported) {
                Watched::Unreported(before) => before.is_some_and(|before| before != size),
                Watched::Reported => true,
            },
            None => true,
        }
    }
}
