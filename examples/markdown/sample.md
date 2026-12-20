# Markdown feature tour

Edit this text: the preview on the right updates with every key. Everything below is supported.

## Text

Plain text with *italic*, **bold**, ***bold italic***, ~~strikethrough~~ and `inline code`.
A hard line break follows this line with two spaces  
and this is the next line. Escape characters with a backslash: \*not italic\*.

Headings go from `#` to `######`:

### Level 3
#### Level 4
##### Level 5
###### Level 6

---

## Lists

- Unordered item
- Another item
  - Nested item
    - Deeper still
- Last item

1. First
2. Second
   1. Nested ordered
   2. Another
3. Third

### Task list

- [x] Tables
- [x] Alerts
- [ ] Math (not supported)
- [ ] Emoji shortcodes (not supported)

### Description list

Term one
: The first definition.

Term two
: The second definition.

## Links

[A link to another document](second.md) opens that file in the editor (the preview has the flag
`no_navigation`, so the link does not change the view; it only fires `LINK_CLICKED`, and this app loads the
file). *Alt+Left* or the back button return. An autolink: https://example.com (not opened: nothing loads
from outside), and a heading anchor [to the tables](#tables) (anchors do nothing yet).

### External links and images

This preview has the flag `allow_external_links`, so web links work after a confirmation:
[the Rust language](https://www.rust-lang.org/) opens a dialog that shows the address, and your
default browser only starts if you press *Open*.

External images are never loaded by themselves. A warning with a *Load image* button takes their place:

![An external image](https://www.rust-lang.org/static/images/rust-logo-blk.svg)

## Quotes and alerts

> A block quote.
>
> > A nested quote.

> [!NOTE]
> Useful information.

> [!TIP]
> A helpful hint.

> [!IMPORTANT]
> Key information.

> [!WARNING]
> Needs attention.

> [!CAUTION]
> Risk of a bad outcome.

## Code

Inline `code` and fenced blocks with highlighting:

```python
import htmldesk

class Notes(htmldesk.Window):
    @htmldesk.on(htmldesk.EventType.CLICK, "save")
    def save(self, e):
        self["status"].inner_text = f"Saved {len(self.items)} items"  # a comment
```

```rust
fn main() {
    let numbers: Vec<u32> = (1..=5).collect();
    println!("sum = {}", numbers.iter().sum::<u32>());
}
```

```html
<button id="save" class="primary">Save</button>
```

```css
.card { padding: 8px 12px; border-radius: 8px; color: var(--fg); }
```

```json
{"name": "htmldesk", "phases": [0, 1, 2, 3, 4, 5], "ready": true}
```

```bash
maturin develop --release && python examples/markdown/app.py
```

```
a block without a language is not highlighted
```

    An indented code block (four spaces).

## Tables

| Left | Center | Right |
|:-----|:------:|------:|
| a    |   b    |     c |
| **bold** | `code` | ~~gone~~ |
| 1    |   2    |     3 |

## Footnotes

A sentence with a footnote.[^1] And another one.[^note]

[^1]: The first footnote text.
[^note]: A named footnote, with **formatting**.

## Raw HTML

<span style="color: tomato">Coloured text</span> and <kbd>Ctrl</kbd> + <kbd>S</kbd> work as HTML.
Tick **safe** above to show them as plain text instead.

<details>
<summary>Is a details block shown?</summary>
It depends on the engine: Blitz may show it open.
</details>
