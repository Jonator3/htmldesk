//! htmldesk patch: text that an element shows without having it as content: the `placeholder`
//! of an empty field and the `alt` text of a picture that could not be loaded.

use blitz_traits::node_id::NodeId;
use markup5ever::local_name;
use parley_web::TextEditor;

use crate::{
    BaseDocument,
    layout::construct::apply_text_styles,
    text::parley::stylo_to_parley,
    text::parley::TextBrush,
    node::{ImageData, SpecialElementData},
    traversal::TreeTraverser,
};

pub struct FallbackText {
    pub editor: TextEditor<TextBrush>,
    /// What the editor was built from, to build it only when that changes.
    key: (String, usize, u32, u32),
}

impl BaseDocument {
    /// The text an element shows in place of content.
    fn fallback_of(&self, node_id: NodeId) -> Option<String> {
        let node = &self.nodes[node_id];
        let element = node.element_data()?;
        if element.name.local == local_name!("select") {
            if self.is_multiple_select(node_id) {
                return None;
            }
            let option = self.selected_options(node_id).first().copied()?;
            return Some(self.option_label(option));
        }
        let text = match (&element.name.local, &element.special_data) {
            (_, SpecialElementData::TextInput(_)) => element
                .attr(local_name!("placeholder"))
                .or_else(|| format_of(element.attr(local_name!("type"))?)),
            (name, SpecialElementData::Image(image)) if *name == local_name!("img") => {
                matches!(**image, ImageData::None)
                    .then(|| element.attr(local_name!("alt")))
                    .flatten()
            }
            (name, SpecialElementData::None) if *name == local_name!("img") => {
                element.attr(local_name!("alt"))
            }
            _ => None,
        };
        text.filter(|text| !text.is_empty()).map(str::to_string)
    }
}

/// What to show in an empty field of a type that takes one format only.
fn format_of(input_type: &str) -> Option<&'static str> {
    match input_type {
        "color" => Some("#rrggbb"),
        "date" => Some("YYYY-MM-DD"),
        "time" => Some("HH:MM"),
        _ => None,
    }
}

impl BaseDocument {
    pub(crate) fn refresh_fallback_texts(&mut self) {
        let root = self.root_element().id;
        let nodes: Vec<NodeId> = TreeTraverser::new_with_root(self, root)
            .filter(|&id| {
                self.nodes[id].element_data().is_some_and(|e| {
                    e.fallback_text.is_some() || self.fallback_of(id).is_some()
                })
            })
            .collect();
        for id in nodes {
            self.refresh_fallback_text(id);
        }
    }

    fn refresh_fallback_text(&mut self, node_id: NodeId) {
        let scale = self.viewport.scale();
        let Some(text) = self.fallback_of(node_id) else {
            if let Some(element) = self.nodes[node_id].element_data_mut() {
                element.fallback_text = None;
            }
            return;
        };
        let node = &self.nodes[node_id];
        let Some(style) = node.primary_styles() else {
            return;
        };
        let is_textarea = node.data.is_element_with_tag_name(&local_name!("textarea"));
        let width = is_textarea.then(|| node.final_layout().content_box_width() * scale);
        let key = (
            text,
            &*style as *const _ as usize,
            width.unwrap_or(0.0).to_bits(),
            scale.to_bits(),
        );
        drop(style);

        let element = self.nodes[node_id].element_data().unwrap();
        if element.fallback_text.as_ref().is_some_and(|f| f.key == key) {
            return;
        }
        let Some(editor) = text_layout(self, node_id, &key.0, width) else {
            return;
        };
        let element = self.nodes[node_id].element_data_mut().unwrap();
        element.fallback_text = Some(Box::new(FallbackText { editor, key }));
    }
}

/// Lay out `text` in the font of an element. `width` wraps it, in device pixels.
pub(crate) fn text_layout(
    doc: &mut BaseDocument,
    node_id: NodeId,
    text: &str,
    width: Option<f32>,
) -> Option<TextEditor<TextBrush>> {
    let scale = doc.viewport.scale();
    let style = doc.nodes[node_id].primary_styles()?;
    let parley_style = stylo_to_parley::style(node_id, &style);
    drop(style);
    let mut editor = TextEditor::new(16.0);
    editor.set_scale(scale);
    editor.set_width(width);
    apply_text_styles(&mut editor, parley_style);
    editor.set_text(text);
    editor.refresh_layout(&mut doc.font_ctx.lock().unwrap(), &mut doc.layout_ctx);
    Some(editor)
}
