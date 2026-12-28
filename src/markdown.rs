//! Markdown to HTML (Phase 5): comrak with the GitHub extensions, code highlighted by syntect.
//!
//! Highlighting uses CSS classes, so one page works in every theme: `highlight_css()` has the rules
//! for a light and a dark theme, each under its own `:root[data-theme=...]`.

use comrak::plugins::syntect::{SyntectAdapter, SyntectAdapterBuilder};
use comrak::{Options, markdown_to_html_with_plugins, options::Plugins};
use pyo3::prelude::*;
use syntect::highlighting::ThemeSet;
use syntect::html::{ClassStyle, css_for_theme_with_class_style};

const LIGHT_THEME: &str = "InspiredGitHub";
const DARK_THEME: &str = "base16-ocean.dark";

thread_local! {
    static ADAPTER: SyntectAdapter = SyntectAdapterBuilder::new().css().build();
}

fn options(safe: bool) -> Options<'static> {
    let mut o = Options::default();
    o.extension.strikethrough = true;
    o.extension.table = true;
    o.extension.autolink = true;
    o.extension.tasklist = true;
    o.extension.footnotes = true;
    o.extension.alerts = true;
    o.extension.description_lists = true;
    o.extension.header_id_prefix = Some(String::new());
    o.render.tasklist_classes = true;
    if safe {
        // raw HTML is shown as text, unsafe links (javascript: and friends) are dropped
        o.render.escape = true;
    } else {
        o.render.r#unsafe = true;
    }
    o
}

/// GitHub-flavoured markdown to an HTML fragment. `safe` escapes raw HTML (for text that users write).
/// With `source_lines` every element says where it came from: `data-sourcepos="line:column-line:column"`.
pub fn render(text: &str, safe: bool, source_lines: bool) -> String {
    let mut options = options(safe);
    options.render.sourcepos = source_lines;
    ADAPTER.with(|adapter| {
        let mut plugins = Plugins::default();
        plugins.render.codefence_syntax_highlighter = Some(adapter);
        // Task-list checkboxes come out `disabled`; htmldesk lets them be clicked (see `_markdown.toggle_task`).
        markdown_to_html_with_plugins(text, &options, &plugins)
            .replace(r#"class="task-list-item-checkbox" checked="" disabled="""#, r#"class="task-list-item-checkbox" checked="""#)
            .replace(r#"class="task-list-item-checkbox" disabled="""#, r#"class="task-list-item-checkbox""#)
    })
}

/// Put `prefix` in front of every selector line of a syntect stylesheet.
fn scoped(css: &str, prefix: &str) -> String {
    let mut out = String::new();
    for line in css.lines() {
        if line.starts_with('.') && line.trim_end().ends_with('{') {
            out.push_str(prefix);
            out.push(' ');
        }
        if line.starts_with("/*") || line.starts_with(" *") {
            continue;
        }
        out.push_str(line);
        out.push('\n');
    }
    out
}

/// The highlighting rules for both themes.
pub fn highlight_css() -> String {
    let themes = ThemeSet::load_defaults();
    let mut out = String::new();
    for (name, selector) in [
        (LIGHT_THEME, ":root[data-theme=\"light\"] .markdown-body"),
        (DARK_THEME, ":root[data-theme=\"dark\"] .markdown-body"),
    ] {
        if let Some(theme) = themes.themes.get(name) {
            if let Ok(css) = css_for_theme_with_class_style(theme, ClassStyle::Spaced) {
                out.push_str(&scoped(&css, selector));
            }
        }
    }
    out
}

/// `markdown_to_html(text, safe=False)`: GitHub-flavoured markdown to HTML.
#[pyfunction]
#[pyo3(signature = (text, safe=false))]
pub fn markdown_to_html(text: &str, safe: bool) -> String {
    render(text, safe, false)
}

/// The CSS that colours highlighted code (light and dark).
#[pyfunction]
pub fn markdown_css() -> String {
    highlight_css()
}
