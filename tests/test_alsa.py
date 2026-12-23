"""libasound comes from the system and is loaded only when a sound is played on a real device."""

import ctypes
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SOUND = Path(__file__).parent.parent / "examples" / "dev" / "phase3" / "sounds" / "chime.wav"
LOADED = "'libasound' in open('/proc/self/maps').read()"

# "Speakers" that write what they are given to a file
CONFIG = """
pcm.!default {{ type plug slave.pcm speakers }}
pcm.speakers {{ type file slave.pcm nothing file "{out}" format raw }}
pcm.nothing {{ type null }}
ctl.!default {{ type hw card 0 }}
"""


def run(code, **env):
    keep = {k: v for k, v in os.environ.items() if k != "HTMLDESK_AUDIO"}
    done = subprocess.run([sys.executable, "-c", code], env={**keep, **env}, capture_output=True, text=True, timeout=60)
    if done.returncode:
        raise AssertionError(done.stderr)
    return done.stdout.split()


class AlsaTest(unittest.TestCase):
    def test_not_loaded_without_sound(self):
        self.assertEqual(run(f"import htmldesk; print({LOADED})"), ["False"])

    def test_plays_through_the_systems_library(self):
        try:
            ctypes.CDLL("libasound.so.2")
        except OSError:
            self.skipTest("ALSA is not installed")
        with tempfile.TemporaryDirectory() as folder:
            out, config = Path(folder, "out.raw"), Path(folder, "asound.conf")
            config.write_text(CONFIG.format(out=out))
            got = run(
                "import time, htmldesk\n"
                f"htmldesk.play_sound({str(SOUND)!r}, anywhere=True)\n"
                "time.sleep(0.5)\n"
                f"print(htmldesk.audio_info(), {LOADED})",
                ALSA_CONFIG_PATH=str(config),
            )
            self.assertEqual(got, ["device", "True"])
            with out.open("rb") as file:
                self.assertTrue(any(file.read(4_000_000)), "only silence was played")


if __name__ == "__main__":
    unittest.main()
