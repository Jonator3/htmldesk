//! The animation engine (Phase 6): tweens, sequences and parallel groups that run in the window loop.
//!
//! Python describes an animation as a tree of tuples (see `htmldesk/animation.py`, `_compile`) and hands it to
//! `_anim_play`. From then on the window loop steps the engine about 60 times a second, **without the GIL**: it
//! works out every animated value and writes the elements' inline `style` itself. Python is only called back
//! when something needs it (a finished animation, a `call()` node, an error): those are queued as events and
//! delivered by `htmldesk.animation._poll`.
//!
//! A node is a function of time (delay, repeat, alternate, easing), so it can be evaluated at any moment; the
//! tests drive the engine with a fake clock (`_anim_set_clock`) and `_anim_step`.

use std::cell::{Cell, RefCell};
use std::collections::HashMap;
use std::rc::Rc;
use std::sync::OnceLock;
use std::time::{Duration, Instant};

use blitz_dom::{LocalName, NodeId, QualName, local_name, ns};
use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyList, PyTuple};

use crate::pyapi::PyElement;
use crate::shared::Shared;

/// Seconds between two steps of the engine while something animates.
const FRAME: f64 = 1.0 / 60.0;

// ---------------------------------------------------------------------------------------------
// Values
// ---------------------------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq)]
enum Val {
    Num(f64, String),
    Color([f64; 4]),
}

/// A number as short CSS text: 8, 0.5, -2.25 (never 8.0 or 1e-05).
fn num(x: f64) -> String {
    let text = format!("{x:.6}");
    let text = text.trim_end_matches('0').trim_end_matches('.');
    if text.is_empty() || text == "-0" { "0".to_string() } else { text.to_string() }
}

fn color_text(c: &[f64; 4]) -> String {
    let ch = |v: f64| v.round_ties_even().clamp(0.0, 255.0) as i64;
    let a = c[3].clamp(0.0, 1.0);
    if a >= 0.9995 {
        format!("rgb({}, {}, {})", ch(c[0]), ch(c[1]), ch(c[2]))
    } else {
        let rounded = (a * 10000.0).round_ties_even() / 10000.0;
        format!("rgba({}, {}, {}, {})", ch(c[0]), ch(c[1]), ch(c[2]), num(rounded))
    }
}

impl Val {
    fn text(&self) -> String {
        match self {
            Val::Num(n, unit) => format!("{}{}", num(*n), unit),
            Val::Color(c) => color_text(c),
        }
    }
}

/// Make both ends use the same unit (a bare `0` takes the other's unit).
fn match_units(a: &mut Val, b: &mut Val, prop: &str) -> Result<(), String> {
    match (a, b) {
        (Val::Num(an, au), Val::Num(bn, bu)) if au != bu => {
            if *an == 0.0 && au.is_empty() {
                *au = bu.clone();
            } else if *bn == 0.0 && bu.is_empty() {
                *bu = au.clone();
            } else {
                let name = |u: &str| if u.is_empty() { "a plain number".to_string() } else { u.to_string() };
                return Err(format!("animate {prop}: cannot blend {} with {}", name(au), name(bu)));
            }
            Ok(())
        }
        (Val::Num(..), Val::Color(_)) | (Val::Color(_), Val::Num(..)) => {
            Err(format!("animate {prop}: cannot blend a number with a colour"))
        }
        _ => Ok(()),
    }
}

fn blend(a: &Val, b: &Val, k: f64) -> Val {
    match (a, b) {
        (Val::Num(x, unit), Val::Num(y, _)) => Val::Num(x + (y - x) * k, unit.clone()),
        (Val::Color(x), Val::Color(y)) => {
            let mut out = [0.0; 4];
            for i in 0..4 {
                out[i] = x[i] + (y[i] - x[i]) * k;
            }
            Val::Color(out)
        }
        _ => b.clone(),
    }
}

/// A number with a unit, or a colour, read from CSS text. `None` when it is neither.
fn parse_val(text: &str) -> Option<Val> {
    let text = text.trim();
    if let Some((n, unit)) = split_number(text) {
        return Some(Val::Num(n, unit));
    }
    parse_color(text).map(Val::Color)
}

fn split_number(text: &str) -> Option<(f64, String)> {
    let bytes = text.as_bytes();
    let mut i = 0;
    if i < bytes.len() && (bytes[i] == b'+' || bytes[i] == b'-') {
        i += 1;
    }
    let digits_start = i;
    while i < bytes.len() && bytes[i].is_ascii_digit() {
        i += 1;
    }
    if i < bytes.len() && bytes[i] == b'.' {
        i += 1;
        while i < bytes.len() && bytes[i].is_ascii_digit() {
            i += 1;
        }
    }
    if i == digits_start || (i == digits_start + 1 && bytes[digits_start] == b'.') {
        return None;
    }
    // exponent, only when digits follow
    if i < bytes.len() && (bytes[i] == b'e' || bytes[i] == b'E') {
        let mut j = i + 1;
        if j < bytes.len() && (bytes[j] == b'+' || bytes[j] == b'-') {
            j += 1;
        }
        let exp_start = j;
        while j < bytes.len() && bytes[j].is_ascii_digit() {
            j += 1;
        }
        if j > exp_start {
            i = j;
        }
    }
    let n: f64 = text[..i].parse().ok()?;
    let unit = text[i..].trim();
    if !unit.chars().all(|c| c.is_ascii_alphabetic() || c == '%') {
        return None;
    }
    Some((n, unit.to_ascii_lowercase()))
}

