//! The Python-facing classes: `View`, `Element`, `Event`, and event dispatch.

use std::cell::Cell;
use std::collections::HashMap;
use std::rc::Rc;
use std::str::FromStr;

use blitz_dom::{BaseDocument, LocalName, NodeId, QualName, Range, local_name, ns};
use blitz_traits::events::{DomEvent, DomEventData, DomEventKind, EventState};
use blitz_traits::net::EntryValue;
use keyboard_types::Modifiers;
use pyo3::exceptions::{PyKeyError, PyRuntimeError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyString};
use style_dom::ElementState;

use crate::validation::Failure;
use crate::aio;
use crate::shared::{Listener, Shared};

/// Listener kind for the window's "close requested" event. It is not a DOM event, so it
/// gets a number above all of Blitz's `DomEventKind` values.
pub const CLOSE_REQUESTED_KIND: u8 = 250;

/// Listener kind for the app-wide events (theme and setting changes), which the page never fires.
const APP_EVENT_KIND: u8 = 251;

/// Listener kind for `INVALID`, which form validation sends and Blitz does not know.
const INVALID_KIND: u8 = 252;

/// Name of the Python package that defines the `EventType` enum.
const PACKAGE: &str = "htmldesk";

// ---------------------------------------------------------------------------------------------
// Element
// ---------------------------------------------------------------------------------------------

#[pyclass(unsendable, name = "Element")]
pub struct PyElement {
    shared: Rc<Shared>,
    node: NodeId,
}

impl PyElement {
    pub fn new(shared: Rc<Shared>, node: NodeId) -> Self {
        Self { shared, node }
    }

    /// The document and node this handle points at (the animation engine writes styles through them).
    pub fn handle(&self) -> (Rc<Shared>, NodeId) {
        (self.shared.clone(), self.node)
    }

    fn clone_handle(&self) -> PyElement {
        PyElement::new(self.shared.clone(), self.node)
    }

    /// Inside an event handler, detach the children instead of letting the next change free them:
    /// Blitz still looks at the event's target when the handlers are done, which may be one of them.
    /// They are freed later (`Shared::free_removed`).
    fn release_children(&self) -> PyResult<()> {
        if !self.shared.in_handler() {
            return Ok(());
        }
        let children = self.write(|doc| {
            let children = doc
                .get_node(self.node)
                .map(|n| n.children.clone())
                .unwrap_or_default();
            let mut m = doc.mutate();
            for child in &children {
                m.remove_node(*child);
            }
            children
        })?;
        for child in children {
            self.shared.defer_free(child);
        }
        Ok(())
    }

    fn gone() -> PyErr {
        PyRuntimeError::new_err("this element has been removed from the document")
    }

    /// Run `f` with read access to the document, failing if the element no longer exists.
    fn read<T>(&self, f: impl FnOnce(&BaseDocument) -> T) -> PyResult<T> {
        let doc = self.shared.doc.borrow();
        if doc.get_node(self.node).is_none() {
            return Err(Self::gone());
        }
        Ok(f(&doc))
    }

    /// Run `f` with write access to the document, failing if the element no longer exists.
    fn write<T>(&self, f: impl FnOnce(&mut BaseDocument) -> T) -> PyResult<T> {
        let mut doc = self.shared.doc.borrow_mut();
        if doc.get_node(self.node).is_none() {
            return Err(Self::gone());
        }
        Ok(f(&mut doc))
    }
}

#[pymethods]
impl PyElement {
    #[getter]
    fn id(&self) -> PyResult<String> {
        self.read(|doc| {
            doc.get_node(self.node)
                .and_then(|n| n.attr(local_name!("id")))
                .unwrap_or("")
                .to_string()
        })
    }

    #[getter]
    fn tag_name(&self) -> PyResult<String> {
        self.read(|doc| {
            doc.get_node(self.node)
                .and_then(|n| n.element_data())
                .map(|e| e.name.local.to_string().to_ascii_uppercase())
                .unwrap_or_default()
        })
    }

    #[getter]
    fn inner_text(&self) -> PyResult<String> {
        self.read(|doc| {
            doc.get_node(self.node)
                .map(|n| n.text_content())
                .unwrap_or_default()
        })
    }

    #[setter]
    fn set_inner_text(&self, text: &str) -> PyResult<()> {
        self.set_text(text)
    }

    #[getter]
    fn text_content(&self) -> PyResult<String> {
        self.inner_text()
    }

    #[setter]
    fn set_text_content(&self, text: &str) -> PyResult<()> {
        self.set_text(text)
    }

    #[getter]
    fn inner_html(&self) -> PyResult<String> {
        self.read(|doc| {
            let Some(node) = doc.get_node(self.node) else {
                return String::new();
            };
            node.children
                .iter()
                .filter_map(|&child| doc.get_node(child))
                .map(|child| child.outer_html())
                .collect::<String>()
        })
    }

    #[setter]
    fn set_inner_html(&self, html: &str) -> PyResult<()> {
        self.release_children()?;
        self.write(|doc| doc.mutate().set_inner_html(self.node, html))
    }

    /// The markdown source this element shows (set with `markdown = ...` or made by an `<md>` tag), or `None`.
    #[getter]
    fn markdown(&self) -> PyResult<Option<String>> {
        self.get_attribute("data-htmldesk-md")
    }

    #[setter(markdown)]
    fn set_markdown_property(&self, text: &str) -> PyResult<()> {
        self.write_markdown(text, false, false)
    }

    /// `set_markdown(text, safe=False, source_lines=False)`: show markdown. `safe=True` shows raw HTML in the text as
    /// plain text. `source_lines=True` gives every element the attribute `data-sourcepos`, its place in the text.
    #[pyo3(name = "set_markdown", signature = (text, safe=false, source_lines=false))]
    fn write_markdown(&self, text: &str, safe: bool, source_lines: bool) -> PyResult<()> {
        let html = crate::markdown::render(text, safe, source_lines);
        self.set_attribute("data-htmldesk-md", text)?;
        let class = self.get_attribute("class")?.unwrap_or_default();
        if !class.split_whitespace().any(|c| c == "markdown-body") {
            self.set_attribute("class", format!("{class} markdown-body").trim())?;
        }
        self.set_inner_html(&html)?;
        // Elements with `allow_external_links` get a placeholder in place of external images.
        Python::attach(|py| {
            py.import(PACKAGE)
                .and_then(|m| m.getattr("_external"))
                .and_then(|m| m.call_method1("rendered", (self.clone_handle(),)))
                .map(|_| ())
        })
    }

    #[getter]
    fn outer_html(&self) -> PyResult<String> {
        self.read(|doc| {
            doc.get_node(self.node)
                .map(|n| n.outer_html())
                .unwrap_or_default()
        })
    }

    #[getter]
    fn class_name(&self) -> PyResult<String> {
        Ok(self.get_attribute("class")?.unwrap_or_default())
    }

    #[setter]
    fn set_class_name(&self, value: &str) -> PyResult<()> {
        self.set_attribute("class", value)
    }

    fn get_attribute(&self, name: &str) -> PyResult<Option<String>> {
        let local = LocalName::from(name);
        self.read(|doc| {
            doc.get_node(self.node)
                .and_then(|n| n.attr(local))
                .map(|v| v.to_string())
        })
    }

    fn has_attribute(&self, name: &str) -> PyResult<bool> {
        Ok(self.get_attribute(name)?.is_some())
    }

