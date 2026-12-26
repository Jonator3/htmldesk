//! htmldesk patch: controls can be operated with the keyboard, as in a browser. Blitz only did it with the mouse.

use blitz_traits::{events::BlitzKeyEvent, node_id::NodeId, time::Timestamp};
use keyboard_types::{Key, Modifiers, NamedKey};
use markup5ever::local_name;

use crate::{BaseDocument, ElementData};

#[derive(Default, Clone, Copy)]
struct Keys {
    enter: bool,
    space: bool,
}

fn keys_for(element: &ElementData) -> Keys {
    const BOTH: Keys = Keys { enter: true, space: true };
    const ENTER: Keys = Keys { enter: true, space: false };
    const SPACE: Keys = Keys { enter: false, space: true };

    match element.name.local {
        local_name!("button") | local_name!("summary") => BOTH,
        local_name!("a") if element.is_link() => ENTER,
        local_name!("input") => match element.attr(local_name!("type")) {
            Some("button" | "submit" | "reset" | "file") => BOTH,
            Some("checkbox" | "radio") => SPACE,
            _ => Keys::default(),
        },
        _ => Keys::default(),
    }
}

fn focused_keys(doc: &BaseDocument, target: NodeId) -> Keys {
    if doc.focus_node_id != Some(target) {
        return Keys::default();
    }
    doc.nodes[target].element_data().map(keys_for).unwrap_or_default()
}

fn is_space(event: &BlitzKeyEvent) -> bool {
    matches!(&event.key, Key::Character(c) if c.as_str() == " ")
}

fn click(doc: &mut BaseDocument, target: NodeId, event: &BlitzKeyEvent, timestamp: Timestamp) {
    let click = doc.nodes[target].synthetic_click_event(event.modifiers);
    doc.queue_ua_event(target, click, timestamp);
}

/// Returns whether the key belongs to a control, so that nothing else must use it.
pub(super) fn key_down(
    doc: &mut BaseDocument,
    target: NodeId,
    event: &BlitzKeyEvent,
    timestamp: Timestamp,
) -> bool {
    if event.modifiers.intersects(Modifiers::CONTROL | Modifiers::ALT | Modifiers::META) {
        return false;
    }
    let keys = focused_keys(doc, target);
    if event.key == Key::Named(NamedKey::Enter) && keys.enter {
        click(doc, target, event, timestamp);
        return true;
    }
    if is_space(event) && keys.space {
        doc.space_pressed_node_id = Some(target);
        return true;
    }
    false
}

/// Space acts on release, and only on the control it was pressed on.
pub(super) fn key_up(
    doc: &mut BaseDocument,
    target: NodeId,
    event: &BlitzKeyEvent,
    timestamp: Timestamp,
) {
    if is_space(event) && doc.space_pressed_node_id.take() == Some(target) && focused_keys(doc, target).space {
        click(doc, target, event, timestamp);
    }
}
