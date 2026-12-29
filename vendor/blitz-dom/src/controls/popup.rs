//! Boxes that float above the page: the list of an open `<select>` and `title` tooltips.
//! They are painted on top and are no elements, so they never show up in the page.

use std::time::Duration;

use blitz_traits::events::{BlitzWheelEvent, MouseEventButton, UiEventData};
use blitz_traits::{node_id::NodeId, time::Timestamp};
use keyboard_types::{Key, NamedKey};
use markup5ever::local_name;
use parley_web::TextEditor;

use crate::{BaseDocument, fallback_text::text_layout, text::parley::TextBrush};

const TOOLTIP_DELAY: Duration = Duration::from_millis(500);
const TYPEAHEAD_PAUSE: Duration = Duration::from_secs(1);
const ROW_PADDING: f32 = 6.0;
const MARGIN: f32 = 2.0;

pub struct PopupRow {
    /// `None` for the title of an `<optgroup>`.
    pub option: Option<NodeId>,
    pub text: TextEditor<TextBrush>,
    pub disabled: bool,
    pub indent: f32,
}

/// Positions are CSS pixels of the viewport.
pub struct Popup {
    pub select: NodeId,
    pub rows: Vec<PopupRow>,
    pub x: f32,
    pub y: f32,
    pub width: f32,
    pub height: f32,
    pub row_height: f32,
    pub scroll: f32,
    pub highlighted: usize,
    anchor: (f64, f64, f64, f64),
}

pub struct Tooltip {
    pub text: TextEditor<TextBrush>,
    pub x: f32,
    pub y: f32,
    pub width: f32,
    pub height: f32,
}

struct Hover {
    node: NodeId,
    due: Timestamp,
    x: f32,
    y: f32,
}

#[derive(Default)]
pub struct Overlay {
    pub popup: Option<Popup>,
    pub tooltip: Option<Tooltip>,
    hover: Option<Hover>,
    typed: String,
    typed_at: Timestamp,
    swallow_release: bool,
}

impl Overlay {
    /// The letters typed in quick succession, ending with `text`.
    pub(crate) fn typed(&mut self, text: &str, timestamp: Timestamp) -> String {
        if timestamp.saturating_duration_since(self.typed_at) > TYPEAHEAD_PAUSE {
            self.typed.clear();
        }
        self.typed_at = timestamp;
        self.typed.push_str(&text.to_lowercase());
        self.typed.clone()
    }
}

impl Popup {
    fn row_at(&self, x: f32, y: f32) -> Option<usize> {
        let inside = x >= self.x
            && x < self.x + self.width
            && y >= self.y
            && y < self.y + self.height;
        let row = ((y - self.y + self.scroll) / self.row_height) as usize;
        (inside && row < self.rows.len()).then_some(row)
    }

    fn contains(&self, x: f32, y: f32) -> bool {
        x >= self.x && x < self.x + self.width && y >= self.y && y < self.y + self.height
    }

    fn scroll_by(&mut self, delta: f32) {
        let room = (self.rows.len() as f32 * self.row_height - self.height).max(0.0);
        self.scroll = (self.scroll + delta).clamp(0.0, room);
    }

    fn reveal(&mut self, row: usize) {
        let top = row as f32 * self.row_height;
        let delta = (top - self.scroll).min(0.0)
            + (top + self.row_height - self.scroll - self.height).max(0.0);
        self.scroll_by(delta);
    }
}

impl BaseDocument {
    fn viewport_css_size(&self) -> (f32, f32) {
        let (width, height) = self.viewport.window_size;
        let scale = self.viewport.scale();
        (width as f32 / scale, height as f32 / scale)
    }

    pub fn close_popup(&mut self) {
        if self.overlay.popup.take().is_some() {
            self.shell_provider.request_redraw();
        }
    }