fn parse_color(text: &str) -> Option<[f64; 4]> {
    let t = text.trim().to_ascii_lowercase();
    match t.as_str() {
        "transparent" => return Some([0.0, 0.0, 0.0, 0.0]),
        "black" => return Some([0.0, 0.0, 0.0, 1.0]),
        "white" => return Some([255.0, 255.0, 255.0, 1.0]),
        "red" => return Some([255.0, 0.0, 0.0, 1.0]),
        "green" => return Some([0.0, 128.0, 0.0, 1.0]),
        "blue" => return Some([0.0, 0.0, 255.0, 1.0]),
        "yellow" => return Some([255.0, 255.0, 0.0, 1.0]),
        "orange" => return Some([255.0, 165.0, 0.0, 1.0]),
        "purple" => return Some([128.0, 0.0, 128.0, 1.0]),
        "gray" | "grey" => return Some([128.0, 128.0, 128.0, 1.0]),
        "cyan" => return Some([0.0, 255.0, 255.0, 1.0]),
        "magenta" => return Some([255.0, 0.0, 255.0, 1.0]),
        "pink" => return Some([255.0, 192.0, 203.0, 1.0]),
        "brown" => return Some([165.0, 42.0, 42.0, 1.0]),
        _ => {}
    }
    if let Some(hex) = t.strip_prefix('#') {
        if !hex.chars().all(|c| c.is_ascii_hexdigit()) || !matches!(hex.len(), 3 | 4 | 6 | 8) {
            return None;
        }
        let digits: Vec<u32> = hex.chars().map(|c| c.to_digit(16).unwrap()).collect();
        let byte = |i: usize| -> f64 {
            if digits.len() <= 4 { (digits[i] * 17) as f64 } else { (digits[2 * i] * 16 + digits[2 * i + 1]) as f64 }
        };
        let a = if digits.len() == 4 || digits.len() == 8 { byte(3) / 255.0 } else { 1.0 };
        return Some([byte(0), byte(1), byte(2), a]);
    }
    let inner = t.strip_prefix("rgba(").or_else(|| t.strip_prefix("rgb("))?.strip_suffix(')')?;
    let parts: Vec<&str> = inner.split(|c: char| c.is_whitespace() || c == ',' || c == '/').filter(|p| !p.is_empty()).collect();
    if parts.len() != 3 && parts.len() != 4 {
        return None;
    }
    let mut out = [0.0, 0.0, 0.0, 1.0];
    for (i, p) in parts.iter().enumerate() {
        let (v, percent) = match p.strip_suffix('%') {
            Some(s) => (s.parse::<f64>().ok()?, true),
            None => (p.parse::<f64>().ok()?, false),
        };
        out[i] = if i < 3 {
            if percent { v * 2.55 } else { v }
        } else if percent {
            v / 100.0
        } else {
            v
        };
    }
    Some(out)
}

// ---------------------------------------------------------------------------------------------
// Easings
// ---------------------------------------------------------------------------------------------

#[derive(Clone, Debug)]
enum Easing {
    Linear,
    Bezier(f64, f64, f64, f64),
    Steps(u32, bool),
    CubicIn,
    CubicOut,
    CubicInOut,
    Back,
    Bounce,
    Elastic,
    Spring { decay: f64, omega: f64 },
    Table(Vec<f64>),
}

fn bezier(x1: f64, y1: f64, x2: f64, y2: f64, x: f64) -> f64 {
    if x <= 0.0 {
        return 0.0;
    }
    if x >= 1.0 {
        return 1.0;
    }
    let coord = |t: f64, a: f64, b: f64| 3.0 * a * t * (1.0 - t).powi(2) + 3.0 * b * t * t * (1.0 - t) + t.powi(3);
    let slope = |t: f64, a: f64, b: f64| 3.0 * a * (1.0 - t).powi(2) + 6.0 * (b - a) * t * (1.0 - t) + 3.0 * (1.0 - b) * t * t;
    let mut t = x;
    for _ in 0..8 {
        let error = coord(t, x1, x2) - x;
        if error.abs() < 1e-6 {
            return coord(t, y1, y2);
        }
        let d = slope(t, x1, x2);
        if d.abs() < 1e-6 {
            break;
        }
        t -= error / d;
    }
    let (mut low, mut high) = (0.0, 1.0);
    t = x;
    for _ in 0..40 {
        let error = coord(t, x1, x2) - x;
        if error.abs() < 1e-6 {
            break;
        }
        if error > 0.0 {
            high = t;
        } else {
            low = t;
        }
        t = (low + high) / 2.0;
    }
    coord(t, y1, y2)
}

fn bounce(mut t: f64) -> f64 {
    let (n, d) = (7.5625, 2.75);
    if t < 1.0 / d {
        n * t * t
    } else if t < 2.0 / d {
        t -= 1.5 / d;
        n * t * t + 0.75
    } else if t < 2.5 / d {
        t -= 2.25 / d;
        n * t * t + 0.9375
    } else {
        t -= 2.625 / d;
        n * t * t + 0.984375
    }
}

