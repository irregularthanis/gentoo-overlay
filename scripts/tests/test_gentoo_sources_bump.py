#!/usr/bin/env python3
"""Offline tests for scripts/gentoo_sources_bump.py.

Each test copies the overlay's real gentoo-sources package and README into a
temporary overlay and builds a fake Gentoo repository from the real ebuild.
Instead of Portage preparing a kernel tree, a stand-in prepare function
returns a made-up tree holding only the patched file. The overlay's patch is
a small stand-in, so kernels where it applies, applies with an offset,
doesn't apply or is already in can be made up; the real patch is checked
against the real ebuild, docs and the upstream change separately.
"""
import difflib
import importlib.util
import io
import re
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
spec = importlib.util.spec_from_file_location("kbump", ROOT / "scripts" / "gentoo_sources_bump.py")
kbump = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kbump)

CP = kbump.CP
PN = kbump.PN
REAL_PKG = ROOT / CP
REAL_EBUILDS = sorted(REAL_PKG.glob(f"{PN}-*.ebuild"), key=lambda p: kbump.version_key(kbump.ebuild_pvr(p)))
REAL_EBUILD = REAL_EBUILDS[-1]
REAL_PVR = kbump.ebuild_pvr(REAL_EBUILD)
REAL_PV = kbump.split_pvr(REAL_PVR)[0]
OUR_PATCH = f"{PN}-{REAL_PV}-{kbump.PATCH_NAME}"
# The scenario tests start from an overlay carrying only this version,
# whatever the real overlay carries (TestRealFiles checks the real files)
BASE_PV = "7.3.8"
BASE_PVR = kbump.overlay_pvr(BASE_PV)
BASE_EBUILD = f"{PN}-{BASE_PVR}.ebuild"


def assert_changes_list(tc, doc, newest):
    """The README's Changes list starts with an entry the bump script writes
    (a version added, or one retired; a retirement alone puts the retired
    version first) and has an entry for the newest version carried."""
    tc.assertIn("## Changes\n\n", doc)
    changes = doc.split("## Changes\n\n", 1)[1]
    tc.assertRegex(changes.splitlines()[0], r"^- \*\*\d[^*:]*(:\*\*|\*\* retired:) ")
    tc.assertIn(f"- **{newest}:**", changes)
BASE_PATCH = f"{PN}-{BASE_PV}-{kbump.PATCH_NAME}"
ISM ="drivers/gpu/drm/amd/display/amdgpu_dm/amdgpu_dm_ism.c"
GENTOO_KEYWORDS = "~alpha ~amd64 ~arm ~arm64 ~x86"

SOURCE = [f"line {i}\n" for i in range(1, 11)]
PATCHED = [line.replace("line 5", "line FIVE") for line in SOURCE]


def gentoo_text(keywords=GENTOO_KEYWORDS):
    """Gentoo's ebuild, as the overlay's ebuild says it was."""
    text = REAL_EBUILD.read_text()
    text = re.sub(r"\n# Overlay:.*?^\)\n", "", text, flags=re.M | re.S)
    return re.sub(r'^KEYWORDS="[^"]*"$', f'KEYWORDS="{keywords}"', text, flags=re.M)


def diff(old, new, name):
    return f"diff --git a/{name} b/{name}\n" + "".join(difflib.unified_diff(old, new, f"a/{name}", f"b/{name}"))


def stand_in_patch(pv):
    return f"Stand-in for the amdgpu fix.\n\nAgainst {PN} {pv}.\n\n" + diff(SOURCE, PATCHED, ISM)


