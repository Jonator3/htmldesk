//! htmldesk patch: form controls and floating boxes Blitz lacks: `<progress>`, `<meter>`,
//! range inputs, `<select>` and `title` tooltips.

mod meter;
mod popup;
mod range;
mod select;

pub use meter::{MeterZone, meter_fraction, meter_zone, progress_fraction};
pub use popup::{Overlay, Popup, PopupRow, Tooltip};
pub use range::Range;

use crate::node::ElementData;

fn number_attr(element: &ElementData, name: &str) -> Option<f64> {
    element
        .attr(markup5ever::LocalName::from(name))
        .and_then(|value: &str| value.trim().parse::<f64>().ok())
        .filter(|value| value.is_finite())
}