impl Easing {
    fn named(name: &str) -> Option<Easing> {
        Some(match name {
            "linear" => Easing::Linear,
            "ease" => Easing::Bezier(0.25, 0.1, 0.25, 1.0),
            "ease_in" => Easing::Bezier(0.42, 0.0, 1.0, 1.0),
            "ease_out" => Easing::Bezier(0.0, 0.0, 0.58, 1.0),
            "ease_in_out" => Easing::Bezier(0.42, 0.0, 0.58, 1.0),
            "ease_in_cubic" => Easing::CubicIn,
            "ease_out_cubic" => Easing::CubicOut,
            "ease_in_out_cubic" => Easing::CubicInOut,
            "ease_out_back" => Easing::Back,
            "ease_out_bounce" => Easing::Bounce,
            "ease_out_elastic" => Easing::Elastic,
            "spring" => Easing::Spring { decay: 3.0 / 0.45, omega: 3.0 * std::f64::consts::PI },
            _ => return None,
        })
    }

    fn at(&self, t: f64) -> f64 {
        match self {
            Easing::Linear => t,
            Easing::Bezier(a, b, c, d) => bezier(*a, *b, *c, *d, t),
            Easing::Steps(count, start) => {
                if t >= 1.0 {
                    1.0
                } else if t <= 0.0 {
                    0.0
                } else {
                    let n = (t * *count as f64).floor() + if *start { 1.0 } else { 0.0 };
                    (n / *count as f64).min(1.0)
                }
            }
            Easing::CubicIn => t.powi(3),
            Easing::CubicOut => 1.0 - (1.0 - t).powi(3),
            Easing::CubicInOut => {
                if t < 0.5 { 4.0 * t.powi(3) } else { 1.0 - (-2.0 * t + 2.0).powi(3) / 2.0 }
            }
            Easing::Back => {
                let c1 = 1.70158;
                let c3 = c1 + 1.0;
                1.0 + c3 * (t - 1.0).powi(3) + c1 * (t - 1.0).powi(2)
            }
            Easing::Bounce => bounce(t),
            Easing::Elastic => {
                if t <= 0.0 {
                    0.0
                } else if t >= 1.0 {
                    1.0
                } else {
                    2f64.powf(-10.0 * t) * ((t * 10.0 - 0.75) * (2.0 * std::f64::consts::PI) / 3.0).sin() + 1.0
                }
            }
            Easing::Spring { decay, omega } => {
                if t <= 0.0 {
                    0.0
                } else if t >= 1.0 {
                    1.0
                } else {
                    1.0 - (-decay * t).exp() * (omega * t).cos()
                }
            }
            Easing::Table(samples) => {
                let last = samples.len() - 1;
                let pos = t.clamp(0.0, 1.0) * last as f64;
                let i = (pos.floor() as usize).min(last);
                if i == last {
                    return samples[last];
                }
                let f = pos - i as f64;
                samples[i] + (samples[i + 1] - samples[i]) * f
            }
        }
    }

    fn from_py(spec: &Bound<'_, PyAny>) -> PyResult<Easing> {
        let t = spec.cast::<PyTuple>().map_err(|_| PyTypeError::new_err("an easing spec is a tuple"))?;
        let kind: String = t.get_item(0)?.extract()?;
        match kind.as_str() {
            "named" => {
                let name: String = t.get_item(1)?.extract()?;
                Easing::named(&name).ok_or_else(|| PyValueError::new_err(format!("unknown easing {name:?}")))
            }
            "bezier" => Ok(Easing::Bezier(
                t.get_item(1)?.extract()?,
                t.get_item(2)?.extract()?,
                t.get_item(3)?.extract()?,
                t.get_item(4)?.extract()?,
            )),
            "steps" => Ok(Easing::Steps(t.get_item(1)?.extract()?, t.get_item(2)?.extract()?)),
            "spring" => Ok(Easing::Spring { decay: t.get_item(1)?.extract()?, omega: t.get_item(2)?.extract()? }),
            "table" => {
                let samples: Vec<f64> = t.get_item(1)?.extract()?;
                if samples.len() < 2 {
                    return Err(PyValueError::new_err("an easing table needs at least 2 samples"));
                }
                Ok(Easing::Table(samples))
            }
            other => Err(PyValueError::new_err(format!("unknown easing kind {other:?}"))),
        }
    }
}

/// `animation._native._anim_ease(spec, t)`: the easing value, for tests that compare with the Python versions.
#[pyfunction]
pub fn _anim_ease(spec: &Bound<'_, PyAny>, t: f64) -> PyResult<f64> {
    Ok(Easing::from_py(spec)?.at(t))
}

// ---------------------------------------------------------------------------------------------
// Inline style text
// ---------------------------------------------------------------------------------------------

type Decls = Vec<(String, String)>;

