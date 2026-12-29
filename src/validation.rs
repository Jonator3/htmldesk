//! Form rules checked before `SUBMIT`: `required`, and `min`, `max` and the format of number fields.
//! A form with `novalidate`, or a submit button with `formnovalidate`, skips them.

use blitz_dom::{BaseDocument, ElementData, LocalName, NodeId, local_name};

pub struct Failure {
    pub node: NodeId,
    /// "required", "format", "number", "min" or "max"
    pub reason: &'static str,
    pub value: String,
}

fn value_of(element: &ElementData) -> String {
    match element.text_input_data() {
        Some(input) => input.editor.raw_text().to_string(),
        None => element.attr(local_name!("value")).unwrap_or("").to_string(),
    }
}

fn input_type(element: &ElementData) -> &str {
    match &*element.name.local {
        "input" => element.attr(local_name!("type")).unwrap_or("text"),
        other => other,
    }
}

fn radio_group_checked(doc: &BaseDocument, controls: &[NodeId], name: Option<&str>) -> bool {
    controls
        .iter()
        .filter_map(|&id| doc.get_node(id)?.element_data())
        .filter(|e| input_type(e) == "radio" && e.attr(local_name!("name")) == name)
        .any(|e| e.checkbox_input_checked() == Some(true))
}

fn limit(element: &ElementData, name: LocalName) -> Option<f64> {
    element.attr(name)?.trim().parse().ok()
}

fn broken_rule(
    doc: &BaseDocument,
    controls: &[NodeId],
    element: &ElementData,
    value: &str,
) -> Option<&'static str> {
    let kind = input_type(element);
    if matches!(kind, "hidden" | "button" | "submit" | "reset" | "image") {
        return None;
    }
    if element.has_attr(local_name!("required")) {
        let missing = match kind {
            "select" => value.is_empty(),
            "checkbox" => element.checkbox_input_checked() != Some(true),
            "radio" => !radio_group_checked(doc, controls, element.attr(local_name!("name"))),
            "file" => element
                .file_data()
                .is_none_or(|files| files.iter().next().is_none()),
            _ => value.is_empty(),
        };
        if missing {
            return Some("required");
        }
    }
    if !value.is_empty() && !has_format(kind, value) {
        return Some("format");
    }
    if kind == "number" && !value.is_empty() {
        let Some(number) = value.trim().parse::<f64>().ok().filter(|n| n.is_finite()) else {
            return Some("number");
        };
        if limit(element, local_name!("min")).is_some_and(|min| number < min) {
            return Some("min");
        }
        if limit(element, local_name!("max")).is_some_and(|max| number > max) {
            return Some("max");
        }
    }
    None
}

/// Whether `value` is a colour, a date or a time, for the fields that ask for one.
fn has_format(kind: &str, value: &str) -> bool {
    let number = |text: &str, digits: usize, max: u32| {
        (text.len() == digits && text.bytes().all(|b| b.is_ascii_digit()))
            .then(|| text.parse::<u32>().ok())
            .flatten()
            .filter(|&n| n <= max)
    };
    match kind {
        "color" => value
            .strip_prefix('#')
            .is_some_and(|hex| hex.len() == 6 && hex.bytes().all(|b| b.is_ascii_hexdigit())),
        "time" => matches!(
            value.split_once(':'),
            Some((hours, minutes)) if number(hours, 2, 23).is_some() && number(minutes, 2, 59).is_some()
        ),
        "date" => {
            let mut parts = value.split('-');
            let year = parts.next().and_then(|y| number(y, 4, 9999));
            let month = parts.next().and_then(|m| number(m, 2, 12)).filter(|&m| m > 0);
            let day = parts.next().and_then(|d| number(d, 2, 31)).filter(|&d| d > 0);
            let (Some(year), Some(month), Some(day), None) = (year, month, day, parts.next()) else {
                return false;
            };
            let leap = year % 4 == 0 && (year % 100 != 0 || year % 400 == 0);
            let length = match month {
                2 => 28 + u32::from(leap),
                4 | 6 | 9 | 11 => 30,
                _ => 31,
            };
            day <= length
        }
        _ => true,
    }
}

/// Mark the form's invalid fields (and unmark the others). Returns them in document order,
/// with one entry for a group of radio buttons.
pub fn check(doc: &mut BaseDocument, form: NodeId, submitter: Option<NodeId>) -> Vec<Failure> {
    let has = |doc: &BaseDocument, id: NodeId, name: LocalName| {
        doc.get_node(id)
            .and_then(|n| n.element_data())
            .is_some_and(|e| e.has_attr(name))
    };
    let skipped = has(doc, form, local_name!("novalidate"))
        || submitter.is_some_and(|id| has(doc, id, local_name!("formnovalidate")));

    let controls = doc.form_controls(form);
    let mut failures = Vec::new();
    let mut radio_groups = Vec::new();
    for &node in &controls {
        let mut failure = None;
        if let Some(n) = doc.get_node(node)
            && let Some(element) = n.element_data()
            && !skipped
            // Fields the user cannot change are not their mistake
            && !n.is_disabled()
            && !element.has_attr(local_name!("readonly"))
        {
            let value = match &*element.name.local {
                "select" => doc
                    .selected_options(node)
                    .first()
                    .map(|&option| doc.option_value(option))
                    .unwrap_or_default(),
                _ => value_of(element),
            };
            if let Some(reason) = broken_rule(doc, &controls, element, &value) {
                failure = Some(Failure { node, reason, value });
            }
        }
        doc.set_invalid(node, failure.is_some());
        if let Some(failure) = failure {
            let element = doc.get_node(node).and_then(|n| n.element_data());
            if let Some(element) = element
                && input_type(element) == "radio"
            {
                let name = element.attr(local_name!("name")).map(str::to_string);
                if radio_groups.contains(&name) {
                    continue;
                }
                radio_groups.push(name);
            }
            failures.push(failure);
        }
    }
    failures
}

/// A field the user changed is no longer marked, nor are the other buttons of its radio group.
pub fn clear(doc: &mut BaseDocument, node: NodeId) {
    let Some(element) = doc.get_node(node).and_then(|n| n.element_data()) else {
        return;
    };
    let radio_name = (input_type(element) == "radio")
        .then(|| element.attr(local_name!("name")).map(str::to_string))
        .flatten();
    let mut nodes = vec![node];
    if radio_name.is_some() {
        if let Ok(radios) = doc.query_selector_all("input[type=radio]") {
            nodes.extend(radios.into_iter().filter(|&id| {
                doc.get_node(id)
                    .and_then(|n| n.element_data())
                    .is_some_and(|e| e.attr(local_name!("name")) == radio_name.as_deref())
            }));
        }
    }
    for id in nodes {
        doc.set_invalid(id, false);
    }
}
