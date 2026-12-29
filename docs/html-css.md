# Supported HTML and CSS

htmldesk draws with [Blitz](https://github.com/DioxusLabs/blitz), not with a browser. This page says what works
and what does not. Everything here was tried with htmldesk 0.5 to 0.7 and the CPU renderer by looking at
pictures with and without the feature. What is not listed was not tried: test it, for example with a
[screenshot](testing.md#screenshots).

Features that are missing are ignored without a message, also in dev mode. An unknown CSS property or selector
only drops its own declaration or rule.

## HTML elements

| Group | Works |
|---|---|
| Structure | `div`, `span`, `p`, `h1`-`h6`, `section`, `article`, `header`, `footer`, `nav`, `main`, `aside`, `address`, `blockquote`, `pre`, `hr`, `br`, `figure`, `figcaption`, `center`; unknown tags act like `span` |
| Text | `b`, `strong`, `i`, `em`, `u`, `ins`, `s`, `del`, `mark`, `small`, `sub`, `sup`, `code`, `samp`, `var`, `cite`, `dfn`, `abbr` |
| Lists | `ul`, `ol` (with `start`), `li`, `dl`, `dt`, `dd` |
| Tables | `table`, `caption`, `thead`, `tbody`, `tfoot`, `tr`, `th`, `td`, `colspan`, `rowspan` |
| Links and media | `a` ([rules](frames.md#links)), `img`, inline `svg`, `iframe` ([nested views](frames.md)) |
| Forms | `form`, `label`, `button`, `textarea`, `output`, `fieldset`, `legend`, `select`, `option`, `optgroup`, `progress`, `meter`, `input` (below) |
| Other | `details` and `summary`, `dialog open`, `style`, `link rel="stylesheet"`, [`md`](markdown.md) |

| `<input type="...">` | |
|---|---|
| `text`, `password`, `email`, `search` | text fields |
| `number` | takes only digits, `.`, `+`, `-` and `e`; Up and Down change it by `step` within `min` and `max` (no spinner buttons) |
| `checkbox`, `radio` | work, radio buttons of one `name` as a group |
| `submit`, `reset`, `button`, `file` | work. `submit` and `reset` have a label of their own, `button` needs a `value` |
| `range` | a slider: drag, click or use the arrow keys, Page Up/Down, Home and End; `min`, `max`, `step` |
| `color`, `date`, `time` | text fields (no pickers) for `#rrggbb` with a swatch, `YYYY-MM-DD` and `HH:MM` |

### Controls

- `<select>`: a list opens on click. It works with the mouse, the arrow keys, Home, End, Enter, Escape and by
  typing the first letters. `multiple` shows the list in place. The closed box is 160px wide unless CSS says
  otherwise, and the open list takes its colours from the `<select>`: single options cannot be styled.
- `<progress value max>` without `value` shows an empty bar.
- `<meter>`: `min`, `max`, `low`, `high`, `optimum`; style the three colours with `:-moz-meter-optimum`,
  `:-moz-meter-sub-optimum` and `:-moz-meter-sub-sub-optimum`.
- `title` shows a tooltip after half a second of hovering, or with keyboard focus.

### Not available

| Missing | Instead |
|---|---|
| `<datalist>` | a `<select>` |
| `<video>`, `<audio>`, `<canvas>`, `<picture>`, `srcset` | `<img>`, [sound](sound.md), inline SVG |
| `<script>`, `on...=` attributes | [Python handlers](events.md). Dev mode warns about both |
| `<q>` quotation marks, `<ol type>`, `<ol reversed>`, `<table border>`, `<bdo>`, `<ruby>` layout, MathML | write the marks, use CSS (`list-style-type`, `border`) |

### Form attributes

| Attribute | Effect |
|---|---|
| `readonly` | the user can select and copy, not change |
| `maxlength` | typed and pasted text is cut at this many characters |
| `disabled` | also on a `<fieldset>`, except for the controls in its first `<legend>` |
| `placeholder` | shown pale while the field is empty. It has the text's colour: `::placeholder` cannot style it |
| `required`, `min`, `max` | [checked before `SUBMIT`](events.md#form-rules) |
| `alt` | the text of a picture that could not be loaded, on one line |

`value` set from Python is not limited by `readonly`, `maxlength` or `type="number"`.

Attributes without effect: `pattern`, `minlength`, `contenteditable`, and the format of
`type="email"`.

`autofocus` works, also after `navigate()`.

## CSS

### Layout

| Works | Does not |
|---|---|
| `display`: `block`, `inline`, `inline-block`, `flex`, `inline-flex`, `grid`, `list-item`, `contents`, `none`, tables | `columns`: whole blocks are spread over columns, but running text is not |
| flexbox: direction, wrap, `justify-content`, `align-*`, `gap`, `order`, `flex` | |
| grid: `fr`, `repeat()`, `minmax()`, `auto-fit`, areas, named lines, `span`, `grid-auto-flow`, `gap`, `place-items` | `subgrid` |
| `position: relative`, `absolute`, `fixed`, `inset`, `z-index` | `position: sticky`; `position: relative` on inline text |
| `float`, `clear` | `shape-outside` |
| `width`, `height`, `min-*`, `max-*`, `box-sizing`, `aspect-ratio`, `margin` (`auto`, negative, collapsing), `padding`, logical properties | `resize` |
| `overflow`: `hidden`, `auto`, `scroll` | scrollbar styling (`scrollbar-width`, `scrollbar-gutter`) |
| `table-layout`, `border-collapse`, `border-spacing`, `vertical-align`, `caption-side` | |
| units `px`, `em`, `rem`, `%`, `ch`, `vw`, `vh`, `dvh`; `calc()`, `min()`, `max()`, `clamp()`, `min-content`, `max-content`, `fit-content` | |

### Text

| Works | Does not |
|---|---|
| `font-family`, `@font-face` (files in the views folder), `font-size`, `font-weight`, `font-style`, `small-caps`, `font-feature-settings` | `writing-mode` |
| `line-height`, `letter-spacing`, `word-spacing`, `text-align`, `text-indent`, `text-transform`, `direction` | `hyphens`, `&shy;`, `tab-size`, `text-wrap: balance` |
| `text-decoration` (line, style, colour, thickness, offset), `text-shadow` | |
| `white-space`, `overflow-wrap`, `word-break` | `text-overflow: ellipsis`, `line-clamp` (long text is just cut off) |
| `list-style-type`: `disc`, `circle`, `square`, `decimal`, `decimal-leading-zero`, `lower-alpha`, `upper-alpha`, `lower-latin`, `upper-latin`, `lower-roman`, `upper-roman`, `lower-greek`, `none`, or a text such as `"- "`; `list-style-position` | `@counter-style`; other types count in `decimal`; `list-style-image`, `quotes` |

The bundled fonts have the weights regular and bold.

### Colours, backgrounds, effects

| Works | Does not |
|---|---|
| names, hex, `rgb()`, `hsl()`, `oklch()`, `color-mix()`, `light-dark()`, relative colours, `currentColor` | |
| `background`: colour, pictures, several layers, size, position, repeat, clip (also `text`); linear, radial, conic and repeating gradients | `background-blend-mode` |
| `border` (all styles), `border-radius`, `outline`, `outline-offset`, `box-shadow` (also `inset`) | `border-image` |
| `opacity`, `visibility`, `mix-blend-mode`, `clip-path`, `mask-image`, `object-fit`, `object-position`, `zoom` | `filter` |
| `transform` in 2D, `transform-origin`, `translate`, `rotate`, `scale` | 3D transforms |
| `pointer-events: none` | `accent-color`, `appearance`, `caret-color` |

### Selectors and rules

| Works | Does not |
|---|---|
| tags, classes, ids, attributes, `>`, `+`, `~`, nesting with `&` | `:has()` |
| `:hover`, `:active`, `:focus`, `:focus-visible`, `:focus-within`, `:checked`, `:disabled`, `:enabled`, `:required`, `:optional`, `:read-only`, `:read-write`, `:placeholder-shown`, `:-moz-meter-*`, `:invalid` and `:user-invalid` (only after a rejected submit), `:link` | `:valid`, `:default`, `:target`, `:lang()` |
| `:first-child`, `:last-child`, `:nth-child()`, `:nth-last-child()`, `:only-child`, `:last-of-type`, `:empty`, `:not()`, `:is()`, `:where()`, `:root` | `:nth-child(... of ...)` |
| `::before`, `::after` with text and `attr()` | counters (`counter()` is empty), `::placeholder`, `::marker`, `::first-line`, `::first-letter`; `content: url()` |
| variables (`var()`), `@property`, `!important`, `all` | |
| `@media` (width, orientation, `prefers-color-scheme`), `@supports`, `@layer`, `@import` (local files) | `@container`, `@scope` |

For light and dark, prefer the [theme variables](themes-settings.md): they also follow `set_theme()`.

### Transitions and animations

`transition` and `@keyframes` work and draw at most 60 frames a second. Each frame redraws the whole window, so for
long or endless movement [`animate()`](animation.md) is the cheaper choice.

## Pictures

PNG, JPEG, WebP, SVG and GIF, moving ones included ([details](animation-images.md#images)).

Next: [Events](events.md).