    fn set_attribute(&self, name: &str, value: &str) -> PyResult<()> {
        let qname = QualName::new(None, ns!(), LocalName::from(name));
        self.write(|doc| doc.mutate().set_attribute(self.node, qname, value))?;
        // Setting `src` on a frame (an `<iframe>` made into a container) loads that view.
        if name == "src" && self.read(|doc| is_frame(doc, self.node))? {
            Python::attach(|py| {
                py.import(PACKAGE)
                    .and_then(|m| m.getattr("_frames"))
                    .and_then(|m| m.call_method1("_src_changed", (self.clone_handle(),)))
                    .map(|_| ())
            })?;
        }
        Ok(())
    }

    /// The first descendant that matches the CSS selector (the element itself never does).
    fn query_selector(&self, selector: &str) -> PyResult<Option<PyElement>> {
        let found = self.read(|doc| doc.query_selector_in(self.node, selector))?;
        let found = found
            .map_err(|e| PyValueError::new_err(format!("invalid selector {selector:?}: {e:?}")))?;
        Ok(found.map(|n| PyElement::new(self.shared.clone(), n)))
    }

    /// All descendants that match the CSS selector, in document order.
    fn query_selector_all(&self, selector: &str) -> PyResult<Vec<PyElement>> {
        let found = self.read(|doc| doc.query_selector_all_in(self.node, selector))?;
        let found = found
            .map_err(|e| PyValueError::new_err(format!("invalid selector {selector:?}: {e:?}")))?;
        Ok(found
            .into_iter()
            .map(|n| PyElement::new(self.shared.clone(), n))
            .collect())
    }

    /// Which document (window) the element belongs to: the same number for elements and the
    /// view of one window. For the frame code, which has to find the window of an element.
    fn _doc_id(&self) -> usize {
        Rc::as_ptr(&self.shared) as usize
    }

    fn remove_attribute(&self, name: &str) -> PyResult<()> {
        let qname = QualName::new(None, ns!(), LocalName::from(name));
        self.write(|doc| doc.mutate().clear_attribute(self.node, qname))
    }

    /// Current value of a form field (text typed into an input / textarea, or its `value`).
    #[getter]
    fn value(&self) -> PyResult<Option<String>> {
        self.read(|doc| {
            let element = doc.get_node(self.node)?.element_data()?;
            if let Some(text) = element.text_input_data() {
                let current = text.editor.text();
                let value: &str = current.as_ref();
                return Some(value.to_string());
            }
            if doc.is_select(self.node) {
                let option = doc.selected_options(self.node).first().copied();
                return Some(option.map(|id| doc.option_value(id)).unwrap_or_default());
            }
            if &*element.name.local == "option" {
                return Some(doc.option_value(self.node));
            }
            if let Some(range) = Range::of(element) {
                return Some(range.text());
            }
            element.attr(local_name!("value")).map(|v| v.to_string())
        })
    }

    /// Set the value of a form field: text in an input / textarea (the cursor moves to the end),
    /// or the `value` attribute of any other element.
    #[setter]
    fn set_value(&self, value: &str) -> PyResult<()> {
        let chose = self.write(|doc| {
            if !doc.is_select(self.node) {
                return false;
            }
            let option = doc
                .select_options(self.node)
                .into_iter()
                .find(|&id| doc.option_value(id) == value);
            doc.set_selected_options(self.node, option.as_slice());
            true
        })?;
        if chose {
            return Ok(());
        }
        self.set_attribute("value", value)?;
        // A textarea that has not been laid out yet has no editor: its first text is its content
        let waiting_textarea = self.read(|doc| {
            doc.get_node(self.node)
                .and_then(|n| n.element_data())
                .map(|e| &*e.name.local == "textarea" && e.text_input_data().is_none())
                .unwrap_or(false)
        })?;
        if waiting_textarea {
            self.set_text(value)?;
        }
        Ok(())
    }

    /// The position of the chosen option of a `<select>`, -1 if none is (`None` for other elements).
    #[getter]
    fn selected_index(&self) -> PyResult<Option<isize>> {
        self.read(|doc| {
            doc.is_select(self.node).then(|| {
                let chosen = doc.selected_options(self.node).first().copied();
                doc.select_options(self.node)
                    .iter()
                    .position(|&id| Some(id) == chosen)
                    .map_or(-1, |at| at as isize)
            })
        })
    }

    #[setter]
    fn set_selected_index(&self, index: isize) -> PyResult<()> {
        let done = self.write(|doc| {
            if !doc.is_select(self.node) {
                return false;
            }
            let option = usize::try_from(index)
                .ok()
                .and_then(|at| doc.select_options(self.node).get(at).copied());
            doc.set_selected_options(self.node, option.as_slice());
            true
        })?;
        if done {
            Ok(())
        } else {
            Err(PyTypeError::new_err("only a <select> has a selected_index"))
        }
    }

    /// The values of all chosen options of a `<select>` (`None` for other elements).
    #[getter]
    fn selected_values(&self) -> PyResult<Option<Vec<String>>> {
        self.read(|doc| {
            doc.is_select(self.node).then(|| {
                doc.selected_options(self.node)
                    .into_iter()
                    .map(|id| doc.option_value(id))
                    .collect()
            })
        })
    }

    /// Whether a checkbox or radio button is checked (`None` for other elements).
    #[getter]
    fn checked(&self) -> PyResult<Option<bool>> {
        self.read(|doc| {
            doc.get_node(self.node)?
                .element_data()?
                .checkbox_input_checked()
        })
    }

    /// Check or uncheck a checkbox or radio button (checking a radio button unchecks the others
    /// of its group).
    #[setter]
    fn set_checked(&self, checked: bool) -> PyResult<()> {
        let done = self.write(|doc| {
            let node = self.node;
            let Some(element) = doc.get_node(node).and_then(|n| n.element_data()) else {
                return false;
            };
            let Some(current) = element.checkbox_input_checked() else {
                return false;
            };
            let radio_group = element
                .attr(local_name!("type"))
                .filter(|t| *t == "radio")
                .and(element.attr(local_name!("name")))
                .map(str::to_string);
            if current != checked {
                if let (true, Some(group)) = (checked, radio_group) {
                    BaseDocument::toggle_radio(doc, group, node);
                } else {
                    doc.snapshot_node_and(node, ElementState::CHECKED, |n| {
                        if let Some(el) = n.element_data_mut() {
                            el.set_checkbox_input_checked(checked);
                        }
                        n.mark_ancestors_dirty();
                    });
                }
                doc.shell_provider.request_redraw();
            }
            true
        })?;
        if done {
            Ok(())
        } else {
            Err(PyTypeError::new_err(
                "only checkboxes and radio buttons can be checked",
            ))
        }
    }

    /// Keep a setting and this form field in step (two-way): see `htmldesk.settings`.
    fn bind_setting(slf: &Bound<'_, Self>, key: &str) -> PyResult<()> {
        slf.py()
            .import("htmldesk._settings")?
            .call_method1("_bind", (slf, key))?;
        Ok(())
    }

    /// Whether the element matches a CSS selector.
    fn matches(&self, selector: &str) -> PyResult<bool> {
        let found = self
            .shared
            .doc
            .borrow()
            .query_selector_all(selector)
            .map_err(|e| PyValueError::new_err(format!("invalid selector {selector:?}: {e:?}")))?;
        Ok(found.contains(&self.node))
    }

