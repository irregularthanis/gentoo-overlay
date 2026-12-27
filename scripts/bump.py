#!/usr/bin/env python3
"""Add ebuilds for new CachyOS EAC package versions.

Reads the CachyOS repository databases, and for each package whose current
upstream version has no ebuild yet, copies the newest existing ebuild to the
new version. Older ebuilds are kept, so several versions stay available.
Run `pkgdev manifest` (or `ebuild ... manifest`) afterwards.

With --prune, also removes ebuilds whose upstream package file is no
longer on the CachyOS mirror. The overlay follows upstream: only versions
CachyOS still serves are kept installable.

Exits with status 3 after the run when the overlay needs attention (see
check_installable, bump_one and main): a package whose newest ebuild can't be
downloaded, a release incomplete on the mirror for more than STUCK_DAYS, or a
package missing from CachyOS's repository. The daily workflow still opens its
pull request, then fails, so these don't go unnoticed.

Unless --dry-run is given, also updates the versions the docs list (see
update_docs). With --summary FILE, writes a Markdown table of what changed
per package, for the pull request.

Usage: scripts/bump.py [--dry-run] [--prune] [--summary FILE]
"""
import io
import re
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request
from pathlib import Path

MIRROR = "https://mirror.cachyos.org/repo"
ROOT = Path(__file__).resolve().parent.parent

# overlay package -> (CachyOS package name, repo path, version mapper)
def kernel_pv(v):           # 7.3.7-2 -> 7.3.7_p2
    pkgver, rel = v.rsplit("-", 1)
    return f"{pkgver}_p{rel}"

SDBOOT_VERSION = re.compile(r"\d+(?:\.\d+)*_\d+-\d+")

# Versions read from cachyos.db end up in ebuild file names and ebuild text:
# anything else than digits, dots and underscores with a release is refused
UPSTREAM_VERSION = re.compile(r"\d+(?:[._]\d+)*-\d+")
UTILS_VERSION = re.compile(r"\d+(?:\.\d+)+")

def sdboot_pv(v):           # 262.2_1-1 -> 262.2.1_p1
    pkgver, rel = v.rsplit("-", 1)
    return f"{pkgver.replace('_', '.')}_p{rel}"

PACKAGES = {
    "sys-kernel/cachyos-eac-kernel-bin": ("linux-cachyos-eac", "x86_64/cachyos", kernel_pv),
    "sys-boot/systemd-boot-cachyos-signed-bin": ("systemd-boot-cachyos-signed", "x86_64/cachyos", sdboot_pv),
    "app-crypt/cachyos-eac-signing-key": ("cachyos-eac-signing-key", "x86_64/cachyos", kernel_pv),
    # Versioned like the kernel; also carries the matching NVIDIA driver versions
    "x11-drivers/cachyos-eac-nvidia-bin": ("linux-cachyos-eac-nvidia-open", "x86_64/cachyos", kernel_pv),
}

# NVIDIA module package -> (ebuild variable, userspace package in its DEPENDS)
NVIDIA_VARIANTS = {
    "linux-cachyos-eac-nvidia-open": ("NV_OPEN_VER", "nvidia-utils"),
    "linux-cachyos-eac-nvidia-580xx": ("NV_580_VER", "nvidia-580xx-utils"),
}
NVIDIA_CP = "x11-drivers/cachyos-eac-nvidia-bin"

# Repository of the x86-64-v3 kernel and NVIDIA builds. The kernel and NVIDIA
# ebuilds carry it as V3_REPO; for a release the x86-64-v3 repository skipped
# (see bump_one), or deleted later (see v3_gone_fallback), it is GENERIC_REPO
# instead.
V3_REPO = "x86_64_v3/cachyos-v3"
GENERIC_REPO = "x86_64/cachyos"

# A release still incomplete on the mirror this many days after CachyOS built
# it is reported as a problem: the missing files are probably never coming
# (a package was renamed or dropped, or a repository skipped the release).
STUCK_DAYS = 3

# Problems found during the run, reported at the end (see main)
PROBLEMS = []

def problem(msg):
    print(f"problem: {msg}")
    PROBLEMS.append(msg)