fn parse_decls(text: &str) -> Decls {
    let mut out: Decls = Vec::new();
    let mut depth = 0i32;
    let mut start = 0;
    let push = |part: &str, out: &mut Decls| {
        if let Some((name, value)) = part.split_once(':') {
            let (name, value) = (name.trim(), value.trim());
            if !name.is_empty() && !value.is_empty() {
                let name = if name.starts_with("--") { name.to_string() } else { name.to_ascii_lowercase() };
                set_decl(out, &name, value.to_string());
            }
        }
    };
    for (i, c) in text.char_indices() {
        match c {
            '(' => depth += 1,
            ')' => depth -= 1,
            ';' if depth <= 0 => {
                push(&text[start..i], &mut out);
                start = i + 1;
            }
            _ => {}
        }
    }
    push(&text[start..], &mut out);
    out
}

fn set_decl(decls: &mut Decls, name: &str, value: String) {
    for (n, v) in decls.iter_mut() {
        if n == name {
            *v = value;
            return;
        }
    }
    decls.push((name.to_string(), value));
}

fn decl_text(decls: &Decls) -> String {
    decls.iter().map(|(n, v)| format!("{n}: {v}")).collect::<Vec<_>>().join("; ")
}

// transform parts: translate_x, translate_y, rotate, scale (both axes), scale_x, scale_y
#[derive(Clone, Copy, PartialEq, Debug)]
enum Part {
    TranslateX,
    TranslateY,
    Rotate,
    Scale,
    ScaleX,
    ScaleY,
}

impl Part {
    fn from_name(name: &str) -> Option<Part> {
        Some(match name {
            "translate_x" => Part::TranslateX,
            "translate_y" => Part::TranslateY,
            "rotate" => Part::Rotate,
            "scale" => Part::Scale,
            "scale_x" => Part::ScaleX,
            "scale_y" => Part::ScaleY,
            _ => return None,
        })
    }
}

#[derive(Clone, Copy)]
struct Parts {
    tx: f64,
    ty: f64,
    rotate: f64,
    sx: f64,
    sy: f64,
}

impl Parts {
    fn neutral() -> Parts {
        Parts { tx: 0.0, ty: 0.0, rotate: 0.0, sx: 1.0, sy: 1.0 }
    }

    /// The parts in `text` when it is in the format `write` produces.
    fn read(text: Option<&str>) -> Parts {
        let mut p = Parts::neutral();
        let Some(text) = text else { return p };
        if let Some(args) = func_args(text, "translate") {
            let v = floats(args, "px");
            if v.len() == 2 {
                (p.tx, p.ty) = (v[0], v[1]);
            }
        }
        if let Some(args) = func_args(text, "rotate") {
            let v = floats(args, "deg");
            if v.len() == 1 {
                p.rotate = v[0];
            }
        }
        if let Some(args) = func_args(text, "scale") {
            let v = floats(args, "");
            if v.len() == 2 {
                (p.sx, p.sy) = (v[0], v[1]);
            }
        }
        p
    }

    fn get(&self, part: Part) -> f64 {
        match part {
            Part::TranslateX => self.tx,
            Part::TranslateY => self.ty,
            Part::Rotate => self.rotate,
            Part::Scale | Part::ScaleX => self.sx,
            Part::ScaleY => self.sy,
        }
    }

    fn set(&mut self, part: Part, v: f64) {
        match part {
            Part::TranslateX => self.tx = v,
            Part::TranslateY => self.ty = v,
            Part::Rotate => self.rotate = v,
            Part::Scale => {
                self.sx = v;
                self.sy = v;
            }
            Part::ScaleX => self.sx = v,
            Part::ScaleY => self.sy = v,
        }
    }

    fn write(&self) -> String {
        let mut out: Vec<String> = Vec::new();
        let (tx, ty) = (num(self.tx), num(self.ty));
        if tx != "0" || ty != "0" {
            out.push(format!("translate({tx}px, {ty}px)"));
        }
        let rotate = num(self.rotate);
        if rotate != "0" {
            out.push(format!("rotate({rotate}deg)"));
        }
        let (sx, sy) = (num(self.sx), num(self.sy));
        if sx != "1" || sy != "1" {
            out.push(format!("scale({sx}, {sy})"));
        }
        if out.is_empty() { "none".to_string() } else { out.join(" ") }
    }
}

fn func_args<'a>(text: &'a str, name: &str) -> Option<&'a str> {
    let mut from = 0;
    while let Some(pos) = text[from..].find(name) {
        let start = from + pos;
        let before_ok = start == 0 || !text[..start].ends_with(|c: char| c.is_ascii_alphanumeric() || c == '_');
        let after = start + name.len();
        if before_ok && text[after..].starts_with('(') {
            let end = text[after..].find(')')?;
            return Some(&text[after + 1..after + end]);
        }
        from = after;
    }
    None
}

fn floats(args: &str, unit: &str) -> Vec<f64> {
    args.split(',')
        .filter_map(|p| p.trim().strip_suffix(unit).unwrap_or(p.trim()).trim().parse::<f64>().ok())
        .collect()
}

// ---------------------------------------------------------------------------------------------
// Elements
// ---------------------------------------------------------------------------------------------

#[derive(Clone)]
struct Target {
    shared: Rc<Shared>,
    node: NodeId,
}

type ElemKey = (usize, NodeId);