class Overlay:
    """A temporary overlay, Gentoo repository and prepared kernel trees."""

    def __init__(self, tmp):
        self.root = Path(tmp) / "overlay"
        self.gentoo = Path(tmp) / "gentoo"
        self.trees = {}          # Gentoo ebuild name -> lines of ISM, or None if prepare fails
        self.prepared = []
        shutil.copytree(REAL_PKG, self.root / CP)
        shutil.copy(ROOT / "README.md", self.root / "README.md")
        pkg = self.root / CP
        gentoo_name = f"{PN}-{BASE_PV}.ebuild"
        for p in pkg.glob(f"{PN}-*.ebuild"):
            p.unlink()
        (pkg / BASE_EBUILD).write_text(kbump.make_ebuild(gentoo_text(), gentoo_name))
        cache = self.root / "metadata" / "md5-cache" / "sys-kernel"
        cache.mkdir(parents=True)
        (cache / f"{PN}-{BASE_PVR}").write_text("cache entry\n")
        (cache / "cachyos-eac-kernel-bin-7.3.7_p3").write_text("another package's entry\n")
        files = pkg / "files"
        for p in files.iterdir():
            p.unlink()
        (files / BASE_PATCH).write_text(stand_in_patch(BASE_PV))
        self._base_docs(gentoo_name)
        (self.gentoo / CP).mkdir(parents=True)
        self.add_gentoo(BASE_PV, gentoo_text())

    def _base_docs(self, gentoo_name):
        """The real docs, with the lines the script maintains set to BASE_PVR."""
        readme = self.root / "README.md"
        row = re.compile(r"^(\| \[`" + re.escape(CP) + r"`\]\([^)]*\) \| )[^|]+( \|)", re.M)
        readme.write_text(row.sub(rf"\g<1>{BASE_PVR}\g<2>", readme.read_text(), count=1))
        doc = self.root / CP / "README.md"
        text = doc.read_text()
        text = re.sub(r"^Current versions: .*$",
                      lambda _: f"Current versions: **{BASE_PVR}** (from Gentoo's `{gentoo_name}`).",
                      text, count=1, flags=re.M)
        text = kbump.FIXED_LINE.sub(lambda _: "Gentoo versions with the fix: none yet.", text, count=1)
        text = re.sub(r"^## Changes\n\n.*\Z", lambda _: f"## Changes\n\n- **{BASE_PVR}:** first version.\n",
                      text, count=1, flags=re.M | re.S)
        doc.write_text(text)

    def add_gentoo(self, pvr, text):
        (self.gentoo / CP / f"{PN}-{pvr}.ebuild").write_text(text)

    def add_tree(self, pvr, ism_lines):
        self.trees[f"{PN}-{pvr}.ebuild"] = ism_lines

    def prepare(self, ebuild, tmp):
        self.prepared.append(ebuild.name)
        lines = self.trees[ebuild.name]
        if lines is None:
            raise RuntimeError("ebuild prepare failed: genpatches don't apply")
        tree = tmp / "work" / "linux-x-gentoo"
        (tree / ISM).parent.mkdir(parents=True)
        (tree / ISM).write_text("".join(lines))
        return tree

    def run(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = kbump.main(["--gentoo", str(self.gentoo), *args], root=self.root, prepare=self.prepare)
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

    def remove_gentoo(self, pvr):
        (self.gentoo / CP / f"{PN}-{pvr}.ebuild").unlink()

    def versions(self):
        return self.readme_row().split("|")[2].strip()

    def snapshot(self):
        return {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}


class TestPrepareTree(unittest.TestCase):
    def test_portage_user_can_reach_the_temp_dir(self):
        # With FEATURES=userpriv the unpack phase runs as the portage user;
        # tempfile's 0700 directory made it fail on gentoo-sources-7.3.9
        seen = {}

        def fake_run(cmd, env, **kwargs):
            seen["mode"] = Path(env["PORTAGE_TMPDIR"]).stat().st_mode & 0o777
            return subprocess.CompletedProcess(cmd, 1, stdout="stop here")

        real_run = kbump.subprocess.run
        kbump.subprocess.run = fake_run
        try:
            with tempfile.TemporaryDirectory() as tmp:
                with self.assertRaises(RuntimeError):
                    kbump.prepare_tree(Path(f"{PN}-7.3.9.ebuild"), Path(tmp))
        finally:
            kbump.subprocess.run = real_run
        self.assertEqual(seen["mode"], 0o755)

    def test_finds_the_tree_in_portages_build_dir(self):
        # Portage unpacks to PORTAGE_TMPDIR/portage/<category>/<PF>/work, not
        # .../<category>/<PN>/<PF>/work
        def fake_run(cmd, env, **kwargs):
            tmp = Path(env["PORTAGE_TMPDIR"])
            (tmp / "portage" / "sys-kernel" / f"{PN}-7.3.9" / "work" / "linux-7.3.9-gentoo").mkdir(parents=True)
            return subprocess.CompletedProcess(cmd, 0, stdout="")

        real_run = kbump.subprocess.run
        kbump.subprocess.run = fake_run
        try:
            with tempfile.TemporaryDirectory() as tmp:
                tree = kbump.prepare_tree(Path(f"{PN}-7.3.9.ebuild"), Path(tmp))
                self.assertEqual(tree, Path(tmp) / "portage" / "sys-kernel" / f"{PN}-7.3.9" / "work"
                                 / "linux-7.3.9-gentoo")
        finally:
            kbump.subprocess.run = real_run


class TestVersions(unittest.TestCase):
    def test_order(self):
        order = ["7.3.8_rc1", "7.3.8", "7.3.8-r1", "7.3.8-r100", "7.3.9", "7.3.10", "7.4", "7.10.1"]
        self.assertEqual(sorted(reversed(order), key=kbump.version_key), order)

    def test_overlay_revision(self):
        self.assertEqual(kbump.overlay_pvr("7.3.8"), "7.3.8-r100")
        self.assertEqual(kbump.overlay_pvr("7.3.8-r2"), "7.3.8-r102")
        self.assertEqual(kbump.gentoo_pvr("7.3.8-r100"), "7.3.8")
        self.assertEqual(kbump.gentoo_pvr("7.3.8-r102"), "7.3.8-r2")
        with self.assertRaises(ValueError):
            kbump.gentoo_pvr("7.3.8-r1")


class TestRealFiles(unittest.TestCase):
    """The committed package is what the script would write."""

    def test_ebuild_is_gentoos_plus_the_overlay_block(self):
        gentoo_name = f"{PN}-{kbump.gentoo_pvr(REAL_PVR)}.ebuild"
        self.assertEqual(kbump.make_ebuild(gentoo_text(), gentoo_name), REAL_EBUILD.read_text())

    def test_overlay_patch_comes_before_src_prepare(self):
        text = REAL_EBUILD.read_text()
        self.assertLess(text.index("inherit "), text.index("PATCHES+=("))
        self.assertLess(text.index("PATCHES+=("), text.index("src_prepare() {"))
        self.assertIn("kernel-2_src_prepare", text, "kernel-2 applies PATCHES in src_prepare")

    def test_patch_named_for_the_version(self):
        patch = REAL_PKG / "files" / OUR_PATCH
        self.assertTrue(patch.is_file(), patch)
        header, body = kbump.split_patch(patch.read_text())
        self.assertIn(f"Against {PN} {REAL_PV}.", header)
        self.assertEqual(kbump.patched_files(body), [ISM])

    def test_patch_header_references_upstream(self):
        header, _ = kbump.split_patch((REAL_PKG / "files" / OUR_PATCH).read_text())
        self.assertIn("712a9f853a44510de019e784e8ef272fabe9a46a", header)
        self.assertIn("https://gitlab.freedesktop.org/drm/amd/-/issues/6115", header)
        self.assertIn("https://lore.kernel.org/r/20261116001151.28754-1-claudioforain@gmail.com/", header)

    def test_patch_is_the_upstream_change(self):
        """The fix's lines, as applied upstream: the HYSTERESIS_BUSY case
        that disallows idle, without the pre-review guard on
        idle_optimizations_allowed."""
        _, body = kbump.split_patch((REAL_PKG / "files" / OUR_PATCH).read_text())
        added = [line[1:].strip() for line in body.splitlines() if line.startswith("+") and not line.startswith("+++")]
        removed = [line for line in body.splitlines() if line.startswith("-") and not line.startswith("---")]
        self.assertEqual(removed, [])
        self.assertIn("case DM_ISM_STATE_HYSTERESIS_BUSY:", added)
        self.assertIn("if (ism->previous_state == DM_ISM_STATE_HYSTERESIS_WAITING) {", added)
        self.assertIn("dc_allow_idle_optimizations(dc, false);", added)
        self.assertNotIn("if (dc->idle_optimizations_allowed)", added)
        self.assertEqual(len(added), 17)

    def test_docs_carry_the_current_version(self):
        row = next(line for line in (ROOT / "README.md").read_text().splitlines()
                   if line.startswith(f"| [`{CP}`]"))
        pvrs = [kbump.ebuild_pvr(p) for p in REAL_EBUILDS]
        self.assertEqual(row.split("|")[2].strip(), ", ".join(pvrs))
        doc = (REAL_PKG / "README.md").read_text()
        current = ", ".join(f"**{v}** (from Gentoo's `{PN}-{kbump.gentoo_pvr(v)}.ebuild`)" for v in pvrs)
        self.assertIn(f"Current versions: {current}.", doc)
        assert_changes_list(self, doc, REAL_PVR)

    def test_docs_record_versions_with_the_fix(self):
        self.assertIsNotNone(kbump.read_fixed(REAL_PKG), "the README has the 'Gentoo versions with the fix' line")

    def test_one_patch_per_version(self):
        pvs = sorted(kbump.pv_of(kbump.ebuild_pvr(p)) for p in REAL_EBUILDS)
        names = sorted(p.name for p in (REAL_PKG / "files").iterdir())
        self.assertEqual(names, sorted(f"{PN}-{pv}-{kbump.PATCH_NAME}" for pv in pvs))

    def test_docs_reference_upstream(self):
        doc = (REAL_PKG / "README.md").read_text()
        self.assertIn("## Upstream", doc)
        self.assertIn("https://gitlab.freedesktop.org/agd5f/linux/-/commit/712a9f853a44510de019e784e8ef272fabe9a46a", doc)
        self.assertIn("https://gitlab.freedesktop.org/drm/amd/-/issues/6115", doc)


class TestMakeEbuild(unittest.TestCase):
    def test_after_a_gentoo_patches_list(self):
        text = gentoo_text().replace("src_prepare() {", 'PATCHES=(\n\t"${FILESDIR}"/x.patch\n)\n\nsrc_prepare() {')
        out = kbump.make_ebuild(text, "x.ebuild")
        self.assertLess(out.index("PATCHES=("), out.index("PATCHES+=("))
        self.assertLess(out.index("PATCHES+=("), out.index("src_prepare() {"))

    def test_patches_set_twice(self):
        text = gentoo_text().replace("src_prepare() {", 'PATCHES=(\n\tx.patch\n)\nPATCHES=(\n\ty.patch\n)\n\nsrc_prepare() {')
        with self.assertRaises(ValueError):
            kbump.make_ebuild(text, "x.ebuild")

    def test_keywords_become_testing_amd64(self):
        self.assertIn('\nKEYWORDS="~amd64"\n', kbump.make_ebuild(gentoo_text("amd64 arm64 x86"), "x.ebuild"))


class TestBump(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.o = Overlay(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def assert_patch_applies(self, patch, lines):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / ISM).parent.mkdir(parents=True)
            (Path(d) / ISM).write_text("".join(lines))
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
        self.assertEqual(self.o.prepared, [])

    def test_follows_testing_amd64(self):
        """Gentoo's 7.x kernels are ~amd64 only: a newer ~amd64 ebuild is followed."""
        self.o.add_gentoo("7.3.9", gentoo_text())
        self.o.add_tree("7.3.9", SOURCE)
        rc, out = self.o.run()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.o.ebuilds(), [f"{PN}-7.3.8-r100.ebuild", f"{PN}-7.3.9-r100.ebuild"],
                         "7.3.8 is still in Gentoo, so the overlay keeps it")

    def test_ignores_ebuild_without_amd64(self):
        self.o.add_gentoo("7.3.9", gentoo_text("~arm64 ~x86"))
        before = self.o.snapshot()
        rc, _ = self.o.run()
        self.assertEqual(rc, 0)
        self.assertEqual(self.o.snapshot(), before)

    def test_gentoo_changed_its_ebuild(self):
        gentoo_eb = self.o.gentoo / CP / f"{PN}-{BASE_PV}.ebuild"
        gentoo_eb.write_text(gentoo_eb.read_text().replace('K_GENPATCHES_VER="', 'K_GENPATCHES_VER="1'))
        doc_before = self.o.package_readme()
        rc, out = self.o.run()
        self.assertEqual(rc, 0)
        self.assertIn("updated to match", out)
        self.assertIn('K_GENPATCHES_VER="1', (self.o.root / CP / BASE_EBUILD).read_text())
        self.assertEqual(self.o.package_readme(), doc_before)
        self.assertEqual(self.o.prepared, [], "same version: no tree prepared")

    def test_new_revision(self):
        pv = BASE_PV
        self.o.add_gentoo(f"{pv}-r1", gentoo_text())
        rc, out = self.o.run()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.o.ebuilds(), [f"{PN}-{pv}-r101.ebuild"])
        self.assertEqual(self.o.files(), [BASE_PATCH])
        self.assertEqual(self.o.prepared, [], "same kernel version: nothing to prepare")
        self.assertEqual(self.o.readme_row().split("|")[2].strip(), f"{pv}-r101")
        doc = self.o.package_readme()
        self.assertIn(f"Current versions: **{pv}-r101** (from Gentoo's `{PN}-{pv}-r1.ebuild`).", doc)
        self.assertIn(f"## Changes\n\n- **{pv}-r101:**", doc)
        cache = self.o.root / "metadata/md5-cache/sys-kernel"
        self.assertFalse((cache / f"{PN}-{BASE_PVR}").exists())
        self.assertTrue((cache / "cachyos-eac-kernel-bin-7.3.7_p3").exists(), "another package's cache entry is kept")

    def test_new_version_patch_applies_with_offset(self):
        self.o.add_gentoo("7.3.9", gentoo_text())
        new_source = ["added 1\n", "added 2\n"] + SOURCE
        self.o.add_tree("7.3.9", new_source)
        rc, out = self.o.run()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.o.prepared, [f"{PN}-7.3.9.ebuild"], "Gentoo's own ebuild is prepared")
        self.assertEqual(self.o.ebuilds(), [f"{PN}-7.3.8-r100.ebuild", f"{PN}-7.3.9-r100.ebuild"])
        new_patch = f"{PN}-7.3.9-{kbump.PATCH_NAME}"
        self.assertEqual(self.o.files(), sorted([BASE_PATCH, new_patch]))
        patch = self.o.root / CP / "files" / new_patch
        self.assertIn(f"Against {PN} 7.3.9.", patch.read_text())
        self.assertIn("Stand-in for the amdgpu fix.", patch.read_text())
        self.assert_patch_applies(patch, new_source)
        self.assertEqual(self.o.readme_row().split("|")[2].strip(), "7.3.8-r100, 7.3.9-r100")
        self.assertIn("**7.3.9-r100** (from Gentoo's `gentoo-sources-7.3.9.ebuild`)", self.o.package_readme())

    def test_new_series(self):
        self.o.add_gentoo("7.4.1", gentoo_text())
        self.o.add_tree("7.4.1", SOURCE)
        rc, out = self.o.run()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.o.ebuilds(), [f"{PN}-7.3.8-r100.ebuild", f"{PN}-7.4.1-r100.ebuild"])

    def test_prepare_fails(self):
        self.o.add_gentoo("7.3.9", gentoo_text())
        self.o.add_tree("7.3.9", None)
        before = self.o.snapshot()
        summary = Path(self._tmp.name) / "summary.md"
        rc, out = self.o.run("--summary", str(summary))
        self.assertEqual(rc, 3)
        self.assertIn("Portage couldn't prepare", out)
        self.assertEqual(self.o.snapshot(), before)
        self.assertIn("genpatches don't apply", summary.read_text())

    def test_prepare_failure_output_in_the_log(self):
        # A run that changes nothing opens no pull request, so Portage's
        # output has to reach the log, not only the summary
        self.o.add_gentoo("7.3.9", gentoo_text())
        self.o.add_tree("7.3.9", None)
        rc, out = self.o.run()
        self.assertEqual(rc, 3)
        self.assertIn(f"Portage's output for {PN}-7.3.9.ebuild:", out)
        self.assertIn("genpatches don't apply", out)

    def test_new_version_patch_fails(self):
        self.o.add_gentoo("7.3.9", gentoo_text())
        self.o.add_tree("7.3.9", [line.replace("line 5", "cinco") for line in SOURCE])
        summary = Path(self._tmp.name) / "summary.md"
        rc, out = self.o.run("--summary", str(summary))
        self.assertEqual(rc, 3)
        self.assertIn("problem: the patch doesn't apply to 7.3.9", out)
        self.assertEqual(self.o.ebuilds(), [f"{PN}-7.3.8-r100.ebuild", f"{PN}-7.3.9-r100.ebuild"])
        new_patch = self.o.root / CP / "files" / f"{PN}-7.3.9-{kbump.PATCH_NAME}"
        self.assertEqual(new_patch.read_text(), stand_in_patch(BASE_PV), "the old patch, for porting")
        text = summary.read_text()
        self.assertIn("**Needs attention:**", text)
        self.assertIn("FAILED", text)

    def test_new_version_file_gone(self):
        self.o.add_gentoo("7.3.9", gentoo_text())
        self.o.trees[f"{PN}-7.3.9.ebuild"] = SOURCE

        def prepare(ebuild, tmp):
            self.o.prepared.append(ebuild.name)
            tree = tmp / "linux"
            tree.mkdir()
            return tree
        out = io.StringIO()
        with redirect_stdout(out):
            rc = kbump.main(["--gentoo", str(self.o.gentoo)], root=self.o.root, prepare=prepare)
        self.assertEqual(rc, 3)
        self.assertIn("the patch doesn't apply to 7.3.9", out.getvalue())

    def test_new_version_already_upstream(self):
        """A new version with the fix is not added; the overlay keeps its
        versions Gentoo still has, and records the fixed version."""
        self.o.add_gentoo("7.3.9", gentoo_text())
        self.o.add_tree("7.3.9", PATCHED)
        rc, out = self.o.run()
        self.assertEqual(rc, 0, out)
        self.assertIn("has the fix", out)
        self.assertEqual(self.o.ebuilds(), [BASE_EBUILD])
        self.assertEqual(self.o.files(), [BASE_PATCH])
        self.assertIn("Gentoo versions with the fix: 7.3.9.", self.o.package_readme())
        self.assertEqual(self.o.versions(), BASE_PVR)

    def test_known_fixed_series_is_not_prepared_again(self):
        self.o.add_gentoo("7.3.9", gentoo_text())
        self.o.add_tree("7.3.9", PATCHED)
        self.o.run()
        self.o.prepared.clear()
        self.o.add_gentoo("7.3.10", gentoo_text())
        before = self.o.snapshot()
        rc, out = self.o.run()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.o.prepared, [], "7.3.10 is past the recorded 7.3.9: nothing downloaded")
        self.assertEqual(self.o.snapshot(), before)

    def test_fixed_in_one_series_still_adds_another(self):
        """A fix recorded for 7.3 says nothing about a new 7.4 series."""
        self.o.add_gentoo("7.3.9", gentoo_text())
        self.o.add_tree("7.3.9", PATCHED)
        self.o.run()
        self.o.add_gentoo("7.4.1", gentoo_text())
        self.o.add_tree("7.4.1", SOURCE)
        rc, out = self.o.run()
        self.assertEqual(rc, 0, out)
        self.assertIn(f"{PN}-7.4.1-r100.ebuild", self.o.ebuilds())

    def test_last_version_retired_removes_the_package(self):
        self.o.add_gentoo("7.3.9", gentoo_text())
        self.o.add_tree("7.3.9", PATCHED)
        self.o.run()
        self.o.remove_gentoo("7.3.8")
        rc, out = self.o.run()
        self.assertEqual(rc, 3)
        self.assertIn("the package is removed", out)
        self.assertFalse((self.o.root / CP).exists())
        self.assertEqual(sorted(p.name for p in (self.o.root / "metadata/md5-cache/sys-kernel").iterdir()),
                         ["cachyos-eac-kernel-bin-7.3.7_p3"])
        self.assertNotIn(f"[`{CP}`]", (self.o.root / "README.md").read_text())

    def test_no_amd64_ebuild(self):
        for p in (self.o.gentoo / CP).glob("*.ebuild"):
            p.write_text(gentoo_text("~arm64"))
        before = self.o.snapshot()
        rc, out = self.o.run()
        self.assertEqual(rc, 3)
        self.assertIn(f"no {CP} ebuild keyworded for amd64", out)
        self.assertEqual(self.o.snapshot(), before)

    def test_gentoo_older_than_overlay(self):
        for p in (self.o.gentoo / CP).glob("*.ebuild"):
            p.unlink()
        self.o.add_gentoo("7.3.1", gentoo_text())
        before = self.o.snapshot()
        rc, out = self.o.run()
        self.assertEqual(rc, 3)
        self.assertIn("has only older 7.3 versions", out)
        self.assertEqual(self.o.snapshot(), before)

    def test_dry_run(self):
        self.o.add_gentoo("7.3.9", gentoo_text())
        self.o.add_tree("7.3.9", SOURCE)
        before = self.o.snapshot()
        rc, out = self.o.run("--dry-run")
        self.assertEqual(rc, 0)
        self.assertIn("new version 7.3.9-r100", out)
        self.assertEqual(self.o.snapshot(), before)

    def test_missing_docs_line_is_a_problem(self):
        doc = self.o.root / CP / "README.md"
        doc.write_text(re.sub(r"^Current versions: .*\n", "", doc.read_text(), flags=re.M))
        self.o.add_gentoo(f"{BASE_PV}-r1", gentoo_text())
        rc, out = self.o.run()
        self.assertEqual(rc, 3)
        self.assertIn("no 'Current versions:' line", out)
        self.assertEqual(self.o.readme_row().split("|")[2].strip(), f"{BASE_PV}-r101")



