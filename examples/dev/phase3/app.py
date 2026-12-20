"""Phase 3 demo: the element API (tree, class_list, inline Style), and sound.

    python examples/dev/phase3/app.py

Click through the six cards. Section 5 plays small sounds from the sounds/ folder; section 6
plays the sounds of your desktop's own sound theme (and shows which ones the theme has).
"""

import time
from pathlib import Path

import htmldesk
from htmldesk import Dialog, EventType, Sound, SystemSound, Window, on, style
from htmldesk.style import Style

HERE = Path(__file__).parent
htmldesk.set_app_id("htmldesk.phase3demo")
htmldesk.set_app_dir(HERE)
htmldesk.set_dev(True)


class Demo(Window):
    def __init__(self):
        super().__init__(
            str(HERE / "views"), "main.html", title="htmldesk phase 3", width=900, height=980
        )
        self.selected = None
        self.removed = []
        self.counter = 3
        self.loop = Sound("sounds/loop.wav", loop=True, volume=0.6)
        self.chime = Sound("sounds/chime.wav")
        self.show_class_list()
        self.show_style(None)
        self.show_tree()
        self.show_focus()
        self.fill_system_sounds()
        self.show_sound()

    # --- 1. class_list ------------------------------------------------------------------
    def show_class_list(self):
        classes = self["swatch"].class_list
        self["cls-out"].inner_text = f"class_list = {list(classes)}   class_name = {self['swatch'].class_name!r}"

    @on(EventType.CLICK, "cls-round")
    def toggle_round(self, e):
        print("round is now", self["swatch"].class_list.toggle("round"))
        self.show_class_list()

    @on(EventType.CLICK, "cls-big")
    def toggle_big(self, e):
        self["swatch"].class_list.toggle("big")
        self.show_class_list()

    @on(EventType.CLICK, "cls-shadow")
    def toggle_border(self, e):
        self["swatch"].class_list.toggle("shadow")
        self.show_class_list()

    @on(EventType.CLICK, "cls-swap")
    def swap(self, e):
        done = self["swatch"].class_list.replace("big", "round")
        self.show_class_list()
        if not done:
            self["cls-out"].inner_text += "   ('big' was not set, nothing replaced)"

    # --- 2. Style -----------------------------------------------------------------------
    def show_style(self, error):
        bar = self["bar"]
        width = bar.get_bounding_client_rect().width
        text = f"style = {str(bar.style) or '(none)'}\nmeasured width = {width:.1f}px (grey box: 300px)"
        if error:
            text += f"\nrefused: {error}"
        self["style-out"].inner_text = text

    def apply_width(self, value):
        self["bar"].style = self["bar"].style.width(value)  # Style is immutable: assign the new one
        self.show_style(None)

    @on(EventType.CLICK, "w-1")
    def w1(self, e):
        self.apply_width(style.percent(50))

    @on(EventType.CLICK, "w-2")
    def w2(self, e):
        self.apply_width(style.percent(50) - style.pixel(10))

    @on(EventType.CLICK, "w-3")
    def w3(self, e):
        self.apply_width(style.percent(5) + style.pixel(5))

    @on(EventType.CLICK, "w-4")
    def w4(self, e):
        self.apply_width((style.percent(100) - style.pixel(20)) / 2)

    @on(EventType.CLICK, "w-5")
    def w5(self, e):
        self.apply_width(style.pixel(120) * 2)

    @on(EventType.CLICK, "w-bad")
    def bad(self, e):
        try:
            self["bar"].style = Style().color("notacolour")
        except ValueError as error:
            self.show_style(error)

    @on(EventType.CLICK, "w-clear")
    def clear(self, e):
        self["bar"].style = None
        self.show_style(None)

    # --- 3. tree ------------------------------------------------------------------------
    def show_tree(self, note=""):
        ul = self["items"]
        order = " > ".join(li.inner_text for li in ul.children)
        sel = self.selected.inner_text if self.selected else "-"
        self["tree-out"].inner_text = f"children: {order}\nselected: {sel}   removed: {len(self.removed)}   {note}"

    def new_item(self, text):
        li = self.create_element("li")
        li.inner_text = text
        li.class_list.add("fresh")
        return li

    def select(self, li):
        if self.selected is not None:
            self.selected.class_list.remove("selected")
        self.selected = li
        if li is not None:
            li.class_list.add("selected")

    @on(EventType.CLICK, selector="#items li")
    def clicked_item(self, e):
        self.select(e.current_target)
        self.show_tree()

    @on(EventType.CLICK, "t-add")
    def add(self, e):
        self.counter += 1
        self["items"].append_child(self.new_item(f"new {self.counter}"))
        self.show_tree()

    @on(EventType.CLICK, "t-top")
    def top(self, e):
        self.counter += 1
        ul = self["items"]
        ul.insert_before(self.new_item(f"new {self.counter}"), ul.first_element_child)
        self.show_tree()

    @on(EventType.CLICK, "t-up")
    def up(self, e):
        li = self.selected
        if li is not None and li.previous_element_sibling is not None:
            li.parent_element.insert_before(li, li.previous_element_sibling)
        self.show_tree()

    @on(EventType.CLICK, "t-down")
    def down(self, e):
        li = self.selected
        if li is not None and li.next_element_sibling is not None:
            after = li.next_element_sibling.next_element_sibling  # None = the end
            li.parent_element.insert_before(li, after)
        self.show_tree()

    @on(EventType.CLICK, "t-clone")
    def clone(self, e):
        if self.selected is not None:
            copy = self.selected.clone_node()
            copy.class_list.remove("selected")
            copy.inner_text = self.selected.inner_text + " (copy)"
            self.selected.parent_element.insert_before(copy, self.selected.next_element_sibling)
        self.show_tree()

    @on(EventType.CLICK, "t-replace")
    def replace(self, e):
        if self.selected is not None:
            old = self.selected
            self.counter += 1
            old.replace_with(self.new_item(f"replaced {self.counter}"))
            self.removed.append(old)  # replace_with only takes it out: it still exists
            self.select(None)
        self.show_tree()

    @on(EventType.CLICK, "t-remove")
    def remove(self, e):
        if self.selected is not None:
            gone = self.selected
            self.select(None)
            gone.remove()  # taken out, still usable (remove(destroy=True) would free it)
            self.removed.append(gone)
        self.show_tree()

    @on(EventType.CLICK, "t-restore")
    def restore(self, e):
        if self.removed:
            self["items"].append_child(self.removed.pop())
        self.show_tree("(an element that was removed can be added again)")

    # --- 4. focus -----------------------------------------------------------------------
    def show_focus(self, note=""):
        active = self.active_element
        name = active.id if active is not None else "nothing"
        save = self["f-save"]
        self["focus-out"].inner_text = (
            f"active_element: {name}\nSave disabled: {save.disabled}   {note}"
        )

    @on(EventType.CLICK, "f-1")
    def focus1(self, e):
        self["f1"].focus()
        self.show_focus()

    @on(EventType.CLICK, "f-2")
    def focus2(self, e):
        self["f2"].focus()
        self.show_focus()

    @on(EventType.CLICK, "f-blur")
    def blur(self, e):
        for field in (self["f1"], self["f2"]):
            field.blur()
        self.show_focus()

    @on(EventType.CLICK, "f-toggle")
    def toggle_disabled(self, e):
        save = self["f-save"]
        save.disabled = not save.disabled
        self.show_focus()

    # FOCUS and BLUR do not bubble: listen on the fields themselves, not on a parent
    @on([EventType.FOCUS, EventType.BLUR], "f1")
    def focus_changed_1(self, e):
        self.show_focus(f"({e.type.name} on {e.target.id})")

    @on([EventType.FOCUS, EventType.BLUR], "f2")
    def focus_changed_2(self, e):
        self.show_focus(f"({e.type.name} on {e.target.id})")

    # --- 5. app sounds ------------------------------------------------------------------
    def show_sound(self, note=""):
        loop = "playing" if self.loop.playing else "paused" if self.loop.paused else "stopped"
        self["sound-out"].inner_text = (
            f"audio: {htmldesk.audio_info()}   master volume: {htmldesk.get_volume():.1f}   "
            f"loop: {loop}   {note}"
        )

    @on(EventType.CLICK, "s-click")
    def click(self, e):
        try:
            htmldesk.play_sound("sounds/click.wav")
        except htmldesk.SoundError as error:
            self.show_sound(f"({error})")

    @on(EventType.CLICK, "s-chime")
    async def chime_done(self, e):
        start = time.perf_counter()
        try:
            self.chime.play()
        except htmldesk.SoundError as error:
            self.show_sound(f"({error})")
            return
        self.show_sound("chime playing...")
        await self.chime.finished  # waits without blocking the window
        self.show_sound(f"chime finished after {time.perf_counter() - start:.2f} s (length {self.chime.duration:.2f} s)")

    @on(EventType.CLICK, "s-loop")
    def play_loop(self, e):
        try:
            self.loop.play()
        except htmldesk.SoundError as error:
            self.show_sound(f"({error})")
            return
        self.show_sound()

    @on(EventType.CLICK, "s-pause")
    def pause_loop(self, e):
        self.loop.pause()
        self.show_sound()

    @on(EventType.CLICK, "s-stop")
    def stop_loop(self, e):
        self.loop.stop()
        self.show_sound()

    @on(EventType.CLICK, "s-down")
    def quieter(self, e):
        htmldesk.set_volume(max(0.0, round(htmldesk.get_volume() - 0.2, 1)))
        self.show_sound()

    @on(EventType.CLICK, "s-up")
    def louder(self, e):
        htmldesk.set_volume(min(1.0, round(htmldesk.get_volume() + 0.2, 1)))
        self.show_sound()

    # --- 6. system sounds ---------------------------------------------------------------
    def fill_system_sounds(self):
        self["sys-info"].inner_text = (
            f"sound theme: {htmldesk.system_sound_theme()}   "
            f"event sounds on: {htmldesk.system_sounds_enabled()}   audio: {htmldesk.audio_info()}"
        )
        box = self["sys"]
        for sound in SystemSound:
            found = htmldesk.find_system_sound(sound)
            button = self.create_element("button")
            button.set_attribute("data-sound", sound.value)
            if found is None:
                button.class_list.add("missing")
                button.inner_text = f"{sound.value}: not in theme"
            else:
                button.inner_text = f"{sound.value}: {found.name}"
            box.append_child(button)

    @on(EventType.CLICK, selector="#sys button")
    def play_one(self, e):
        name = e.current_target.get_attribute("data-sound")
        played = htmldesk.play_system_sound(name)
        self["dialog-out"].inner_text = f"play_system_sound({name!r}) -> {played}"

    async def ask(self, text, **options):
        answer = await Dialog(text, parent=self, **options).show()
        self["dialog-out"].inner_text = f"answer: {answer!r}"

    @on(EventType.CLICK, "d-warn")
    async def warn(self, e):
        await self.ask("This might delete things. Continue?", sound=SystemSound.WARNING, title="Careful")

    @on(EventType.CLICK, "d-err")
    async def error(self, e):
        await self.ask("The file could not be saved.", buttons={"OK": True}, sound=SystemSound.ERROR, title="Error")

    @on(EventType.CLICK, "d-quiet")
    async def quiet(self, e):
        await self.ask("No sound for this one.", sound=False)

    @on(EventType.CLICK, "d-default")
    async def default(self, e):
        await self.ask("Plain question?")


Demo()
htmldesk.run()
