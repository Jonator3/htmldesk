"""docs/html-css.md: what it says works changes the picture, and what it says is missing does not.

A failure in ``test_missing`` is good news: the engine learned something. Then correct the page and this list.
"""

import unittest

from htmldesk import Window
from htmldesk.testing import AppTestCase

BOX = '<div id="w"><div id="t">Hello <b>big</b> world, some text</div><div id="s">second</div></div>'
STYLE = "body{background:#fff;margin:10px}#w{width:220px}#t{background:#cde;border:2px solid #345}#s{background:#fdc}"


def css(rule, before="", html=BOX):
    return (before + rule, html), (before, html)


def element(html):
    return ("", html), ("", "")


FLEX = "#w{display:flex;height:120px}#t{width:60px}"
GRID = "#w{display:grid;grid-template-columns:80px 80px}"
FIELD = "<input>"

WORKS = {
    # layout
    "flex gap": css("#w{gap:20px}", FLEX),
    "flex justify-content": css("#w{justify-content:center}", FLEX),
    "flex align-items": css("#w{align-items:center}", FLEX),
    "flex order": css("#t{order:2}", FLEX),
    "inline-flex": css("b{display:inline-flex;width:80px;background:red}", "b{background:red}"),
    "grid fr": css("#w{grid-template-columns:1fr 3fr}", GRID),
    "grid areas": css('#w{grid-template-areas:"b a"}#t{grid-area:a}#s{grid-area:b}', GRID),
    "grid span": css("#t{grid-column:span 2}", GRID),
    "position absolute": css("#s{position:absolute;right:5px;bottom:5px}"),
    "position fixed": css("#s{position:fixed;top:100px}"),
    "float": css("#t{float:right}", "#t{width:60px}"),
    "aspect-ratio": css("#t{aspect-ratio:1}", "#t{width:90px}"),
    "overflow hidden": css("#t{overflow:hidden}", "#t{height:10px}#s{display:none}"),
    "calc": css("#t{width:calc(100% - 60px)}"),
    "clamp": css("#t{width:clamp(20px,30%,90px)}"),
    "rem": css("#t{width:5rem}"),
    "vh": css("#t{height:20vh}"),
    "border-collapse": css("table{border-collapse:collapse}", "td{border:2px solid red}", "<table><tr><td>a<td>b</table>"),
    # text
    "text-align": css("#t{text-align:center}"),
    "letter-spacing": css("#t{letter-spacing:3px}"),
    "text-shadow": css("#t{text-shadow:2px 2px 3px red}"),
    "wavy underline": css("#t{text-decoration:underline wavy red}", "#t{text-decoration:underline red}"),
    "small-caps": css("#t{font-variant:small-caps}"),
    "list-style-type": css("ul{list-style-type:square}", "", "<ul><li>a</ul>"),
    "attr()": css("#t::before{content:attr(id)}"),
    # effects
    "conic gradient": css("#t{background:conic-gradient(red,blue)}"),
    "background-clip text": css("#t{background-clip:text}", "#t{background:linear-gradient(red,blue);color:transparent}"),
    "inset shadow": css("#t{box-shadow:inset 0 0 8px red}"),
    "mask-image": css("#t{mask-image:linear-gradient(black,transparent)}"),
    "clip-path": css("#t{clip-path:circle(30%)}"),
    "mix-blend-mode": css("#s{mix-blend-mode:multiply}", "#s{margin-top:-20px}"),
    "rotate": css("#t{transform:rotate(10deg)}"),
    "zoom": css("#t{zoom:1.5}"),
    "color-mix": css("#t{color:color-mix(in srgb,red,blue)}"),
    "light-dark": css("#t{color:light-dark(red,blue)}"),
    # selectors and rules
    "nesting": css("#w{& #s{color:red}}"),
    "nth-child": css("#w > :nth-child(2n){color:red}"),
    "last-child": css("#w > :last-child{color:red}"),
    "is, not": css("#w > :is(:not(#t)){color:red}"),
    "attribute": css("[id=s]{color:red}"),
    "variables": css(":root{--c:red}#s{color:var(--c)}"),
    "media": css("@media (min-width:100px){#s{color:red}}"),
    "supports": css("@supports (display:grid){#s{color:red}}"),
    "layer": css("@layer a{#w{padding:9px}}"),
    # elements
    "checkbox": element("<input type=checkbox>"),
    "radio": element("<input type=radio>"),
    "textarea": element("<textarea></textarea>"),
    "file input": element("<input type=file>"),
    "svg": element('<svg width=40 height=40><circle cx=20 cy=20 r=18 fill="red"/></svg>'),
    "reset without value": element("<input type=reset>"),
    "svg text": (("", "<svg width=90 height=40><text x=5 y=20>hi</text></svg>"), ("", "<svg width=90 height=40></svg>")),
    "list counters": css("ul{list-style-type:upper-roman}", "ul{list-style-type:decimal}", "<ul><li>a</ul>"),
    "dialog open": element("<dialog open>x</dialog>"),
    "details open": (("", "<details open><summary>a</summary><p>b</p></details>"), ("", "<details><summary>a</summary><p>b</p></details>")),
    "required": css("input:required{background:red !important}", "", "<input required>"),
    "read-write": css("input:read-write{background:red !important}", "", "<input>"),
    "placeholder-shown": css("input:placeholder-shown{background:red !important}", "", "<input placeholder=x>"),
    "placeholder": (("", "<input placeholder=x>"), ("", FIELD)),
    "alt": (("", "<img src=none.png alt=x>"), ("", "<img src=none.png>")),
    "read-only": css("input:read-only{background:red !important}", "", "<input readonly>"),
    "select": element("<select><option>one</select>"),
    "progress": element("<progress value=.5></progress>"),
    "meter": element("<meter value=.5></meter>"),
    "caption": (("", "<table><caption>c</caption><tr><td>a</table>"), ("", "<table><tr><td>a</table>")),
    "range": element("<input type=range>"),
    "range value": (("", "<input type=range value=10>"), ("", "<input type=range value=90>")),
    "color field": (("", "<input type=color value='#ff0000'>"), ("", "<input type=color value='#0000ff'>")),
    "date hint": (("", "<input type=date>"), ("", FIELD)),
    "multiple select": element("<select multiple><option>one<option>two</select>"),
    "meter pseudo class": css("meter:-moz-meter-optimum{background:red !important}", "", "<meter value=.5></meter>"),
}