    /// The element itself or its nearest ancestor that matches the selector (or `None`).
    fn closest(&self, selector: &str) -> PyResult<Option<PyElement>> {
        let doc = self.shared.doc.borrow();
        let found = doc
            .query_selector_all(selector)
            .map_err(|e| PyValueError::new_err(format!("invalid selector {selector:?}: {e:?}")))?;
        let mut current = Some(self.node);
        while let Some(id) = current {
            if found.contains(&id) {
                return Ok(Some(PyElement::new(self.shared.clone(), id)));
            }
            current = doc.get_node(id).and_then(|n| n.parent);
        }
        Ok(None)
    }

    #[pyo3(signature = (types, callback, once=false))]
    fn add_event_listener(
        &self,
        types: &Bound<'_, PyAny>,
        callback: &Bound<'_, PyAny>,
        once: bool,
    ) -> PyResult<()> {
        add_listeners(&self.shared, self.node, types, callback, once)
    }

    fn remove_event_listener(
        &self,
        types: &Bound<'_, PyAny>,
        callback: &Bound<'_, PyAny>,
    ) -> PyResult<()> {
        remove_listeners(&self.shared, self.node, types, callback)
    }

    // ---- classes and inline style (the objects themselves are Python, see _dom.py/style.py) ----

    /// `el.class_list.add("a")`, `.remove`, `.toggle`, `.contains`, `.replace`.
    #[getter]
    fn class_list<'py>(slf: &Bound<'py, Self>) -> PyResult<Bound<'py, PyAny>> {
        slf.py().import("htmldesk._dom")?.getattr("ClassList")?.call1((slf,))
    }

    /// The inline style as an immutable `Style`. Assign a `Style` (or CSS text, or `None`) to
    /// change it; invalid CSS raises `ValueError`.
    #[getter]
    fn style<'py>(slf: &Bound<'py, Self>) -> PyResult<Bound<'py, PyAny>> {
        let text = slf.borrow().get_attribute("style")?.unwrap_or_default();
        slf.py().import("htmldesk.style")?.getattr("Style")?.call_method1("parse", (text,))
    }

    #[setter]
    fn set_style(slf: &Bound<'_, Self>, value: &Bound<'_, PyAny>) -> PyResult<()> {
        let css = slf
            .py()
            .import("htmldesk.style")?
            .call_method1("_to_inline_css", (value,))?;
        if css.is_none() {
            slf.borrow().remove_attribute("style")
        } else {
            slf.borrow().set_attribute("style", css.extract::<&str>()?)
        }
    }

    // ---- form state ----

    #[getter]
    fn disabled(&self) -> PyResult<bool> {
        self.has_attribute("disabled")
    }

    #[setter]
    fn set_disabled(&self, disabled: bool) -> PyResult<()> {
        if disabled {
            self.set_attribute("disabled", "")
        } else {
            self.remove_attribute("disabled")
        }
    }

    /// Give this element the keyboard focus (only focusable elements take it).
    fn focus(&self) -> PyResult<()> {
        self.write(|doc| {
            doc.set_focus_to(self.node);
            doc.shell_provider.request_redraw();
        })
    }

    /// `select_text(start, end=None)`: select a part of the text of an input or textarea and scroll it
    /// into view. Positions count the characters of `value`; without `end` only the caret moves there.
    #[pyo3(signature = (start, end=None))]
    fn select_text(&self, start: usize, end: Option<usize>) -> PyResult<()> {
        let found = self.write(|doc| {
            doc.resolve_at_frame_time(); // a new value has no layout yet
            let Some(text) = doc
                .get_node(self.node)
                .and_then(|n| n.element_data())
                .and_then(|e| e.text_input_data())
                .map(|input| input.editor.raw_text().to_string())
            else {
                return false;
            };
            let byte = |position: usize| {
                text.char_indices()
                    .nth(position)
                    .map_or(text.len(), |(byte, _)| byte)
            };
            let start = byte(start);
            let end = end.map_or(start, byte).max(start);
            doc.with_text_input(self.node, |mut driver| {
                driver.refresh_layout();
                driver.select_byte_range(start, end);
            });
            doc.clamp_text_input_scroll(self.node);
            doc.shell_provider.request_redraw();
            true
        })?;
        if !found {
            return Err(PyValueError::new_err(format!(
                "select_text() needs a text field with a layout, not {}",
                self.__repr__()
            )));
        }
        Ok(())
    }

    /// Take the keyboard focus away if this element has it.
    fn blur(&self) -> PyResult<()> {
        self.write(|doc| {
            if doc.get_focussed_node_id() == Some(self.node) {
                doc.clear_focus();
                doc.shell_provider.request_redraw();
            }
        })
    }

    /// Whether this element has the keyboard focus.
    #[getter]
    fn focused(&self) -> PyResult<bool> {
        self.read(|doc| doc.get_focussed_node_id() == Some(self.node))
    }

    // ---- tree ----

    #[getter]
    fn parent_element(&self) -> PyResult<Option<PyElement>> {
        let parent = self.read(|doc| doc.get_node(self.node).and_then(|n| n.parent))?;
        Ok(self.element_or_none(parent))
    }

    /// Child elements (text between them is not included).
    #[getter]
    fn children(&self) -> PyResult<Vec<PyElement>> {
        let ids = self.element_children(self.node)?;
        Ok(ids.into_iter().map(|id| self.sibling(id)).collect())
    }

    #[getter]
    fn first_element_child(&self) -> PyResult<Option<PyElement>> {
        let ids = self.element_children(self.node)?;
        Ok(ids.first().map(|&id| self.sibling(id)))
    }

    #[getter]
    fn last_element_child(&self) -> PyResult<Option<PyElement>> {
        let ids = self.element_children(self.node)?;
        Ok(ids.last().map(|&id| self.sibling(id)))
    }

    #[getter]
    fn next_element_sibling(&self) -> PyResult<Option<PyElement>> {
        self.sibling_element(1)
    }

    #[getter]
    fn previous_element_sibling(&self) -> PyResult<Option<PyElement>> {
        self.sibling_element(-1)
    }

    /// Whether `other` is this element or inside it.
    fn contains(&self, other: PyRef<'_, PyElement>) -> PyResult<bool> {
        self.same_document(&other)?;
        self.read(|doc| is_inside(doc, self.node, other.node))
    }

    /// Add `child` as the last child (moving it if it is already somewhere else).
    fn append_child<'py>(
        slf: &Bound<'py, Self>,
        child: &Bound<'py, PyElement>,
    ) -> PyResult<Bound<'py, PyElement>> {
        slf.borrow().insert_child(&child.borrow(), None)?;
        Ok(child.clone())
    }

    /// Add `new` before `reference` (at the end when `reference` is `None`).
    #[pyo3(signature = (new, reference=None))]
    fn insert_before<'py>(
        slf: &Bound<'py, Self>,
        new: &Bound<'py, PyElement>,
        reference: Option<&Bound<'py, PyElement>>,
    ) -> PyResult<Bound<'py, PyElement>> {
        let reference = reference.map(|r| r.borrow());
        slf.borrow().insert_child(&new.borrow(), reference.as_deref())?;
        Ok(new.clone())
    }

    /// Take `child` out of this element. It stays usable and can be added again.
    fn remove_child<'py>(
        slf: &Bound<'py, Self>,
        child: &Bound<'py, PyElement>,
    ) -> PyResult<Bound<'py, PyElement>> {
        let this = slf.borrow();
        let c = child.borrow();
        this.same_document(&c)?;
        let parent = this.read(|doc| doc.get_node(c.node).and_then(|n| n.parent))?;
        if parent != Some(this.node) {
            return Err(PyValueError::new_err("the element is not a child of this element"));
        }
        this.write(|doc| doc.mutate().remove_node(c.node))?;
        Ok(child.clone())
    }

    /// Take this element out of its parent. By default it stays usable and can be added
    /// again; `destroy=True` frees it (and everything inside it) for good.
    #[pyo3(signature = (destroy=false))]
    fn remove(&self, destroy: bool) -> PyResult<()> {
        let defer = destroy && self.shared.in_handler();
        self.write(|doc| {
            let mut m = doc.mutate();
            if defer {
                m.remove_node(self.node);
            } else if destroy {
                m.remove_and_drop_node(self.node);
            } else {
                m.remove_node(self.node);
            }
        })?;
        if defer {
            self.shared.defer_free(self.node);
        }
        Ok(())
    }

    /// Put `other` where this element is; this element is taken out of the tree.
    fn replace_with(&self, other: PyRef<'_, PyElement>) -> PyResult<()> {
        self.same_document(&other)?;
        if self.read(|doc| is_inside(doc, other.node, self.node))? {
            return Err(PyValueError::new_err("cannot replace an element with one that contains it"));
        }
        self.write(|doc| doc.mutate().replace_with_nodes(self.node, &[other.node]))
    }

    /// A copy of this element (with everything inside it unless `deep=False`), not yet in the tree.
    #[pyo3(signature = (deep=true))]
    fn clone_node(&self, deep: bool) -> PyResult<PyElement> {
        let copy = self.write(|doc| {
            let mut m = doc.mutate();
            let copy = m.deep_clone_node(self.node);
            if !deep {
                m.remove_and_drop_all_children(copy);
            }
            copy
        })?;
        Ok(self.sibling(copy))
    }

    /// Position and size on the page after layout, as `Rect(x, y, width, height)` in CSS pixels.
    fn get_bounding_client_rect<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        let rect = self.write(|doc| {
            doc.resolve_at_frame_time();
            doc.get_client_bounding_rect(self.node)
        })?;
        let (x, y, w, h) = rect.map_or((0.0, 0.0, 0.0, 0.0), |r| (r.x, r.y, r.width, r.height));
        py.import("htmldesk._dom")?.getattr("Rect")?.call1((x, y, w, h))
    }

    /// How far the element's content is scrolled down, in CSS pixels (0 at the top).
    #[getter]
    fn scroll_top(&self) -> PyResult<f64> {
        self.read(|doc| doc.get_node(self.node).map_or(0.0, |n| n.scroll_offset().y))
    }

    /// Scroll the element's content to this offset (clamped to what can be scrolled).
    #[setter]
    fn set_scroll_top(&self, value: f64) -> PyResult<()> {
        self.write(|doc| {
            doc.resolve_at_frame_time();
            let x = doc.get_node(self.node).map_or(0.0, |n| n.scroll_offset().x);
            doc.scroll_to(self.node, x, value.max(0.0), blitz_dom::ScrollBehavior::Instant);
            doc.shell_provider.request_redraw();
        })
    }

    /// Call the Python listeners for an event of this type on this element and its ancestors,
    /// as if it happened, with the given `Event` fields. Only listeners run: there is no
    /// default action (a checkbox is not toggled, a link not followed) and `e.is_trusted` is
    /// `False`. Returns `False` if a listener called `prevent_default()`.
    #[pyo3(signature = (event_type, **fields))]
    fn dispatch_event(
        &self,
        event_type: &Bound<'_, PyAny>,
        fields: Option<&Bound<'_, PyDict>>,
    ) -> PyResult<bool> {
        let py = event_type.py();
        let chain = self.read(|doc| doc.node_chain(self.node))?;
        let kinds = parse_event_types(py, event_type)?;
        let [(kind_id, _)] = kinds.as_slice() else {
            return Err(PyValueError::new_err("dispatch_event() takes one EventType"));
        };
        if *kind_id == APP_EVENT_KIND || *kind_id == CLOSE_REQUESTED_KIND {
            return Err(PyValueError::new_err(
                "only element events can be dispatched (not window or app events)",
            ));
        }
        let data = EventData::from_python(fields)?;
        self.shared.handler_running(true);
        let (prevented, _) = fire(py, &self.shared, &chain, self.node, *kind_id, data);
        self.shared.handler_running(false);
        Ok(!prevented)
    }

    fn __eq__(&self, other: &Bound<'_, PyAny>) -> bool {
        other
            .cast::<PyElement>()
            .is_ok_and(|o| {
                let o = o.borrow();
                Rc::ptr_eq(&o.shared, &self.shared) && o.node == self.node
            })
    }

    fn __hash__(&self) -> u64 {
        (Rc::as_ptr(&self.shared) as usize as u64).wrapping_mul(31).wrapping_add(self.node.as_u64())
    }

    fn __repr__(&self) -> String {
        let tag = self
            .tag_name()
            .unwrap_or_else(|_| "?".into())
            .to_lowercase();
        match self.id() {
            Ok(id) if !id.is_empty() => format!("<Element {tag}#{id}>"),
            _ => format!("<Element {tag}>"),
        }
    }
}

