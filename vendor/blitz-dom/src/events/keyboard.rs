use crate::input_rules::{InputRules, NumberRange};
use crate::{BaseDocument, node::GeneratedTextInputEvent, util::ACTION_MOD};
use blitz_traits::node_id::NodeId;
use blitz_traits::{
    SmolStr,
    events::{
        BlitzBeforeInputEvent, BlitzClipboardEvent, BlitzCompositionEvent, BlitzInputEvent,
        BlitzInputType, BlitzKeyEvent, DomEvent, DomEventData,
    },
    time::Timestamp,
};
use keyboard_types::{Key, Modifiers, NamedKey};
use markup5ever::local_name;

pub(super) enum KeyboardOrTextInputEvent {
    KeyDown(BlitzKeyEvent),
    KeyPress(BlitzKeyEvent),
    AppleStandardKeyBinding(SmolStr),
}

pub(crate) fn handle_key_or_input_event(
    doc: &mut BaseDocument,
    target: NodeId,
    event: KeyboardOrTextInputEvent,
    timestamp: Timestamp,
) {
    if let KeyboardOrTextInputEvent::KeyDown(event) = &event {
        if event.is_composing {
            return;
        }
        if event.key == Key::Named(NamedKey::Tab) {
            let backwards = event.modifiers.contains(Modifiers::SHIFT);
            if backwards {
                doc.focus_prev_node_at(timestamp);
            } else {
                doc.focus_next_node_at(timestamp);
            }
            return;
        }

        // htmldesk patch: keys on a focused select or slider
        if control_key(doc, target, event, timestamp) {
            return;
        }

        // htmldesk patch, before text input: Space would otherwise become a `keypress`
        if super::activation::key_down(doc, target, event, timestamp) {
            return;
        }

        if event.state.is_pressed()
            && event.modifiers.contains(ACTION_MOD)
            && let Key::Character(key) = &event.key
        {
            let data = match key.as_str() {
                "c" | "C" => Some(DomEventData::Copy(BlitzClipboardEvent::for_copy_or_cut())),
                "x" | "X" => Some(DomEventData::Cut(BlitzClipboardEvent::for_copy_or_cut())),
                "v" | "V" => {
                    let _ = doc.shell_provider.request_clipboard_text();
                    return;
                }
                _ => None,
            };
            if let Some(data) = data {
                let target = doc
                    .focus_node_id
                    .or_else(|| doc.find_body_node().map(|body| body.id))
                    .unwrap_or(target);
                doc.queue_ua_event(target, data, timestamp);
                return;
            }
        }

        // Text insertion is the default action of the `keypress` event
        if event.generates_keypress() {
            doc.queue_ua_event(target, DomEventData::KeyPress(event.clone()), timestamp);
            return;
        }
    }

    if let Some(node_id) = doc.focus_node_id {
        if target != node_id {
            return;
        }

        let node = &mut doc.nodes[node_id];
        let Some(element_data) = node.element_data_mut() else {
            return;
        };

        // htmldesk patch: Up and Down change a number field by its `step`
        let rules = InputRules::of(element_data);
        if let (Some(range), KeyboardOrTextInputEvent::KeyDown(key)) = (rules.number, &event)
            && matches!(key.key, Key::Named(NamedKey::ArrowUp | NamedKey::ArrowDown))
        {
            if !rules.readonly {
                step_number(doc, node_id, range, key.key == Key::Named(NamedKey::ArrowUp), timestamp);
            }
            return;
        }

        if let Some(input_data) = element_data.text_input_data_mut() {
            let previous_selection = input_data.selection_endpoints();
            let generated_event = match event {
                KeyboardOrTextInputEvent::KeyDown(blitz_key_event) => input_data
                    .apply_keydown_event(
                        &mut doc.font_ctx.lock().unwrap(),
                        &mut doc.layout_ctx,
                        blitz_key_event,
                    ),
                KeyboardOrTextInputEvent::KeyPress(blitz_key_event) => {
                    input_data.apply_keypress_event(blitz_key_event)
                }
                KeyboardOrTextInputEvent::AppleStandardKeyBinding(command) => input_data
                    .apply_apple_standard_keybinding(
                        &mut doc.font_ctx.lock().unwrap(),
                        &mut doc.layout_ctx,
                        &command,
                    ),
            };

            let (selection_changed, selection) = input_data.selection_change_events(
                previous_selection,
                matches!(generated_event, Some(GeneratedTextInputEvent::Select)),
            );
            if let Some(selection) = selection {
                doc.queue_ua_event(node_id, DomEventData::Select(selection), timestamp);
            }
            if let Some(generated_event) = generated_event {
                doc.apply_generated_text_input_event(node_id, generated_event, timestamp);
            }
            if selection_changed {
                doc.queue_selectionchange(node_id, timestamp);
            }
        }
    }
}

