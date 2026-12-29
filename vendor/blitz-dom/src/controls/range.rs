use blitz_traits::node_id::NodeId;
use blitz_traits::{events::BlitzInputEvent, events::DomEventData, time::Timestamp};
use keyboard_types::{Key, NamedKey};
use markup5ever::{local_name, ns, QualName};

use super::number_attr;
use crate::{BaseDocument, node::ElementData};

/// Diameter of the thumb in CSS pixels; the value runs between its centres at both ends.
const THUMB: f32 = 16.0;

#[derive(Clone, Copy, Debug)]
pub struct Range {
    pub min: f64,
    pub max: f64,
    step: f64,
    pub value: f64,
}

impl Range {
    pub fn of(element: &ElementData) -> Option<Self> {
        let is_range = element.name.local == local_name!("input")
            && element.attr(local_name!("type")) == Some("range");
        is_range.then(|| {
            let min = number_attr(element, "min").unwrap_or(0.0);
            let max = number_attr(element, "max").unwrap_or(100.0).max(min);
            let step = number_attr(element, "step").filter(|s| *s > 0.0).unwrap_or(1.0);
            let range = Range { min, max, step, value: 0.0 };
            let value = number_attr(element, "value").unwrap_or((min + max) / 2.0);
            Range { value: range.snap(value), ..range }
        })
    }

    pub fn fraction(&self) -> f64 {
        match self.max > self.min {
            true => (self.value - self.min) / (self.max - self.min),
            false => 0.0,
        }
    }

    fn snap(&self, value: f64) -> f64 {
        let steps = ((value - self.min) / self.step).round();
        let mut snapped = self.min + steps * self.step;
        if snapped > self.max {
            snapped -= self.step;
        }
        snapped.clamp(self.min, self.max)
    }

    pub fn text(&self) -> String {
        // Without rounding, 0.1 + 0.2 would show as 0.30000000000000004
        let decimals = |n: f64| n.to_string().split_once('.').map_or(0, |(_, d)| d.len());
        let places = decimals(self.step).max(decimals(self.min));
        let text = format!("{:.places$}", self.value);
        match text.contains('.') {
            true => text.trim_end_matches('0').trim_end_matches('.').to_string(),
            false => text,
        }
    }
}

impl BaseDocument {
    fn range(&self, node_id: NodeId) -> Option<Range> {
        Range::of(self.nodes.get(node_id)?.element_data()?)
    }

    fn set_range(&mut self, node_id: NodeId, range: Range, value: f64, timestamp: Timestamp) {
        let next = Range { value: range.snap(value), ..range };
        if next.value == range.value {
            return;
        }
        let value = next.text();
        self.mutate()
            .set_attribute(node_id, QualName::new(None, ns!(), local_name!("value")), &value);
        self.queue_ua_event(
            node_id,
            DomEventData::Input(BlitzInputEvent { value }),
            timestamp,
        );
        self.shell_provider.request_redraw();
    }

    /// Set the value from a pointer position (viewport coordinates).
    pub(crate) fn drag_range(&mut self, node_id: NodeId, x: f32, timestamp: Timestamp) {
        let (Some(range), Some(rect)) = (self.range(node_id), self.get_client_bounding_rect(node_id))
        else {
            return;
        };
        let room = (rect.width as f32 - THUMB).max(1.0);
        let fraction = ((x - rect.x as f32 - THUMB / 2.0) / room).clamp(0.0, 1.0) as f64;
        let value = range.min + fraction * (range.max - range.min);
        self.set_range(node_id, range, value, timestamp);
    }

    pub(crate) fn queue_change(&mut self, node_id: NodeId, value: String, timestamp: Timestamp) {
        self.queue_ua_event(
            node_id,
            DomEventData::Change(BlitzInputEvent { value }),
            timestamp,
        );
    }

    /// Arrow, Home, End and Page keys on a focused range input.
    pub(crate) fn range_key(&mut self, node_id: NodeId, key: &Key, timestamp: Timestamp) -> bool {
        let Some(range) = self.range(node_id) else {
            return false;
        };
        let page = ((range.max - range.min) / 10.0).max(range.step);
        let value = match key {
            Key::Named(NamedKey::ArrowLeft | NamedKey::ArrowDown) => range.value - range.step,
            Key::Named(NamedKey::ArrowRight | NamedKey::ArrowUp) => range.value + range.step,
            Key::Named(NamedKey::PageDown) => range.value - page,
            Key::Named(NamedKey::PageUp) => range.value + page,
            Key::Named(NamedKey::Home) => range.min,
            Key::Named(NamedKey::End) => range.max,
            _ => return false,
        };
        self.set_range(node_id, range, value, timestamp);
        if let Some(next) = self.range(node_id)
            && next.value != range.value
        {
            self.queue_change(node_id, next.text(), timestamp);
        }
        true
    }
}
