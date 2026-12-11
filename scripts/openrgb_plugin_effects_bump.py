#!/usr/bin/env python3
"""Follow Gentoo's stable app-misc/openrgb-plugin-effects ebuild.

The overlay's openrgb-plugin-effects is Gentoo's newest amd64-stable ebuild
with two changes: KEYWORDS="~amd64" and a PATCHES+= line for the Sequence
fix (see make_ebuild), after Gentoo's own PATCHES. Gentoo's ebuild applies
patches from its files/ directory, so the overlay keeps copies of those
files (see sync_files). Gentoo's revision N becomes the overlay's revision
100 + N, so Gentoo's 1.1 is the overlay's 1.1-r100. The overlay keeps only
that one version.

What a run does, compared with Gentoo's newest stable ebuild:

- Same version, same ebuild and files: nothing.
- Same version, Gentoo changed its ebuild or files: updates the overlay's.
- New revision of the same upstream version: new ebuild, same patch.
- New upstream version: downloads the release, applies Gentoo's patches the
  way eapply does, then this patch with no fuzz, and writes it again against
  the result. If it doesn't apply, the new ebuild still gets the old patch,
  so a pull request can show what needs porting, and the run reports a
  problem. If it applies in reverse, upstream has the change: the package is
  removed, also reported as a problem so the docs and CI get cleaned up by
  hand before merging.

Unless --dry-run is given, also updates the version in the README's package
table and the package README's "Current version" line and "Changes" list.
With --summary FILE, writes a Markdown summary for the pull request.

Exits with status 3 when the overlay needs attention (the patch doesn't
apply, upstream has the change, Gentoo has no stable ebuild, a docs line is
missing). The daily workflow then opens its pull request as a draft and
fails the run.

Usage: scripts/openrgb_plugin_effects_bump.py [--gentoo DIR] [--dry-run] [--summary FILE]
"""
import argparse
import difflib
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CP = "app-misc/openrgb-plugin-effects"
PN = CP.split("/")[1]
STABLE = "amd64"
REV_BASE = 100
PATCH_NAME = "sequence-previous-color-flash.patch"
UPSTREAM_MR = "https://gitlab.com/OpenRGBDevelopers/OpenRGBEffectsPlugin/-/merge_requests/364"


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
    """'4.20.5-r1' -> ('4.20.5', 1); '4.20.5' -> ('4.20.5', 0)."""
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


def newest_stable(gentoo):
    """Path of Gentoo's newest ebuild stable on amd64, or None."""
    stable = [p for p in (gentoo / CP).glob(f"{PN}-*.ebuild")
              if STABLE in keywords(p.read_text())]
    return max(stable, key=lambda p: version_key(ebuild_pvr(p)), default=None)


def overlay_block(gentoo_name):
    return (f"# Overlay: Gentoo's {gentoo_name} plus this patch. It fixes\n"
            "# the Sequence effect showing the previous color for one frame at the end\n"
            f"# of a fade ({UPSTREAM_MR}).\n"
            "PATCHES+=(\n"
            f"\t\"${{FILESDIR}}\"/${{P}}-{PATCH_NAME}\n"
            ")\n")


def make_ebuild(text, gentoo_name):
    """The overlay's ebuild for Gentoo's ebuild text: after Gentoo's PATCHES
    list, or before src_prepare (or the first function) when there is none.
    Raises ValueError if the ebuild has changed in a way this can't follow."""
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


def gentoo_patches(text, pv):
    """File names of the patches Gentoo's ebuild applies from FILESDIR."""
    names = re.findall(r'"?\$\{FILESDIR\}"?/([^"\s)]+)', text)
    return [expand(n, pv) for n in names]


def expand(value, pv):
    out = (value.replace("${PV%.*}", pv.rsplit(".", 1)[0])
           .replace("${PN}", PN).replace("${PV}", pv).replace("${P}", f"{PN}-{pv}"))
    if "$" in out:
        raise ValueError(f"can't expand {value}")
    return out


def sync_files(gentoo_dir, pkg, dry_run):
    """Makes the overlay's files/ hold Gentoo's files plus the overlay's
    patches. Returns the names that changed."""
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


def src_uri(text, pv):
    """The release tarball's URL: the first URL in the ebuild's SRC_URI."""
    m = re.search(r'^SRC_URI="([^"]*)"', text, re.M)
    urls = re.findall(r"https?://\S+", m.group(1)) if m else []
    if not urls:
        raise ValueError("SRC_URI has no URL")
    return expand(urls[0], pv)


# --- The patch ---------------------------------------------------------------