impl Target {
    fn key(&self) -> ElemKey {
        (Rc::as_ptr(&self.shared) as usize, self.node)
    }

    fn style_text(&self) -> Result<String, String> {
        let doc = self.shared.doc.borrow();
        match doc.get_node(self.node) {
            Some(n) => Ok(n.attr(local_name!("style")).unwrap_or("").to_string()),
            None => Err("the element was removed from the page".to_string()),
        }
    }

    fn write_style(&self, text: &str) -> Result<(), String> {
        let mut doc = self.shared.doc.borrow_mut();
        if doc.get_node(self.node).is_none() {
            return Err("the element was removed from the page".to_string());
        }
        let qname = QualName::new(None, ns!(), LocalName::from("style"));
        doc.mutate().set_attribute(self.node, qname, text);
        Ok(())
    }
}

// ---------------------------------------------------------------------------------------------
// The animation tree
// ---------------------------------------------------------------------------------------------

enum PropKind {
    Plain,
    Part(Part),
}

struct PropSpec {
    name: String,
    kind: PropKind,
    from: Option<Val>,
    to: Val,
}

struct Resolved {
    name: String,
    part: Option<Part>,
    from: Val,
    to: Val,
}

struct Tween {
    id: u64,
    target: Target,
    duration: f64,
    ease: Easing,
    props: Vec<PropSpec>,
    resolved: RefCell<Option<Vec<Resolved>>>,
}

enum Kind {
    Tween(Tween),
    Seq(Vec<Node>),
    Par(Vec<Node>),
    Wait(f64),
    Call(u64),
}

struct Node {
    delay: f64,
    repeat: f64,
    alternate: bool,
    kind: Kind,
    /// For `Call`: the pass (of its groups) in which it last fired.
    fired: Cell<Option<u64>>,
}

/// What one run computed in one step.
enum Out {
    Text(String),
    Number(f64),
}

struct Ctx<'a> {
    owner: &'a mut HashMap<(ElemKey, String), u64>,
    values: HashMap<(ElemKey, String), Out>,
    targets: HashMap<ElemKey, Target>,
    order: Vec<(ElemKey, String)>,
    events: &'a mut Vec<Event>,
    run: u64,
}

impl Node {
    fn length(&self) -> f64 {
        match &self.kind {
            Kind::Tween(t) => t.duration,
            Kind::Seq(children) => children.iter().map(Node::duration).sum(),
            Kind::Par(children) => children.iter().map(Node::duration).fold(0.0, f64::max),
            Kind::Wait(s) => *s,
            Kind::Call(_) => 0.0,
        }
    }

    fn duration(&self) -> f64 {
        let length = self.length();
        self.delay + if self.repeat.is_infinite() { f64::INFINITY } else { length * self.repeat }
    }

    /// Write the state at `t` seconds since this node started (delay included). `epoch` identifies the pass of
    /// every group above, so that `call()` runs once per pass.
    fn evaluate(&self, ctx: &mut Ctx, t: f64, epoch: u64) -> Result<(), String> {
        let t = t - self.delay;
        if t < 0.0 {
            return Ok(());
        }
        let length = self.length();
        if length <= 0.0 {
            return self.at(ctx, 0.0, epoch.wrapping_mul(31).wrapping_add(1));
        }
        let (passes, mut local) = if self.repeat.is_finite() && t >= length * self.repeat {
            (self.repeat - 1.0, length)
        } else {
            let p = (t / length).floor();
            (p, t - p * length)
        };
        if self.alternate && (passes as u64) % 2 == 1 {
            local = length - local;
        }
        self.at(ctx, local, epoch.wrapping_mul(31).wrapping_add(passes as u64 + 1))
    }

    fn at(&self, ctx: &mut Ctx, local: f64, epoch: u64) -> Result<(), String> {
        match &self.kind {
            Kind::Tween(tween) => tween.at(ctx, local),
            Kind::Seq(children) => {
                let mut offset = 0.0;
                for child in children {
                    if local < offset {
                        break;
                    }
                    let d = child.duration();
                    child.evaluate(ctx, (local - offset).min(d), epoch)?;
                    offset += d;
                }
                Ok(())
            }
            Kind::Par(children) => {
                for child in children {
                    child.evaluate(ctx, local.min(child.duration()), epoch)?;
                }
                Ok(())
            }
            Kind::Wait(_) => Ok(()),
            Kind::Call(tag) => {
                if self.fired.get() != Some(epoch) {
                    self.fired.set(Some(epoch));
                    ctx.events.push(Event::Call { run: ctx.run, tag: *tag });
                }
                Ok(())
            }
        }
    }

    fn collect_tweens(&self, out: &mut Vec<u64>) {
        match &self.kind {
            Kind::Tween(t) => out.push(t.id),
            Kind::Seq(c) | Kind::Par(c) => c.iter().for_each(|n| n.collect_tweens(out)),
            _ => {}
        }
    }
}

