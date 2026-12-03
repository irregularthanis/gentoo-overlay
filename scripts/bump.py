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
    # Versioned like the kernel; also carries the matching NVIDIA driver versions
    "x11-drivers/cachyos-eac-nvidia-bin": ("linux-cachyos-eac-nvidia-open", "x86_64/cachyos", kernel_pv),
}

# NVIDIA module package -> (ebuild variable, userspace package in its DEPENDS)
NVIDIA_VARIANTS = {
    "linux-cachyos-eac-nvidia-open": ("NV_OPEN_VER", "nvidia-utils"),
    "linux-cachyos-eac-nvidia-580xx": ("NV_580_VER", "nvidia-580xx-utils"),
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
    names = list(NVIDIA_VARIANTS) if cp.startswith("x11-drivers/") else [name]
    urls = []
    for n in names:
        urls.append(f"{MIRROR}/{repo}/{n}-{ver}-{arch}.pkg.tar.zst")
        if cp.startswith(("sys-kernel/", "x11-drivers/")):
            urls.append(f"{MIRROR}/x86_64_v3/cachyos-v3/{n}-{ver}-{arch}.pkg.tar.zst")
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
    DEPENDS.setdefault(repo, {})
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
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
    return out

DEPENDS = {}

# Rewrite NV_OPEN_VER / NV_580_VER in an NVIDIA ebuild from the module
# packages' DEPENDS (e.g. nvidia-utils=620.85.02).
def update_nvidia_versions(ebuild, repo, kernel_ver, dry):
    text = ebuild.read_text()
    for pkg, (var, utils) in NVIDIA_VARIANTS.items():
        deps = DEPENDS[repo].get(pkg, [])
        if VERSIONS[repo].get(pkg) != kernel_ver:
            print(f"  {pkg} is not at {kernel_ver} yet ({VERSIONS[repo].get(pkg)}); check before releasing",
                  file=sys.stderr)
        ver = next((d.split("=", 1)[1] for d in deps if d.startswith(utils + "=")), None)
        if not ver:
            print(f"  could not find {utils}= in {pkg} DEPENDS", file=sys.stderr)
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

def main():
    dry = "--dry-run" in sys.argv
    do_prune = "--prune" in sys.argv
    cache = {}
    for cp, (name, repo, mapper) in PACKAGES.items():
        cache.setdefault(repo, repo_versions(repo))
        VERSIONS[repo] = cache[repo]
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
            if cp.startswith("x11-drivers/"):
                update_nvidia_versions(target, repo, upstream, dry=True)
            continue
        existing = sorted(pkgdir.glob(f"{pn}-*.ebuild"), key=lambda p: vkey(p.stem[len(pn) + 1:]))
        print(f"{cp}: new version {upstream} -> {pv} (from {existing[-1].name})")
        if not dry:
            shutil.copy(existing[-1], target)
        if cp.startswith("x11-drivers/"):
            update_nvidia_versions(target if not dry else existing[-1], repo, upstream, dry)

if __name__ == "__main__":
    main()
