//! htmldesk patch: limits on what the user can change in a text field: `readonly`, `maxlength`
//! and `type=number`. Values set by a program are not limited, as in a browser.

use blitz_traits::{
    SmolStr,
    events::{BlitzBeforeInputEvent, BlitzInputType},
};
use markup5ever::local_name;

use crate::node::ElementData;

const NUMBER_CHARS: &str = "0123456789.+-eE";

#[derive(Default)]
pub(crate) struct InputRules {
    pub readonly: bool,
    max_length: Option<usize>,
    pub number: Option<NumberRange>,
    /// The only characters the field takes, if its type has a format.
    allowed: Option<&'static str>,
}

#[derive(Clone, Copy)]
pub(crate) struct NumberRange {
    min: Option<f64>,
    max: Option<f64>,
    step: f64,
}

impl InputRules {
    pub fn of(element: &ElementData) -> Self {
        let number_attr = |name| {
            element
                .attr(name)
                .and_then(|value: &str| value.trim().parse::<f64>().ok())
                .filter(|value| value.is_finite())
        };
        let number = (element.attr(local_name!("type")) == Some("number")).then(|| NumberRange {
            min: number_attr(local_name!("min")),
            max: number_attr(local_name!("max")),
            step: number_attr(local_name!("step"))
                .filter(|step| *step > 0.0)
                .unwrap_or(1.0),
        });
        let allowed = match element.attr(local_name!("type")) {
            Some("number") => Some(NUMBER_CHARS),
            Some("color") => Some("#0123456789abcdefABCDEF"),
            Some("date") => Some("0123456789-"),
            Some("time") => Some("0123456789:"),
            _ => None,
        };
        InputRules {
            allowed,
            readonly: element.has_attr(local_name!("readonly")),
            max_length: element
                .attr(local_name!("maxlength"))
                .filter(|_| allowed.is_none())
                .and_then(|value| value.trim().parse().ok())
                .or(match element.attr(local_name!("type")) {
                    Some("color") => Some(7),
                    Some("date") => Some(10),
                    Some("time") => Some(5),
                    _ => None,
                }),
            number,
        }
    }

    /// The change that may happen, or `None` to ignore it. `value_len` and `selected_len` count characters.
    pub fn restrict(
        &self,
        event: &BlitzBeforeInputEvent,
        value_len: usize,
        selected_len: usize,
    ) -> Option<BlitzBeforeInputEvent> {
        if self.readonly {
            return None;
        }
        let text: String = match event.input_type {
            BlitzInputType::InsertText
            | BlitzInputType::InsertFromPaste
            | BlitzInputType::InsertCompositionText => event.data.as_deref()?.to_string(),
            BlitzInputType::InsertLineBreak | BlitzInputType::InsertParagraph => "\n".into(),
            _ => return Some(event.clone()),
        };

        let mut allowed = text.clone();
        if let Some(chars) = self.allowed {
            allowed.retain(|c| chars.contains(c));
        }
        if let Some(max) = self.max_length {
            let room = max.saturating_sub(value_len.saturating_sub(selected_len));
            allowed = allowed.chars().take(room).collect();
        }

        if allowed == text {
            Some(event.clone())
        } else if allowed.is_empty() {
            None
        } else {
            Some(BlitzBeforeInputEvent {
                input_type: event.input_type,
                data: Some(SmolStr::from(allowed)),
                is_composing: event.is_composing,
            })
        }
    }
}

impl NumberRange {
    /// The value one step up or down from `value`, inside `min` and `max`.
    pub fn stepped(&self, value: &str, up: bool) -> String {
        let value = value.trim().parse::<f64>().unwrap_or(0.0);
        let mut next = value + if up { self.step } else { -self.step };
        if let Some(min) = self.min {
            next = next.max(min);
        }
        if let Some(max) = self.max {
            next = next.min(max);
        }
        // Without rounding, 0.1 + 0.2 would show as 0.30000000000000004
        let decimals = [self.step, value, self.min.unwrap_or(0.0)]
            .iter()
            .map(|n| n.to_string().split_once('.').map_or(0, |(_, d)| d.len()))
            .max()
            .unwrap_or(0);
        let text = format!("{next:.decimals$}");
        match text.contains('.') {
            true => text.trim_end_matches('0').trim_end_matches('.').to_string(),
            false => text,
        }
    }
}