pub(crate) fn handle_before_input_event(
    doc: &mut BaseDocument,
    target: NodeId,
    event: &BlitzBeforeInputEvent,
    timestamp: Timestamp,
    default_prevented: bool,
) {
    let Some(node) = doc.nodes.get_mut(target) else {
        return;
    };
    let Some(element) = node.element_data_mut() else {
        return;
    };
    let rules = InputRules::of(element);
    let Some(input_data) = element.text_input_data_mut() else {
        return;
    };

    if event.input_type == BlitzInputType::DeleteByCut {
        let Some(text) = input_data.editor.selected_text() else {
            return;
        };
        let _ = doc.shell_provider.set_clipboard_text(text.to_owned());
    }
    if !default_prevented {
        // htmldesk patch: `readonly`, `maxlength` and number fields
        input_data
            .editor
            .driver(&mut doc.font_ctx.lock().unwrap(), &mut doc.layout_ctx)
            .clear_compose();
        let chars = |text: &str| text.chars().count();
        let allowed = rules.restrict(
            event,
            chars(input_data.editor.raw_text()),
            input_data.editor.selected_text().map_or(0, chars),
        );
        let previous = input_data.selection_endpoints();
        let input = allowed.and_then(|event| {
            input_data.apply_before_input_event(
                &mut doc.font_ctx.lock().unwrap(),
                &mut doc.layout_ctx,
                &event,
            )
        });
        let selection_changed = input_data.selection_endpoints() != previous;
        if let Some(input) = input {
            doc.apply_generated_text_input_event(target, input, timestamp);
        }
        if selection_changed {
            doc.queue_selectionchange(target, timestamp);
        }
    }
    doc.finish_ime_commit(target, event, timestamp);
}

impl BaseDocument {
    pub(super) fn handle_clipboard_event(&mut self, event: &DomEvent, default_prevented: bool) {
        if !event.is_trusted() {
            return;
        }

        let input = self
            .get_node(event.target)
            .and_then(|node| node.element_data())
            .and_then(|el| el.text_input_data());
        let before_input = match &event.data {
            DomEventData::Copy(data) | DomEventData::Cut(data) if default_prevented => {
                if let Some(text) = data.clipboard_data().get_data("text/plain") {
                    let _ = self.shell_provider.set_clipboard_text(text);
                }
                None
            }
            DomEventData::Copy(_) => {
                let text = match input {
                    Some(input) => input.editor.selected_text().map(str::to_owned),
                    None => self.get_selected_text(),
                };
                if let Some(text) = text {
                    let _ = self.shell_provider.set_clipboard_text(text);
                }
                None
            }
            DomEventData::Cut(_) => input
                .filter(|input| input.editor.selected_text().is_some())
                .map(|input| input.before_input_event(BlitzInputType::DeleteByCut, None, false)),
            DomEventData::Paste(data) if !default_prevented => input.and_then(|input| {
                let text = data.clipboard_data().get_data("text/plain")?;
                Some(input.before_input_event(
                    BlitzInputType::InsertFromPaste,
                    Some(SmolStr::from(text)),
                    false,
                ))
            }),
            _ => None,
        };
        if let Some(before_input) = before_input {
            self.queue_ua_event(
                event.target,
                DomEventData::BeforeInput(before_input),
                event.timestamp,
            );
        }
    }

