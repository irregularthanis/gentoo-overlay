#!/usr/bin/env python3
"""Follow Gentoo's newest sys-kernel/gentoo-sources ebuild.

The overlay's gentoo-sources is Gentoo's newest amd64 ebuild (stable or
~amd64: the kernel series this fix is for are only ~amd64 in Gentoo) with
two changes: KEYWORDS="~amd64" and a PATCHES+= block for the amdgpu cursor
idle fix (see make_ebuild), before src_prepare. kernel-2.eclass applies
PATCHES after Gentoo's genpatches. Gentoo's revision N becomes the overlay's
revision 100 + N, so Gentoo's 7.3.8 is the overlay's 7.3.8-r100. The
overlay keeps only that one version; Gentoo's other kernel series stay
Gentoo's.

What a run does, compared with Gentoo's newest amd64 ebuild:

- Same version, same ebuild: nothing.
- Same version, Gentoo changed its ebuild: updates the overlay's.
- New revision of the same kernel version: new ebuild, same patch.
- New kernel version: has Portage prepare Gentoo's ebuild (`ebuild ...
  prepare`: the kernel tarball plus genpatches, exactly as it installs
  them), applies this patch to that tree with no fuzz, and writes it again
  against the result. If it doesn't apply, the new ebuild still gets the old
  patch, so a pull request can show what needs porting, and the run reports
  a problem. If it applies in reverse, the kernel has the fix: the package
  is removed, also reported as a problem so the docs and CI get cleaned up
  by hand before merging.

Preparing a tree needs Portage, so the daily workflow runs this script in
Gentoo's stage3 container. Unless --dry-run is given, also updates the
version in the README's package table and the package README's "Current
version" line and "Changes" list. With --summary FILE, writes a Markdown
summary for the pull request.

Exits with status 3 when the overlay needs attention (the patch doesn't
apply, the kernel has the fix, Gentoo has no amd64 ebuild, a docs line is
missing). The daily workflow then opens its pull request as a draft and
fails the run.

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


def newest(gentoo):
    """Path of Gentoo's newest ebuild keyworded for amd64 (stable or ~), or None."""
    ours = [p for p in (gentoo / CP).glob(f"{PN}-*.ebuild")
            if {ARCH, f"~{ARCH}"} & set(keywords(p.read_text()))]
    return max(ours, key=lambda p: version_key(ebuild_pvr(p)), default=None)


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
    env = dict(os.environ, PORTAGE_TMPDIR=str(tmp))
    r = subprocess.run(["ebuild", str(ebuild), "clean", "prepare"], env=env, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if r.returncode != 0:
        raise RuntimeError(f"ebuild {ebuild.name} prepare failed:\n{r.stdout[-4000:]}")
    work = Path(tmp) / "portage" / CP / ebuild.name[:-len(".ebuild")] / "work"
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

def update_docs(root, old_pvr, new_pvr, gentoo_name, run):
    readme = root / "README.md"
    text = readme.read_text()
    row = re.compile(r"^(\| \[`" + re.escape(CP) + r"`\]\([^)]*\) \| )[^|]+( \|)", re.M)
    text, n = row.subn(rf"\g<1>{new_pvr}\g<2>", text)
    if n != 1:
        run.problem(f"README.md: no row for {CP} in the package table, its version was not updated")
    else:
        readme.write_text(text)

    doc = root / CP / "README.md"
    text = doc.read_text()
    text, n = re.subn(r"^Current version: .*$",
                      f"Current version: **{new_pvr}**, from Gentoo's `{gentoo_name}`.", text, flags=re.M)
    if n != 1:
        run.problem(f"{CP}/README.md: no 'Current version:' line, it was not updated")
    if new_pvr != old_pvr and f"- **{new_pvr}:**" not in text:
        entry = f"- **{new_pvr}:** Gentoo's `{gentoo_name}` with the patch, from the bump workflow.\n"
        text, n = re.subn(r"^(## Changes\n\n)", rf"\g<1>{entry}", text, flags=re.M)
        if n != 1:
            run.problem(f"{CP}/README.md: no '## Changes' list, the new version was not added")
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

def write_summary(path, old, new, gentoo_name, status, run):
    lines = ["| Package | Old | New | From Gentoo's | Patch |", "|---|---|---|---|---|",
             f"| `{CP}` | {old or '-'} | {new or 'removed'} | `{gentoo_name or '-'}` | {status} |", ""]
    for n in run.notes:
        lines.append(f"- {n}")
    if run.problems:
        lines += ["", "**Needs attention:**", ""]
        lines += [f"- {p}" for p in run.problems]
    if run.patch_output:
        lines += ["", "<details><summary>patch output</summary>", "", "```", run.patch_output.rstrip(), "```",
                  "", "</details>"]
    Path(path).write_text("\n".join(lines) + "\n")


def bump(root, gentoo, dry_run, run, prepare=prepare_tree):
    """Returns (old overlay version, new overlay version or None if removed,
    Gentoo's ebuild name, patch status)."""
    pkg = root / CP
    ours = sorted(pkg.glob(f"{PN}-*.ebuild"), key=lambda p: version_key(ebuild_pvr(p)))
    if len(ours) != 1:
        raise SystemExit(f"expected one {PN} ebuild in the overlay, found {len(ours)}")
    old_eb = ours[0]
    old_pvr = ebuild_pvr(old_eb)
    old_pv, _ = split_pvr(old_pvr)

    theirs = newest(gentoo)
    if theirs is None:
        run.problem(f"Gentoo has no {CP} ebuild keyworded for {ARCH}; nothing changed")
        return old_pvr, old_pvr, None, "unchanged"
    g_pvr = ebuild_pvr(theirs)
    new_pvr = overlay_pvr(g_pvr)
    new_pv, _ = split_pvr(new_pvr)
    if version_key(new_pvr) < version_key(old_pvr):
        run.problem(f"Gentoo's newest {ARCH} ebuild ({g_pvr}) is older than the overlay's base "
                    f"({gentoo_pvr(old_pvr)}); nothing changed")
        return old_pvr, old_pvr, theirs.name, "unchanged"

    g_text = theirs.read_text()
    try:
        new_text = make_ebuild(g_text, theirs.name)
    except ValueError as e:
        run.problem(str(e))
        return old_pvr, old_pvr, theirs.name, "unchanged"

    new_eb = pkg / f"{PN}-{new_pvr}.ebuild"
    if new_pvr == old_pvr:
        changed_files = sync_files(theirs.parent, pkg, dry_run)
        if changed_files:
            run.note(f"Gentoo changed files/: {', '.join(changed_files)}; the overlay's copies updated")
        if old_eb.read_text() == new_text:
            if not changed_files:
                print(f"{CP}: {old_pvr} is up to date with Gentoo's {theirs.name}")
            return old_pvr, old_pvr, theirs.name, "unchanged"
        run.note(f"Gentoo changed {theirs.name}; {new_pvr} updated to match")
        if not dry_run:
            new_eb.write_text(new_text)
        return old_pvr, new_pvr, theirs.name, "unchanged"

    run.note(f"new version {new_pvr} (Gentoo's {g_pvr}, was {old_pvr})")
    old_patch = pkg / "files" / f"{PN}-{old_pv}-{PATCH_NAME}"
    new_patch = pkg / "files" / f"{PN}-{new_pv}-{PATCH_NAME}"
    patch_text = old_patch.read_text()
    status = "unchanged"

    if new_pv != old_pv:
        with tempfile.TemporaryDirectory() as tmp:
            try:
                tree = prepare(theirs, Path(tmp))
            except RuntimeError as e:
                run.patch_output = str(e)
                run.problem(f"Portage couldn't prepare Gentoo's {theirs.name}, so the patch couldn't be tried")
                return old_pvr, old_pvr, theirs.name, "unchanged"
            status, ported = port_patch(patch_text, tree, run)
        if status == "ported":
            patch_text = re.sub(rf"^Against {re.escape(PN)} {re.escape(old_pv)}\.$",
                                f"Against {PN} {new_pv}.", ported, flags=re.M)
            run.note(f"the patch applies to {new_pv} and was written again against it")
        elif status == "upstream":
            run.problem(f"the patch applies to {new_pv} in reverse: the kernel has the fix. The package is "
                        "removed; remove its CI workflows, tests and docs before merging")
            if not dry_run:
                shutil.rmtree(pkg)
                for entry in (root / "metadata" / "md5-cache" / CP.split("/")[0]).glob(f"{PN}-*"):
                    entry.unlink()
                remove_from_docs(root, run)
            return old_pvr, None, theirs.name, "already upstream"
        else:
            run.problem(f"the patch doesn't apply to {new_pv}: port it to the new version "
                        f"(files/{new_patch.name} is still the {old_pv} patch)")

    changed_files = sync_files(theirs.parent, pkg, dry_run)
    if changed_files:
        run.note(f"files/ updated from Gentoo's: {', '.join(changed_files)}")
    if not dry_run:
        new_eb.write_text(new_text)
        old_eb.unlink()
        if new_patch != old_patch:
            new_patch.write_text(patch_text)
            old_patch.unlink()
        cache = root / "metadata" / "md5-cache" / CP.split("/")[0] / f"{PN}-{old_pvr}"
        if cache.exists():
            cache.unlink()
        update_docs(root, old_pvr, new_pvr, theirs.name, run)
    return old_pvr, new_pvr, theirs.name, status


def main(argv=None, root=ROOT, prepare=prepare_tree):
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--gentoo", type=Path, default=Path("/var/db/repos/gentoo"),
                    help="Gentoo repository checkout (default: /var/db/repos/gentoo)")
    ap.add_argument("--dry-run", action="store_true", help="report only, change nothing")
    ap.add_argument("--summary", type=Path, help="write a Markdown summary for the pull request")
    args = ap.parse_args(argv)

    run = Run()
    old, new, gentoo_name, status = bump(root, args.gentoo, args.dry_run, run, prepare)
    if args.summary:
        write_summary(args.summary, old, new, gentoo_name, status, run)
    return 3 if run.problems else 0


if __name__ == "__main__":
    sys.exit(main())
