"""Counts the frames of an animating window and checks that it still reports a resize.

Needs a display (run it under ``xvfb-run``); see run.sh.
"""

import os
import threading
import time

import htmldesk
from htmldesk import EventType, Window

PAGE = """<style>@keyframes k{to{margin-left:100px}} #a{width:20px;animation:k 1s linear infinite}
#b{height:20px}</style><div id="a">a</div><div id="b">b</div>"""
SECONDS = 2.0

window = Window(html=PAGE, width=400, height=300)
results, sizes = [], []
window["b"].add_event_listener(EventType.RESIZE, lambda e: sizes.append(e.height))


def check(name, ok):
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + name, flush=True)


def frame_log():
    # The log belongs to the thread that draws
    box, done = [], threading.Event()
    htmldesk.call_soon_threadsafe(lambda: (box.extend(htmldesk.frame_log()), done.set()))
    done.wait(5)
    return box


def script():
    time.sleep(1.5)
    frame_log()
    time.sleep(SECONDS)
    rate = len(frame_log()) / SECONDS
    check(f"an animation runs smoothly but not faster than 60 fps ({rate:.0f})", 30 <= rate <= 65)
    check("adding a RESIZE listener sends nothing", sizes == [])
    htmldesk.call_soon_threadsafe(lambda: setattr(window["b"], "style", "height:50px"))
    time.sleep(0.5)
    check(f"a real window reports the resize of an element ({sizes})", sizes == [50])
    print(f"\n{sum(results)} of {len(results)} checks passed", flush=True)
    os._exit(0 if all(results) else 1)


threading.Thread(target=script, daemon=True).start()
htmldesk.run()
