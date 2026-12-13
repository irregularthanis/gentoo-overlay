#!/usr/bin/env python3
"""Offline tests for scripts/xfce4_settings_bump.py.

Each test copies the overlay's real xfce4-settings package and README into a
temporary overlay, builds a fake Gentoo repository from the real ebuild, and
serves fake release tarballs instead of downloading. The patch in the
temporary overlay is a small stand-in touching one file, so releases where it
applies, applies with an offset, doesn't apply or is already in can be made
up; the real patch is checked against the real ebuild and docs separately.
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
spec = importlib.util.spec_from_file_location("xbump", ROOT / "scripts" / "xfce4_settings_bump.py")
xbump = importlib.util.module_from_spec(spec)
spec.loader.exec_module(xbump)

CP = xbump.CP
PN = xbump.PN
REAL_PKG = ROOT / CP
REAL_EBUILD = next(REAL_PKG.glob(f"{PN}-*.ebuild"))
REAL_PVR = xbump.ebuild_pvr(REAL_EBUILD)
REAL_PV = xbump.split_pvr(REAL_PVR)[0]
STABLE_KEYWORDS = 'KEYWORDS="amd64 arm arm64 ~hppa ~loong ppc ppc64 ~riscv ~sparc x86"'

SOURCE = [f"line {i}\n" for i in range(1, 11)]
PATCHED = [line.replace("line 5", "line FIVE") for line in SOURCE]


def gentoo_text():
    """Gentoo's ebuild, as the overlay's ebuild says it was."""
    text = REAL_EBUILD.read_text()
    text = re.sub(r"^# Overlay:.*?^\)\n\n", "", text, flags=re.M | re.S)
    return re.sub(r'^KEYWORDS="[^"]*"$', STABLE_KEYWORDS, text, flags=re.M)


def stand_in_patch(pv):
    body = "".join(difflib.unified_diff(SOURCE, PATCHED, "a/src/a.c", "b/src/a.c"))
    return f"Stand-in for the Mirror of patch.\n\nAgainst {PN} {pv}.\n\ndiff --git a/src/a.c b/src/a.c\n{body}"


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
        cache = self.root / "metadata" / "md5-cache" / "xfce-base"
        cache.mkdir(parents=True)
        (cache / f"{PN}-{REAL_PVR}").write_text("cache entry\n")
        files = self.root / CP / "files"
        for p in files.iterdir():
            p.unlink()
        (files / f"{PN}-{REAL_PV}-{xbump.PATCH_NAME}").write_text(stand_in_patch(REAL_PV))
        (self.gentoo / CP).mkdir(parents=True)
        self.add_gentoo(xbump.gentoo_pvr(REAL_PVR), gentoo_text())

    def add_gentoo(self, pvr, text):
        (self.gentoo / CP / f"{PN}-{pvr}.ebuild").write_text(text)

    def add_release(self, pv, lines):
        top = f"{PN}-{pv}"
        with tarfile.open(self.tarballs / f"{top}.tar.bz2", "w:bz2") as tar:
            data = "".join(lines).encode()
            info = tarfile.TarInfo(f"{top}/src/a.c")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))

    def fetch(self, url, dest):
        self.fetched.append(url)
        shutil.copy(self.tarballs / url.rsplit("/", 1)[1], dest)

    def run(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = xbump.main(["--gentoo", str(self.gentoo), *args], root=self.root, fetch=self.fetch)
        return rc, out.getvalue()

    def ebuilds(self):
        return sorted(p.name for p in (self.root / CP).glob("*.ebuild"))

    def patches(self):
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
        order = ["1.0_alpha1", "1.0_beta", "1.0_rc1", "1.0", "1.0-r1", "1.0_p1", "1.0.1",
                 "4.20.5", "4.20.5-r1", "4.20.5-r100", "4.20.6", "4.20.10", "4.21.3"]
        self.assertEqual(sorted(reversed(order), key=xbump.version_key), order)

    def test_overlay_revision(self):
        self.assertEqual(xbump.overlay_pvr("4.20.5"), "4.20.5-r100")
        self.assertEqual(xbump.overlay_pvr("4.20.5-r1"), "4.20.5-r101")
        self.assertEqual(xbump.gentoo_pvr("4.20.5-r100"), "4.20.5")
        self.assertEqual(xbump.gentoo_pvr("4.20.5-r101"), "4.20.5-r1")
        with self.assertRaises(ValueError):
            xbump.gentoo_pvr("4.20.5-r1")


class TestRealFiles(unittest.TestCase):
    """The committed package is what the script would write."""

    def test_ebuild_is_gentoos_plus_the_overlay_block(self):
        gentoo_name = f"{PN}-{xbump.gentoo_pvr(REAL_PVR)}.ebuild"
        self.assertEqual(xbump.make_ebuild(gentoo_text(), gentoo_name), REAL_EBUILD.read_text())

    def test_patch_named_for_the_version(self):
        patch = REAL_PKG / "files" / f"{PN}-{REAL_PV}-{xbump.PATCH_NAME}"
        self.assertTrue(patch.is_file(), patch)
        header, body = xbump.split_patch(patch.read_text())
        self.assertIn(f"Against {PN} {REAL_PV}.", header)
        # The dialog, the display settings backends and xfsettingsd (since the
        # rework after the upstream review)
        self.assertEqual(xbump.patched_files(body),
                         ["common/resources/display-dialog.glade",
                          "dialogs/display-settings/display-settings-wayland.c",
                          "dialogs/display-settings/display-settings-x11.c",
                          "dialogs/display-settings/display-settings.c",
                          "dialogs/display-settings/display-settings.h",
                          "dialogs/display-settings/main.c",
                          "xfsettingsd/displays-wayland.c",
                          "xfsettingsd/displays-x11.c"])

    def test_docs_carry_the_current_version(self):
        row = next(line for line in (ROOT / "README.md").read_text().splitlines()
                   if line.startswith(f"| [`{CP}`]"))
        self.assertEqual(row.split("|")[2].strip(), REAL_PVR)
        doc = (REAL_PKG / "README.md").read_text()
        gentoo_name = f"{PN}-{xbump.gentoo_pvr(REAL_PVR)}.ebuild"
        self.assertIn(f"Current version: **{REAL_PVR}**, from Gentoo's `{gentoo_name}`.", doc)
        self.assertIn(f"## Changes\n\n- **{REAL_PVR}:**", doc)

    def test_docs_track_the_upstream_merge_request(self):
        """The package README and the patch header link the upstream merge request."""
        mr = "https://gitlab.xfce.org/xfce/xfce4-settings/-/merge_requests/233"
        doc = (REAL_PKG / "README.md").read_text()
        upstream = doc[doc.index("## Upstream"):doc.index("## Tests")]
        self.assertIn(mr, upstream)
        self.assertIn("| Status |", upstream)
        self.assertNotIn("is planned", upstream)
        header, _ = xbump.split_patch((REAL_PKG / "files" / f"{PN}-{REAL_PV}-{xbump.PATCH_NAME}").read_text())
        self.assertIn(mr, header)

    def test_src_uri(self):
        self.assertEqual(xbump.src_uri(gentoo_text(), "4.20.6"),
                         f"https://archive.xfce.org/src/xfce/{PN}/4.20/{PN}-4.20.6.tar.bz2")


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
        self.o.add_gentoo("4.21.3", gentoo_text().replace(STABLE_KEYWORDS, 'KEYWORDS="~amd64 ~x86"'))
        before = self.o.snapshot()
        rc, _ = self.o.run()
        self.assertEqual(rc, 0)
        self.assertEqual(self.o.snapshot(), before)

    def test_gentoo_changed_its_ebuild(self):
        gentoo_eb = self.o.gentoo / CP / f"{PN}-{xbump.gentoo_pvr(REAL_PVR)}.ebuild"
        gentoo_eb.write_text(gentoo_eb.read_text().replace(">=xfce-base/exo-4.18.0:=", ">=xfce-base/exo-4.20.0:="))
        readme_before = (self.o.root / "README.md").read_text()
        doc_before = self.o.package_readme()
        rc, out = self.o.run()
        self.assertEqual(rc, 0)
        self.assertIn("updated to match", out)
        self.assertEqual(self.o.ebuilds(), [REAL_EBUILD.name])
        self.assertIn(">=xfce-base/exo-4.20.0:=", (self.o.root / CP / REAL_EBUILD.name).read_text())
        self.assertEqual((self.o.root / "README.md").read_text(), readme_before)
        self.assertEqual(self.o.package_readme(), doc_before)

    def test_new_revision(self):
        pv = REAL_PV
        self.o.add_gentoo(f"{pv}-r1", gentoo_text())
        rc, out = self.o.run()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.o.ebuilds(), [f"{PN}-{pv}-r101.ebuild"])
        self.assertIn(f"Gentoo's {PN}-{pv}-r1.ebuild", (self.o.root / CP / f"{PN}-{pv}-r101.ebuild").read_text())
        self.assertEqual(self.o.patches(), [f"{PN}-{pv}-{xbump.PATCH_NAME}"])
        self.assertEqual(self.o.fetched, [], "same upstream version: nothing to download")
        self.assertEqual(self.o.readme_row().split("|")[2].strip(), f"{pv}-r101")
        doc = self.o.package_readme()
        self.assertIn(f"Current version: **{pv}-r101**, from Gentoo's `{PN}-{pv}-r1.ebuild`.", doc)
        self.assertIn(f"## Changes\n\n- **{pv}-r101:**", doc)
        self.assertFalse((self.o.root / "metadata/md5-cache/xfce-base" / f"{PN}-{REAL_PVR}").exists())

    def test_new_version_patch_applies_with_offset(self):
        self.o.add_gentoo("4.99.1", gentoo_text())
        new_source = ["added 1\n", "added 2\n"] + SOURCE
        self.o.add_release("4.99.1", new_source)
        rc, out = self.o.run()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.o.fetched, [f"https://archive.xfce.org/src/xfce/{PN}/4.99/{PN}-4.99.1.tar.bz2"])
        self.assertEqual(self.o.ebuilds(), [f"{PN}-4.99.1-r100.ebuild"])
        self.assertEqual(self.o.patches(), [f"{PN}-4.99.1-{xbump.PATCH_NAME}"])
        patch = self.o.root / CP / "files" / f"{PN}-4.99.1-{xbump.PATCH_NAME}"
        self.assertIn(f"Against {PN} 4.99.1.", patch.read_text())
        self.assertIn("Stand-in for the Mirror of patch.", patch.read_text())
        self.assert_patch_applies(patch, new_source)
        self.assertEqual(self.o.readme_row().split("|")[2].strip(), "4.99.1-r100")
        self.assertIn("Current version: **4.99.1-r100**", self.o.package_readme())

    def test_new_version_patch_fails(self):
        self.o.add_gentoo("4.99.1", gentoo_text())
        self.o.add_release("4.99.1", [line.replace("line 5", "cinco") for line in SOURCE])
        summary = Path(self._tmp.name) / "summary.md"
        rc, out = self.o.run("--summary", str(summary))
        self.assertEqual(rc, 3)
        self.assertIn("problem: the patch doesn't apply to 4.99.1", out)
        self.assertEqual(self.o.ebuilds(), [f"{PN}-4.99.1-r100.ebuild"])
        new_patch = self.o.root / CP / "files" / f"{PN}-4.99.1-{xbump.PATCH_NAME}"
        self.assertEqual(new_patch.read_text(), stand_in_patch(REAL_PV), "the old patch, for porting")
        text = summary.read_text()
        self.assertIn("**Needs attention:**", text)
        self.assertIn("patch output", text)
        self.assertIn("FAILED", text)
        self.assertIn("Current version: **4.99.1-r100**", self.o.package_readme())

    def test_new_version_already_upstream(self):
        self.o.add_gentoo("4.99.1", gentoo_text())
        self.o.add_release("4.99.1", PATCHED)
        rc, out = self.o.run()
        self.assertEqual(rc, 3)
        self.assertIn("Xfce has the change", out)
        self.assertFalse((self.o.root / CP).exists())
        self.assertEqual(list((self.o.root / "metadata/md5-cache/xfce-base").iterdir()), [])
        self.assertNotIn(f"[`{CP}`]", (self.o.root / "README.md").read_text())

    def test_no_stable_ebuild(self):
        for p in (self.o.gentoo / CP).glob("*.ebuild"):
            p.write_text(p.read_text().replace(STABLE_KEYWORDS, 'KEYWORDS="~amd64"'))
        before = self.o.snapshot()
        rc, out = self.o.run()
        self.assertEqual(rc, 3)
        self.assertIn("no xfce-base/xfce4-settings ebuild stable", out)
        self.assertEqual(self.o.snapshot(), before)

    def test_gentoo_older_than_overlay(self):
        for p in (self.o.gentoo / CP).glob("*.ebuild"):
            p.unlink()
        self.o.add_gentoo("4.18.0", gentoo_text())
        before = self.o.snapshot()
        rc, out = self.o.run()
        self.assertEqual(rc, 3)
        self.assertIn("older than the overlay's base", out)
        self.assertEqual(self.o.snapshot(), before)

    def test_gentoo_sets_patches(self):
        self.o.add_gentoo("4.99.1", gentoo_text().replace("src_prepare() {", 'PATCHES=( "${FILESDIR}"/x.patch )\n\nsrc_prepare() {'))
        before = self.o.snapshot()
        rc, out = self.o.run()
        self.assertEqual(rc, 3)
        self.assertIn("sets PATCHES itself", out)
        self.assertEqual(self.o.snapshot(), before)

    def test_dry_run(self):
        self.o.add_gentoo("4.99.1", gentoo_text())
        self.o.add_release("4.99.1", SOURCE)
        before = self.o.snapshot()
        rc, out = self.o.run("--dry-run")
        self.assertEqual(rc, 0)
        self.assertIn("new version 4.99.1-r100", out)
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
