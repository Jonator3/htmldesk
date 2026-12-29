//! htmldesk patch: drawing of `<progress>`, `<meter>`, range inputs, the arrow of a
//! `<select>`, the swatch of a colour field and the boxes that float above the page.
//! Everything takes its colours from CSS, so themes and pages can restyle it.

use anyrender::{AntiAliasing, PaintScene};
use blitz_dom::{CopyStyleGetters, Range, local_name, meter_fraction, progress_fraction};
use kurbo::{Affine, BezPath, Circle, Rect, RoundedRect, Stroke};
use peniko::Fill;

use super::{BlitzDomPainter, ElementCx};
use crate::color::{Color, ToColorColor as _};
use crate::text::{TextPaintOptions, stroke_text};

fn fill(scene: &mut impl PaintScene, transform: Affine, color: Color, shape: &impl kurbo::Shape) {
    scene.fill(Fill::NonZero, transform, color, None, shape, AntiAliasing::Enabled);
}

fn parse_hex(value: &str) -> Option<Color> {
    let hex = value.strip_prefix('#').filter(|h| h.len() == 6 && h.is_ascii())?;
    let channel = |at: usize| u8::from_str_radix(&hex[at..at + 2], 16).ok();
    Some(Color::from_rgb8(channel(0)?, channel(2)?, channel(4)?))
}

impl ElementCx<'_, '_> {
    pub(super) fn draw_control(&self, scene: &mut impl PaintScene) {
        let name = &self.element.name.local;
        let color = self.style.clone_color().as_srgb_color();
        if *name == local_name!("progress") {
            // Without a value the amount is unknown: show a piece in the middle
            let (from, to) = match progress_fraction(self.element) {
                Some(fraction) => (0.0, fraction),
                None => (0.35, 0.65),
            };
            self.draw_bar(scene, color, from, to);
        } else if *name == local_name!("meter") {
            self.draw_bar(scene, color, 0.0, meter_fraction(self.element));
        } else if let Some(range) = Range::of(self.element) {
            self.draw_slider(scene, color, range.fraction());
        } else if *name == local_name!("select") && self.node.attr(local_name!("multiple")).is_none() {
            self.draw_arrow(scene, color);
        } else if *name == local_name!("input") && self.node.attr(local_name!("type")) == Some("color") {
            self.draw_swatch(scene, color);
        }
    }

    fn draw_bar(&self, scene: &mut impl PaintScene, color: Color, from: f64, to: f64) {
        let area = self.frame.border_box;
        if to <= from {
            return;
        }
        let bar = Rect::new(
            area.x0 + area.width() * from,
            area.y0,
            area.x0 + area.width() * to,
            area.y1,
        );
        fill(scene, self.transform, color, &bar.to_rounded_rect(area.height() / 2.0));
    }

    fn draw_slider(&self, scene: &mut impl PaintScene, color: Color, fraction: f64) {
        let area = self.frame.border_box;
        // Matches the thumb size that pointer positions are read with
        let radius = 8.0 * self.scale;
        let middle = area.center().y;
        let at = area.x0 + radius + (area.width() - 2.0 * radius).max(0.0) * fraction;
        let track = |x0, x1| {
            RoundedRect::new(x0, middle - 2.0 * self.scale, x1, middle + 2.0 * self.scale, 2.0 * self.scale)
        };
        fill(scene, self.transform, color.multiply_alpha(0.25), &track(area.x0, area.x1));
        fill(scene, self.transform, color, &track(area.x0, at));
        fill(scene, self.transform, color, &Circle::new((at, middle), radius));
        if self.node.is_focussed() {
            scene.stroke(
                &Stroke::new(2.0 * self.scale),
                self.transform,
                color.multiply_alpha(0.4),
                None,
                &Circle::new((at, middle), radius + 2.0 * self.scale),
                AntiAliasing::Enabled,
            );
        }
    }

    fn draw_arrow(&self, scene: &mut impl PaintScene, color: Color) {
        let area = self.frame.border_box;
        let (x, y, size) = (area.x1 - 14.0 * self.scale, area.center().y, 4.0 * self.scale);
        let mut arrow = BezPath::new();
        arrow.move_to((x - size, y - size / 2.0));
        arrow.line_to((x, y + size / 2.0));
        arrow.line_to((x + size, y - size / 2.0));
        scene.stroke(&Stroke::new(1.5 * self.scale), self.transform, color, None, &arrow, AntiAliasing::Enabled);
    }