impl Tween {
    fn current(&self, ctx: &Ctx, prop: &PropSpec) -> Result<Option<Val>, String> {
        let key = (self.target.key(), prop.name.clone());
        match (&prop.kind, ctx.values.get(&key)) {
            (PropKind::Part(_), Some(Out::Number(n))) => return Ok(Some(Val::Num(*n, String::new()))),
            (PropKind::Plain, Some(Out::Text(text))) => return Ok(parse_val(text)),
            _ => {}
        }
        let style = parse_decls(&self.target.style_text()?);
        match &prop.kind {
            PropKind::Part(part) => {
                let transform = style.iter().find(|(n, _)| n == "transform").map(|(_, v)| v.as_str());
                Ok(Some(Val::Num(Parts::read(transform).get(*part), String::new())))
            }
            PropKind::Plain => {
                let found = style.iter().find(|(n, _)| *n == prop.name).map(|(_, v)| v.clone());
                match found {
                    Some(text) => Ok(parse_val(&text)),
                    None if prop.name == "opacity" => Ok(Some(Val::Num(1.0, String::new()))),
                    None => Ok(None),
                }
            }
        }
    }

    /// Fix the start values (from the element's inline style where only a target was given) and take the
    /// properties over from older animations.
    fn resolve(&self, ctx: &mut Ctx) -> Result<Vec<Resolved>, String> {
        let mut out = Vec::new();
        for prop in &self.props {
            let mut to = prop.to.clone();
            let mut from = match &prop.from {
                Some(v) => v.clone(),
                None => match self.current(ctx, prop)? {
                    Some(v) => v,
                    None => {
                        return Err(format!(
                            "animate {}: the element has no inline {} to start from; give (from, to)",
                            prop.name, prop.name
                        ));
                    }
                },
            };
            match_units(&mut from, &mut to, &prop.name)?;
            let part = match &prop.kind {
                PropKind::Part(p) => Some(*p),
                PropKind::Plain => None,
            };
            out.push(Resolved { name: prop.name.clone(), part, from, to });
        }
        for r in &out {
            ctx.owner.insert((self.target.key(), r.name.clone()), self.id);
        }
        Ok(out)
    }

    fn at(&self, ctx: &mut Ctx, local: f64) -> Result<(), String> {
        if self.resolved.borrow().is_none() {
            let resolved = self.resolve(ctx)?;
            *self.resolved.borrow_mut() = Some(resolved);
        }
        let k = if self.duration > 0.0 { self.ease.at(local / self.duration) } else { 1.0 };
        let resolved = self.resolved.borrow();
        let key = self.target.key();
        for r in resolved.as_ref().unwrap() {
            if ctx.owner.get(&(key, r.name.clone())) != Some(&self.id) {
                continue; // a newer animation took this property over
            }
            let out = match &r.part {
                Some(_) => match (&r.from, &r.to) {
                    (Val::Num(a, _), Val::Num(b, _)) => Out::Number(a + (b - a) * k),
                    _ => continue,
                },
                None => Out::Text(blend(&r.from, &r.to, k).text()),
            };
            let slot = (key, r.name.clone());
            if !ctx.values.contains_key(&slot) {
                ctx.order.push(slot.clone());
            }
            ctx.targets.entry(key).or_insert_with(|| self.target.clone());
            ctx.values.insert(slot, out);
        }
        Ok(())
    }
}

/// Write what a step computed into the elements' inline styles (one write per element).
fn apply(ctx: &mut Ctx) -> Result<(), String> {
    let mut by_element: Vec<ElemKey> = Vec::new();
    for (key, _) in &ctx.order {
        if !by_element.contains(key) {
            by_element.push(*key);
        }
    }
    for key in by_element {
        let target = ctx.targets.get(&key).expect("target recorded with its values").clone();
        let mut decls = parse_decls(&target.style_text()?);
        let mut parts: Option<Parts> = None;
        for (k, name) in &ctx.order {
            if *k != key {
                continue;
            }
            match ctx.values.get(&(*k, name.clone())) {
                Some(Out::Number(n)) => {
                    let part = Part::from_name(name).ok_or_else(|| format!("{name} is not a transform part"))?;
                    let current = parts.get_or_insert_with(|| {
                        Parts::read(decls.iter().find(|(n, _)| n == "transform").map(|(_, v)| v.as_str()))
                    });
                    current.set(part, *n);
                }
                Some(Out::Text(text)) => set_decl(&mut decls, name, text.clone()),
                None => {}
            }
        }
        if let Some(p) = parts {
            set_decl(&mut decls, "transform", p.write());
        }
        target.write_style(&decl_text(&decls))?;
    }
    Ok(())
}

// ---------------------------------------------------------------------------------------------
// Spec from Python
// ---------------------------------------------------------------------------------------------

fn parse_val_py(obj: &Bound<'_, PyAny>, kind: i64) -> PyResult<Val> {
    match kind {
        0 => {
            let (n, unit): (f64, String) = obj.extract()?;
            Ok(Val::Num(n, unit))
        }
        _ => {
            let (r, g, b, a): (f64, f64, f64, f64) = obj.extract()?;
            Ok(Val::Color([r, g, b, a]))
        }
    }
}

struct Build<'a> {
    next_tween: &'a mut u64,
}

