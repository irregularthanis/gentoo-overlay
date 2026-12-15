#!/usr/bin/env python3
"""Follow Gentoo's sys-kernel/gentoo-sources ebuilds, kernel series by series.

Each overlay version is one of Gentoo's gentoo-sources ebuilds keyworded for
amd64 (stable or ~amd64: the kernel series this fix is for are only ~amd64
in Gentoo) with two changes: KEYWORDS="~amd64" and a PATCHES+= block for the
amdgpu cursor idle fix (see make_ebuild), before src_prepare. kernel-2.eclass
applies PATCHES after Gentoo's genpatches. Gentoo's revision N becomes the
overlay's revision 100 + N, so Gentoo's 7.3.8 is the overlay's 7.3.8-r100.
Every gentoo-sources version is its own slot, so several can be installed.

The overlay can carry several versions, one patch file per version. A run:

1. Keeps every overlay version while Gentoo still has that kernel version,
   following Gentoo's changes to its ebuild and new revisions of it. When
   Gentoo removes it, the overlay version retires. If Gentoo has only older
   versions left in that series, nothing is retired and the run reports a
   problem.
2. For each kernel series (7.3, 7.4, ...) the overlay carries, adds Gentoo's
   newest version in that series when it is newer than the overlay's.
3. Adds Gentoo's newest version when it starts a series newer than any the
   overlay carries.

To add a version, Portage prepares Gentoo's ebuild (`ebuild ... prepare`:
the kernel tarball plus genpatches, exactly as it installs them), the
patch of the overlay's newest version in that series (or overall, for a new
series) is applied with no fuzz, and written again against the result. If it
doesn't apply, the new ebuild still gets the old patch, so a pull request
can show what needs porting, and the run reports a problem. If it applies in
reverse, that kernel has the fix: it is not added, and the package README's
"Gentoo versions with the fix" line records it, so later runs skip that
series' versions from there on without preparing them. Older overlay
versions stay until Gentoo removes them; when the last one retires, the
package is removed, reported as a problem so the docs and CI get cleaned up
by hand before merging.

Preparing a tree needs Portage, so the daily workflow runs this script in
Gentoo's stage3 container. Unless --dry-run is given, also updates the
versions in the README's package table and the package README's "Current
versions" line and "Changes" list. With --summary FILE, writes a Markdown
summary for the pull request.

Exits with status 3 when the overlay needs attention (a patch doesn't apply,
Portage can't prepare an ebuild, the package was removed, Gentoo has no
amd64 ebuild, a docs line is missing). The daily workflow then opens its
pull request as a draft and fails the run.

Usage: scripts/gentoo_sources_bump.py [--gentoo DIR] [--dry-run] [--summary FILE]
"""
import argparse
import difflib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CP = "sys-kernel/gentoo-sources"
PN = CP.split("/")[1]
ARCH = "amd64"
REV_BASE = 100
PATCH_NAME = "amdgpu-cursor-idle.patch"
UPSTREAM_ISSUE = "https://gitlab.freedesktop.org/drm/amd/-/issues/6115"


class Run:
    """What a run found and did, for the log, the summary and the exit code."""

    def __init__(self):
        self.notes = []
        self.problems = []
        self.patch_output = ""

    def note(self, msg):
        print(msg)
        self.notes.append(msg)

    def problem(self, msg):
        print(f"problem: {msg}")
        self.problems.append(msg)


# --- Versions ----------------------------------------------------------------

_VER = re.compile(r"^(\d+(?:\.\d+)*)([a-z]?)((?:_(?:alpha|beta|pre|rc|p)\d*)*)(?:-r(\d+))?$")
_SUFFIX = {"alpha": 0, "beta": 1, "pre": 2, "rc": 3, "p": 5}


