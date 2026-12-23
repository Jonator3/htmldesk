# First program

A task list in three steps: a view (HTML), a window class (Python), and `run()`. You need htmldesk
[installed](installation.md).
The finished program is in the repository
([`examples/first_app/`](https://github.com/Jonator3/htmldesk/tree/main/examples/first_app)).

## 1. The view

A view is an HTML file. `{{ ... }}` and `{% ... %}` are [templates](templates.md): the window fills them in
from the `data` you pass. Save as `views/index.html`:

```html
<!DOCTYPE html>
<html>
<head>
  <title>{{ title }}</title>
  <style>
    form { display: flex; gap: 8px; margin-bottom: 12px; }
    input[type=text] { flex: 1; }
    li.done { text-decoration: line-through; color: var(--muted); }
  </style>
</head>
<body>
  <h1>{{ title }}</h1>
  <form id="add-form">
    <input type="text" id="text" name="text" placeholder="New task">
    <button type="submit">{{ icons.add }} Add</button>
  </form>
  <ul id="tasks">
    {% for task in tasks %}<li>{{ task }}</li>{% endfor %}
  </ul>
  <p id="status">{{ tasks | length }} tasks</p>
  <button id="quit">{{ icons.close }} Quit</button>
</body>
</html>
```

`{{ icons.add }}` is one of the [default icons](icons.md).

No JavaScript and no `onclick`: the page is only structure and style. Give an `id` to every element
Python needs to reach. Colours such as `var(--muted)` come from the default theme
([Themes and settings](themes-settings.md)), so light and dark mode work without extra CSS.

## 2. The window class

Save as `app.py`, next to `views/`:

```python
from pathlib import Path

import htmldesk
from htmldesk import Dialog, EventType, Window, on

HERE = Path(__file__).parent


class Tasks(Window):
    def __init__(self):
        super().__init__(HERE / "views", "index.html", title="Tasks",
                         data={"title": "My tasks", "tasks": ["Try htmldesk"]})

    def update_status(self):
        count = len(self.query_selector_all("#tasks li"))
        self["status"].inner_text = f"{count} tasks"

    @on(EventType.SUBMIT, "add-form")
    def add(self, e):
        text = e.form_data["text"].strip()
        if text:
            item = self.create_element("li")
            item.inner_text = text
            self["tasks"].append_child(item)
            self["text"].value = ""
            self.update_status()

    @on(EventType.CLICK, selector="#tasks li")
    def toggle(self, e):
        e.current_target.class_list.toggle("done")

    @on(EventType.CLICK, "quit")
    async def quit(self, e):
        if await Dialog("Quit?", parent=self).show():
            htmldesk.quit()


if __name__ == "__main__":
    Tasks()
    htmldesk.run()
```

What each part does:

- `Window(views_dir, "index.html", data=...)` renders the view as a template and creates a window.
  Windows open when `htmldesk.run()` starts.
- `window["status"]` is the element with `id="status"`. `inner_text`, `value`, `class_list`, ... read and
  change it ([Elements and styles](elements.md)).
- `@on(EventType.SUBMIT, "add-form")` calls the method when the form with that id is submitted. Forms never
  navigate; `e.form_data` holds the typed values (`{"text": "..."}`).
- `@on(EventType.CLICK, selector="#tasks li")` is a *delegated* handler: it also covers list items added
  later. `e.current_target` is the matched `<li>`.
- An `async def` handler can `await`. `Dialog(...).show()` returns the answer (`True` for Yes) while the
  rest of the app stays responsive. `htmldesk.quit()` ends `run()`.

## 3. Run it

```bash
python app.py
```

Type a task and press Enter or click **Add**; click a task to cross it out; **Quit** asks first.

## Where to go next

- Look and layout: [Views and templates](templates.md), [Themes and settings](themes-settings.md).
- More interaction: [Events](events.md), [Elements and styles](elements.md).
- What works in HTML and CSS: [Supported HTML and CSS](html-css.md).
- Several screens: [Nested views and navigation](frames.md).
- Pop-ups and multiple windows: [Windows and dialogs](windows.md).
- Giving it to others: [Packaging your app](packaging.md).