fn build(obj: &Bound<'_, PyAny>, b: &mut Build) -> PyResult<Node> {
    let t = obj.cast::<PyTuple>().map_err(|_| PyTypeError::new_err("an animation spec is a tuple"))?;
    let kind: String = t.get_item(0)?.extract()?;
    let common = |first: usize| -> PyResult<(f64, f64, bool)> {
        Ok((t.get_item(first)?.extract()?, t.get_item(first + 1)?.extract()?, t.get_item(first + 2)?.extract()?))
    };
    let make = |kind: Kind, (delay, repeat, alternate): (f64, f64, bool)| Node {
        delay,
        repeat,
        alternate,
        kind,
        fired: Cell::new(None),
    };
    match kind.as_str() {
        "tween" => {
            // ("tween", element, duration, ease, props, delay, repeat, alternate)
            let element = t.get_item(1)?;
            let handle = element.cast::<PyElement>().map_err(|_| PyTypeError::new_err("animate: not an element"))?;
            let (shared, node) = handle.borrow().handle();
            let duration: f64 = t.get_item(2)?.extract()?;
            let ease = Easing::from_py(&t.get_item(3)?)?;
            let mut props = Vec::new();
            for item in t.get_item(4)?.cast::<PyList>()?.iter() {
                let p = item.cast::<PyTuple>()?;
                let name: String = p.get_item(0)?.extract()?;
                let pk: i64 = p.get_item(1)?.extract()?;
                let (from, to) = (p.get_item(2)?, p.get_item(3)?);
                if pk == 2 {
                    let part = Part::from_name(&name).ok_or_else(|| PyValueError::new_err(format!("unknown transform part {name}")))?;
                    let n = |o: &Bound<'_, PyAny>| -> PyResult<Val> { Ok(Val::Num(o.extract::<f64>()?, String::new())) };
                    props.push(PropSpec {
                        name,
                        kind: PropKind::Part(part),
                        from: if from.is_none() { None } else { Some(n(&from)?) },
                        to: n(&to)?,
                    });
                } else {
                    props.push(PropSpec {
                        name,
                        kind: PropKind::Plain,
                        from: if from.is_none() { None } else { Some(parse_val_py(&from, pk)?) },
                        to: parse_val_py(&to, pk)?,
                    });
                }
            }
            let id = *b.next_tween;
            *b.next_tween += 1;
            let tween = Tween { id, target: Target { shared, node }, duration, ease, props, resolved: RefCell::new(None) };
            Ok(make(Kind::Tween(tween), common(5)?))
        }
        "seq" | "par" => {
            // ("seq", [children], delay, repeat, alternate)
            let mut children = Vec::new();
            for child in t.get_item(1)?.cast::<PyList>()?.iter() {
                children.push(build(&child, b)?);
            }
            let kind = if kind == "seq" { Kind::Seq(children) } else { Kind::Par(children) };
            Ok(make(kind, common(2)?))
        }
        "wait" => Ok(make(Kind::Wait(t.get_item(1)?.extract()?), common(2)?)),
        "call" => Ok(make(Kind::Call(t.get_item(1)?.extract()?), common(2)?)),
        other => Err(PyValueError::new_err(format!("unknown animation kind {other:?}"))),
    }
}

// ---------------------------------------------------------------------------------------------
// The engine
// ---------------------------------------------------------------------------------------------

enum Event {
    Call { run: u64, tag: u64 },
    Finished { run: u64 },
    Error { run: u64, message: String },
}

struct Run {
    id: u64,
    root: Node,
    start: f64,
    duration: f64,
    tweens: Vec<u64>,
}

#[derive(Default)]
struct Engine {
    runs: Vec<Run>,
    owner: HashMap<(ElemKey, String), u64>,
    events: Vec<Event>,
    next_tween: u64,
    next_due: f64,
    steps: u64,
}

thread_local! {
    static ENGINE: RefCell<Engine> = RefCell::new(Engine::default());
    static FAKE_CLOCK: Cell<Option<f64>> = const { Cell::new(None) };
}

fn now() -> f64 {
    static START: OnceLock<Instant> = OnceLock::new();
    FAKE_CLOCK.with(|c| c.get()).unwrap_or_else(|| START.get_or_init(Instant::now).elapsed().as_secs_f64())
}

impl Engine {
    /// Evaluate one run at `elapsed` seconds. Returns an error message when the run must stop.
    fn evaluate(owner: &mut HashMap<(ElemKey, String), u64>, events: &mut Vec<Event>, run: &Run, elapsed: f64) -> Result<(), String> {
        let mut ctx = Ctx { owner, values: HashMap::new(), targets: HashMap::new(), order: Vec::new(), events, run: run.id };
        run.root.evaluate(&mut ctx, elapsed, 1)?;
        apply(&mut ctx)
    }

    fn release(&mut self, run: &Run) {
        self.owner.retain(|_, id| !run.tweens.contains(id));
    }

    fn step(&mut self, at: f64) {
        self.steps += 1;
        let runs = std::mem::take(&mut self.runs);
        for run in runs {
            let elapsed = (at - run.start).max(0.0);
            match Engine::evaluate(&mut self.owner, &mut self.events, &run, elapsed) {
                Err(message) => {
                    self.events.push(Event::Error { run: run.id, message });
                    self.release(&run);
                }
                Ok(()) if elapsed >= run.duration => {
                    self.events.push(Event::Finished { run: run.id });
                    self.release(&run);
                }
                Ok(()) => self.runs.push(run),
            }
        }
    }
}

