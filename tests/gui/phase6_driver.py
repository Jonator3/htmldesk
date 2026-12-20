"""Drives phase6_app.py (examples/dev/phase6) in a real window: animations through the real loop, plus screenshots.

Needs a display (run it under ``xvfb-run``); see run.sh. Screenshots go to $SHOT_DIR (default: not taken).
"""

import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

if not os.environ.get("DISPLAY"):
    print("SKIP: needs a display (run under xvfb-run)")
    sys.exit(77)

HERE = Path(__file__).parent
SHOT_DIR = os.environ.get("SHOT_DIR")
IMPORT = shutil.which("import")

lines = queue.Queue()
proc = subprocess.Popen([sys.executable, str(HERE / "phase6_app.py")], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
threading.Thread(target=lambda: [lines.put(l.rstrip("\n")) for l in proc.stdout], daemon=True).start()

checks, failed, seen = 0, 0, []
end = time.time() + 60
done = False
while time.time() < end and not done:
    try:
        line = lines.get(timeout=0.2)
    except queue.Empty:
        if proc.poll() is not None:
            break
        continue
    seen.append(line)
    if line.startswith("CHECK "):
        checks += 1
        ok = " ok" in line.split(" ", 3)[2:3][0:1] or line.split(" ")[2] == "ok"
        print(("PASS  " if ok else "FAIL  ") + line[6:])
        failed += 0 if ok else 1
    elif line.startswith("SHOT ") and SHOT_DIR and IMPORT:
        subprocess.run([IMPORT, "-window", "root", str(Path(SHOT_DIR) / f"p6_{line[5:]}.png")])
    elif line == "DONE":
        done = True
    elif line.startswith(("Traceback", "  File", "RuntimeError", "ValueError", "TypeError", "AttributeError")):
        print("OUTPUT", line)

try:
    proc.wait(timeout=10)
except subprocess.TimeoutExpired:
    proc.kill()
if not done:
    print("FAIL  script did not finish; last output:", seen[-10:])
    sys.exit(1)
print(f"{checks - failed}/{checks} checks passed")
sys.exit(1 if failed else 0)
