#!/usr/bin/env python3
"""Offline checks of the Wayland UI tests' layout helpers (pos, geom, apart
in xfce4-settings-ui/run-wl.sh), against sample wlr-randr output.

A helper that prints the same thing for two outputs when wlr-randr lists
neither (it failed, or the compositor is gone) turns every check comparing
two outputs into a pass. These cases pin that down without Docker.
"""
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

RUN_WL = Path(__file__).resolve().parent / "xfce4-settings-ui" / "run-wl.sh"

# wlr-randr's output for the default layout (C at 0,0, A at 1680,0, B at
# 3600,0); a disabled output has no mode marked current and no Position line
OUTPUT = """\
HEADLESS-1 "Headless output 1"
  Enabled: yes
  Modes:
    1920x1080 px, 60.000000 Hz (current)
  Position: 3600,0
  Transform: normal
  Scale: 1.000000
HEADLESS-2 "Headless output 2"
  Enabled: yes
  Modes:
    1920x1080 px, 60.000000 Hz (current)
  Position: 1680,0
  Transform: normal
  Scale: 1.000000
HEADLESS-3 "Headless output 3"
  Enabled: yes
  Modes:
    1680x1200 px, 60.000000 Hz (current)
  Position: 0,0
  Transform: normal
  Scale: 1.000000
"""

DISABLED_1 = OUTPUT.replace(
    "  Enabled: yes\n  Modes:\n    1920x1080 px, 60.000000 Hz (current)\n  Position: 3600,0\n"
    "  Transform: normal\n  Scale: 1.000000\nHEADLESS-2",
    "  Enabled: no\n  Modes:\n    1920x1080 px, 60.000000 Hz\nHEADLESS-2", 1)


def helpers():
    """The helper definitions from run-wl.sh, one line each."""
    text = RUN_WL.read_text()
    lines = [l for l in text.splitlines() if re.match(r"^(pos|geom|apart)\(\) \{", l)]
    assert len(lines) == 3, lines
    return "\n".join(lines)


class LayoutHelpers(unittest.TestCase):
    def run_with(self, wlr_randr, command):
        with tempfile.TemporaryDirectory() as tmp:
            sample = Path(tmp) / "wlr-randr.txt"
            sample.write_text(wlr_randr)
            script = f'ex() {{ cat "{sample}"; }}\n{helpers()}\n{command}'
            return subprocess.run(["bash", "-c", script], capture_output=True, text=True)

    def out(self, wlr_randr, command):
        return self.run_with(wlr_randr, command).stdout.strip()

    def test_disabled_sample_has_no_position_for_output_1(self):
        self.assertNotEqual(DISABLED_1, OUTPUT)
        self.assertEqual(DISABLED_1.split("HEADLESS-2")[0].count("Position"), 0)

    def test_pos_and_geom_of_listed_outputs(self):
        self.assertEqual(self.out(OUTPUT, "pos HEADLESS-1"), "3600,0")
        self.assertEqual(self.out(OUTPUT, "pos HEADLESS-3"), "0,0")
        self.assertEqual(self.out(OUTPUT, "geom HEADLESS-2"), "1920x1080+1680+0")
        self.assertEqual(self.out(OUTPUT, "geom HEADLESS-3"), "1680x1200+0+0")

    def test_disabled_output_does_not_take_the_next_ones_position(self):
        self.assertEqual(self.out(DISABLED_1, "pos HEADLESS-1"), "missing:HEADLESS-1")
        self.assertEqual(self.out(DISABLED_1, "geom HEADLESS-1"), "missing:HEADLESS-1")
        self.assertEqual(self.out(DISABLED_1, "pos HEADLESS-2"), "1680,0")

    def test_no_output_never_compares_equal(self):
        """wlr-randr printed nothing: two outputs must not look the same."""
        self.assertNotEqual(self.out("", "geom HEADLESS-1"), self.out("", "geom HEADLESS-2"))
        self.assertNotEqual(self.out("", "pos HEADLESS-1"), self.out("", "pos HEADLESS-2"))

    def test_apart(self):
        self.assertEqual(self.run_with(OUTPUT, "apart HEADLESS-1 HEADLESS-2").returncode, 0)
        mirrored = OUTPUT.replace("Position: 3600,0", "Position: 1680,0")
        self.assertNotEqual(self.run_with(mirrored, "apart HEADLESS-1 HEADLESS-2").returncode, 0)
        self.assertNotEqual(self.run_with("", "apart HEADLESS-1 HEADLESS-2").returncode, 0)
        self.assertNotEqual(self.run_with(DISABLED_1, "apart HEADLESS-1 HEADLESS-2").returncode, 0)


if __name__ == "__main__":
    unittest.main()