    pub(crate) fn open_popup(&mut self, select: NodeId) {
        let Some(rect) = self.get_client_bounding_rect(select) else {
            return;
        };
        let selected = self.selected_options(select).first().copied();
        let mut rows = Vec::new();
        let mut group = None;
        for option in self.select_options(select) {
            let parent = self.nodes[option].parent.filter(|&id| {
                self.nodes[id].data.is_element_with_tag_name(&local_name!("optgroup"))
            });
            if let Some(id) = parent
                && group != parent
            {
                let title = self.nodes[id].attr(local_name!("label")).unwrap_or("").to_string();
                rows.extend(self.popup_row(select, None, &title, 0.0));
            }
            group = parent;
            let indent = if parent.is_some() { 14.0 } else { 0.0 };
            let label = self.option_label(option);
            rows.extend(self.popup_row(select, Some(option), &label, indent));
        }
        if rows.is_empty() {
            return;
        }

        let scale = self.viewport.scale();
        let text_size = |row: &PopupRow| {
            row.text
                .try_layout()
                .map_or((0.0, 0.0), |l| (l.width() / scale, l.height() / scale))
        };
        let row_height = rows.iter().map(|r| text_size(r).1).fold(16.0, f32::max) + ROW_PADDING;
        let widest = rows.iter().map(|r| text_size(r).0 + r.indent).fold(0.0, f32::max);
        let (window_width, window_height) = self.viewport_css_size();

        let width = (widest + 4.0 * ROW_PADDING)
            .max(rect.width as f32)
            .min(window_width - 2.0 * MARGIN);
        let wanted = rows.len() as f32 * row_height;
        let below = window_height - (rect.y + rect.height) as f32 - MARGIN;
        let above = rect.y as f32 - MARGIN;
        let downwards = wanted <= below || below >= above;
        let height = wanted.min(if downwards { below } else { above }).max(row_height);
        let x = (rect.x as f32).min(window_width - width - MARGIN).max(MARGIN);
        let y = match downwards {
            true => (rect.y + rect.height) as f32,
            false => rect.y as f32 - height,
        };

        let highlighted = rows.iter().position(|r| r.option.is_some() && r.option == selected);
        let mut popup = Popup {
            select,
            rows,
            x,
            y,
            width,
            height,
            row_height,
            scroll: 0.0,
            highlighted: highlighted.unwrap_or(0),
            anchor: (rect.x, rect.y, rect.width, rect.height),
        };
        popup.reveal(popup.highlighted);
        self.overlay.tooltip = None;
        self.overlay.hover = None;
        self.overlay.popup = Some(popup);
        self.shell_provider.request_redraw();
    }

    fn popup_row(&mut self, select: NodeId, option: Option<NodeId>, label: &str, indent: f32) -> Option<PopupRow> {
        let disabled = option.is_some_and(|id| self.option_disabled(id));
        let text = text_layout(self, select, label, None)?;
        Some(PopupRow { option, text, disabled, indent })
    }

    fn choose_row(&mut self, row: usize, timestamp: Timestamp) {
        let Some(popup) = &self.overlay.popup else {
            return;
        };
        let select = popup.select;
        let Some(row) = popup.rows.get(row).filter(|r| !r.disabled) else {
            return;
        };
        let Some(option) = row.option else {
            return;
        };
        self.close_popup();
        self.choose_options(select, &[option], timestamp);
    }

    /// Give the floating boxes the input first. Returns true if the page must not see it.
    pub(crate) fn overlay_handles(&mut self, event: &UiEventData, timestamp: Timestamp) -> bool {
        match event {
            UiEventData::PointerMove(e) => {
                let (x, y) = (e.client_x(), e.client_y());
                if let Some(popup) = &mut self.overlay.popup {
                    if let Some(row) = popup.row_at(x, y)
                        && popup.highlighted != row
                    {
                        popup.highlighted = row;
                        self.shell_provider.request_redraw();
                    }
                    return true;
                }
                self.hover_title(x, y, timestamp);
                false
            }
            UiEventData::PointerDown(e) => {
                self.hide_tooltip();
                let (x, y) = (e.client_x(), e.client_y());
                let Some(popup) = &self.overlay.popup else {
                    return false;
                };
                if !popup.contains(x, y) {
                    self.close_popup();
                }
                self.overlay.swallow_release = true;
                true
            }
            UiEventData::PointerUp(e) => {
                if std::mem::take(&mut self.overlay.swallow_release) {
                    let (x, y) = (e.client_x(), e.client_y());
                    let row = self.overlay.popup.as_ref().and_then(|p| p.row_at(x, y));
                    if let Some(row) = row
                        && e.button == MouseEventButton::Main
                    {
                        self.choose_row(row, timestamp);
                    }
                    return true;
                }
                false
            }
            UiEventData::Wheel(e) => self.overlay_wheel(e),
            UiEventData::KeyDown(e) if e.state.is_pressed() => {
                self.hide_tooltip();
                self.overlay.popup.is_some() && self.popup_key(&e.key, timestamp)
            }
            UiEventData::KeyUp(e) => {
                if e.key == Key::Named(NamedKey::Tab) {
                    self.title_of_focus(timestamp);
                }
                self.overlay.popup.is_some()
            }
            UiEventData::PointerLeave(_) => {
                self.hide_tooltip();
                false
            }
            _ => false,
        }
    }

    fn overlay_wheel(&mut self, event: &BlitzWheelEvent) -> bool {
        self.hide_tooltip();
        let (x, y) = (event.coords.client_x, event.coords.client_y);
        let (_, delta) = event.delta.to_pixels(20.0);
        let Some(popup) = &mut self.overlay.popup else {
            return false;
        };
        if !popup.contains(x, y) {
            self.close_popup();
            return false;
        }
        popup.scroll_by(-delta as f32);
        self.shell_provider.request_redraw();
        true
    }

