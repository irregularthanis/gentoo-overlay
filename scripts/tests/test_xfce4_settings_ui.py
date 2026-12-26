#!/usr/bin/env python3
"""Offline checks of the Wayland UI tests' layout helpers (pos, geom, apart
in xfce4-settings-ui/run-wl.sh), against sample wlr-randr output, and of the
X11 ones (geom, overlaps, active, apart in run-x11.sh), against sample
layout.py output.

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
RUN_X11 = RUN_WL.with_name("run-x11.sh")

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


# layout.py's output for the default layout with B mirroring A (C at 0,0, the
# pair at 1680,0), and with C dragged over the pair
X11_PAIR = """\
DUMMY0 1920x1080+1680+0
DUMMY1 1920x1080+1680+0
DUMMY2 1680x1200+0+0
"""
X11_OVERLAP = X11_PAIR.replace("1680x1200+0+0", "1680x1200+1000+0") + "overlap: DUMMY0 DUMMY2\noverlap: DUMMY1 DUMMY2\n"


def x11_helpers():
    """The helper definitions from run-x11.sh, each up to the line where its
    braces balance."""
    lines = RUN_X11.read_text().splitlines()
    out, names = [], set()
    i = 0
    while i < len(lines):
        m = re.match(r"^(geom|overlaps|active|apart)\(\) \{", lines[i])
        if m:
            names.add(m.group(1))
            depth = 0
            while True:
                out.append(lines[i])
                depth += lines[i].count("{") - lines[i].count("}")
                if depth <= 0:
                    break
                i += 1
        i += 1
    assert names == {"geom", "overlaps", "active", "apart"}, names
    return "\n".join(out)


class X11LayoutHelpers(unittest.TestCase):
    def run_with(self, layout, command, ex_status=0):
        with tempfile.TemporaryDirectory() as tmp:
            sample = Path(tmp) / "layout.txt"
            sample.write_text(layout)
            script = f'ex() {{ cat "{sample}"; return {ex_status}; }}\n{x11_helpers()}\n{command}'
            return subprocess.run(["bash", "-c", script], capture_output=True, text=True)

    def out(self, layout, command, ex_status=0):
        return self.run_with(layout, command, ex_status).stdout.strip()

    def test_geom_of_listed_outputs(self):
        self.assertEqual(self.out(X11_PAIR, "geom DUMMY0"), "1920x1080+1680+0")
        self.assertEqual(self.out(X11_PAIR, "geom DUMMY2"), "1680x1200+0+0")

    def test_unlisted_output_is_missing(self):
        """An output without a CRTC isn't listed by layout.py."""
        self.assertEqual(self.out(X11_PAIR, "geom DUMMY3"), "missing:DUMMY3")

    def test_no_output_never_compares_equal(self):
        """layout.py printed nothing (the session is gone): two outputs must
        not look the same, whole or cut at + as X1 and X12 do."""
        self.assertNotEqual(self.out("", "geom DUMMY1"), self.out("", "geom DUMMY0"))
        for cut in ("-f1", "-f2-"):
            with self.subTest(cut=cut):
                self.assertNotEqual(self.out("", f"geom DUMMY1 | cut -d+ {cut}"),
                                    self.out("", f"geom DUMMY0 | cut -d+ {cut}"))

    def test_overlaps(self):
        self.assertEqual(self.out(X11_PAIR, "overlaps"), "")
        self.assertEqual(self.out(X11_OVERLAP, "overlaps"), "overlap: DUMMY0 DUMMY2\noverlap: DUMMY1 DUMMY2")

    def test_no_overlap_does_not_pass_in_a_dead_session(self):
        self.assertNotEqual(self.out("", "overlaps"), "")
        self.assertNotEqual(self.out(X11_PAIR, "overlaps", ex_status=1), "")

    def test_active(self):
        self.assertEqual(self.run_with(X11_PAIR, "active DUMMY2").returncode, 0)
        self.assertNotEqual(self.run_with(X11_PAIR, "active DUMMY3").returncode, 0)
        self.assertNotEqual(self.run_with("", "active DUMMY0").returncode, 0)

    def test_apart(self):
        self.assertEqual(self.run_with(X11_PAIR, "apart DUMMY0 DUMMY2").returncode, 0)
        self.assertNotEqual(self.run_with(X11_PAIR, "apart DUMMY0 DUMMY1").returncode, 0)
        self.assertNotEqual(self.run_with("", "apart DUMMY0 DUMMY1").returncode, 0)
        self.assertNotEqual(self.run_with(X11_PAIR, "apart DUMMY0 DUMMY3").returncode, 0)


class Cases(unittest.TestCase):
    def test_x11_default_cases_are_the_defined_ones(self):
        """run-x11.sh runs every case it defines, and only those."""
        text = RUN_X11.read_text()
        defined = re.findall(r"^(X\d+)\(\) \{", text, re.M)
        default = re.search(r"^CASES=\$\{\*:-(.*)\}$", text, re.M).group(1).split()
        self.assertTrue(defined)
        self.assertEqual(sorted(default), sorted(defined))

    def test_restore_cases_check_their_change_first(self):
        """W8, W10, X9 and X10 check that the change they then undo took
        effect, so an ignored Apply or move can't pass the restore check."""
        wl = RUN_WL.read_text()
        x11 = RUN_X11.read_text()
        bodies = {
            "W8": wl.split("== wl-$V W8")[1].split("== wl-$V W9")[0],
            "W10": wl.split("== wl-$V W10")[1].split("\nW11")[0],
            "X9": x11.split("\nX9() {")[1].split("\nX10() {")[0],
            "X10": x11.split("\nX10() {")[1].split("\nhotplug() {")[0],
        }
        for case, body in bodies.items():
            with self.subTest(case=case):
                changed = body.find('ne "$c" "$s"')
                restored = body.find('"$s"; }' if case.startswith("X") else 'eq "$(layout)" "$s"')
                if case.startswith("X") and restored < 0:
                    restored = body.find('eq "$(start_layout)" "$s"')
                self.assertGreaterEqual(changed, 0)
                self.assertGreater(restored, changed)


if __name__ == "__main__":
    unittest.main()
