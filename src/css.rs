//! Checks inline-style values with the same CSS parser Blitz uses for its styles, so an
//! invalid value is reported to Python instead of being dropped silently as a browser would.

use cssparser::Parser;
use selectors::matching::QuirksMode;
use style::parser::ParserContext;
use style::properties::{PropertyDeclaration, PropertyId, SourcePropertyDeclaration};
use style::stylesheets::{CssRuleType, Origin, UrlExtraData};
use style_traits::ParsingMode;

/// `Ok(())` when `name: value` is a declaration Blitz understands.
pub fn check_declaration(name: &str, value: &str) -> Result<(), String> {
    let url = url::Url::parse("file:///").map_err(|e| e.to_string())?;
    let url_data = UrlExtraData::from(url);
    let mut context = ParserContext::new(
        Origin::Author,
        &url_data,
        Some(CssRuleType::Style),
        ParsingMode::DEFAULT,
        QuirksMode::NoQuirks,
        Default::default(),
        None,
        None,
        Default::default(),
    );
    let property_id = PropertyId::parse(name, &context)
        .map_err(|_| format!("unknown CSS property {name:?}"))?;
    let mut declaration = SourcePropertyDeclaration::default();
    let mut parser = Parser::new(value);
    PropertyDeclaration::parse_into(&mut declaration, property_id, &mut context, &mut parser)
        .map_err(|_| format!("invalid value for {name}: {value:?}"))?;
    if !parser.is_exhausted() {
        return Err(format!("invalid value for {name}: {value:?}"));
    }
    Ok(())
}