MISSING = {
    "::placeholder": css("input::placeholder{color:red}", "", "<input placeholder=xxxx>"),
    # layout
    "columns of text": css("#w{columns:2}", "", '<div id="w">' + "word " * 40 + "</div>"),
    "subgrid": css("#t{grid-template-columns:subgrid}", GRID + "#t{grid-column:span 2;display:grid}"),
    "shape-outside": css("b{shape-outside:circle()}", "b{float:left;width:50px;height:50px}"),
    # text
    "writing-mode": css("#t{writing-mode:vertical-rl}"),
    "ellipsis": css("#t{text-overflow:ellipsis}", "#t{width:60px;overflow:hidden;white-space:nowrap}"),
    "tab-size": css("#t{tab-size:20}", "#t{white-space:pre}", '<div id="t">a\tb</div>'),
    "counter": css('#t::before{counter-increment:n;content:counter(n) "x"}', '#t::before{content:"x"}'),
    "list-style-image": css("ul{list-style-image:linear-gradient(red,blue)}", "", "<ul><li>a</ul>"),
    # effects
    "filter": css("#t{filter:grayscale(1)}"),
    "border-image": css("#t{border-image:linear-gradient(red,blue) 1}"),
    "background-blend-mode": css("#t{background-blend-mode:multiply}", "#t{background:linear-gradient(red,blue),lime}"),
    "3D transform": css("#t{transform:rotateY(60deg)}"),
    "accent-color": css("input{accent-color:red}", "", "<input type=checkbox checked>"),
    "appearance": css("input{appearance:none}", "", "<input type=checkbox checked>"),
    # selectors and rules
    "has": css("#w:has(b){background:red;padding:9px}"),
    "container": css("@container (min-width:100px){#s{color:red}}", "#w{container-type:inline-size}"),
    "scope": css("@scope (#w){#s{color:red}}"),
    "marker": css("li::marker{color:red}", "", "<ul><li>a</ul>"),
    "first-letter": css("#t::first-letter{color:red}"),
    "first-line": css("#t::first-line{color:red}"),
    # elements and attributes
    "video": element("<video width=60 height=30></video>"),
    "canvas": element("<canvas width=60 height=30></canvas>"),
}


class HtmlCssTest(AppTestCase):
    size = (320, 240)

    def picture(self, rules, html):
        window = Window(html=f"<!DOCTYPE html><html><head><style>{STYLE}{rules}</style></head><body>{html}</body></html>")
        self.settle()
        data = self.screenshot(window)
        window.close()
        self.settle()
        return data

    def changes(self, pair):
        return self.picture(*pair[0]) != self.picture(*pair[1])

    def test_works(self):
        for name, pair in WORKS.items():
            with self.subTest(name):
                self.assertTrue(self.changes(pair), f"{name} has no effect")

    def test_missing(self):
        for name, pair in MISSING.items():
            with self.subTest(name):
                self.assertFalse(self.changes(pair), f"{name} has an effect now: update docs/html-css.md")

    def test_transition_and_keyframes(self):
        win = Window(html="""<style>@keyframes k{from{margin-left:0}to{margin-left:100px}}
            #a{width:20px;animation:k 2s linear infinite} #b{width:20px;transition:width 1s linear} #b.x{width:220px}</style>
            <div id=a>a</div><div id=b>b</div>""")
        self.settle()
        start = win["a"].get_bounding_client_rect().x
        win["b"].class_list.add("x")
        self.advance(0.5)
        self.assertGreater(win["a"].get_bounding_client_rect().x, start + 10)
        self.assertTrue(50 < win["b"].get_bounding_client_rect().width < 200)

    def test_sticky_scrolls_away(self):
        win = Window(html="""<div id=box style="height:60px;overflow:auto"><div id=h style="position:sticky;top:0">h</div>
            <div style="height:300px">x</div></div>""")
        win["box"].scroll_top = 50
        self.settle()
        self.assertLess(win["h"].get_bounding_client_rect().y, 0)


if __name__ == "__main__":
    unittest.main()
