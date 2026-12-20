"""Phase 5 demo: the <md> tag, element.markdown, safe mode and Dialog(markdown=True).

    python examples/dev/phase5/app.py
"""

from pathlib import Path

import htmldesk
from htmldesk import Dialog, EventType, Frame, Window, on

HERE = Path(__file__).parent

SAMPLE = """\
# Live preview

Type **markdown** on the left. Some `code`:

```rust
fn main() {
    println!("hello");
}
```

1. First
2. Second
   - nested *item*
3. Third

<span style="color: tomato">raw HTML</span> works unless **safe** is ticked.

> A quote. See [the other view](other.html).
"""


class Editor(Frame):
    """Controller of editor.html: the preview follows the text."""

    def setup(self):
        self["src"].value = SAMPLE
        self.refresh()

    def refresh(self):
        self["preview"].set_markdown(self["src"].value, safe=self["safe"].checked)

    @on(EventType.INPUT, "src")
    def edited(self, e):
        self.refresh()

    @on(EventType.CHANGE, "safe")
    def safe_changed(self, e):
        self.refresh()


class Demo(Window):
    controllers = {"editor.html": Editor}

    def __init__(self):
        super().__init__(HERE / "views", "index.html", title="htmldesk markdown", width=1000, height=680,
                         data={"version": "Phase 5"})

    @on(EventType.CLICK, "dialog")
    async def dialog(self, e):
        await Dialog(markdown=True, text="**Delete this note?**\n\nIt has `3` attachments.\n\n- the text\n- the pictures", title="Markdown dialog").show()

    @on(EventType.CLICK, "theme")
    def toggle_theme(self, e):
        dark = htmldesk.effective_theme() == "dark"
        htmldesk.set_theme("light" if dark else "dark")
        self["theme"].inner_text = "Dark" if dark else "Light"


if __name__ == "__main__":
    Demo()
    htmldesk.run()