def version_key(pvr):
    """Sort key for a Gentoo version with optional revision (PMS order)."""
    m = _VER.match(pvr)
    if not m:
        raise ValueError(f"not a Gentoo version: {pvr}")
    nums = tuple(int(n) for n in m.group(1).split("."))
    letter = ord(m.group(2)) if m.group(2) else 0
    suffixes = [(_SUFFIX[name], int(num or 0))
                for name, num in re.findall(r"_(alpha|beta|pre|rc|p)(\d*)", m.group(3))]
    suffixes.append((4, 0))  # no suffix sorts between _rc and _p
    return nums, letter, tuple(suffixes), int(m.group(4) or 0)


def split_pvr(pvr):
    """'7.3.8-r1' -> ('7.3.8', 1); '7.3.8' -> ('7.3.8', 0)."""
    m = re.match(r"^(.*?)(?:-r(\d+))?$", pvr)
    return m.group(1), int(m.group(2) or 0)


def overlay_pvr(gentoo_pvr):
    pv, rev = split_pvr(gentoo_pvr)
    return f"{pv}-r{REV_BASE + rev}"


def gentoo_pvr(overlay):
    pv, rev = split_pvr(overlay)
    if rev < REV_BASE:
        raise ValueError(f"overlay revision below r{REV_BASE}: {overlay}")
    return pv if rev == REV_BASE else f"{pv}-r{rev - REV_BASE}"


def ebuild_pvr(path):
    return path.name[len(PN) + 1:-len(".ebuild")]


# --- Gentoo's ebuilds --------------------------------------------------------

def keywords(text):
    m = re.search(r'^KEYWORDS="([^"]*)"', text, re.M)
    return m.group(1).split() if m else []


def amd64_ebuilds(gentoo):
    """Gentoo's ebuilds keyworded for amd64 (stable or ~)."""
    return [p for p in (gentoo / CP).glob(f"{PN}-*.ebuild")
            if {ARCH, f"~{ARCH}"} & set(keywords(p.read_text()))]


def pv_of(pvr):
    return split_pvr(pvr)[0]


def series(pv):
    """'7.3.8' -> '7.3'."""
    return ".".join(pv.split(".")[:2])


def overlay_block(gentoo_name):
    return (f"# Overlay: Gentoo's {gentoo_name} plus this patch. It fixes\n"
            "# the amdgpu cursor stutter with two or more displays (accepted upstream,\n"
            f"# {UPSTREAM_ISSUE}).\n"
            "PATCHES+=(\n"
            f"\t\"${{FILESDIR}}\"/${{P}}-{PATCH_NAME}\n"
            ")\n")


def make_ebuild(text, gentoo_name):
    """The overlay's ebuild for Gentoo's ebuild text: the block goes after
    Gentoo's PATCHES list, or before src_prepare (or the first function)
    when there is none. Raises ValueError if the ebuild has changed in a way
    this can't follow."""
    text, n = re.subn(r'^KEYWORDS="[^"]*"$', 'KEYWORDS="~amd64"', text, flags=re.M)
    if n != 1:
        raise ValueError(f"Gentoo's {gentoo_name} has no single KEYWORDS line")
    lists = list(re.finditer(r"^PATCHES=\(\n(?:.*\n)*?\)\n", text, re.M))
    if len(lists) > 1:
        raise ValueError(f"Gentoo's {gentoo_name} sets PATCHES more than once; place the overlay's patch by hand")
    if lists:
        end = lists[0].end()
        return text[:end] + "\n" + overlay_block(gentoo_name) + text[end:]
    if re.search(r"^\s*PATCHES", text, re.M):
        raise ValueError(f"Gentoo's {gentoo_name} sets PATCHES in a form this can't follow; place the overlay's patch by hand")
    m = (re.search(r"^src_prepare\(\) \{$", text, re.M)
         or re.search(r"^[a-z_]+\(\) \{$", text, re.M))
    if not m:
        raise ValueError(f"Gentoo's {gentoo_name} defines no phase function to put PATCHES before")
    return text[:m.start()] + overlay_block(gentoo_name) + "\n" + text[m.start():]