/// Start an animation. `id` is chosen by Python and comes back in the events.
#[pyfunction]
pub fn _anim_play(id: u64, spec: &Bound<'_, PyAny>) -> PyResult<()> {
    let mut next = ENGINE.with(|e| e.borrow().next_tween);
    let mut builder = Build { next_tween: &mut next };
    let root = build(spec, &mut builder)?;
    let mut tweens = Vec::new();
    root.collect_tweens(&mut tweens);
    let duration = root.duration();
    ENGINE.with(|e| {
        let mut e = e.borrow_mut();
        e.next_tween = next;
        if let Some(pos) = e.runs.iter().position(|r| r.id == id) {
            let old = e.runs.remove(pos);
            e.release(&old);
        }
        e.runs.push(Run { id, root, start: now(), duration, tweens });
    });
    Ok(())
}

/// Stop an animation where it is (no events). Returns whether it was running.
#[pyfunction]
pub fn _anim_cancel(id: u64) -> bool {
    ENGINE.with(|e| {
        let mut e = e.borrow_mut();
        match e.runs.iter().position(|r| r.id == id) {
            Some(pos) => {
                let run = e.runs.remove(pos);
                e.release(&run);
                true
            }
            None => false,
        }
    })
}

/// Jump to the end of an animation: the final values are written and a `finished` event is queued.
#[pyfunction]
pub fn _anim_finish(id: u64) -> PyResult<bool> {
    ENGINE.with(|e| {
        let mut e = e.borrow_mut();
        let Some(pos) = e.runs.iter().position(|r| r.id == id) else { return Ok(false) };
        let run = e.runs.remove(pos);
        if run.duration.is_infinite() {
            e.runs.insert(pos, run);
            return Err(PyValueError::new_err("an animation that repeats forever has no end"));
        }
        let e = &mut *e;
        match Engine::evaluate(&mut e.owner, &mut e.events, &run, run.duration) {
            Ok(()) => e.events.push(Event::Finished { run: run.id }),
            Err(message) => e.events.push(Event::Error { run: run.id, message }),
        }
        e.release(&run);
        Ok(true)
    })
}

/// Step the engine now (tests; the window loop calls `tick`).
#[pyfunction]
pub fn _anim_step() {
    ENGINE.with(|e| e.borrow_mut().step(now()));
}

/// Use a fake clock (seconds) instead of the real one; `None` goes back to the real clock.
#[pyfunction]
#[pyo3(signature = (seconds=None))]
pub fn _anim_set_clock(seconds: Option<f64>) {
    FAKE_CLOCK.with(|c| c.set(seconds));
}

/// The queued events: `("call", run, tag)`, `("finished", run)`, `("error", run, message)`.
#[pyfunction]
pub fn _anim_take_events(py: Python<'_>) -> PyResult<Py<PyList>> {
    let events = ENGINE.with(|e| std::mem::take(&mut e.borrow_mut().events));
    let list = PyList::empty(py);
    for event in events {
        let item = match event {
            Event::Call { run, tag } => ("call", run, tag).into_pyobject(py)?.into_any(),
            Event::Finished { run } => ("finished", run).into_pyobject(py)?.into_any(),
            Event::Error { run, message } => ("error", run, message).into_pyobject(py)?.into_any(),
        };
        list.append(item)?;
    }
    Ok(list.unbind())
}

/// How many animations are playing.
#[pyfunction]
pub fn _anim_active() -> usize {
    ENGINE.with(|e| e.borrow().runs.len())
}

/// How many times the engine has stepped (the frame rate check of the window tests).
#[pyfunction]
pub fn _anim_steps() -> u64 {
    ENGINE.with(|e| e.borrow().steps)
}

/// Drop every animation without events (the window loop ended).
#[pyfunction]
pub fn _anim_clear() {
    ENGINE.with(|e| {
        let mut e = e.borrow_mut();
        e.runs.clear();
        e.owner.clear();
        e.events.clear();
    });
}

// ---------------------------------------------------------------------------------------------
// Called by the window loop
// ---------------------------------------------------------------------------------------------

/// Step the engine when a frame is due. Returns when the loop should wake up next (`None`: nothing animates).
pub fn tick() -> Option<Duration> {
    ENGINE.with(|e| {
        let mut e = e.borrow_mut();
        if e.runs.is_empty() {
            return None;
        }
        let at = now();
        if at >= e.next_due {
            e.step(at);
            // Keep a steady rhythm (deadline pacing); after a long stall do not try to catch up.
            e.next_due = if at - e.next_due > FRAME { at + FRAME } else { e.next_due + FRAME };
        }
        if e.runs.is_empty() {
            return None;
        }
        Some(Duration::from_secs_f64((e.next_due - at).max(0.0)))
    })
}

/// Events are waiting for Python.
pub fn has_events() -> bool {
    ENGINE.with(|e| !e.borrow().events.is_empty())
}

/// An animation is waiting for its first step (it was started after this frame's `tick`).
pub fn tick_pending() -> bool {
    ENGINE.with(|e| !e.borrow().runs.is_empty())
}