    fn popup_key(&mut self, key: &Key, timestamp: Timestamp) -> bool {
        let Some(popup) = &self.overlay.popup else {
            return false;
        };
        let (select, row) = (popup.select, popup.highlighted);
        let current = popup.rows.get(row).and_then(|r| r.option);
        match key {
            Key::Named(NamedKey::Escape) => self.close_popup(),
            Key::Named(NamedKey::Enter) => self.choose_row(row, timestamp),
            Key::Character(c) if c == " " => self.choose_row(row, timestamp),
            // Tab takes the choice along and still moves on
            Key::Named(NamedKey::Tab) => {
                self.choose_row(row, timestamp);
                self.close_popup();
                return false;
            }
            _ => {
                if let Some(option) = self.option_for_key(select, current, key, timestamp)
                    && let Some(popup) = &mut self.overlay.popup
                    && let Some(next) = popup.rows.iter().position(|r| r.option == Some(option))
                {
                    popup.highlighted = next;
                    popup.reveal(next);
                    self.shell_provider.request_redraw();
                }
            }
        }
        true
    }

    fn title_owner(&self, mut node_id: Option<NodeId>) -> Option<NodeId> {
        while let Some(id) = node_id {
            let node = &self.nodes[id];
            if let Some(title) = node.attr(local_name!("title")) {
                return (!title.is_empty()).then_some(id);
            }
            node_id = node.parent;
        }
        None
    }

    fn hide_tooltip(&mut self) {
        // The hover stays known, so the tooltip does not come back while the pointer rests
        if let Some(hover) = &mut self.overlay.hover {
            hover.due = Timestamp::ZERO;
        }
        if self.overlay.tooltip.take().is_some() {
            self.shell_provider.request_redraw();
        }
    }

    fn wait_for_tooltip(&mut self, node: NodeId, x: f32, y: f32, timestamp: Timestamp) {
        self.overlay.hover = Some(Hover { node, due: timestamp + TOOLTIP_DELAY, x, y });
        // Nothing else may cause a frame when the delay is over
        let shell = self.shell_provider.clone();
        std::thread::spawn(move || {
            std::thread::sleep(TOOLTIP_DELAY + Duration::from_millis(20));
            shell.request_redraw();
        });
    }

    fn hover_title(&mut self, x: f32, y: f32, timestamp: Timestamp) {
        let owner = self.title_owner(self.hit(x, y).map(|hit| hit.node_id));
        if owner == self.overlay.hover.as_ref().map(|h| h.node) {
            return;
        }
        self.hide_tooltip();
        self.overlay.hover = None;
        if let Some(node) = owner {
            self.wait_for_tooltip(node, x, y, timestamp);
        }
    }

    fn title_of_focus(&mut self, timestamp: Timestamp) {
        let owner = self.title_owner(self.focus_node_id);
        let Some(rect) = owner.and_then(|id| self.get_client_bounding_rect(id)) else {
            return;
        };
        if let Some(node) = owner {
            let below = (rect.y + rect.height) as f32 - 16.0;
            self.wait_for_tooltip(node, rect.x as f32, below, timestamp);
        }
    }

    /// Show a tooltip that is due, and close a popup whose select moved or went away.
    pub(crate) fn update_overlay(&mut self) {
        if let Some(popup) = &self.overlay.popup {
            let rect = self
                .nodes
                .get(popup.select)
                .filter(|n| n.flags.is_in_document() && !n.is_disabled())
                .and_then(|_| self.get_client_bounding_rect(popup.select));
            if rect.map(|r| (r.x, r.y, r.width, r.height)) != Some(popup.anchor) {
                self.close_popup();
            }
        }

        let Some(hover) = &self.overlay.hover else {
            return;
        };
        let (node, x, y) = (hover.node, hover.x, hover.y);
        if hover.due == Timestamp::ZERO
            || self.overlay.tooltip.is_some()
            || self.frame_time().saturating_duration_since(hover.due) == Duration::ZERO
        {
            return;
        }
        let Some(title) = self
            .nodes
            .get(node)
            .filter(|n| n.flags.is_in_document())
            .and_then(|n| n.attr(local_name!("title")))
            .map(str::to_string)
        else {
            return;
        };
        // The page's font: `<html>` is often unstyled, and the hovered element may be a heading
        let font_of = self
            .query_selector("body")
            .ok()
            .flatten()
            .unwrap_or(self.root_element().id);
        let (window_width, window_height) = self.viewport_css_size();
        let wrap = (window_width - 24.0).min(320.0);
        let wrap = wrap * self.viewport.scale();
        let Some(text) = text_layout(self, font_of, &title, Some(wrap)) else {
            return;
        };
        let scale = self.viewport.scale();
        let Some((width, height)) = text.try_layout().map(|l| {
            (l.width() / scale + 2.0 * ROW_PADDING, l.height() / scale + ROW_PADDING)
        }) else {
            return;
        };
        let left = x.min(window_width - width - MARGIN).max(MARGIN);
        let below = y + 20.0;
        let top = match below + height <= window_height - MARGIN {
            true => below,
            false => (y - height - 8.0).max(MARGIN),
        };
        self.overlay.tooltip = Some(Tooltip { text, x: left, y: top, width, height });
        self.shell_provider.request_redraw();
    }
}