    fn draw_swatch(&self, scene: &mut impl PaintScene, border: Color) {
        let Some(chosen) = self
            .element
            .text_input_data()
            .and_then(|input| parse_hex(input.editor.raw_text()))
        else {
            return;
        };
        let area = self.frame.border_box;
        let size = (area.height() - 10.0 * self.scale).max(0.0);
        // Inside the padding, where the field clips what is drawn
        let x = area.x1 - size - 9.0 * self.scale;
        let y = area.center().y - size / 2.0;
        let swatch = RoundedRect::new(x, y, x + size, y + size, 3.0 * self.scale);
        fill(scene, self.transform, chosen, &swatch);
        scene.stroke(&Stroke::new(self.scale), self.transform, border.multiply_alpha(0.4), None, &swatch, AntiAliasing::Enabled);
    }
}

/// Colours of a floating box: the ones of the element it belongs to.
struct Look {
    text: Color,
    back: Color,
}

impl BlitzDomPainter<'_, '_> {
    fn look_of(&self, node_id: blitz_dom::NodeId) -> Look {
        let plain = Look { text: Color::BLACK, back: Color::WHITE };
        let Some(style) = self.dom.get_node(node_id).and_then(|n| n.primary_styles()) else {
            return plain;
        };
        let text = style.clone_color();
        let back = style
            .get_background()
            .background_color
            .resolve_to_absolute(&text)
            .as_srgb_color();
        let text = text.as_srgb_color();
        // A transparent element has no colour to put behind the text
        let back = match back.components[3] > 0.0 {
            true => back,
            false if text.components[0] > 0.5 => Color::from_rgb8(21, 27, 35),
            false => Color::WHITE,
        };
        Look { text, back }
    }

    pub(super) fn draw_overlay(&self, scene: &mut impl PaintScene) {
        let scale = self.scale * self.visual_zoom;
        let origin = Affine::translate((self.initial_x, self.initial_y));
        if let Some(popup) = &self.dom.overlay.popup {
            let look = self.look_of(popup.select);
            let area = Rect::new(
                popup.x as f64,
                popup.y as f64,
                (popup.x + popup.width) as f64,
                (popup.y + popup.height) as f64,
            )
            .scale_from_origin(scale);
            let frame = area.to_rounded_rect(6.0 * scale);
            fill(scene, origin, look.back, &frame);

            scene.push_clip_layer(Fill::NonZero, origin, &area);
            for (index, row) in popup.rows.iter().enumerate() {
                let top = (popup.y - popup.scroll + index as f32 * popup.row_height) as f64 * scale;
                let height = popup.row_height as f64 * scale;
                if top + height < area.y0 || top > area.y1 {
                    continue;
                }
                if index == popup.highlighted && row.option.is_some() {
                    let bar = Rect::new(area.x0, top, area.x1, top + height);
                    fill(scene, origin, look.text.multiply_alpha(0.12), &bar);
                }
                let Some(layout) = row.text.try_layout() else {
                    continue;
                };
                let color = if row.disabled || row.option.is_none() {
                    look.text.multiply_alpha(0.55)
                } else {
                    look.text
                };
                let x = area.x0 + (8.0 + row.indent as f64) * scale;
                let y = top + (height - layout.height() as f64) / 2.0;
                stroke_text(
                    scene,
                    layout.lines(),
                    self.dom,
                    origin * Affine::translate((x, y)),
                    TextPaintOptions { scale: self.scale, brush_override: Some(color), hint: true },
                    popup.select,
                    &mut self.draw_text_context.borrow_mut(),
                );
            }
            scene.pop_layer();
            scene.stroke(&Stroke::new(scale), origin, look.text.multiply_alpha(0.3), None, &frame, AntiAliasing::Enabled);
        }

        if let Some(tooltip) = &self.dom.overlay.tooltip
            && let Some(layout) = tooltip.text.try_layout()
        {
            let root = self.dom.root_element().id;
            // Turned around, so it stands out from the page
            let look = self.look_of(root);
            let area = Rect::new(
                tooltip.x as f64,
                tooltip.y as f64,
                (tooltip.x + tooltip.width) as f64,
                (tooltip.y + tooltip.height) as f64,
            )
            .scale_from_origin(scale);
            fill(scene, origin, look.text, &area.to_rounded_rect(5.0 * scale));
            stroke_text(
                scene,
                layout.lines(),
                self.dom,
                origin * Affine::translate((area.x0 + 6.0 * scale, area.y0 + 3.0 * scale)),
                TextPaintOptions { scale: self.scale, brush_override: Some(look.back), hint: true },
                root,
                &mut self.draw_text_context.borrow_mut(),
            );
        }
    }
}
