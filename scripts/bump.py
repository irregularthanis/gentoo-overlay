#!/usr/bin/env python3
"""Add ebuilds for new CachyOS EAC package versions.

Reads the CachyOS repository databases, and for each package whose current
upstream version has no ebuild yet, copies the newest existing ebuild to the
new version. Older ebuilds are kept, so several versions stay available.
Run `pkgdev manifest` (or `ebuild ... manifest`) afterwards.

With --prune, also removes ebuilds whose upstream package file is no
longer on the CachyOS mirror. The overlay follows upstream: only versions
CachyOS still serves are kept installable.

Usage: scripts/bump.py [--dry-run] [--prune]
"""
import io
import re
import shutil
import sys
import tarfile
import urllib.error
import urllib.request
from pathlib import Path

MIRROR = "https://mirror.cachyos.org/repo"
ROOT = Path(__file__).resolve().parent.parent

# overlay package -> (CachyOS package name, repo path, version mapper)
def kernel_pv(v):           # 7.3.7-2 -> 7.3.7_p2
    pkgver, rel = v.rsplit("-", 1)
    return f"{pkgver}_p{rel}"

def sdboot_pv(v):           # 262.2_1-1 -> 262.2.1_p1
    pkgver, rel = v.rsplit("-", 1)
    return f"{pkgver.replace('_', '.')}_p{rel}"

PACKAGES = {
    "sys-kernel/cachyos-eac-kernel-bin": ("linux-cachyos-eac", "x86_64/cachyos", kernel_pv),
    "sys-boot/systemd-boot-cachyos-signed-bin": ("systemd-boot-cachyos-signed", "x86_64/cachyos", sdboot_pv),
    "app-crypt/cachyos-eac-signing-key": ("cachyos-eac-signing-key", "x86_64/cachyos", kernel_pv),
}

def mirror_has(url):
    req = urllib.request.Request(url, method="HEAD",
                                 headers={"User-Agent": "irregularthanis-overlay-bump"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status == 200
    except urllib.error.HTTPError:
        return False

# Upstream file URL(s) for an existing ebuild version, from the reverse mapping
def upstream_urls(cp, pv):
    name, repo, _ = PACKAGES[cp]
    base, rel = pv.rsplit("_p", 1)
    if cp.startswith("sys-boot/"):
        a, b, c = base.split(".")
        ver = f"{a}.{b}_{c}-{rel}"
    else:
        ver = f"{base}-{rel}"
    arch = "any" if cp.startswith("app-crypt/") else "x86_64"
    urls = [f"{MIRROR}/{repo}/{name}-{ver}-{arch}.pkg.tar.zst"]
    if cp.startswith("sys-kernel/"):
        urls.append(f"{MIRROR}/x86_64_v3/cachyos-v3/{name}-{ver}-{arch}.pkg.tar.zst")
    return urls

def prune(cp, current_pv, dry):
    pn = cp.split("/")[1]
    for eb in sorted((ROOT / cp).glob(f"{pn}-*.ebuild")):
        pv = eb.stem[len(pn) + 1:]
        if pv == current_pv:
            continue
        if not all(mirror_has(u) for u in upstream_urls(cp, pv)):
            print(f"{cp}: {pv} no longer on the mirror, removing")
            if not dry:
                eb.unlink()

def repo_versions(repo):
    name = repo.rsplit("/", 1)[1]
    req = urllib.request.Request(f"{MIRROR}/{repo}/{name}.db",
                                 headers={"User-Agent": "irregularthanis-overlay-bump"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
    out = {}
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        for m in t.getmembers():
            if not m.name.endswith("/desc"):
                continue
            fields, key = {}, None
            for line in t.extractfile(m).read().decode().splitlines():
                if line.startswith("%") and line.endswith("%"):
                    key = line.strip("%")
                elif line and key:
                    fields.setdefault(key, line)
            ver = fields["VERSION"].split(":", 1)[-1]   # drop epoch
            out[fields["NAME"]] = ver
    return out

def vkey(pv):
    return [int(x) if x.isdigit() else x for x in re.split(r"[._p]+", pv)]

def main():
    dry = "--dry-run" in sys.argv
    do_prune = "--prune" in sys.argv
    cache = {}
    for cp, (name, repo, mapper) in PACKAGES.items():
        cache.setdefault(repo, repo_versions(repo))
        upstream = cache[repo].get(name)
        if not upstream:
            print(f"{cp}: {name} not found in {repo}", file=sys.stderr)
            continue
        pv = mapper(upstream)
        pkgdir = ROOT / cp
        pn = cp.split("/")[1]
        target = pkgdir / f"{pn}-{pv}.ebuild"
        if do_prune:
            prune(cp, pv, dry)
        if target.exists():
            print(f"{cp}: {pv} up to date")
            continue
        existing = sorted(pkgdir.glob(f"{pn}-*.ebuild"), key=lambda p: vkey(p.stem[len(pn) + 1:]))
        print(f"{cp}: new version {upstream} -> {pv} (from {existing[-1].name})")
        if not dry:
            shutil.copy(existing[-1], target)

if __name__ == "__main__":
    main()
