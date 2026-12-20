//! Templates: minijinja (Jinja2-compatible) with strict undefined variables and auto-escaping always on.
//!
//! * Strict: a missing variable is an error (`TemplateError` naming the template and line),
//!   not an empty string.
//! * HTML auto-escaping is always on; `{{ value | safe }}` inserts raw HTML on purpose.
//! * Templates are read from the views folder only (`extends`, `include` and `import` too).
//! * Python data is turned into template values: dict, list, tuple, set, str, numbers, bool and
//!   None directly; other objects are looked up by attribute (or item) and print with `str()`.

use std::fmt;
use std::path::{Path, PathBuf};
use std::sync::Arc;

use minijinja::value::{Enumerator, Object, Value};
use minijinja::{AutoEscape, Environment, Error, ErrorKind, UndefinedBehavior};
use pyo3::create_exception;
use pyo3::exceptions::{PyException, PyFileNotFoundError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyFloat, PyInt, PyList, PySet, PyString, PyTuple};

use crate::loader::read_inside;

create_exception!(
    _native,
    TemplateError,
    PyException,
    "A template could not be rendered (syntax error, missing variable, ...)."
);

/// Marks the loader error for a template name that points outside the views folder.
const OUTSIDE: &str = "outside the views folder";

/// An arbitrary Python object seen from a template: attributes and items by name, `str()` to print.
struct PyObj(Py<PyAny>);

impl fmt::Debug for PyObj {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "<python object>")
    }
}

impl Object for PyObj {
    fn get_value(self: &Arc<Self>, key: &Value) -> Option<Value> {
        let name = key.as_str()?;
        if name.starts_with('_') {
            return None; // no private or dunder access from templates
        }
        Python::attach(|py| {
            let obj = self.0.bind(py);
            let found = obj.getattr(name).or_else(|_| obj.get_item(name)).ok()?;
            to_value(&found).ok()
        })
    }

    fn enumerate(self: &Arc<Self>) -> Enumerator {
        Enumerator::NonEnumerable
    }

    fn render(self: &Arc<Self>, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let text = Python::attach(|py| {
            self.0
                .bind(py)
                .str()
                .map(|s| s.to_string_lossy().into_owned())
                .unwrap_or_default()
        });
        f.write_str(&text)
    }
}

/// Python value -> template value.
fn to_value(obj: &Bound<'_, PyAny>) -> PyResult<Value> {
    if obj.is_none() {
        return Ok(Value::from(()));
    }
    if let Ok(b) = obj.cast::<PyBool>() {
        return Ok(Value::from(b.is_true()));
    }
    if obj.is_instance_of::<PyInt>() {
        if let Ok(i) = obj.extract::<i64>() {
            return Ok(Value::from(i));
        }
        if let Ok(i) = obj.extract::<u64>() {
            return Ok(Value::from(i));
        }
        return Ok(Value::from(obj.str()?.to_string_lossy().into_owned()));
    }
    if obj.is_instance_of::<PyFloat>() {
        return Ok(Value::from(obj.extract::<f64>()?));
    }
    // Text that is already safe HTML (markupsafe's `__html__` protocol): do not escape it again.
    if let Ok(html) = obj.call_method0("__html__") {
        return Ok(Value::from_safe_string(
            html.str()?.to_string_lossy().into_owned(),
        ));
    }
    if obj.is_instance_of::<PyString>() {
        return Ok(Value::from(obj.extract::<String>()?));
    }
    if let Ok(dict) = obj.cast::<PyDict>() {
        let mut map = std::collections::BTreeMap::new();
        for (key, value) in dict.iter() {
            map.insert(to_value(&key)?, to_value(&value)?);
        }
        return Ok(Value::from_iter(map));
    }
    if obj.is_instance_of::<PyList>()
        || obj.is_instance_of::<PyTuple>()
        || obj.is_instance_of::<PySet>()
    {
        let mut items = Vec::new();
        for item in obj.try_iter()? {
            items.push(to_value(&item?)?);
        }
        return Ok(Value::from(items));
    }
    Ok(Value::from_object(PyObj(obj.clone().unbind())))
}

fn context(data: Option<&Bound<'_, PyDict>>) -> PyResult<Value> {
    match data {
        Some(dict) => to_value(dict.as_any()),
        None => Ok(Value::from_iter(
            std::collections::BTreeMap::<String, Value>::new(),
        )),
    }
}

fn map_error(err: Error) -> PyErr {
    match err.kind() {
        ErrorKind::TemplateNotFound => PyFileNotFoundError::new_err(format!("template: {err}")),
        ErrorKind::InvalidOperation
            if err.detail().is_some_and(|detail| detail.contains(OUTSIDE)) =>
        {
            PyValueError::new_err(err.detail().unwrap_or(OUTSIDE).to_string())
        }
        _ => {
            // `{:#}` shows the template, the line, the code around it and the variables in reach.
            let mut message = format!("{err:#}");
            let mut source = std::error::Error::source(&err);
            while let Some(cause) = source {
                message.push_str(&format!("\n  caused by: {cause}"));
                source = cause.source();
            }
            TemplateError::new_err(message)
        }
    }
}

/// The template environment of one window (its views folder).
#[pyclass(unsendable, name = "_Templates")]
pub struct PyTemplates {
    env: Environment<'static>,
}

#[pymethods]
impl PyTemplates {
    #[new]
    #[pyo3(signature = (views_dir=None))]
    fn new(views_dir: Option<PathBuf>) -> PyResult<Self> {
        let root: Option<PathBuf> =
            match views_dir {
                Some(dir) => Some(dir.canonicalize().map_err(|e| {
                    PyFileNotFoundError::new_err(format!("views folder {dir:?}: {e}"))
                })?),
                None => None,
            };
        let mut env = Environment::new();
        env.set_undefined_behavior(UndefinedBehavior::Strict);
        env.set_auto_escape_callback(|_| AutoEscape::Html);
        env.set_loader(move |name| load(root.as_deref(), name));
        Ok(Self { env })
    }

    /// Render the template file `name` (from the views folder) with `data`.
    #[pyo3(signature = (name, data=None))]
    fn render(&mut self, name: &str, data: Option<&Bound<'_, PyDict>>) -> PyResult<String> {
        let ctx = context(data)?;
        self.env.clear_templates(); // templates are read from disk on every render, so edits show up
        let template = self.env.get_template(name).map_err(map_error)?;
        template.render(ctx).map_err(map_error)
    }

    /// Render template text (`extends`, `include` and `import` still read from the views folder).
    #[pyo3(signature = (source, data=None))]
    fn render_string(&mut self, source: &str, data: Option<&Bound<'_, PyDict>>) -> PyResult<String> {
        let ctx = context(data)?;
        self.env.clear_templates();
        self.env.render_str(source, ctx).map_err(map_error)
    }
}

/// Template loader: reads `name` from inside the views folder.
fn load(root: Option<&Path>, name: &str) -> Result<Option<String>, Error> {
    let Some(root) = root else { return Ok(None) };
    let path = root.join(name);
    let Ok(real) = path.canonicalize() else {
        return Ok(None); // not found
    };
    if !real.starts_with(root) {
        return Err(Error::new(
            ErrorKind::InvalidOperation,
            format!("template {name:?} is {OUTSIDE}"),
        ));
    }
    match read_inside(root, &real) {
        Ok(bytes) => String::from_utf8(bytes).map(Some).map_err(|_| {
            Error::new(
                ErrorKind::InvalidOperation,
                format!("template {name:?} is not valid UTF-8"),
            )
        }),
        Err(e) => Err(Error::new(ErrorKind::InvalidOperation, e)),
    }
}
