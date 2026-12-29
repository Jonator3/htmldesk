use blitz_traits::node_id::NodeId;
use blitz_traits::{events::BlitzInputEvent, events::DomEventData, time::Timestamp};
use keyboard_types::{Key, NamedKey};
use markup5ever::local_name;
use style_dom::ElementState;

use crate::{BaseDocument, traversal::TreeTraverser};

impl BaseDocument {
    pub fn is_select(&self, node_id: NodeId) -> bool {
        self.nodes
            .get(node_id)
            .is_some_and(|n| n.data.is_element_with_tag_name(&local_name!("select")))
    }

    pub fn is_multiple_select(&self, node_id: NodeId) -> bool {
        self.is_select(node_id) && self.nodes[node_id].attr(local_name!("multiple")).is_some()
    }

    /// The options of a select, also those inside an `<optgroup>`, in document order.
    pub fn select_options(&self, select: NodeId) -> Vec<NodeId> {
        TreeTraverser::new_with_root(self, select)
            .filter(|&id| self.nodes[id].data.is_element_with_tag_name(&local_name!("option")))
            .collect()
    }

    /// The select an option belongs to.
    pub fn option_select(&self, option: NodeId) -> Option<NodeId> {
        let mut current = self.nodes.get(option)?.parent;
        while let Some(id) = current {
            if self.is_select(id) {
                return Some(id);
            }
            current = self.nodes[id].parent;
        }
        None
    }

    pub fn option_label(&self, option: NodeId) -> String {
        let node = &self.nodes[option];
        match node.attr(local_name!("label")) {
            Some(label) => label.to_string(),
            None => node
                .text_content()
                .split_whitespace()
                .collect::<Vec<_>>()
                .join(" "),
        }
    }

    pub fn option_value(&self, option: NodeId) -> String {
        match self.nodes[option].attr(local_name!("value")) {
            Some(value) => value.to_string(),
            None => self.option_label(option),
        }
    }

    pub fn option_disabled(&self, option: NodeId) -> bool {
        let node = &self.nodes[option];
        node.attr(local_name!("disabled")).is_some()
            || node.parent.is_some_and(|parent| {
                let group = &self.nodes[parent];
                group.data.is_element_with_tag_name(&local_name!("optgroup"))
                    && group.attr(local_name!("disabled")).is_some()
            })
    }

    fn option_chosen(&self, option: NodeId) -> bool {
        self.nodes[option]
            .element_data()
            .is_some_and(|e| e.element_state.contains(ElementState::CHECKED))
    }

    /// The chosen options. A select without `multiple` always has one, if any can be chosen.
    pub fn selected_options(&self, select: NodeId) -> Vec<NodeId> {
        let options = self.select_options(select);
        let chosen: Vec<NodeId> = options
            .iter()
            .copied()
            .filter(|&id| self.option_chosen(id))
            .collect();
        if self.is_multiple_select(select) {
            return chosen;
        }
        chosen
            .last()
            .copied()
            .or_else(|| options.into_iter().find(|&id| !self.option_disabled(id)))
            .into_iter()
            .collect()
    }

    /// Make exactly these options of a select the chosen ones. Returns whether that changed anything.
    pub fn set_selected_options(&mut self, select: NodeId, chosen: &[NodeId]) -> bool {
        let mut changed = false;
        for option in self.select_options(select) {
            changed |= self.set_option_state(option, chosen.contains(&option));
        }
        if changed {
            self.shell_provider.request_redraw();
        }
        changed
    }

    pub(crate) fn set_option_state(&mut self, option: NodeId, chosen: bool) -> bool {
        if self.option_chosen(option) == chosen {
            return false;
        }
        self.snapshot_node_and(option, ElementState::CHECKED, |node| {
            if let Some(element) = node.element_data_mut() {
                element.element_state.set(ElementState::CHECKED, chosen);
            }
            node.mark_ancestors_dirty();
        });
        true
    }

    /// The user's choice: like `set_selected_options`, with the events that tell the page.
    pub(crate) fn choose_options(&mut self, select: NodeId, chosen: &[NodeId], timestamp: Timestamp) {
        // Settle the implicit first choice, or choosing it would count as a change
        let current = self.selected_options(select);
        self.set_selected_options(select, &current);
        if !self.set_selected_options(select, chosen) {
            return;
        }
        let value = chosen.first().map(|&id| self.option_value(id)).unwrap_or_default();
        self.queue_ua_event(
            select,
            DomEventData::Input(BlitzInputEvent { value: value.clone() }),
            timestamp,
        );
        self.queue_change(select, value, timestamp);
    }

    /// The enabled option a key leads to, starting at `from`.
    pub(crate) fn option_for_key(&mut self, select: NodeId, from: Option<NodeId>, key: &Key, timestamp: Timestamp) -> Option<NodeId> {
        let options: Vec<NodeId> = self
            .select_options(select)
            .into_iter()
            .filter(|&id| !self.option_disabled(id))
            .collect();
        if options.is_empty() {
            return None;
        }
        let last = options.len() - 1;
        let at = from.and_then(|from| options.iter().position(|&id| id == from));
        let index = match key {
            Key::Named(NamedKey::ArrowDown | NamedKey::ArrowRight) => at.map_or(0, |i| (i + 1).min(last)),
            Key::Named(NamedKey::ArrowUp | NamedKey::ArrowLeft) => at.map_or(0, |i| i.saturating_sub(1)),
            Key::Named(NamedKey::PageDown) => at.map_or(0, |i| (i + 10).min(last)),
            Key::Named(NamedKey::PageUp) => at.map_or(0, |i| i.saturating_sub(10)),
            Key::Named(NamedKey::Home) => 0,
            Key::Named(NamedKey::End) => last,
            Key::Character(typed) => {
                let prefix = self.overlay.typed(typed, timestamp);
                // The same letter again walks through the options that start with it
                let first = prefix.chars().next()?;
                let repeated = prefix.chars().all(|c| c == first);
                let needle = if repeated { first.to_string() } else { prefix };
                let start = at.map_or(0, |i| if repeated { i + 1 } else { i });
                (0..options.len())
                    .map(|offset| (start + offset) % options.len())
                    .find(|&i| self.option_label(options[i]).to_lowercase().starts_with(&needle))?
            }
            _ => return None,
        };
        Some(options[index])
    }
}
