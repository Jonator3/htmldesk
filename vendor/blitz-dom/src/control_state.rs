//! htmldesk patch: state of form controls that depends on more than one attribute.
//! Blitz knew `disabled` on the control itself only, and nothing of the other states.

use blitz_traits::node_id::NodeId;
use markup5ever::local_name;
use style_dom::ElementState;

use crate::{BaseDocument, MeterZone, Node, meter_zone, traversal::TreeTraverser};

const TEXT_TYPES: [&str; 11] = [
    "text", "password", "email", "search", "number", "tel", "url", "color", "date", "time", "",
];

impl Node {
    /// `disabled` on the element, or (for a control) a `<fieldset disabled>` around it.
    pub fn is_disabled(&self) -> bool {
        let Some(element) = self.element_data() else {
            return false;
        };
        element.has_attr(local_name!("disabled"))
            || (element.can_be_disabled() && self.in_disabled_fieldset())
    }

    fn in_disabled_fieldset(&self) -> bool {
        let mut child = self;
        while let Some(parent) = child.parent.map(|id| self.with(id)) {
            let is_fieldset = parent.data.is_element_with_tag_name(&local_name!("fieldset"));
            if is_fieldset
                && parent.attr(local_name!("disabled")).is_some()
                // The controls in the first legend stay usable
                && first_legend(parent) != Some(child.id)
            {
                return true;
            }
            child = parent;
        }
        false
    }

    /// Whether the user can edit the text of this field.
    pub fn is_editable(&self) -> bool {
        let Some(element) = self.element_data() else {
            return false;
        };
        let is_text_field = element.name.local == local_name!("textarea")
            || (element.name.local == local_name!("input")
                && TEXT_TYPES.contains(&element.attr(local_name!("type")).unwrap_or("")));
        is_text_field && !element.has_attr(local_name!("readonly")) && !self.is_disabled()
    }

    fn shows_placeholder(&self) -> bool {
        self.element_data().is_some_and(|element| {
            element.has_attr(local_name!("placeholder"))
                && element
                    .text_input_data()
                    .is_some_and(|input| input.editor.raw_text().is_empty())
        })
    }
}

fn first_legend(fieldset: &Node) -> Option<NodeId> {
    fieldset.children.iter().copied().find(|&id| {
        fieldset
            .with(id)
            .data
            .is_element_with_tag_name(&local_name!("legend"))
    })
}

impl BaseDocument {
    /// Bring the state that selectors read up to date, before styles are computed.
    pub(crate) fn refresh_control_states(&mut self) {
        let root = self.root_element().id;
        let controls: Vec<NodeId> = TreeTraverser::new_with_root(self, root)
            .filter(|&id| {
                self.nodes[id].element_data().is_some_and(|e| {
                    e.can_be_disabled() || e.name.local == local_name!("fieldset")
                })
            })
            .collect();
        for id in controls {
            let node = &self.nodes[id];
            let disabled = node.is_disabled();
            let editable = node.is_editable();
            let placeholder = node.shows_placeholder();
            self.set_state(id, ElementState::DISABLED, disabled);
            self.set_state(id, ElementState::ENABLED, !disabled);
            self.set_state(id, ElementState::READWRITE, editable);
            self.set_state(id, ElementState::PLACEHOLDER_SHOWN, placeholder);
        }
        self.refresh_meter_states(root);
    }

    /// For `:-moz-meter-optimum` and friends, so that themes can colour a meter.
    fn refresh_meter_states(&mut self, root: NodeId) {
        let meters: Vec<(NodeId, MeterZone)> = TreeTraverser::new_with_root(self, root)
            .filter_map(|id| {
                let element = self.nodes[id].element_data()?;
                (element.name.local == local_name!("meter")).then(|| (id, meter_zone(element)))
            })
            .collect();
        for (id, zone) in meters {
            self.set_state(id, ElementState::OPTIMUM, zone == MeterZone::Optimum);
            self.set_state(id, ElementState::SUB_OPTIMUM, zone == MeterZone::SubOptimum);
            self.set_state(id, ElementState::SUB_SUB_OPTIMUM, zone == MeterZone::SubSubOptimum);
        }
    }

    /// Mark or unmark a field as failing validation (`:invalid`).
    pub fn set_invalid(&mut self, node_id: NodeId, invalid: bool) {
        self.set_state(node_id, ElementState::USER_INVALID, invalid);
    }

    fn set_state(&mut self, node_id: NodeId, flag: ElementState, on: bool) {
        let Some(element) = self.nodes.get(node_id).and_then(|n| n.element_data()) else {
            return;
        };
        if element.element_state.contains(flag) == on {
            return;
        }
        self.snapshot_node_state_only(node_id);
        let node = &mut self.nodes[node_id];
        if let Some(element) = node.element_data_mut() {
            element.element_state.set(flag, on);
        }
        node.mark_ancestors_dirty();
        self.shell_provider.request_redraw();
    }
}