class TestKeptVersions(unittest.TestCase):
    """The overlay keeps each version while Gentoo has it, and follows each
    kernel series it carries."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.o = Overlay(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def carry(self, *pvs):
        """Has the overlay add Gentoo's versions pvs, next to the real one."""
        for pv in pvs:
            self.o.add_gentoo(pv, gentoo_text())
            self.o.add_tree(pv, SOURCE)
        rc, out = self.o.run()
        self.assertEqual(rc, 0, out)

    def test_retired_when_gentoo_removes_it(self):
        self.carry("7.3.9")
        self.o.remove_gentoo("7.3.8")
        rc, out = self.o.run()
        self.assertEqual(rc, 0, out)
        self.assertIn("retired 7.3.8-r100", out)
        self.assertEqual(self.o.ebuilds(), [f"{PN}-7.3.9-r100.ebuild"])
        self.assertEqual(self.o.files(), [f"{PN}-7.3.9-{kbump.PATCH_NAME}"])
        self.assertFalse((self.o.root / "metadata/md5-cache/sys-kernel" / f"{PN}-7.3.8-r100").exists())
        self.assertEqual(self.o.versions(), "7.3.9-r100")
        self.assertIn(f"- **7.3.8-r100** retired: Gentoo removed `{PN}-7.3.8.ebuild`.", self.o.package_readme())

    def test_retired_alone_keeps_the_docs_valid(self):
        """Gentoo removes a version and adds none: the retirement is the first
        Changes entry, and the docs still pass the real-files checks."""
        self.carry("7.3.9")
        self.o.remove_gentoo("7.3.8")
        rc, out = self.o.run()
        self.assertEqual(rc, 0, out)
        doc = self.o.package_readme()
        self.assertTrue(doc.split("## Changes\n\n", 1)[1].startswith("- **7.3.8-r100** retired: "))
        assert_changes_list(self, doc, "7.3.9-r100")

    def test_replaced_in_its_series(self):
        """Gentoo replaces 7.3.8 with 7.3.10 in one go: retire one, port to the other."""
        self.o.remove_gentoo("7.3.8")
        self.o.add_gentoo("7.3.10", gentoo_text())
        self.o.add_tree("7.3.10", ["added\n"] + SOURCE)
        rc, out = self.o.run()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.o.ebuilds(), [f"{PN}-7.3.10-r100.ebuild"])
        self.assertEqual(self.o.files(), [f"{PN}-7.3.10-{kbump.PATCH_NAME}"])

    def test_older_series_follows_its_point_releases(self):
        """With 7.4 carried too, a new 7.3 point release is still added."""
        self.carry("7.4.1")
        self.o.add_gentoo("7.3.10", gentoo_text())
        self.o.add_tree("7.3.10", SOURCE)
        rc, out = self.o.run()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.o.ebuilds(), [f"{PN}-7.3.10-r100.ebuild", f"{PN}-7.3.8-r100.ebuild",
                                            f"{PN}-7.4.1-r100.ebuild"])
        self.assertEqual(self.o.versions(), "7.3.8-r100, 7.3.10-r100, 7.4.1-r100")

    def test_series_dropped_by_gentoo(self):
        self.carry("7.4.1")
        self.o.remove_gentoo("7.3.8")
        rc, out = self.o.run()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.o.ebuilds(), [f"{PN}-7.4.1-r100.ebuild"])

    def test_revision_of_an_older_kept_version(self):
        self.carry("7.4.1")
        self.o.add_gentoo(f"{BASE_PV}-r1", gentoo_text())
        self.o.remove_gentoo(BASE_PV)
        rc, out = self.o.run()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.o.ebuilds(), [f"{PN}-{BASE_PV}-r101.ebuild", f"{PN}-7.4.1-r100.ebuild"])
        self.assertEqual(self.o.prepared, [f"{PN}-7.4.1.ebuild"], "a revision is not prepared")

    def test_never_adds_older_kernels(self):
        for pv in ("7.2.20", "7.3.7"):
            self.o.add_gentoo(pv, gentoo_text())
        before = self.o.snapshot()
        rc, out = self.o.run()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.o.snapshot(), before)
        self.assertEqual(self.o.prepared, [])

    def test_up_to_date_with_several_versions(self):
        self.carry("7.4.1")
        before = self.o.snapshot()
        self.o.prepared.clear()
        rc, out = self.o.run()
        self.assertEqual(rc, 0, out)
        self.assertIn("up to date", out)
        self.assertEqual(self.o.snapshot(), before)
        self.assertEqual(self.o.prepared, [])


if __name__ == "__main__":
    unittest.main()
