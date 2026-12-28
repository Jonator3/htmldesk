//! htmldesk patch: text that an element shows without having it as content: the `placeholder`
//! of an empty field and the `alt` text of a picture that could not be loaded.

use blitz_traits::node_id::NodeId;
use markup5ever::local_name;
use parley_web::TextEditor;

use crate::{
    BaseDocument, Node,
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

fn fallback_of(node: &Node) -> Option<&str> {
    let element = node.element_data()?;
    let text = match (&element.name.local, &element.special_data) {
        (_, SpecialElementData::TextInput(_)) => element.attr(local_name!("placeholder")),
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
    text.filter(|text| !text.is_empty())
}

impl BaseDocument {
    pub(crate) fn refresh_fallback_texts(&mut self) {
        let root = self.root_element().id;
        let nodes: Vec<NodeId> = TreeTraverser::new_with_root(self, root)
            .filter(|&id| {
                self.nodes[id].element_data().is_some_and(|e| {
                    e.fallback_text.is_some() || fallback_of(&self.nodes[id]).is_some()
                })
            })
            .collect();
        for id in nodes {
            self.refresh_fallback_text(id);
        }
    }

    fn refresh_fallback_text(&mut self, node_id: NodeId) {
        let scale = self.viewport.scale();
        let node = &self.nodes[node_id];
        let Some(text) = fallback_of(node).map(str::to_string) else {
            if let Some(element) = self.nodes[node_id].element_data_mut() {
                element.fallback_text = None;
            }
            return;
        };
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
        let parley_style = stylo_to_parley::style(node_id, &style);
        drop(style);

        let element = self.nodes[node_id].element_data().unwrap();
        if element.fallback_text.as_ref().is_some_and(|f| f.key == key) {
            return;
        }
        let mut editor = TextEditor::new(16.0);
        editor.set_scale(scale);
        editor.set_width(width);
        apply_text_styles(&mut editor, parley_style);
        editor.set_text(&key.0);
        editor.refresh_layout(&mut self.font_ctx.lock().unwrap(), &mut self.layout_ctx);
        let element = self.nodes[node_id].element_data_mut().unwrap();
        element.fallback_text = Some(Box::new(FallbackText { editor, key }));
    }
}