impl PyElement {
    fn sibling(&self, node: NodeId) -> PyElement {
        PyElement::new(self.shared.clone(), node)
    }

    /// An element handle for `node` if it is an element (not text, not the document itself).
    fn element_or_none(&self, node: Option<NodeId>) -> Option<PyElement> {
        let id = node?;
        let doc = self.shared.doc.borrow();
        doc.get_node(id)
            .is_some_and(|n| n.is_element())
            .then(|| self.sibling(id))
    }

    fn element_children(&self, parent: NodeId) -> PyResult<Vec<NodeId>> {
        self.read(|doc| {
            doc.get_node(parent)
                .map(|n| {
                    n.children
                        .iter()
                        .copied()
                        .filter(|&c| doc.get_node(c).is_some_and(|c| c.is_element()))
                        .collect()
                })
                .unwrap_or_default()
        })
    }

    fn sibling_element(&self, step: isize) -> PyResult<Option<PyElement>> {
        let parent = self.read(|doc| doc.get_node(self.node).and_then(|n| n.parent))?;
        let Some(parent) = parent else {
            return Ok(None);
        };
        let ids = self.element_children(parent)?;
        let Some(at) = ids.iter().position(|&id| id == self.node) else {
            return Ok(None);
        };
        Ok(at
            .checked_add_signed(step)
            .and_then(|i| ids.get(i))
            .map(|&id| self.sibling(id)))
    }

    fn same_document(&self, other: &PyElement) -> PyResult<()> {
        if Rc::ptr_eq(&self.shared, &other.shared) {
            Ok(())
        } else {
            Err(PyValueError::new_err(
                "the elements belong to different windows",
            ))
        }
    }