def sync_files(gentoo_dir, pkg, dry_run):
    """Makes the overlay's files/ hold Gentoo's files (gentoo-sources has
    none today) plus the overlay's patches. Returns the names that changed."""
    ours = re.compile(rf"^{re.escape(PN)}-.*-{re.escape(PATCH_NAME)}$")
    theirs = {p.name: p.read_bytes() for p in (gentoo_dir / "files").glob("*")} \
        if (gentoo_dir / "files").is_dir() else {}
    files = pkg / "files"
    have = {p.name: p.read_bytes() for p in files.glob("*") if not ours.match(p.name)} \
        if files.is_dir() else {}
    changed = sorted(n for n in theirs.keys() | have.keys() if theirs.get(n) != have.get(n))
    if changed and not dry_run:
        files.mkdir(exist_ok=True)
        for name in changed:
            if name in theirs:
                (files / name).write_bytes(theirs[name])
            else:
                (files / name).unlink()
    return changed


def prepare_tree(ebuild, tmp):
    """Has Portage unpack and prepare Gentoo's ebuild under tmp (the kernel
    tarball plus genpatches, as installed) and returns the source tree. Runs
    in the bump workflow's stage3 container, as root."""
    # tempfile makes tmp root-only (0700), but with FEATURES=userpriv (on in
    # stage3) the unpack phase runs as the portage user, which must reach
    # PORTAGE_TMPDIR/portage
    os.chmod(tmp, 0o755)
    env = dict(os.environ, PORTAGE_TMPDIR=str(tmp))
    r = subprocess.run(["ebuild", str(ebuild), "clean", "prepare"], env=env, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if r.returncode != 0:
        raise RuntimeError(f"ebuild {ebuild.name} prepare failed:\n{r.stdout[-4000:]}")
    # Portage's build dir is PORTAGE_TMPDIR/portage/<category>/<PF>
    work = Path(tmp) / "portage" / CP.split("/")[0] / ebuild.name[:-len(".ebuild")] / "work"
    if not work.is_dir():
        raise RuntimeError(f"ebuild {ebuild.name} prepare left no {work}")
    trees = [p for p in work.iterdir() if p.is_dir() and p.name.startswith("linux-")]
    if len(trees) != 1:
        raise RuntimeError(f"expected one linux-* tree in {work}, found {len(trees)}")
    return trees[0]


# --- The patch ---------------------------------------------------------------

def split_patch(text):
    """(description header, diff body)."""
    i = text.find("diff --git ")
    if i < 0:
        i = text.find("--- ")
    if i < 0:
        raise ValueError("the patch has no diff")
    return text[:i], text[i:]


def patched_files(body):
    return re.findall(r"^\+\+\+ b/(\S+)", body, re.M)


def run_patch(srcdir, body, *args):
    # --force, like Gentoo's eapply: never asks, and never treats a patch that
    # looks already applied as reversed (--batch would apply it backwards)
    return subprocess.run(["patch", "-p1", "--force", "--fuzz=0", "--no-backup-if-mismatch", *args],
                          cwd=srcdir, input=body, text=True, capture_output=True)


def rediff(body, srcdir, patched):
    """The patch written again against the sources in srcdir (unpatched),
    given the same files patched in patched."""
    out = []
    for name in patched_files(body):
        old = (srcdir / name).read_text().splitlines(keepends=True)
        new = (patched / name).read_text().splitlines(keepends=True)
        out.append(f"diff --git a/{name} b/{name}\n")
        out.extend(difflib.unified_diff(old, new, f"a/{name}", f"b/{name}"))
    return "".join(out)


def port_patch(patch_text, tree, run):
    """Applies this patch (no fuzz) to a copy of the files it touches in the
    prepared tree. Returns ("ported", new patch text), ("upstream", None) or
    ("failed", None)."""
    header, body = split_patch(patch_text)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for name in patched_files(body):
            if not (tree / name).is_file():
                run.patch_output = f"{name} is not in the new kernel"
                return "failed", None
            (work / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(tree / name, work / name)
        result = run_patch(work, body)
        if result.returncode == 0:
            return "ported", header + rediff(body, tree, work)
        run.patch_output = result.stdout + result.stderr
        if run_patch(tree, body, "-R", "--dry-run").returncode == 0:
            return "upstream", None
        return "failed", None


# --- Docs --------------------------------------------------------------------

FIXED_LINE = re.compile(r"^Gentoo versions with the fix: (.*)\.$", re.M)


def read_fixed(pkg):
    """Versions recorded as having the fix, or None if the line is missing."""
    m = FIXED_LINE.search((pkg / "README.md").read_text())
    if not m:
        return None
    return [] if m.group(1) == "none yet" else [v.strip() for v in m.group(1).split(",")]


def known_fixed(fixed, pv):
    """Whether a recorded version of the same series, at or below pv, has the fix."""
    return any(series(f) == series(pv) and version_key(f) <= version_key(pv) for f in fixed or [])


def update_docs(root, versions, added, retired, fixed, run):
    """versions: the overlay's versions after the run, as {pvr: Gentoo ebuild name}."""
    pvrs = sorted(versions, key=version_key)
    readme = root / "README.md"
    text = readme.read_text()
    row = re.compile(r"^(\| \[`" + re.escape(CP) + r"`\]\([^)]*\) \| )[^|]+( \|)", re.M)
    text, n = row.subn(rf"\g<1>{', '.join(pvrs)}\g<2>", text)
    if n != 1:
        run.problem(f"README.md: no row for {CP} in the package table, its versions were not updated")
    else:
        readme.write_text(text)

    doc = root / CP / "README.md"
    text = doc.read_text()
    current = ", ".join(f"**{v}** (from Gentoo's `{versions[v]}`)" for v in pvrs)
    text, n = re.subn(r"^Current versions: .*$", lambda _: f"Current versions: {current}.", text, flags=re.M)
    if n != 1:
        run.problem(f"{CP}/README.md: no 'Current versions:' line, it was not updated")
    line = f"Gentoo versions with the fix: {', '.join(fixed) if fixed else 'none yet'}."
    text, n = FIXED_LINE.subn(lambda _: line, text)
    if n != 1 and fixed:
        run.problem(f"{CP}/README.md: no 'Gentoo versions with the fix:' line, {', '.join(fixed)} not recorded")
    entries = [f"- **{v}:** Gentoo's `{name}` with the patch, from the bump workflow.\n" for v, name in added]
    entries += [f"- **{v}** retired: Gentoo removed `{PN}-{gentoo_pvr(v)}.ebuild`.\n" for v in retired]
    entries = [e for e in entries if e not in text]
    if entries:
        text, n = re.subn(r"^(## Changes\n\n)", lambda m: m.group(1) + "".join(entries), text, flags=re.M)
        if n != 1:
            run.problem(f"{CP}/README.md: no '## Changes' list, the changes were not added")
    doc.write_text(text)


def remove_from_docs(root, run):
    readme = root / "README.md"
    text = readme.read_text()
    text, n = re.subn(r"^\| \[`" + re.escape(CP) + r"`\].*\n", "", text, flags=re.M)
    if n == 1:
        readme.write_text(text)
    else:
        run.problem(f"README.md: no row for {CP} in the package table to remove")


# --- Main --------------------------------------------------------------------

def write_summary(path, old, new, run):
    lines = ["| Package | Before | After |", "|---|---|---|",
             f"| `{CP}` | {', '.join(old) or '-'} | {', '.join(new) or 'removed'} |", ""]
    for n in run.notes:
        lines.append(f"- {n}")
    if run.problems:
        lines += ["", "**Needs attention:**", ""]
        lines += [f"- {p}" for p in run.problems]
    if run.patch_output:
        lines += ["", "<details><summary>patch output</summary>", "", "```", run.patch_output.rstrip(), "```",
                  "", "</details>"]
    Path(path).write_text("\n".join(lines) + "\n")


def patch_path(pkg, pv):
    return pkg / "files" / f"{PN}-{pv}-{PATCH_NAME}"


def bump(root, gentoo, dry_run, run, prepare=prepare_tree):
    """Returns (overlay versions before, overlay versions after)."""
    pkg = root / CP
    ours = sorted(pkg.glob(f"{PN}-*.ebuild"), key=lambda p: version_key(ebuild_pvr(p)))
    if not ours:
        raise SystemExit(f"no {PN} ebuild in the overlay")
    before = [ebuild_pvr(p) for p in ours]

    theirs = amd64_ebuilds(gentoo)
    if not theirs:
        run.problem(f"Gentoo has no {CP} ebuild keyworded for {ARCH}; nothing changed")
        return before, before
    by_pv = {}  # Gentoo's kernel version -> its newest revision's ebuild
    for p in theirs:
        pv = pv_of(ebuild_pvr(p))
        if pv not in by_pv or version_key(ebuild_pvr(p)) > version_key(ebuild_pvr(by_pv[pv])):
            by_pv[pv] = p

    fixed = read_fixed(pkg)
    fixed_before = list(fixed or [])
    versions = {}       # overlay pvr after the run -> Gentoo ebuild name
    writes = {}         # path -> text
    removes = []        # paths
    added, retired = [], []
    carried = sorted({series(pv_of(v)) for v in before}, key=version_key)

    # 1. The overlay's versions: follow Gentoo's ebuild of the same kernel version
    for eb in ours:
        pvr = ebuild_pvr(eb)
        pv = pv_of(pvr)
        g = by_pv.get(pv)
        if g is None:
            older = [v for v in by_pv if series(v) == series(pv)]
            if older and all(version_key(v) < version_key(pv) for v in older):
                run.problem(f"Gentoo removed {PN}-{gentoo_pvr(pvr)}.ebuild but has only older {series(pv)} "
                            f"versions ({', '.join(sorted(older, key=version_key))}); {pvr} is kept")
                versions[pvr] = f"{PN}-{gentoo_pvr(pvr)}.ebuild"
                continue
            run.note(f"retired {pvr}: Gentoo removed {PN}-{gentoo_pvr(pvr)}.ebuild")
            retired.append(pvr)
            removes += [eb, patch_path(pkg, pv)]
            continue
        g_pvr = ebuild_pvr(g)
        new_pvr = overlay_pvr(g_pvr)
        if version_key(new_pvr) < version_key(pvr):
            run.problem(f"Gentoo's {g.name} is older than the overlay's base for {pvr}; {pvr} is kept")
            versions[pvr] = f"{PN}-{gentoo_pvr(pvr)}.ebuild"
            continue
        try:
            new_text = make_ebuild(g.read_text(), g.name)
        except ValueError as e:
            run.problem(str(e))
            versions[pvr] = f"{PN}-{gentoo_pvr(pvr)}.ebuild"
            continue
        versions[new_pvr] = g.name
        if new_pvr == pvr:
            if eb.read_text() != new_text:
                run.note(f"Gentoo changed {g.name}; {pvr} updated to match")
                writes[eb] = new_text
        else:
            run.note(f"new version {new_pvr} (Gentoo's {g_pvr}, was {pvr})")
            added.append((new_pvr, g.name))
            writes[pkg / f"{PN}-{new_pvr}.ebuild"] = new_text
            removes.append(eb)

    # 2. and 3. Versions to add: Gentoo's newest in each carried series, and a newer series
    candidates = []
    for s in carried:
        in_series = [pv for pv in by_pv if series(pv) == s]
        if not in_series:
            continue
        top = max(in_series, key=version_key)
        mine = [pv_of(v) for v in before if series(pv_of(v)) == s]
        if version_key(top) > version_key(max(mine, key=version_key)):
            candidates.append((by_pv[top], max(mine, key=version_key)))
    newest = max(by_pv, key=version_key)
    newest_mine = max((pv_of(v) for v in before), key=version_key)
    if series(newest) not in carried and version_key(newest) > version_key(newest_mine):
        candidates.append((by_pv[newest], newest_mine))

    for g, src_pv in candidates:
        g_pvr = ebuild_pvr(g)
        new_pvr = overlay_pvr(g_pvr)
        g_pv = pv_of(g_pvr)
        if known_fixed(fixed, g_pv):
            print(f"{CP}: {g_pvr} is not added, Gentoo's {series(g_pv)} kernels have the fix from {fixed}")
            continue
        try:
            new_text = make_ebuild(g.read_text(), g.name)
        except ValueError as e:
            run.problem(str(e))
            continue
        patch_text = patch_path(pkg, src_pv).read_text()
        with tempfile.TemporaryDirectory() as tmp:
            try:
                tree = prepare(g, Path(tmp))
            except RuntimeError as e:
                run.patch_output = str(e)
                run.problem(f"Portage couldn't prepare Gentoo's {g.name}, so the patch couldn't be tried")
                # Also in the log: the summary only reaches a pull request,
                # and a run that changes nothing opens none
                print(f"Portage's output for {g.name}:\n{str(e).rstrip()}")
                continue
            status, ported = port_patch(patch_text, tree, run)
        if status == "upstream":
            run.note(f"Gentoo's {g_pvr} has the fix (the patch applies in reverse): not added, and recorded so "
                     f"later {series(g_pv)} versions are skipped. Gentoo's own version is higher than the overlay's, "
                     "so users get it; the overlay's older versions retire as Gentoo removes them")
            fixed = sorted(set(fixed or []) | {g_pv}, key=version_key)
            continue
        run.note(f"new version {new_pvr} (Gentoo's {g_pvr})")
        if status == "ported":
            patch_text = re.sub(rf"^Against {re.escape(PN)} {re.escape(src_pv)}\.$",
                                f"Against {PN} {g_pv}.", ported, flags=re.M)
            run.note(f"the patch applies to {g_pv} and was written again against it")
        else:
            run.problem(f"the patch doesn't apply to {g_pv}: port it to the new version "
                        f"(files/{patch_path(pkg, g_pv).name} is still the {src_pv} patch)")
        versions[new_pvr] = g.name
        added.append((new_pvr, g.name))
        writes[pkg / f"{PN}-{new_pvr}.ebuild"] = new_text
        writes[patch_path(pkg, g_pv)] = patch_text

    after = sorted(versions, key=version_key)
    if not after:
        run.problem("Gentoo removed every version the overlay carries: the package is removed; "
                    "remove its CI workflows, tests and docs before merging")
        if not dry_run:
            shutil.rmtree(pkg)
            for entry in (root / "metadata" / "md5-cache" / CP.split("/")[0]).glob(f"{PN}-*"):
                entry.unlink()
            remove_from_docs(root, run)
        return before, []

    changed_files = sync_files(gentoo / CP, pkg, dry_run)
    if changed_files:
        run.note(f"files/ updated from Gentoo's: {', '.join(changed_files)}")
    if fixed != fixed_before:
        run.note(f"recorded Gentoo versions with the fix: {', '.join(fixed)}")
    if fixed is None:
        run.problem(f"{CP}/README.md: no 'Gentoo versions with the fix:' line")
    if not dry_run:
        for path in removes:
            if path not in writes and path.exists():
                path.unlink()
        for path, text in writes.items():
            path.write_text(text)
        cache = root / "metadata" / "md5-cache" / CP.split("/")[0]
        for v in before:
            if v not in versions and (cache / f"{PN}-{v}").exists():
                (cache / f"{PN}-{v}").unlink()
        if after != before or added or retired or fixed != fixed_before:
            update_docs(root, versions, added, retired, fixed, run)
    if after == before and not writes and not changed_files and fixed == fixed_before:
        print(f"{CP}: {', '.join(after)} up to date with Gentoo's ebuilds")
    return before, after


def main(argv=None, root=ROOT, prepare=prepare_tree):
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--gentoo", type=Path, default=Path("/var/db/repos/gentoo"),
                    help="Gentoo repository checkout (default: /var/db/repos/gentoo)")
    ap.add_argument("--dry-run", action="store_true", help="report only, change nothing")
    ap.add_argument("--summary", type=Path, help="write a Markdown summary for the pull request")
    args = ap.parse_args(argv)

    run = Run()
    before, after = bump(root, args.gentoo, args.dry_run, run, prepare)
    if args.summary:
        write_summary(args.summary, before, after, run)
    return 3 if run.problems else 0


if __name__ == "__main__":
    sys.exit(main())
