#!/usr/bin/env python3
"""Offline tests for scripts/openrgb_plugin_effects_bump.py.

Each test copies the overlay's real openrgb-plugin-effects package and
README into a temporary overlay, builds a fake Gentoo repository from the
real ebuild, and serves made-up release tarballs instead of downloading.
The overlay's patch and Gentoo's two patches are small stand-ins touching
src/a.c and src/b.c, so releases where they apply, apply with an offset,
don't apply or already have the change can be made up; the real files are
checked against the real ebuild and docs separately.
"""
import difflib
import importlib.util
import io
import re
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
spec = importlib.util.spec_from_file_location("obump", ROOT / "scripts" / "openrgb_plugin_effects_bump.py")
obump = importlib.util.module_from_spec(spec)
spec.loader.exec_module(obump)

CP = obump.CP
PN = obump.PN
REAL_PKG = ROOT / CP
REAL_EBUILD = next(REAL_PKG.glob(f"{PN}-*.ebuild"))
REAL_PVR = obump.ebuild_pvr(REAL_EBUILD)
REAL_PV = obump.split_pvr(REAL_PVR)[0]
OUR_PATCH = f"{PN}-{REAL_PV}-{obump.PATCH_NAME}"
GENTOO_PATCHES = ["openrgb-plugin-effects-1.0-dep.patch", "openrgb-plugin-effects-0.9_p20250723-build-system.patch"]
TOP = "openrgbeffectsplugin"

SOURCE = [f"line {i}\n" for i in range(1, 11)]
PATCHED = [line.replace("line 5", "line FIVE") for line in SOURCE]
B_SOURCE = [f"b {i}\n" for i in range(1, 11)]


def gentoo_text():
    """Gentoo's ebuild, as the overlay's ebuild says it was."""
    text = REAL_EBUILD.read_text()
    text = re.sub(r"\n# Overlay:.*?^\)\n", "", text, flags=re.M | re.S)
    return re.sub(r'^KEYWORDS="[^"]*"$', 'KEYWORDS="amd64"', text, flags=re.M)


def diff(old, new, name):
    return f"diff --git a/{name} b/{name}\n" + "".join(difflib.unified_diff(old, new, f"a/{name}", f"b/{name}"))


def stand_in_patch(pv):
    return f"Stand-in for the Sequence patch.\n\nAgainst {PN} {pv}.\n\n" + diff(SOURCE, PATCHED, "src/a.c")


def gentoo_stand_in(i):
    """Gentoo's patch number i (0 or 1): changes one line of src/b.c."""
    new = list(B_SOURCE)
    new[2 + 4 * i] = f"b {3 + 4 * i} gentoo\n"
    return diff(B_SOURCE, new, "src/b.c")