    /// Insert `child` into this element before `reference` (or last), moving it if needed.
    fn insert_child(&self, child: &PyElement, reference: Option<&PyElement>) -> PyResult<()> {
        self.same_document(child)?;
        if self.read(|doc| is_inside(doc, child.node, self.node))? {
            return Err(PyValueError::new_err(
                "cannot put an element inside itself or inside something it contains",
            ));
        }
        if let Some(reference) = reference {
            self.same_document(reference)?;
            let parent = self.read(|doc| doc.get_node(reference.node).and_then(|n| n.parent))?;
            if parent != Some(self.node) {
                return Err(PyValueError::new_err(
                    "the reference element is not a child of this element",
                ));
            }
            if reference.node == child.node {
                return Ok(());
            }
        }
        self.write(|doc| {
            let mut m = doc.mutate();
            if m.node_has_parent(child.node) {
                m.remove_node(child.node);
            }
            match reference {
                Some(r) => m.insert_nodes_before(r.node, &[child.node]),
                None => m.append_children(self.node, &[child.node]),
            }
        })
    }

    /// Replace all children with a single text node.
    fn set_text(&self, text: &str) -> PyResult<()> {
        self.release_children()?;
        self.write(|doc| {
            let mut m = doc.mutate();
            m.remove_and_drop_all_children(self.node);
            if !text.is_empty() {
                let t = m.create_text_node(text);
                m.append_children(self.node, &[t]);
            }
        })
    }
}

/// Whether the node is a frame container made from an `<iframe>` (see `htmldesk/_frames.py`).
fn is_frame(doc: &BaseDocument, node: NodeId) -> bool {
    doc.get_node(node)
        .and_then(|n| n.attr(LocalName::from("data-htmldesk-frame")))
        .is_some()
}

/// Whether `inner` is `outer` or somewhere below it.
fn is_inside(doc: &BaseDocument, outer: NodeId, inner: NodeId) -> bool {
    let mut current = Some(inner);
    while let Some(id) = current {
        if id == outer {
            return true;
        }
        current = doc.get_node(id).and_then(|n| n.parent);
    }
    false
}

// ---------------------------------------------------------------------------------------------
// View
// ---------------------------------------------------------------------------------------------

#[pyclass(unsendable, name = "View")]
pub struct PyView {
    shared: Rc<Shared>,
}

impl PyView {
    pub fn new(shared: Rc<Shared>) -> Self {
        Self { shared }
    }

    fn element(&self, node: NodeId) -> PyElement {
        PyElement::new(self.shared.clone(), node)
    }
}

#[pymethods]
impl PyView {
    /// The size of the drawing area in physical pixels, `(width, height)`; what is really drawn,
    /// which can be smaller than the size asked for (the desktop may cap a window to the screen).
    #[getter]
    fn viewport_size(&self) -> (u32, u32) {
        self.shared.doc.borrow().viewport().window_size
    }

    /// The height in CSS pixels the page needs when laid out `width` CSS pixels wide, measured
    /// from the real layout (the `<body>` box). The viewport is restored afterwards. Used by
    /// `Dialog` to size its window to the text and buttons.
    fn content_height(&self, width: f32) -> PyResult<f32> {
        let mut doc = self.shared.doc.borrow_mut();
        let saved = doc.viewport().clone();
        let scale = saved.hidpi_scale;
        let probe = blitz_traits::shell::Viewport::new(
            (width.max(1.0) * scale).round() as u32,
            (4000.0 * scale) as u32,
            scale,
            saved.color_scheme,
        );
        doc.set_viewport(probe);
        doc.resolve_at_frame_time();
        let height = doc
            .query_selector("body")
            .ok()
            .flatten()
            .and_then(|id| doc.get_node(id).map(|n| n.final_layout().size.height));
        doc.set_viewport(saved);
        doc.resolve_at_frame_time();
        height.ok_or_else(|| pyo3::exceptions::PyRuntimeError::new_err("the page has no <body>"))
    }

    /// The width in CSS pixels the `<body>` takes when the page is laid out at most
    /// `max_width` wide. Pair it with a body style that shrinks to its content (for example
    /// `width: max-content`). The viewport is restored afterwards. Used by `Dialog`.
    fn content_width(&self, max_width: f32) -> PyResult<f32> {
        let mut doc = self.shared.doc.borrow_mut();
        let saved = doc.viewport().clone();
        let scale = saved.hidpi_scale;
        let probe = blitz_traits::shell::Viewport::new(
            (max_width.max(1.0) * scale).round() as u32,
            (4000.0 * scale) as u32,
            scale,
            saved.color_scheme,
        );
        doc.set_viewport(probe);
        doc.resolve_at_frame_time();
        let width = doc
            .query_selector("body")
            .ok()
            .flatten()
            .and_then(|id| doc.get_node(id).map(|n| n.final_layout().size.width));
        doc.set_viewport(saved);
        doc.resolve_at_frame_time();
        width.ok_or_else(|| pyo3::exceptions::PyRuntimeError::new_err("the page has no <body>"))
    }

    /// A new, empty element that is not in the page yet: add it with `append_child()` or
    /// `insert_before()`. Attributes can be passed as keyword arguments only through
    /// `set_attribute()` afterwards (keeps one way to do it).
    fn create_element(&self, tag: &str) -> PyResult<PyElement> {
        let tag = tag.trim().to_ascii_lowercase();
        let valid = !tag.is_empty()
            && tag.chars().all(|c| c.is_ascii_alphanumeric() || c == '-')
            && tag.chars().next().is_some_and(|c| c.is_ascii_alphabetic());
        if !valid {
            return Err(PyValueError::new_err(format!("invalid tag name {tag:?}")));
        }
        let name = QualName::new(None, ns!(html), LocalName::from(tag.as_str()));
        let node = self.shared.doc.borrow_mut().mutate().create_element(name, vec![]);
        Ok(self.element(node))
    }

    /// The element that has the keyboard focus, or `None`.
    #[getter]
    fn active_element(&self) -> Option<PyElement> {
        let doc = self.shared.doc.borrow();
        // With nothing focused Blitz reports the page itself; there that means "no element".
        doc.get_focussed_node_id()
            .filter(|&id| {
                doc.get_node(id).is_some_and(|n| {
                    n.element_data().is_some_and(|e| {
                        e.name.local != local_name!("html") && e.name.local != local_name!("body")
                    })
                })
            })
            .map(|id| self.element(id))
    }

    /// See `Element._doc_id`.
    fn _doc_id(&self) -> usize {
        Rc::as_ptr(&self.shared) as usize
    }

    /// `view["save"]`: element by id, like a dict. Raises `KeyError` if there is none.
    fn __getitem__(&self, id: &str) -> PyResult<PyElement> {
        let node = self.shared.doc.borrow().get_element_by_id(id);
        node.map(|n| self.element(n))
            .ok_or_else(|| PyKeyError::new_err(id.to_string()))
    }

    fn __contains__(&self, id: &str) -> bool {
        self.shared.doc.borrow().get_element_by_id(id).is_some()
    }

    /// Like `view[id]`, but returns `None` when there is no such element.
    fn get(&self, id: &str) -> Option<PyElement> {
        let node = self.shared.doc.borrow().get_element_by_id(id);
        node.map(|n| self.element(n))
    }

    fn query_selector(&self, selector: &str) -> PyResult<Option<PyElement>> {
        let found = self
            .shared
            .doc
            .borrow()
            .query_selector(selector)
            .map_err(|e| PyValueError::new_err(format!("invalid selector {selector:?}: {e:?}")))?;
        Ok(found.map(|n| self.element(n)))
    }

    fn query_selector_all(&self, selector: &str) -> PyResult<Vec<PyElement>> {
        let found = self
            .shared
            .doc
            .borrow()
            .query_selector_all(selector)
            .map_err(|e| PyValueError::new_err(format!("invalid selector {selector:?}: {e:?}")))?;
        Ok(found.into_iter().map(|n| self.element(n)).collect())
    }

