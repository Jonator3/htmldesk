//! htmldesk patch: list markers that Blitz drew as an empty box.

const LATIN: [char; 26] = [
    'a', 'b', 'c', 'd', 'e', 'f', 'g', 'h', 'i', 'j', 'k', 'l', 'm', 'n', 'o', 'p', 'q', 'r', 's',
    't', 'u', 'v', 'w', 'x', 'y', 'z',
];
const GREEK: [char; 24] = [
    'α', 'β', 'γ', 'δ', 'ε', 'ζ', 'η', 'θ', 'ι', 'κ', 'λ', 'μ', 'ν', 'ξ', 'ο', 'π', 'ρ', 'σ', 'τ',
    'υ', 'φ', 'χ', 'ψ', 'ω',
];
const ROMAN: [(usize, &str); 13] = [
    (1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"),
    (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i"),
];

/// a, b, ... z, aa, ab, ...
fn alphabetic(index: usize, symbols: &[char]) -> String {
    let mut digits = Vec::new();
    let mut rest = index + 1;
    while rest > 0 {
        rest -= 1;
        digits.push(symbols[rest % symbols.len()]);
        rest /= symbols.len();
    }
    digits.iter().rev().collect()
}

fn roman(mut number: usize) -> String {
    // Roman numerals end at 3999
    if !(1..4000).contains(&number) {
        return number.to_string();
    }
    let mut out = String::new();
    for (value, digit) in ROMAN {
        while number >= value {
            out.push_str(digit);
            number -= value;
        }
    }
    out
}

/// The marker text of the item at `index` (from 0). Unknown styles count in decimal.
pub(super) fn marker(style: &str, index: usize) -> String {
    let text = match style {
        "lower-alpha" | "lower-latin" => alphabetic(index, &LATIN),
        "upper-alpha" | "upper-latin" => alphabetic(index, &LATIN).to_ascii_uppercase(),
        "lower-greek" => alphabetic(index, &GREEK),
        "lower-roman" => roman(index + 1),
        "upper-roman" => roman(index + 1).to_ascii_uppercase(),
        "decimal-leading-zero" => format!("{:02}", index + 1),
        _ => (index + 1).to_string(),
    };
    format!("{text}. ")
}