def fetch(url, dest):
    with urllib.request.urlopen(url, timeout=120) as r, open(dest, "wb") as f:
        shutil.copyfileobj(r, f)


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
    given the same tree patched in patched."""
    out = []
    for name in patched_files(body):
        old = (srcdir / name).read_text().splitlines(keepends=True)
        new = (patched / name).read_text().splitlines(keepends=True)
        out.append(f"diff --git a/{name} b/{name}\n")
        out.extend(difflib.unified_diff(old, new, f"a/{name}", f"b/{name}"))
    return "".join(out)


def port_patch(patch_text, tarball, run, gentoo_patch_texts=()):
    """Applies Gentoo's patches (with patch's default fuzz, like eapply) and
    then this patch (no fuzz) to the release in tarball. Returns ("ported",
    new patch text), ("upstream", None) or ("failed", None)."""
    header, body = split_patch(patch_text)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        with tarfile.open(tarball) as tar:
            tar.extractall(tmp / "orig", filter="data")
        top = [p for p in (tmp / "orig").iterdir() if p.is_dir()]
        if len(top) != 1:
            raise ValueError("the release tarball doesn't have one top directory")
        orig = top[0]
        for i, text in enumerate(gentoo_patch_texts):
            r = subprocess.run(["patch", "-p1", "--force", "--no-backup-if-mismatch"], cwd=orig,
                               input=text, text=True, capture_output=True)
            if r.returncode != 0:
                run.patch_output = r.stdout + r.stderr
                run.problem(f"Gentoo's patch {i + 1} doesn't apply to the new release, so this "
                            "patch couldn't be tried; check Gentoo's ebuild")
                return "gentoo patch failed", None
        work = tmp / "work"
        shutil.copytree(orig, work)
        result = run_patch(work, body)
        if result.returncode == 0:
            return "ported", header + rediff(body, orig, work)
        run.patch_output = result.stdout + result.stderr
        if run_patch(orig, body, "-R", "--dry-run").returncode == 0:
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


def bump(root, gentoo, dry_run, run, fetch=fetch):
    """Returns (old overlay version, new overlay version or None if removed,
    Gentoo's ebuild name, patch status)."""
    pkg = root / CP
    ours = sorted(pkg.glob(f"{PN}-*.ebuild"), key=lambda p: version_key(ebuild_pvr(p)))
    if len(ours) != 1:
        raise SystemExit(f"expected one {PN} ebuild in the overlay, found {len(ours)}")
    old_eb = ours[0]
    old_pvr = ebuild_pvr(old_eb)
    old_pv, _ = split_pvr(old_pvr)

    theirs = newest_stable(gentoo)
    if theirs is None:
        run.problem(f"Gentoo has no {CP} ebuild stable on {STABLE}; nothing changed")
        return old_pvr, old_pvr, None, "unchanged"
    g_pvr = ebuild_pvr(theirs)
    new_pvr = overlay_pvr(g_pvr)
    new_pv, _ = split_pvr(new_pvr)
    if version_key(new_pvr) < version_key(old_pvr):
        run.problem(f"Gentoo's newest stable ebuild ({g_pvr}) is older than the overlay's base "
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
        try:
            g_patches = [(theirs.parent / "files" / n).read_text() for n in gentoo_patches(g_text, new_pv)]
        except (OSError, ValueError) as e:
            run.problem(f"can't read the patches Gentoo's {theirs.name} applies: {e}")
            return old_pvr, old_pvr, theirs.name, "unchanged"
        with tempfile.TemporaryDirectory() as tmp:
            url = src_uri(g_text, new_pv)
            tarball = Path(tmp) / url.rsplit("/", 1)[1]
            fetch(url, tarball)
            status, ported = port_patch(patch_text, tarball, run, g_patches)
        if status == "ported":
            patch_text = re.sub(rf"^Against {re.escape(PN)} {re.escape(old_pv)}\.$",
                                f"Against {PN} {new_pv}.", ported, flags=re.M)
            run.note(f"the patch applies to {new_pv} and was written again against it")
        elif status == "upstream":
            run.problem(f"the patch applies to {new_pv} in reverse: upstream has the change. The package is "
                        "removed; remove its CI workflows, tests and docs before merging")
            if not dry_run:
                shutil.rmtree(pkg)
                for entry in (root / "metadata" / "md5-cache" / CP.split("/")[0]).glob(f"{PN}-*"):
                    entry.unlink()
                remove_from_docs(root, run)
            return old_pvr, None, theirs.name, "already upstream"
        elif status == "failed":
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


def main(argv=None, root=ROOT, fetch=fetch):
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--gentoo", type=Path, default=Path("/var/db/repos/gentoo"),
                    help="Gentoo repository checkout (default: /var/db/repos/gentoo)")
    ap.add_argument("--dry-run", action="store_true", help="report only, change nothing")
    ap.add_argument("--summary", type=Path, help="write a Markdown summary for the pull request")
    args = ap.parse_args(argv)

    run = Run()
    old, new, gentoo_name, status = bump(root, args.gentoo, args.dry_run, run, fetch)
    if args.summary:
        write_summary(args.summary, old, new, gentoo_name, status, run)
    return 3 if run.problems else 0


if __name__ == "__main__":
    sys.exit(main())