    /// Listen on the whole view (events bubble up to the root element).
    #[pyo3(signature = (types, callback, once=false))]
    fn add_event_listener(
        &self,
        types: &Bound<'_, PyAny>,
        callback: &Bound<'_, PyAny>,
        once: bool,
    ) -> PyResult<()> {
        let root = self.shared.doc.borrow().root_element().id;
        add_listeners(&self.shared, root, types, callback, once)
    }

    fn remove_event_listener(
        &self,
        types: &Bound<'_, PyAny>,
        callback: &Bound<'_, PyAny>,
    ) -> PyResult<()> {
        let root = self.shared.doc.borrow().root_element().id;
        remove_listeners(&self.shared, root, types, callback)
    }
}

// ---------------------------------------------------------------------------------------------
// Event listeners
// ---------------------------------------------------------------------------------------------

/// Turn an `EventType` member, or an iterable of them, into event kind numbers.
fn parse_event_types(py: Python<'_>, types: &Bound<'_, PyAny>) -> PyResult<Vec<(u8, Py<PyAny>)>> {
    let enum_cls = py.import(PACKAGE)?.getattr("EventType")?;

    fn push(
        enum_cls: &Bound<'_, PyAny>,
        member: &Bound<'_, PyAny>,
        out: &mut Vec<(u8, Py<PyAny>)>,
    ) -> PyResult<()> {
        if !member.is_instance(enum_cls)? {
            return Err(PyTypeError::new_err(format!(
                "event types must be EventType members, got {}",
                member.repr()?
            )));
        }
        let name: String = member.getattr("value")?.extract()?;
        let kind_id = if name == "close-requested" {
            CLOSE_REQUESTED_KIND
        } else if name == "invalid" {
            INVALID_KIND
        } else if name == "theme-changed" || name == "setting-changed" || name == "navigated" || name == "markdown-changed" || name == "link-clicked" {
            // App-wide events: windows keep these listeners in Python; on an element they are
            // accepted but never fire.
            APP_EVENT_KIND
        } else {
            DomEventKind::from_str(&name)
                .map_err(|_| {
                    PyValueError::new_err(format!(
                        "event type {name:?} is not supported by this engine"
                    ))
                })?
                .discriminant()
        };
        // The same type listed twice is ignored.
        if !out.iter().any(|(k, _)| *k == kind_id) {
            out.push((kind_id, member.clone().unbind()));
        }
        Ok(())
    }

    let mut out = Vec::new();
    if types.is_instance(&enum_cls)? {
        push(&enum_cls, types, &mut out)?;
    } else {
        if types.is_instance_of::<PyString>() {
            return Err(PyTypeError::new_err(
                "event types must be EventType members, not strings (e.g. EventType.CLICK)",
            ));
        }
        for item in types.try_iter()? {
            push(&enum_cls, &item?, &mut out)?;
        }
    }
    Ok(out)
}

fn add_listeners(
    shared: &Rc<Shared>,
    node: NodeId,
    types: &Bound<'_, PyAny>,
    callback: &Bound<'_, PyAny>,
    once: bool,
) -> PyResult<()> {
    let py = types.py();
    if !callback.is_callable() {
        return Err(PyTypeError::new_err("the event handler must be callable"));
    }
    for (kind, member) in parse_event_types(py, types)? {
        if kind == DomEventKind::Resize.discriminant() {
            shared.resize.borrow_mut().watch(&mut shared.doc.borrow_mut(), node);
        }
        let key = (node, kind);
        let mut map = shared.listeners.borrow_mut();
        let list = map.entry(key).or_default();
        // Registering the same handler twice for the same type does nothing (as in JS).
        if list.iter().any(|l| l.callback.bind(py).is(callback)) {
            continue;
        }
        list.push(Listener {
            id: shared.next_listener_id(),
            callback: callback.clone().unbind(),
            event_type: member,
            once,
        });
    }
    Ok(())
}

fn remove_listeners(
    shared: &Rc<Shared>,
    node: NodeId,
    types: &Bound<'_, PyAny>,
    callback: &Bound<'_, PyAny>,
) -> PyResult<()> {
    let py = types.py();
    for (kind, _) in parse_event_types(py, types)? {
        let key = (node, kind);
        let mut map = shared.listeners.borrow_mut();
        if let Some(list) = map.get_mut(&key) {
            list.retain(|l| !l.callback.bind(py).is(callback));
            if list.is_empty() {
                map.remove(&key);
                if kind == DomEventKind::Resize.discriminant() {
                    shared.resize.borrow_mut().unwatch(&mut shared.doc.borrow_mut(), node);
                }
            }
        }
    }
    Ok(())
}

// ---------------------------------------------------------------------------------------------
// Event object + dispatch
// ---------------------------------------------------------------------------------------------

#[derive(Default)]
struct EventFlags {
    default_prevented: Cell<bool>,
    propagation_stopped: Cell<bool>,
    immediate_stopped: Cell<bool>,
}

#[pyclass(unsendable, name = "Event")]
pub struct PyEvent {
    #[pyo3(get, name = "type")]
    event_type: Py<PyAny>,
    #[pyo3(get)]
    target: Py<PyElement>,
    #[pyo3(get)]
    current_target: Py<PyElement>,
    #[pyo3(get)]
    client_x: Option<f32>,
    #[pyo3(get)]
    client_y: Option<f32>,
    #[pyo3(get)]
    button: Option<u8>,
    /// `WHEEL` events: how far the wheel turned, in pixels. Positive is down / right.
    #[pyo3(get)]
    delta_x: Option<f64>,
    #[pyo3(get)]
    delta_y: Option<f64>,
    /// `RESIZE` events: the new size in CSS pixels.
    #[pyo3(get)]
    width: Option<f64>,
    #[pyo3(get)]
    height: Option<f64>,
    /// `INVALID` events: "required", "number", "min" or "max".
    #[pyo3(get)]
    reason: Option<String>,
    #[pyo3(get)]
    key: Option<String>,
    #[pyo3(get)]
    code: Option<String>,
    #[pyo3(get)]
    value: Option<String>,
    #[pyo3(get)]
    ctrl_key: bool,
    #[pyo3(get)]
    shift_key: bool,
    #[pyo3(get)]
    alt_key: bool,
    #[pyo3(get)]
    meta_key: bool,
    /// Key events: the key is being held down and repeating.
    #[pyo3(get)]
    repeat: bool,
    form_data: Option<Py<PyDict>>,
    files: Vec<std::path::PathBuf>,
    /// Drag events: the dragged or dropped text (`text/plain`), if any.
    #[pyo3(get)]
    text: Option<String>,
    /// Drag events: what the drag carries (`"text/plain"`, ..., `"Files"`).
    #[pyo3(get)]
    data_types: Vec<String>,
    /// `False` for events made by `Element.dispatch_event()`.
    #[pyo3(get)]
    is_trusted: bool,
    flags: Rc<EventFlags>,
}

#[pymethods]
impl PyEvent {
    fn prevent_default(&self) {
        self.flags.default_prevented.set(true);
    }

    fn stop_propagation(&self) {
        self.flags.propagation_stopped.set(true);
    }

    fn stop_immediate_propagation(&self) {
        self.flags.propagation_stopped.set(true);
        self.flags.immediate_stopped.set(true);
    }

    #[getter]
    fn default_prevented(&self) -> bool {
        self.flags.default_prevented.get()
    }