# Notes per package for the summary table (see write_summary)
NOTES = {}

def note(cp, msg):
    NOTES.setdefault(cp, []).append(msg)

class MirrorError(Exception):
    """The mirror gave an answer that says nothing about whether a file exists."""

# True if the file is on the mirror, False only if the mirror says it is gone
# (404/410). Anything else (403, 5xx, timeouts) raises MirrorError, so that a
# mirror problem never prunes ebuilds or skips a release silently.
def mirror_has(url):
    req = urllib.request.Request(url, method="HEAD",
                                 headers={"User-Agent": "irregularthanis-overlay-bump"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            # mirror.cachyos.org answers 200 with an HTML page for files it
            # doesn't have; real packages are application/octet-stream.
            ctype = r.headers.get("Content-Type", "")
            return r.status == 200 and not ctype.startswith("text/html")
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            return False
        raise MirrorError(f"{url}: HTTP {e.code}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise MirrorError(f"{url}: {e}") from e

# Upstream file URL(s) for an existing ebuild version, from the reverse mapping.
# v3_repo is the ebuild's V3_REPO (see ebuild_v3_repo).
def upstream_urls(cp, pv, v3_repo=V3_REPO):
    name, repo, _ = PACKAGES[cp]
    base, rel = pv.rsplit("_p", 1)
    if cp.startswith("sys-boot/"):
        # sdboot_pv turned the "_" into a ".": the last dot is the "_"
        # (262.3.1 -> 262.3_1, 263.1 -> 263_1)
        head, tail = base.rsplit(".", 1)
        ver = f"{head}_{tail}-{rel}"
    else:
        ver = f"{base}-{rel}"
    arch = "any" if cp.startswith("app-crypt/") else "x86_64"
    names = list(NVIDIA_VARIANTS) if cp.startswith("x11-drivers/") else [name]
    urls = []
    for n in names:
        urls.append(f"{MIRROR}/{repo}/{n}-{ver}-{arch}.pkg.tar.zst")
        if cp.startswith(("sys-kernel/", "x11-drivers/")):
            urls.append(f"{MIRROR}/{v3_repo}/{n}-{ver}-{arch}.pkg.tar.zst")
    return list(dict.fromkeys(urls))   # one entry when v3_repo is the generic repo

# V3_REPO of an existing ebuild; ebuilds without the variable use V3_REPO
def ebuild_v3_repo(ebuild):
    m = re.search(r'^V3_REPO="([^"]*)"', ebuild.read_text(), flags=re.M)
    return m.group(1) if m else V3_REPO

def set_v3_repo(ebuild, v3_repo):
    text, n = re.subn(r'^V3_REPO="[^"]*"', f'V3_REPO="{v3_repo}"', ebuild.read_text(), flags=re.M)
    if n != 1:
        raise SystemExit(f"bump.py: {ebuild.name} needs exactly one V3_REPO line, has {n}")
    ebuild.write_text(text)

KERNEL_CP = "sys-kernel/cachyos-eac-kernel-bin"

def ebuild_nvidia_modules(ebuild):
    m = re.search(r'^NVIDIA_MODULES=(\d)$', ebuild.read_text(), flags=re.M)
    return m.group(1) if m else "1"

def set_nvidia_modules(ebuild, value):
    text, n = re.subn(r'^NVIDIA_MODULES=\d$', f'NVIDIA_MODULES={value}', ebuild.read_text(), flags=re.M)
    if n != 1:
        raise SystemExit(f"bump.py: {ebuild.name} needs exactly one NVIDIA_MODULES line, has {n}")
    ebuild.write_text(text)

# Set NVIDIA_MODULES=1 in each kernel ebuild added without its NVIDIA modules
# (see bump_one) whose NVIDIA ebuild is there now. If the newest one still
# has none STUCK_DAYS after CachyOS built the kernel, and the NVIDIA package
# isn't at that kernel version (when it is, its own release is reported as
# stuck), that is a problem: CachyOS may never build them for this kernel.
def nvidia_modules_arrived(dry):
    kpn, npn = KERNEL_CP.split("/")[1], NVIDIA_CP.split("/")[1]
    versions = ebuild_versions(KERNEL_CP)
    for pv in versions:
        eb = ROOT / KERNEL_CP / f"{kpn}-{pv}.ebuild"
        if ebuild_nvidia_modules(eb) == "1":
            continue
        if (ROOT / NVIDIA_CP / f"{npn}-{pv}.ebuild").exists():
            print(f"{KERNEL_CP}: {pv}'s NVIDIA modules arrived, NVIDIA_MODULES=1")
            note(KERNEL_CP, f"{pv}'s NVIDIA modules arrived: `USE=nvidia` installs them")
            if not dry:
                set_nvidia_modules(eb, "1")
            continue
        name, repo, mapper = PACKAGES[KERNEL_CP]
        upstream = VERSIONS.get(repo, {}).get(name)
        built = BUILDDATES.get(repo, {}).get(name)
        if pv != versions[-1] or not upstream or not UPSTREAM_VERSION.fullmatch(upstream) \
                or mapper(upstream) != pv or built is None:
            continue
        days = (time.time() - built) / 86400
        if days > STUCK_DAYS and VERSIONS[repo].get(PACKAGES[NVIDIA_CP][0]) != upstream:
            problem(f"{KERNEL_CP}: {pv} was built {days:.0f} days ago and CachyOS hasn't "
                    f"published its NVIDIA modules yet; USE=nvidia can't install it")

def prune(cp, keep, dry):
    pn = cp.split("/")[1]
    for eb in sorted((ROOT / cp).glob(f"{pn}-*.ebuild")):
        pv = eb.stem[len(pn) + 1:]
        if pv in keep:
            continue
        if not all(mirror_has(u) for u in upstream_urls(cp, pv, ebuild_v3_repo(eb))):
            print(f"{cp}: {pv} no longer on the mirror, removing")
            note(cp, f"Removed {pv}: no longer on the mirror")
            if not dry:
                eb.unlink()

# Repository databases are zstd-compressed tarballs. Python 3.14's tarfile
# reads zstd; older versions go through the zstd command.
def open_db(data):
    try:
        return tarfile.open(fileobj=io.BytesIO(data))
    except tarfile.ReadError:
        if not data.startswith(b"\x28\xb5\x2f\xfd"):
            raise
        raw = subprocess.run(["zstd", "-dcq"], input=data, capture_output=True, check=True).stdout
        return tarfile.open(fileobj=io.BytesIO(raw))

def repo_versions(repo):
    name = repo.rsplit("/", 1)[1]
    req = urllib.request.Request(f"{MIRROR}/{repo}/{name}.db",
                                 headers={"User-Agent": "irregularthanis-overlay-bump"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
    out = {}
    DEPENDS.setdefault(repo, {})
    BUILDDATES.setdefault(repo, {})
    with open_db(data) as t:
        for m in t.getmembers():
            if not m.name.endswith("/desc"):
                continue
            fields, key, deps = {}, None, []
            for line in t.extractfile(m).read().decode().splitlines():
                if line.startswith("%") and line.endswith("%"):
                    key = line.strip("%")
                elif line and key:
                    fields.setdefault(key, line)
                    if key == "DEPENDS":
                        deps.append(line)
            ver = fields["VERSION"].split(":", 1)[-1]   # drop epoch
            out[fields["NAME"]] = ver
            DEPENDS[repo][fields["NAME"]] = deps
            if fields.get("BUILDDATE", "").isdigit():
                BUILDDATES[repo][fields["NAME"]] = int(fields["BUILDDATE"])
    return out

DEPENDS = {}
BUILDDATES = {}   # repo -> package -> build time (Unix seconds)

# Rewrite NV_OPEN_VER / NV_580_VER in an NVIDIA ebuild from the module
# packages' DEPENDS (e.g. nvidia-utils=620.85.02). For a new ebuild (new),
# a version it can't take from the right package is a problem: the ebuild
# would keep the previous release's exact nvidia-drivers pin. Otherwise
# (an ebuild already there, only checked) it is printed to the log.
def update_nvidia_versions(ebuild, repo, kernel_ver, dry, new=False):
    report = problem if new else (lambda msg: print(f"  {msg}"))
    text = ebuild.read_text()
    for pkg, (var, utils) in NVIDIA_VARIANTS.items():
        deps = DEPENDS[repo].get(pkg, [])
        if VERSIONS[repo].get(pkg) != kernel_ver:
            report(f"{NVIDIA_CP}: {pkg} is at {VERSIONS[repo].get(pkg)}, not {kernel_ver}; "
                   f"check {var} in {ebuild.name} before releasing")
        ver = next((d.split("=", 1)[1] for d in deps if d.startswith(utils + "=")), None)
        if not ver or not UTILS_VERSION.fullmatch(ver):
            report(f"{NVIDIA_CP}: no {utils}=<version> in {pkg}'s DEPENDS; {var} in {ebuild.name} "
                   f"keeps its previous value, set it by hand")
            continue
        new = re.sub(rf'^{var}="[^"]*"', f'{var}="{ver}"', text, flags=re.M)
        if new != text:
            print(f"  {var} -> {ver}")
            text = new
    if not dry:
        ebuild.write_text(text)

VERSIONS = {}

def vkey(pv):
    return [int(x) if x.isdigit() else x for x in re.split(r"[._p]+", pv)]

def ebuild_versions(cp):
    pn = cp.split("/")[1]
    pvs = [p.stem[len(pn) + 1:] for p in (ROOT / cp).glob(f"{pn}-*.ebuild")]
    return sorted(pvs, key=vkey)

# True when CachyOS's x86-64-v3 repository skipped kernel release `upstream`:
# its file isn't there and the repository already has a newer kernel, so it
# will never come. (CachyOS doesn't always build every release for both
# repositories; 7.3.7-3, for example, only went to the generic one.) A v3
# repository that is behind is only late, and the release waits for it.
def v3_skipped(upstream):
    v3 = VERSIONS.get(V3_REPO, {}).get("linux-cachyos-eac")
    if not v3 or vkey(kernel_pv(v3)) <= vkey(kernel_pv(upstream)):
        return False
    url = upstream_urls("sys-kernel/cachyos-eac-kernel-bin", kernel_pv(upstream))[1]
    return not mirror_has(url)

# Add the ebuild for upstream version `upstream` if it is new and complete on
# the mirror. Returns the newest version the overlay has afterwards.
def bump_one(cp, name, repo, upstream, pv, dry):
    pn = cp.split("/")[1]
    target = ROOT / cp / f"{pn}-{pv}.ebuild"
    existing = ebuild_versions(cp)
    # systemd-boot versions map back to CachyOS's only in the form
    # <systemd version>_<n>-<release> (sdboot_pv, upstream_urls and the
    # ebuild's MY_PV all assume it)
    if cp.startswith("sys-boot/") and not SDBOOT_VERSION.fullmatch(upstream):
        problem(f"{cp}: CachyOS version {upstream} isn't of the form <systemd version>_<n>-<release>, "
                f"which the ebuild's version is mapped from; map it by hand")
        return existing[-1]
    if target.exists():
        print(f"{cp}: {pv} up to date")
        if cp.startswith("x11-drivers/"):
            update_nvidia_versions(target, repo, upstream, dry=True)
        return pv
    # A new upstream version whose ebuild version sorts below the newest one
    # the overlay has would never be installed: Portage keeps the higher one.
    # This happens when CachyOS's numbering changes form (systemd-boot's
    # 263_2-1 maps to 263.2_p1, which sorts above 263.1_1-1's 263.1.1_p1),
    # or when CachyOS goes back to an older release.
    if existing and vkey(pv) < vkey(existing[-1]):
        problem(f"{cp}: CachyOS version {upstream} maps to {pv}, which sorts below the overlay's "
                f"{existing[-1]}, so Portage would never install it; map it by hand")
        return existing[-1]
    # A release only counts once every file the ebuild needs is on the
    # mirror: the x86-64-v3 repository or the NVIDIA 580xx package can lag.
    # If the x86-64-v3 repository skipped this release, USE=x86-64-v3 gets the
    # generic build of it: the kernel and its NVIDIA modules switch together,
    # so the modules always match the kernel build they were signed for.
    v3_repo = V3_REPO
    if cp.startswith(("sys-kernel/", "x11-drivers/")) and v3_skipped(upstream):
        v3_repo = GENERIC_REPO
    missing = [u for u in upstream_urls(cp, pv, v3_repo) if not mirror_has(u)]
    if missing:
        print(f"{cp}: {pv} not complete on the mirror yet, skipping: {' '.join(missing)}")
        note(cp, f"{pv} not complete on the mirror yet")
        built = BUILDDATES.get(repo, {}).get(name)
        if built is not None:
            days = (time.time() - built) / 86400
            if days > STUCK_DAYS:
                problem(f"{cp}: {pv} was built {days:.0f} days ago and is still not complete "
                        f"on the mirror; these files may never come: {' '.join(missing)}")
        return existing[-1]
    # A kernel whose NVIDIA modules aren't on the mirror yet is added with
    # NVIDIA_MODULES=0: it installs with USE=-nvidia, and with USE=nvidia its
    # pkg_pretend explains why it can't. nvidia_modules_arrived sets it to 1
    # once the NVIDIA ebuild of its version is there.
    nvidia_modules = "1"
    if cp == KERNEL_CP:
        waiting = [u for u in upstream_urls(NVIDIA_CP, pv, v3_repo) if not mirror_has(u)]
        if waiting:
            print(f"{cp}: {pv}'s NVIDIA modules are not on the mirror yet: {' '.join(waiting)}")
            note(cp, f"{pv} added without NVIDIA modules (not on the mirror yet): "
                     f"`USE=nvidia` waits for them")
            nvidia_modules = "0"
    src = ROOT / cp / f"{pn}-{existing[-1]}.ebuild"
    print(f"{cp}: new version {upstream} -> {pv} (from {src.name})")
    if v3_repo != V3_REPO:
        print(f"  {V3_REPO} skipped {upstream} (it has "
              f"{VERSIONS[V3_REPO]['linux-cachyos-eac']}); USE=x86-64-v3 installs the generic build")
        note(cp, f"CachyOS's x86-64-v3 repository skipped {upstream} (it has "
                 f"{VERSIONS[V3_REPO]['linux-cachyos-eac']}): `USE=x86-64-v3` installs the generic build")
    if not dry:
        shutil.copy(src, target)
        # The ebuild copied from may have used the generic fallback
        if cp.startswith(("sys-kernel/", "x11-drivers/")):
            set_v3_repo(target, v3_repo)
        if cp == KERNEL_CP:
            set_nvidia_modules(target, nvidia_modules)
    if cp.startswith("x11-drivers/"):
        update_nvidia_versions(target if not dry else src, repo, upstream, dry, new=True)
    return pv

# After a v3_gone_fallback switch, each USE=x86-64-v3 distfile of version pv
# is the generic file itself: give its Manifest entry the generic entry's size
# and hashes. (The bump workflow keeps existing Manifest entries without
# downloading them again, so it would keep the deleted v3 file's hashes.)
def manifest_v3_from_generic(cp, pv):
    pn = cp.split("/")[1]
    manifest = ROOT / cp / "Manifest"
    lines = manifest.read_text().splitlines()
    generic = {}
    for line in lines:
        f = line.split()
        if f[0] == "DIST" and f[1].startswith(f"{pn}-{pv}-") and f[1].endswith("-x86-64.tar.zst"):
            generic[f[1][:-len("-x86-64.tar.zst")] + "-x86-64-v3.tar.zst"] = f[2:]
    out, done = [], set()
    for line in lines:
        f = line.split()
        if f[0] == "DIST" and f[1] in generic:
            line = " ".join(["DIST", f[1], *generic[f[1]]])
            done.add(f[1])
        out.append(line)
    if done != set(generic) or not generic:
        raise SystemExit(f"bump.py: {cp} Manifest: no matching x86-64-v3 entries for {pv}")
    manifest.write_text("\n".join(out) + "\n")

# Switch the newest kernel or NVIDIA ebuild to the generic build when
# CachyOS deleted its x86-64-v3 kernel file: the x86-64-v3 repository moved on
# to a release the generic one doesn't have yet, so the overlay's newest
# release is gone from it for good. The same fallback bump_one uses for a
# release the x86-64-v3 repository skipped. The decision is taken on the
# kernel file for both packages, and only when every generic file of both
# (those that have an ebuild of this version) is there, so the kernel and its
# NVIDIA modules always switch together; otherwise neither switches and
# check_installable reports them. Returns True when it switched (or, with
# --dry-run, would switch) the ebuild.
FALLBACK_PACKAGES = ("sys-kernel/cachyos-eac-kernel-bin", "x11-drivers/cachyos-eac-nvidia-bin")

def v3_gone(pv):
    if mirror_has(upstream_urls(FALLBACK_PACKAGES[0], pv)[1]):
        return False
    for cp in FALLBACK_PACKAGES:
        pn = cp.split("/")[1]
        if (ROOT / cp / f"{pn}-{pv}.ebuild").exists() and \
                not all(mirror_has(u) for u in upstream_urls(cp, pv, GENERIC_REPO)):
            return False
    return True

def v3_gone_fallback(cp, pv, dry):
    if cp not in FALLBACK_PACKAGES:
        return False
    pn = cp.split("/")[1]
    eb = ROOT / cp / f"{pn}-{pv}.ebuild"
    if not eb.exists() or ebuild_v3_repo(eb) != V3_REPO:
        return False
    if not v3_gone(pv):
        return False
    print(f"{cp}: {pv}'s x86-64-v3 kernel is gone from {V3_REPO}; USE=x86-64-v3 installs the generic build")
    note(cp, f"{pv}'s x86-64-v3 build is gone from CachyOS's x86-64-v3 repository: "
             f"`USE=x86-64-v3` installs the generic build")
    if not dry:
        set_v3_repo(eb, GENERIC_REPO)
        manifest_v3_from_generic(cp, pv)
    return True

# Report a package whose newest ebuild can't be downloaded: Portage picks the
# newest version, so the package can't be installed. (Pruning keeps the
# newest ebuild even when its files are gone.)
# v3_repo overrides the ebuild's V3_REPO (a --dry-run fallback, see main).
def check_installable(cp, pv, v3_repo=None):
    pn = cp.split("/")[1]
    eb = ROOT / cp / f"{pn}-{pv}.ebuild"
    if not eb.exists():
        return   # --dry-run: the release was just found complete, but not added
    missing = [u for u in upstream_urls(cp, pv, v3_repo or ebuild_v3_repo(eb)) if not mirror_has(u)]
    if missing:
        problem(f"{cp}: no installable version: the files of the newest ebuild, {pv}, "
                f"are gone from the mirror: {' '.join(missing)}")

def nvidia_versions(ebuild):
    text = ebuild.read_text()
    return {var: m.group(1) for var, _ in NVIDIA_VARIANTS.values()
            if (m := re.search(rf'^{var}="([^"]*)"', text, flags=re.M))}

# Keep the versions the docs list in step with the newest ebuilds: the Version
# column of the README's package table, and the nvidia-drivers versions in the
# NVIDIA package's README. A table or line that can't be found is a problem,
# so a changed doc layout doesn't leave stale versions behind silently.
def update_docs():
    readme = ROOT / "README.md"
    text = readme.read_text()
    for cp in PACKAGES:
        pv = ebuild_versions(cp)[-1]
        text, n = re.subn(rf'^(\| \[`{re.escape(cp)}`\]\([^)]*\) \| )[^|]*?( \|)',
                          lambda m: f"{m.group(1)}{pv}{m.group(2)}", text, flags=re.M)
        if n != 1:
            problem(f"README.md: no row for {cp} in the package table, its version was not updated")
    readme.write_text(text)

    cp = "x11-drivers/cachyos-eac-nvidia-bin"
    pv = ebuild_versions(cp)[-1]
    nv = nvidia_versions(ROOT / cp / f"{cp.split('/')[1]}-{pv}.ebuild")
    doc = ROOT / cp / "README.md"
    text = doc.read_text()
    text, n1 = re.subn(r'^(\| Required `nvidia-drivers` \(exact\) \| )[^|]*?( \| )[^|]*?( \|)$',
                       lambda m: f"{m.group(1)}{nv.get('NV_OPEN_VER')}{m.group(2)}{nv.get('NV_580_VER')}{m.group(3)}",
                       text, flags=re.M)
    kernel = pv.replace("_p", "-")
    text, n2 = re.subn(r'^These are the versions for EAC kernel [^;]*;',
                       f"These are the versions for EAC kernel {kernel};", text, flags=re.M)
    if n1 != 1 or n2 != 1 or len(nv) != len(NVIDIA_VARIANTS):
        problem(f"{cp}/README.md: the nvidia-drivers versions table or its kernel line "
                f"was not found, so they were not updated")
    doc.write_text(text)

# Markdown table of what the run changed, for the pull request text
def write_summary(path, before):
    rows = ["| Package | Before | After | Notes |", "|---|---|---|---|"]
    for cp in PACKAGES:
        old = before.get(cp, "–")
        new = ebuild_versions(cp)[-1] if ebuild_versions(cp) else "–"
        notes = list(NOTES.get(cp, []))
        if cp.startswith("x11-drivers/") and new != old:
            nv = nvidia_versions(ROOT / cp / f"{cp.split('/')[1]}-{new}.ebuild")
            notes.append(f"Requires `nvidia-drivers` {nv.get('NV_OPEN_VER')} (`USE=kernel-open`) "
                         f"or {nv.get('NV_580_VER')} (580xx)")
        if new == old and not notes:
            notes.append("Up to date")
        after = f"**{new}**" if new != old else new
        rows.append(f"| `{cp}` | {old} | {after} | {'<br>'.join(notes)} |")
    if PROBLEMS:
        rows += ["", "**Problems** (the run fails after opening this pull request):", ""]
        rows += [f"- {p}" for p in PROBLEMS]
    Path(path).write_text("\n".join(rows) + "\n")

# Returns the problems found (see PROBLEMS); empty when all is well
def main():
    dry = "--dry-run" in sys.argv
    do_prune = "--prune" in sys.argv
    summary = sys.argv[sys.argv.index("--summary") + 1] if "--summary" in sys.argv else None
    PROBLEMS.clear()
    NOTES.clear()
    before = {cp: v[-1] for cp in PACKAGES if (v := ebuild_versions(cp))}
    cache = {}
    for cp, (name, repo, mapper) in PACKAGES.items():
        # Each repository database is downloaded once per run, so every
        # package (and the NVIDIA pins) is compared against the same snapshot
        if repo not in cache:
            cache[repo] = repo_versions(repo)
        VERSIONS[repo] = cache[repo]
        if cp.startswith(("sys-kernel/", "x11-drivers/")) and V3_REPO not in VERSIONS:
            VERSIONS[V3_REPO] = repo_versions(V3_REPO)
        upstream = cache[repo].get(name)
        if not upstream:
            problem(f"{cp}: {name} not found in {repo}; CachyOS may have renamed or dropped it")
            continue
        if not UPSTREAM_VERSION.fullmatch(upstream):
            problem(f"{cp}: CachyOS version {upstream!r} of {name} is not a version this script "
                    f"can map (digits, dots and underscores, then -<release>); skipped")
            continue
        pv = mapper(upstream)
        newest = bump_one(cp, name, repo, upstream, pv, dry)
        # Pruning comes after the bump, and never removes the version just
        # added or the newest one the overlay has, so a package always keeps
        # at least one ebuild.
        if do_prune:
            prune(cp, {pv, newest}, dry)
        # A dry run checks the files the fallback would switch to
        switched = v3_gone_fallback(cp, newest, dry)
        check_installable(cp, newest, GENERIC_REPO if switched else None)
    nvidia_modules_arrived(dry)
    if not dry:
        update_docs()
    if summary:
        write_summary(summary, before)
    return list(PROBLEMS)

if __name__ == "__main__":
    try:
        problems = main()
    except MirrorError as e:
        sys.exit(f"bump.py: mirror error, nothing changed reliably: {e}")
    if problems:
        print(f"bump.py: {len(problems)} problem(s) need attention:", file=sys.stderr)
        for msg in problems:
            print(f"  {msg}", file=sys.stderr)
        sys.exit(3)