    pub(crate) fn apply_generated_text_input_event(
        &mut self,
        node_id: NodeId,
        event: GeneratedTextInputEvent,
        timestamp: Timestamp,
    ) {
        let node = &mut self.nodes[node_id];
        let element_data = node
            .element_data_mut()
            .expect("apply_generated_text_input_event called on a node that is not an element");
        let input_data = element_data
            .text_input_data_mut()
            .expect("apply_generated_text_input_event called on a node that is not a text input");

        match event {
            GeneratedTextInputEvent::BeforeInput(before_input) => {
                self.queue_ua_event(node_id, DomEventData::BeforeInput(before_input), timestamp);
            }
            GeneratedTextInputEvent::Input => {
                let value = input_data.editor.raw_text().to_string();
                self.queue_ua_event(
                    node_id,
                    DomEventData::Input(BlitzInputEvent { value }),
                    timestamp,
                );
                self.shell_provider.request_redraw();
            }
            GeneratedTextInputEvent::CompositionStart => self.queue_ua_event(
                node_id,
                DomEventData::CompositionStart(BlitzCompositionEvent {
                    data: SmolStr::default(),
                }),
                timestamp,
            ),
            GeneratedTextInputEvent::CompositionUpdate(data) => self.queue_ua_event(
                node_id,
                DomEventData::CompositionUpdate(BlitzCompositionEvent { data }),
                timestamp,
            ),
            GeneratedTextInputEvent::CompositionEnd(data) => self.queue_ua_event(
                node_id,
                DomEventData::CompositionEnd(BlitzCompositionEvent { data }),
                timestamp,
            ),
            GeneratedTextInputEvent::Select | GeneratedTextInputEvent::PreEditChange => {
                self.shell_provider.request_redraw();
            }
            GeneratedTextInputEvent::SelectionChange => {
                self.queue_selectionchange(node_id, timestamp);
            }
            GeneratedTextInputEvent::Submit => {
                self.commit_focused_input_change(node_id, timestamp);
                implicit_form_submission(self, node_id, timestamp);
            }
        }
    }
}

/// https://html.spec.whatwg.org/multipage/form-control-infrastructure.html#field-that-blocks-implicit-submission
/// htmldesk patch
fn control_key(
    doc: &mut BaseDocument,
    target: NodeId,
    event: &BlitzKeyEvent,
    timestamp: Timestamp,
) -> bool {
    let shortcut = event.modifiers.intersects(Modifiers::CONTROL | Modifiers::ALT | Modifiers::META);
    if !event.state.is_pressed() || shortcut || doc.nodes[target].is_disabled() {
        return false;
    }
    if !doc.is_select(target) {
        return doc.range_key(target, &event.key, timestamp);
    }
    let opens = matches!(&event.key, Key::Named(NamedKey::Enter))
        || matches!(&event.key, Key::Character(c) if c == " ");
    if opens && !doc.is_multiple_select(target) {
        doc.open_popup(target);
        return true;
    }
    let current = doc.selected_options(target).last().copied();
    match doc.option_for_key(target, current, &event.key, timestamp) {
        Some(option) => {
            doc.choose_options(target, &[option], timestamp);
            true
        }
        None => false,
    }
}

/// htmldesk patch
fn step_number(
    doc: &mut BaseDocument,
    node_id: NodeId,
    range: NumberRange,
    up: bool,
    timestamp: Timestamp,
) {
    let Some(input_data) = doc.nodes[node_id]
        .element_data_mut()
        .and_then(|el| el.text_input_data_mut())
    else {
        return;
    };
    let next = range.stepped(input_data.editor.raw_text(), up);
    if next == input_data.editor.raw_text() {
        return;
    }
    input_data.set_text(&mut doc.font_ctx.lock().unwrap(), &mut doc.layout_ctx, &next);
    doc.apply_generated_text_input_event(node_id, GeneratedTextInputEvent::Input, timestamp);
}

fn implicit_form_submission(doc: &mut BaseDocument, text_target: NodeId, timestamp: Timestamp) {
    let Some(form_owner_id) = doc.controls_to_form.get(&text_target).copied() else {
        return;
    };
    if doc
        .controls_to_form
        .iter()
        .filter(|(_control_id, form_id)| **form_id == form_owner_id)
        .filter_map(|(control_id, _)| doc.nodes[*control_id].element_data())
        .filter(|element_data| {
            element_data.attr(local_name!("type")).is_some_and(|t| {
                matches!(
                    t,
                    "text"
                        | "search"
                        | "email"
                        | "url"
                        | "tel"
                        | "password"
                        | "date"
                        | "month"
                        | "week"
                        | "time"
                        | "datetime-local"
                        | "number"
                        // htmldesk patch
                        | "color"
                )
            })
        })
        .count()
        > 1
    {
        return;
    }

    doc.queue_submit_form(form_owner_id, None, timestamp);
}