    /// Drag events: the dragged files as `pathlib.Path` objects (known from the drop on).
    #[getter]
    fn files<'py>(&self, py: Python<'py>) -> PyResult<Vec<Bound<'py, PyAny>>> {
        let path_cls = py.import("pathlib")?.getattr("Path")?;
        self.files.iter().map(|p| path_cls.call1((p,))).collect()
    }

    /// `SUBMIT` events: the form's fields as a dict (`name` → value).
    #[getter]
    fn form_data(&self, py: Python<'_>) -> Option<Py<PyDict>> {
        self.form_data.as_ref().map(|d| d.clone_ref(py))
    }
}

/// What an event tells Python, filled from Blitz's event data.
#[derive(Default)]
struct EventData {
    client_x: Option<f32>,
    client_y: Option<f32>,
    button: Option<u8>,
    delta_x: Option<f64>,
    delta_y: Option<f64>,
    width: Option<f64>,
    height: Option<f64>,
    reason: Option<String>,
    key: Option<String>,
    code: Option<String>,
    value: Option<String>,
    ctrl_key: bool,
    shift_key: bool,
    alt_key: bool,
    meta_key: bool,
    repeat: bool,
    form_data: Option<Py<PyDict>>,
    files: Vec<std::path::PathBuf>,
    text: Option<String>,
    data_types: Vec<String>,
    /// Made by Python (`dispatch_event`), not by user input.
    synthetic: bool,
}

impl EventData {
    fn from_python(fields: Option<&Bound<'_, PyDict>>) -> PyResult<Self> {
        let mut data = EventData {
            synthetic: true,
            ..Default::default()
        };
        let Some(fields) = fields else { return Ok(data) };
        for (name, value) in fields {
            let name: String = name.extract()?;
            match name.as_str() {
                "client_x" => data.client_x = value.extract()?,
                "client_y" => data.client_y = value.extract()?,
                "button" => data.button = value.extract()?,
                "delta_x" => data.delta_x = value.extract()?,
                "delta_y" => data.delta_y = value.extract()?,
                "width" => data.width = value.extract()?,
                "height" => data.height = value.extract()?,
                "reason" => data.reason = value.extract()?,
                "key" => data.key = value.extract()?,
                "code" => data.code = value.extract()?,
                "value" => data.value = value.extract()?,
                "ctrl_key" => data.ctrl_key = value.extract()?,
                "shift_key" => data.shift_key = value.extract()?,
                "alt_key" => data.alt_key = value.extract()?,
                "meta_key" => data.meta_key = value.extract()?,
                "repeat" => data.repeat = value.extract()?,
                "form_data" => {
                    data.form_data = value
                        .extract::<Option<Bound<'_, PyDict>>>()?
                        .map(Bound::unbind);
                }
                "files" => data.files = value.extract()?,
                "text" => data.text = value.extract()?,
                "data_types" => data.data_types = value.extract()?,
                other => {
                    return Err(PyTypeError::new_err(format!(
                        "Event has no field {other:?} that can be set"
                    )));
                }
            }
        }
        Ok(data)
    }

    fn set_modifiers(&mut self, mods: Modifiers) {
        self.ctrl_key = mods.contains(Modifiers::CONTROL);
        self.shift_key = mods.contains(Modifiers::SHIFT);
        self.alt_key = mods.contains(Modifiers::ALT);
        self.meta_key = mods.contains(Modifiers::META);
    }
}

fn is_coroutine(result: &Bound<'_, PyAny>) -> bool {
    result.hasattr("send").unwrap_or(false)
        && result.hasattr("throw").unwrap_or(false)
        && result.hasattr("close").unwrap_or(false)
}

/// Call the Python listeners registered for `kind_id`, bubbling from the target up `chain`.
/// Returns whether a handler called `prevent_default()` and whether propagation was stopped.
fn fire(
    py: Python<'_>,
    shared: &Rc<Shared>,
    chain: &[NodeId],
    target_node: NodeId,
    kind_id: u8,
    data: EventData,
) -> (bool, bool) {
    let flags = Rc::new(EventFlags::default());
    let Ok(target) = Py::new(py, PyElement::new(shared.clone(), target_node)) else {
        return (false, false);
    };

    for &node in chain {
        // Copy the listeners first: a handler may add or remove listeners while we iterate.
        let snapshot: Vec<(u64, Py<PyAny>, Py<PyAny>, bool)> = {
            let map = shared.listeners.borrow();
            match map.get(&(node, kind_id)) {
                Some(list) => list
                    .iter()
                    .map(|l| {
                        (
                            l.id,
                            l.callback.clone_ref(py),
                            l.event_type.clone_ref(py),
                            l.once,
                        )
                    })
                    .collect(),
                None => continue,
            }
        };
        let Ok(current) = Py::new(py, PyElement::new(shared.clone(), node)) else {
            continue;
        };

        for (id, callback, event_type, once) in snapshot {
            if once && let Some(list) = shared.listeners.borrow_mut().get_mut(&(node, kind_id)) {
                list.retain(|l| l.id != id);
            }
            let Ok(py_event) = Py::new(
                py,
                PyEvent {
                    event_type,
                    target: target.clone_ref(py),
                    current_target: current.clone_ref(py),
                    client_x: data.client_x,
                    client_y: data.client_y,
                    button: data.button,
                    delta_x: data.delta_x,
                    delta_y: data.delta_y,
                    width: data.width,
                    height: data.height,
                    reason: data.reason.clone(),
                    key: data.key.clone(),
                    code: data.code.clone(),
                    value: data.value.clone(),
                    ctrl_key: data.ctrl_key,
                    shift_key: data.shift_key,
                    alt_key: data.alt_key,
                    meta_key: data.meta_key,
                    repeat: data.repeat,
                    form_data: data.form_data.as_ref().map(|d| d.clone_ref(py)),
                    files: data.files.clone(),
                    text: data.text.clone(),
                    data_types: data.data_types.clone(),
                    is_trusted: !data.synthetic,
                    flags: flags.clone(),
                },
            ) else {
                continue;
            };
            match callback.bind(py).call1((py_event,)) {
                // Uncaught errors in a handler are printed; the app keeps running.
                Err(err) => err.print(py),
                // `async def` handlers become asyncio tasks, run by the window loop.
                Ok(result) if is_coroutine(&result) => {
                    if let Err(err) = aio::spawn(py, &result) {
                        err.print(py);
                    }
                }
                Ok(_) => {}
            }
            if flags.immediate_stopped.get() {
                break;
            }
        }
        if flags.propagation_stopped.get() {
            break;
        }
    }

    // A handler may have resolved a future or scheduled a callback.
    aio::note_handler_ran();
    (
        flags.default_prevented.get(),
        flags.propagation_stopped.get(),
    )
}