class Overlay:
    """A temporary overlay and Gentoo repository."""

    def __init__(self, tmp):
        self.root = Path(tmp) / "overlay"
        self.gentoo = Path(tmp) / "gentoo"
        self.tarballs = Path(tmp) / "tarballs"
        self.tarballs.mkdir()
        self.fetched = []
        shutil.copytree(REAL_PKG, self.root / CP)
        shutil.copy(ROOT / "README.md", self.root / "README.md")
        cache = self.root / "metadata" / "md5-cache" / "app-misc"
        cache.mkdir(parents=True)
        (cache / f"{PN}-{REAL_PVR}").write_text("cache entry\n")
        (cache / "openrgb-1.1").write_text("another package's entry\n")
        files = self.root / CP / "files"
        for p in files.iterdir():
            p.unlink()
        (files / OUR_PATCH).write_text(stand_in_patch(REAL_PV))
        gfiles = self.gentoo / CP / "files"
        gfiles.mkdir(parents=True)
        for i, name in enumerate(GENTOO_PATCHES):
            (gfiles / name).write_text(gentoo_stand_in(i))
            (files / name).write_text(gentoo_stand_in(i))
        self.add_gentoo(obump.gentoo_pvr(REAL_PVR), gentoo_text())

    def add_gentoo(self, pvr, text):
        (self.gentoo / CP / f"{PN}-{pvr}.ebuild").write_text(text)

    def add_release(self, pv, a_lines, b_lines=B_SOURCE):
        with tarfile.open(self.tarballs / f"release_{pv}.tar.gz", "w:gz") as tar:
            for name, lines in (("src/a.c", a_lines), ("src/b.c", b_lines)):
                data = "".join(lines).encode()
                info = tarfile.TarInfo(f"{TOP}/{name}")
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))

    def fetch(self, url, dest):
        self.fetched.append(url)
        shutil.copy(self.tarballs / url.rsplit("/", 1)[1], dest)

    def run(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = obump.main(["--gentoo", str(self.gentoo), *args], root=self.root, fetch=self.fetch)
        return rc, out.getvalue()

    def ebuilds(self):
        return sorted(p.name for p in (self.root / CP).glob("*.ebuild"))

    def files(self):
        return sorted(p.name for p in (self.root / CP / "files").iterdir())

    def readme_row(self):
        return next(line for line in (self.root / "README.md").read_text().splitlines()
                    if line.startswith(f"| [`{CP}`]"))

    def package_readme(self):
        return (self.root / CP / "README.md").read_text()

    def snapshot(self):
        return {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}


class TestVersions(unittest.TestCase):
    def test_order(self):
        order = ["1.0_rc1", "1.0", "1.0-r1", "1.0_p1", "1.1", "1.1-r1", "1.1-r100", "1.2", "1.10"]
        self.assertEqual(sorted(reversed(order), key=obump.version_key), order)

    def test_overlay_revision(self):
        self.assertEqual(obump.overlay_pvr("1.1"), "1.1-r100")
        self.assertEqual(obump.overlay_pvr("1.1-r2"), "1.1-r102")
        self.assertEqual(obump.gentoo_pvr("1.1-r100"), "1.1")
        self.assertEqual(obump.gentoo_pvr("1.1-r102"), "1.1-r2")
        with self.assertRaises(ValueError):
            obump.gentoo_pvr("1.1-r1")


class TestRealFiles(unittest.TestCase):
    """The committed package is what the script would write."""

    def test_ebuild_is_gentoos_plus_the_overlay_block(self):
        gentoo_name = f"{PN}-{obump.gentoo_pvr(REAL_PVR)}.ebuild"
        self.assertEqual(obump.make_ebuild(gentoo_text(), gentoo_name), REAL_EBUILD.read_text())

    def test_overlay_patch_comes_after_gentoos(self):
        text = REAL_EBUILD.read_text()
        self.assertLess(text.index("PATCHES=("), text.index("PATCHES+=("))
        self.assertLess(text.index("PATCHES+=("), text.index("src_prepare() {"))

    def test_gentoo_patches_are_kept(self):
        self.assertEqual(sorted(obump.gentoo_patches(gentoo_text(), REAL_PV)), sorted(GENTOO_PATCHES))
        for name in GENTOO_PATCHES:
            self.assertTrue((REAL_PKG / "files" / name).is_file(), name)

    def test_patch_named_for_the_version(self):
        patch = REAL_PKG / "files" / OUR_PATCH
        self.assertTrue(patch.is_file(), patch)
        header, body = obump.split_patch(patch.read_text())
        self.assertIn(f"Against {PN} {REAL_PV}.", header)
        self.assertEqual(obump.patched_files(body), ["Effects/Sequence/Sequence.cpp"])

    def test_docs_carry_the_current_version(self):
        row = next(line for line in (ROOT / "README.md").read_text().splitlines()
                   if line.startswith(f"| [`{CP}`]"))
        self.assertEqual(row.split("|")[2].strip(), REAL_PVR)
        doc = (REAL_PKG / "README.md").read_text()
        gentoo_name = f"{PN}-{obump.gentoo_pvr(REAL_PVR)}.ebuild"
        self.assertIn(f"Current version: **{REAL_PVR}**, from Gentoo's `{gentoo_name}`.", doc)
        self.assertIn(f"## Changes\n\n- **{REAL_PVR}:**", doc)

    def test_src_uri(self):
        self.assertEqual(obump.src_uri(gentoo_text(), "1.2"),
                         "https://codeberg.org/OpenRGB/OpenRGBEffectsPlugin/archive/release_1.2.tar.gz")


class TestMakeEbuild(unittest.TestCase):
    def test_without_gentoo_patches(self):
        text = re.sub(r"^PATCHES=\(\n(?:.*\n)*?\)\n\n", "", gentoo_text(), flags=re.M)
        out = obump.make_ebuild(text, "x.ebuild")
        self.assertLess(out.index("PATCHES+=("), out.index("src_prepare() {"))
        self.assertIn('KEYWORDS="~amd64"', out)

    def test_patches_set_twice(self):
        text = gentoo_text().replace("src_prepare() {", 'PATCHES=(\n\tx.patch\n)\n\nsrc_prepare() {')
        with self.assertRaises(ValueError):
            obump.make_ebuild(text, "x.ebuild")


class TestBump(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.o = Overlay(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def assert_patch_applies(self, patch, lines):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "src").mkdir()
            (Path(d) / "src" / "a.c").write_text("".join(lines))
            r = subprocess.run(["patch", "-p1", "--fuzz=0", "--dry-run"], cwd=d,
                               input=patch.read_text(), text=True, capture_output=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertNotIn("offset", r.stdout)

    def test_up_to_date(self):
        before = self.o.snapshot()
        rc, out = self.o.run()
        self.assertEqual(rc, 0)
        self.assertIn("up to date", out)
        self.assertEqual(self.o.snapshot(), before)
        self.assertEqual(self.o.fetched, [])

    def test_ignores_newer_testing_ebuild(self):
        self.o.add_gentoo("1.2", gentoo_text().replace('KEYWORDS="amd64"', 'KEYWORDS="~amd64"'))
        before = self.o.snapshot()
        rc, _ = self.o.run()
        self.assertEqual(rc, 0)
        self.assertEqual(self.o.snapshot(), before)

    def test_gentoo_changed_its_ebuild(self):
        gentoo_eb = self.o.gentoo / CP / f"{PN}-{obump.gentoo_pvr(REAL_PVR)}.ebuild"
        gentoo_eb.write_text(gentoo_eb.read_text().replace("media-libs/openal", "media-libs/openal:="))
        doc_before = self.o.package_readme()
        rc, out = self.o.run()
        self.assertEqual(rc, 0)
        self.assertIn("updated to match", out)
        self.assertIn("media-libs/openal:=", (self.o.root / CP / REAL_EBUILD.name).read_text())
        self.assertEqual(self.o.package_readme(), doc_before)

    def test_gentoo_changed_its_files(self):
        gfiles = self.o.gentoo / CP / "files"
        (gfiles / GENTOO_PATCHES[0]).write_text(gentoo_stand_in(1))
        (gfiles / GENTOO_PATCHES[1]).unlink()
        (gfiles / "new.patch").write_text(gentoo_stand_in(0))
        rc, out = self.o.run()
        self.assertEqual(rc, 0, out)
        self.assertIn("Gentoo changed files/", out)
        self.assertEqual(self.o.files(), sorted([GENTOO_PATCHES[0], "new.patch", OUR_PATCH]))
        self.assertEqual((self.o.root / CP / "files" / GENTOO_PATCHES[0]).read_text(), gentoo_stand_in(1))
        self.assertEqual((self.o.root / CP / "files" / OUR_PATCH).read_text(), stand_in_patch(REAL_PV))

    def test_new_revision(self):
        pv = REAL_PV
        self.o.add_gentoo(f"{pv}-r1", gentoo_text())
        rc, out = self.o.run()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.o.ebuilds(), [f"{PN}-{pv}-r101.ebuild"])
        self.assertIn(OUR_PATCH, self.o.files())
        self.assertEqual(self.o.fetched, [], "same upstream version: nothing to download")
        self.assertEqual(self.o.readme_row().split("|")[2].strip(), f"{pv}-r101")
        doc = self.o.package_readme()
        self.assertIn(f"Current version: **{pv}-r101**, from Gentoo's `{PN}-{pv}-r1.ebuild`.", doc)
        self.assertIn(f"## Changes\n\n- **{pv}-r101:**", doc)
        cache = self.o.root / "metadata/md5-cache/app-misc"
        self.assertFalse((cache / f"{PN}-{REAL_PVR}").exists())
        self.assertTrue((cache / "openrgb-1.1").exists(), "another package's cache entry is kept")

    def test_new_version_patch_applies_with_offset(self):
        self.o.add_gentoo("1.2", gentoo_text())
        new_source = ["added 1\n", "added 2\n"] + SOURCE
        self.o.add_release("1.2", new_source)
        rc, out = self.o.run()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.o.fetched, ["https://codeberg.org/OpenRGB/OpenRGBEffectsPlugin/archive/release_1.2.tar.gz"])
        self.assertEqual(self.o.ebuilds(), [f"{PN}-1.2-r100.ebuild"])
        new_patch = f"{PN}-1.2-{obump.PATCH_NAME}"
        self.assertEqual(self.o.files(), sorted(GENTOO_PATCHES + [new_patch]))
        patch = self.o.root / CP / "files" / new_patch
        self.assertIn(f"Against {PN} 1.2.", patch.read_text())
        self.assertIn("Stand-in for the Sequence patch.", patch.read_text())
        self.assert_patch_applies(patch, new_source)
        self.assertEqual(self.o.readme_row().split("|")[2].strip(), "1.2-r100")
        self.assertIn("Current version: **1.2-r100**", self.o.package_readme())

    def test_gentoo_patch_fails_on_new_release(self):
        self.o.add_gentoo("1.2", gentoo_text())
        self.o.add_release("1.2", SOURCE, [f"other {i}\n" for i in range(1, 11)])
        rc, out = self.o.run()
        self.assertEqual(rc, 3)
        self.assertIn("Gentoo's patch 1 doesn't apply", out)
        self.assertNotIn("the patch doesn't apply", out, "only Gentoo's patch is reported")
        self.assertEqual(self.o.ebuilds(), [f"{PN}-1.2-r100.ebuild"], "the draft still gets the new ebuild")

    def test_new_version_patch_fails(self):
        self.o.add_gentoo("1.2", gentoo_text())
        self.o.add_release("1.2", [line.replace("line 5", "cinco") for line in SOURCE])
        summary = Path(self._tmp.name) / "summary.md"
        rc, out = self.o.run("--summary", str(summary))
        self.assertEqual(rc, 3)
        self.assertIn("problem: the patch doesn't apply to 1.2", out)
        self.assertEqual(self.o.ebuilds(), [f"{PN}-1.2-r100.ebuild"])
        new_patch = self.o.root / CP / "files" / f"{PN}-1.2-{obump.PATCH_NAME}"
        self.assertEqual(new_patch.read_text(), stand_in_patch(REAL_PV), "the old patch, for porting")
        text = summary.read_text()
        self.assertIn("**Needs attention:**", text)
        self.assertIn("FAILED", text)

    def test_new_version_already_upstream(self):
        self.o.add_gentoo("1.2", gentoo_text())
        self.o.add_release("1.2", PATCHED)
        rc, out = self.o.run()
        self.assertEqual(rc, 3)
        self.assertIn("upstream has the change", out)
        self.assertFalse((self.o.root / CP).exists())
        self.assertEqual(sorted(p.name for p in (self.o.root / "metadata/md5-cache/app-misc").iterdir()),
                         ["openrgb-1.1"])
        self.assertNotIn(f"[`{CP}`]", (self.o.root / "README.md").read_text())

    def test_no_stable_ebuild(self):
        for p in (self.o.gentoo / CP).glob("*.ebuild"):
            p.write_text(p.read_text().replace('KEYWORDS="amd64"', 'KEYWORDS="~amd64"'))
        before = self.o.snapshot()
        rc, out = self.o.run()
        self.assertEqual(rc, 3)
        self.assertIn(f"no {CP} ebuild stable", out)
        self.assertEqual(self.o.snapshot(), before)

    def test_gentoo_older_than_overlay(self):
        for p in (self.o.gentoo / CP).glob("*.ebuild"):
            p.unlink()
        self.o.add_gentoo("1.0", gentoo_text())
        before = self.o.snapshot()
        rc, out = self.o.run()
        self.assertEqual(rc, 3)
        self.assertIn("older than the overlay's base", out)
        self.assertEqual(self.o.snapshot(), before)

    def test_dry_run(self):
        self.o.add_gentoo("1.2", gentoo_text())
        self.o.add_release("1.2", SOURCE)
        (self.o.gentoo / CP / "files" / "new.patch").write_text(gentoo_stand_in(0))
        before = self.o.snapshot()
        rc, out = self.o.run("--dry-run")
        self.assertEqual(rc, 0)
        self.assertIn("new version 1.2-r100", out)
        self.assertEqual(self.o.snapshot(), before)

    def test_missing_docs_line_is_a_problem(self):
        doc = self.o.root / CP / "README.md"
        doc.write_text(re.sub(r"^Current version: .*\n", "", doc.read_text(), flags=re.M))
        self.o.add_gentoo(f"{REAL_PV}-r1", gentoo_text())
        rc, out = self.o.run()
        self.assertEqual(rc, 3)
        self.assertIn("no 'Current version:' line", out)
        self.assertEqual(self.o.readme_row().split("|")[2].strip(), f"{REAL_PV}-r101")


if __name__ == "__main__":
    unittest.main()