/// Entry point from the Blitz event handler: translate one DOM event for Python.
pub fn dispatch(
    py: Python<'_>,
    shared: &Rc<Shared>,
    chain: &[NodeId],
    event: &DomEvent,
    state: &mut EventState,
    kind_id: u8,
) {
    let mut data = EventData::default();
    match &event.data {
        DomEventData::Click(p)
        | DomEventData::DoubleClick(p)
        | DomEventData::ContextMenu(p)
        | DomEventData::MouseDown(p)
        | DomEventData::MouseUp(p)
        | DomEventData::MouseMove(p)
        | DomEventData::MouseEnter(p)
        | DomEventData::MouseLeave(p) => {
            data.client_x = Some(p.coords.client_x);
            data.client_y = Some(p.coords.client_y);
            data.button = Some(p.button as u8);
            data.set_modifiers(p.mods);
        }
        DomEventData::Wheel(w) => {
            // Like a browser's `deltaX`/`deltaY`: pixels, positive = down / right. Blitz (winit)
            // counts positive as up / left, and a line is 20 pixels (as when it scrolls itself).
            let (x, y) = w.delta.to_pixels(20.0);
            data.delta_x = Some(0.0 - x);
            data.delta_y = Some(0.0 - y);
            data.client_x = Some(w.coords.client_x);
            data.client_y = Some(w.coords.client_y);
            data.set_modifiers(w.mods);
        }
        DomEventData::KeyDown(k) | DomEventData::KeyUp(k) => {
            data.key = Some(k.key.to_string());
            data.code = Some(format!("{:?}", k.code));
            data.repeat = k.is_auto_repeating;
            data.set_modifiers(k.modifiers);
        }
        DomEventData::DragEnter(d)
        | DomEventData::DragOver(d)
        | DomEventData::DragLeave(d)
        | DomEventData::Drop(d) => {
            data.client_x = Some(d.client_x());
            data.client_y = Some(d.client_y());
            data.set_modifiers(d.mods);
            let transfer = d.data_transfer.borrow();
            data.files = transfer.files().map(|p| p.to_path_buf()).collect();
            data.text = transfer.get_data("text/plain");
            data.data_types = transfer.types();
        }
        DomEventData::Resize(r) => {
            data.width = Some(r.border_box_width.into());
            data.height = Some(r.border_box_height.into());
        }
        DomEventData::WindowResize(r) => {
            data.width = Some(r.width.into());
            data.height = Some(r.height.into());
        }
        DomEventData::Input(i) | DomEventData::Change(i) => data.value = Some(i.value.clone()),
        DomEventData::Submit(s) => match build_form_data(py, shared, event.target, s.submitter) {
            Ok(dict) => data.form_data = Some(dict.unbind()),
            Err(err) => err.print(py),
        },
        _ => {}
    }

    let is_submit = matches!(event.data, DomEventData::Submit(_));
    let (prevented, stopped) = fire(py, shared, chain, event.target, kind_id, data);

    // Submitting a form never navigates; it only fires the event.
    if prevented || is_submit {
        state.prevent_default();
    }
    if stopped {
        state.stop_propagation();
    }
}

/// A form was not submitted because of this field. Like `FOCUS`, the event does not bubble.
pub fn dispatch_invalid(py: Python<'_>, shared: &Rc<Shared>, failure: Failure) {
    let data = EventData {
        reason: Some(failure.reason.to_string()),
        value: Some(failure.value),
        ..EventData::default()
    };
    fire(py, shared, &[failure.node], failure.node, INVALID_KIND, data);
}

/// The window is being closed by the user. Returns whether a listener kept it open with
/// `e.prevent_default()`.
pub fn dispatch_close_requested(py: Python<'_>, shared: &Rc<Shared>) -> bool {
    let root = shared.doc.borrow().root_element().id;
    let (prevented, _) = fire(
        py,
        shared,
        &[root],
        root,
        CLOSE_REQUESTED_KIND,
        EventData::default(),
    );
    prevented
}

// ---------------------------------------------------------------------------------------------
// Forms
// ---------------------------------------------------------------------------------------------

#[derive(Clone, Copy, PartialEq, Eq)]
enum FieldKind {
    /// A checkbox without a `value` attribute: `True` / `False`.
    Bool,
    /// `type=number` / `type=range`: a float.
    Number,
    /// A `<select multiple>`: a list, however many options are chosen.
    List,
}

fn scan_fields(
    doc: &BaseDocument,
    id: NodeId,
    kinds: &mut HashMap<String, FieldKind>,
    bools: &mut Vec<String>,
) {
    let Some(node) = doc.get_node(id) else {
        return;
    };
    if let Some(element) = node.element_data()
        && doc.is_multiple_select(id)
        && let Some(name) = element
            .attr(local_name!("name"))
            .filter(|name| !name.is_empty())
    {
        kinds.insert(name.to_string(), FieldKind::List);
    }
    if let Some(element) = node.element_data()
        && element.name.local == local_name!("input")
        && let Some(name) = element
            .attr(local_name!("name"))
            .filter(|name| !name.is_empty())
    {
        let kind = element
            .attr(local_name!("type"))
            .unwrap_or("text")
            .to_ascii_lowercase();
        match kind.as_str() {
            "checkbox" if element.attr(local_name!("value")).is_none() => {
                kinds.insert(name.to_string(), FieldKind::Bool);
                bools.push(name.to_string());
            }
            "number" | "range" => {
                kinds.insert(name.to_string(), FieldKind::Number);
            }
            _ => {}
        }
    }
    for &child in &node.children {
        scan_fields(doc, child, kinds, bools);
    }
}

/// The form's fields as a dict: text → `str`, checkbox → `bool`, number / range → `float`,
/// fields that appear several times (or a multi-select) → `list`, files → `pathlib.Path`.
fn build_form_data<'py>(
    py: Python<'py>,
    shared: &Rc<Shared>,
    form: NodeId,
    submitter: Option<NodeId>,
) -> PyResult<Bound<'py, PyDict>> {
    let doc = shared.doc.borrow();
    let entries = doc.construct_form_entry_list(form, submitter);

    let mut kinds = HashMap::new();
    let mut bool_fields = Vec::new();
    scan_fields(&doc, form, &mut kinds, &mut bool_fields);

    let mut order: Vec<String> = Vec::new();
    let mut groups: HashMap<String, Vec<Bound<'py, PyAny>>> = HashMap::new();
    for entry in &entries.0 {
        let value: Bound<'py, PyAny> = match &entry.value {
            EntryValue::String(text) => match kinds.get(&entry.name) {
                Some(FieldKind::Number) => match text.trim().parse::<f64>() {
                    Ok(number) => number.into_pyobject(py)?.into_any(),
                    Err(_) => text.as_str().into_pyobject(py)?.into_any(),
                },
                _ => text.as_str().into_pyobject(py)?.into_any(),
            },
            EntryValue::File(path) => py.import("pathlib")?.getattr("Path")?.call1((path,))?,
            EntryValue::EmptyFile => py.None().into_bound(py),
        };
        if !groups.contains_key(&entry.name) {
            order.push(entry.name.clone());
        }
        groups.entry(entry.name.clone()).or_default().push(value);
    }

    let dict = PyDict::new(py);
    for name in &order {
        let values = &groups[name];
        if kinds.get(name) == Some(&FieldKind::Bool) {
            dict.set_item(name, true)?;
        } else if values.len() == 1 && kinds.get(name) != Some(&FieldKind::List) {
            dict.set_item(name, &values[0])?;
        } else {
            dict.set_item(name, PyList::new(py, values)?)?;
        }
    }
    // A list with nothing chosen has no entry; it shows up as `[]`
    for (name, kind) in &kinds {
        if *kind == FieldKind::List && !dict.contains(name)? {
            dict.set_item(name, PyList::empty(py))?;
        }
    }
    // Unchecked checkboxes are not part of a submission; they show up as `False`.
    for name in &bool_fields {
        if !dict.contains(name)? {
            dict.set_item(name, false)?;
        }
    }
    Ok(dict)
}
