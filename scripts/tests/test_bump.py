"""Offline tests for scripts/bump.py. Run: python3 -m unittest discover -s scripts/tests"""
import importlib.util
import io
import re
import runpy
import shutil
import subprocess
import tarfile
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent.parent
spec = importlib.util.spec_from_file_location("bump", ROOT / "scripts" / "bump.py")
bump = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bump)

KERNEL = "sys-kernel/cachyos-eac-kernel-bin"
SDBOOT = "sys-boot/systemd-boot-cachyos-signed-bin"
KEY = "app-crypt/cachyos-eac-signing-key"
NVIDIA = "x11-drivers/cachyos-eac-nvidia-bin"


def newest_ebuild(cp, root=ROOT):
    """The package's newest ebuild by version, as Portage orders them: as text,
    7.3.9_p1 would sort above 7.3.10_p1."""
    pn = cp.split("/")[1]
    return max((root / cp).glob(f"{pn}-*.ebuild"), key=lambda p: bump.vkey(p.stem[len(pn) + 1:]))


def repo_db(packages):
    """A pacman repository database: {name: (version, [depends])}, or
    {name: (version, [depends], build time)}."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for name, (ver, deps, *built) in packages.items():
            text = f"%NAME%\n{name}\n\n%VERSION%\n{ver}\n\n"
            if deps:
                text += "%DEPENDS%\n" + "\n".join(deps) + "\n\n"
            if built:
                text += f"%BUILDDATE%\n{built[0]}\n\n"
            data = text.encode()
            info = tarfile.TarInfo(f"{name}-{ver}/desc")
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    return buf.getvalue()


class FakeResponse(io.BytesIO):
    status = 200

    def __init__(self, data=b"", content_type="application/octet-stream"):
        super().__init__(data)
        self.headers = {"Content-Type": content_type}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def http_error(url, code):
    return urllib.error.HTTPError(url, code, "x", {}, None)


class Mirror:
    """Fakes urlopen: serves repo DBs and answers HEAD from a set of URLs.
    Every repository serves `packages`, except those given in `repos`
    ({repo path: packages})."""

    def __init__(self, packages, present=(), errors=None, repos=None):
        self.db = repo_db(packages)
        self.repos = {r: repo_db(p) for r, p in (repos or {}).items()}
        self.present = set(present)
        self.errors = errors or {}

    def __call__(self, req, timeout=None):
        url = req.full_url
        if url in self.errors:
            raise http_error(url, self.errors[url])
        if url.endswith(".db"):
            repo = url[len(bump.MIRROR) + 1:].rsplit("/", 1)[0]
            return FakeResponse(self.repos.get(repo, self.db))
        if url in self.present:
            return FakeResponse(b"")
        raise http_error(url, 404)


class VersionMapping(unittest.TestCase):
    def test_kernel_pv(self):
        self.assertEqual(bump.kernel_pv("7.3.7-2"), "7.3.7_p2")
        self.assertEqual(bump.kernel_pv("7.10.1-12"), "7.10.1_p12")

    def test_sdboot_pv(self):
        self.assertEqual(bump.sdboot_pv("262.2_1-1"), "262.2.1_p1")

    def test_sdboot_two_part_version(self):
        """systemd 263's first CachyOS build is 263_1-1: two parts, not three."""
        self.assertEqual(bump.sdboot_pv("263_1-1"), "263.1_p1")
        self.assertEqual(bump.upstream_urls(SDBOOT, "263.1_p1"), [
            f"{bump.MIRROR}/x86_64/cachyos/systemd-boot-cachyos-signed-263_1-1-x86_64.pkg.tar.zst"])

    def test_sdboot_mapping_round_trips(self):
        for v in ("262.2_1-1", "262.3_1-1", "263_1-1", "263_2-3", "263.1_1-1"):
            url = bump.upstream_urls(SDBOOT, bump.sdboot_pv(v))[0]
            self.assertTrue(url.endswith(f"/systemd-boot-cachyos-signed-{v}-x86_64.pkg.tar.zst"), (v, url))

    def test_sdboot_ebuild_agrees_with_the_mapping(self):
        """The ebuild's own MY_PV gives the file name upstream_urls does."""
        import subprocess
        eb = newest_ebuild(SDBOOT)
        lines = [l for l in eb.read_text().splitlines() if l.startswith(("MY_BASE=", "MY_PV="))]
        self.assertEqual(len(lines), 2, lines)
        for v in ("262.2_1-1", "262.3_1-1", "263_1-1", "263_2-3", "263.1_1-1"):
            pv = bump.sdboot_pv(v)
            out = subprocess.run(["bash", "-c", "\n".join(lines) + '\necho "$MY_PV"'],
                                 env={"PV": pv}, capture_output=True, text=True, check=True).stdout.strip()
            self.assertEqual(out, v, pv)

    def test_upstream_urls_reverse_the_mapping(self):
        k = bump.upstream_urls(KERNEL, "7.3.7_p3")
        self.assertEqual(k, [
            f"{bump.MIRROR}/x86_64/cachyos/linux-cachyos-eac-7.3.7-3-x86_64.pkg.tar.zst",
            f"{bump.MIRROR}/x86_64_v3/cachyos-v3/linux-cachyos-eac-7.3.7-3-x86_64.pkg.tar.zst",
        ])
        self.assertEqual(bump.upstream_urls(SDBOOT, "262.2.1_p1"), [
            f"{bump.MIRROR}/x86_64/cachyos/systemd-boot-cachyos-signed-262.2_1-1-x86_64.pkg.tar.zst"])
        self.assertEqual(bump.upstream_urls(KEY, "1_p2"), [
            f"{bump.MIRROR}/x86_64/cachyos/cachyos-eac-signing-key-1-2-any.pkg.tar.zst"])
        n = bump.upstream_urls(NVIDIA, "7.3.7_p3")
        self.assertEqual(len(n), 4)
        for variant in ("nvidia-open", "nvidia-580xx"):
            self.assertTrue(any(f"linux-cachyos-eac-{variant}-7.3.7-3-" in u and "/cachyos-v3/" in u for u in n))
            self.assertTrue(any(f"linux-cachyos-eac-{variant}-7.3.7-3-" in u and "/x86_64/cachyos/" in u for u in n))

    def test_upstream_urls_with_generic_v3_repo(self):
        # A release the x86-64-v3 repository skipped: both USE settings use
        # the generic file, listed once
        self.assertEqual(bump.upstream_urls(KERNEL, "7.3.7_p3", bump.GENERIC_REPO), [
            f"{bump.MIRROR}/x86_64/cachyos/linux-cachyos-eac-7.3.7-3-x86_64.pkg.tar.zst"])
        n = bump.upstream_urls(NVIDIA, "7.3.7_p3", bump.GENERIC_REPO)
        self.assertEqual(len(n), 2)
        self.assertFalse(any("/cachyos-v3/" in u for u in n))

    def test_vkey_orders_numerically(self):
        pvs = ["7.3.10_p1", "7.3.7_p10", "7.3.7_p2", "7.4.0_p1"]
        self.assertEqual(sorted(pvs, key=bump.vkey), ["7.3.7_p2", "7.3.7_p10", "7.3.10_p1", "7.4.0_p1"])


class NewestEbuild(unittest.TestCase):
    """The ebuild tests source the newest ebuild by version, so they keep
    testing it once a bump leaves two side by side."""

    def test_picks_by_version_not_by_name(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        (tmp / KERNEL).mkdir(parents=True)
        for pv in ("7.3.9_p1", "7.3.10_p1", "7.3.10_p0"):
            (tmp / KERNEL / f"cachyos-eac-kernel-bin-{pv}.ebuild").touch()
        self.assertEqual(newest_ebuild(KERNEL, tmp).name, "cachyos-eac-kernel-bin-7.3.10_p1.ebuild")
        self.assertEqual(max((tmp / KERNEL).glob("*.ebuild")).name, "cachyos-eac-kernel-bin-7.3.9_p1.ebuild")

    def test_no_test_picks_an_ebuild_by_name(self):
        source = Path(__file__).read_text()
        self.assertNotRegex(source, r'max\(\(ROOT / \w+\)\.glob\("\*\.ebuild"\)\)')


class KernelPostinst(unittest.TestCase):
    """The kernel ebuild's pkg_postinst, run in bash with Portage's helpers
    and the cachyos-eac tool stubbed: when it syncs the EAC entry itself."""

    STUBS = r"""
inherit() { :; }
use() { [[ " ${USE_FLAGS} " == *" $1 "* ]]; }
has() { local x=$1; shift; [[ " $* " == *" ${x} "* ]]; }
has_version() { [[ ${NVIDIA_INSTALLED} == 1 ]]; }
elog() { echo "elog: $*"; }
ewarn() { echo "ewarn: $*"; }
depmod() { :; }
# is-set-up answers TOOL_SETUP (0 by default), entry-version prints TOOL_ENTRY
cachyos-eac() {
	case $1 in entry-version) echo "${TOOL_ENTRY:-}"; return ;; esac
	echo "tool: $*"
	[[ $1 != is-set-up ]] || return "${TOOL_SETUP:-0}"
}
"""

    def postinst(self, use, replacing="", nvidia_installed=False, cp=KERNEL, setup=0, entry="",
                 installed=(), root=""):
        """installed: kernel versions (KV) with a vmlinuz under EROOT"""
        pn = cp.split("/")[1]
        eb = newest_ebuild(cp)
        pv = eb.stem[len(pn) + 1:]
        eroot = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, eroot)
        for kv in installed:
            (eroot / "lib" / "modules" / kv).mkdir(parents=True)
            (eroot / "lib" / "modules" / kv / "vmlinuz").touch()
        script = self.STUBS + f'source "{eb}"\npkg_postinst\n'
        env = {"PATH": "/usr/bin:/bin", "PV": pv, "P": f"{pn}-{pv}",
               "USE_FLAGS": use, "REPLACING_VERSIONS": replacing.replace("PV", pv),
               "NVIDIA_INSTALLED": "1" if nvidia_installed else "0",
               "TOOL_SETUP": str(setup), "TOOL_ENTRY": entry, "ROOT": root, "EROOT": str(eroot)}
        out = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True, check=True).stdout
        kv = f"{pv.rsplit('_p', 1)[0]}-{pv.rsplit('_p', 1)[1]}-cachyos-eac"
        return out, kv

    def test_without_nvidia_syncs(self):
        out, kv = self.postinst("")
        self.assertIn(f"tool: sync {kv}", out)

    def test_nvidia_new_version_leaves_the_sync_to_the_nvidia_package(self):
        for replacing in ("", "7.3.7_p3"):
            with self.subTest(replacing=replacing):
                out, kv = self.postinst("nvidia", replacing, nvidia_installed=True)
                self.assertNotIn("tool: sync", out)
                self.assertIn(f"switches to {kv} when cachyos-eac-nvidia-bin", out)

    def test_nvidia_same_version_reinstall_syncs_and_asks_for_the_modules(self):
        """The NVIDIA package isn't reinstalled with the kernel, so the kernel
        syncs: otherwise the ESP keeps the previous image, which may reject
        the reinstalled modules (a build switched at the same version)."""
        out, kv = self.postinst("nvidia x86-64-v3", "PV", nvidia_installed=True)
        self.assertIn(f"tool: sync {kv}", out)
        self.assertIn("emerge --oneshot =x11-drivers/cachyos-eac-nvidia-bin-", out)

    def test_nvidia_same_version_without_its_modules_waits_for_them(self):
        out, _ = self.postinst("nvidia", "PV", nvidia_installed=False)
        self.assertNotIn("tool: sync", out)


    def newer_kv(self, kv, step=1):
        base, rel, _ = kv.split("-", 2)
        major, minor, patch = base.split(".")
        return f"{major}.{minor}.{int(patch) + step}-{rel}-cachyos-eac"

    def test_not_set_up_shows_the_setup_link(self):
        for use in ("", "nvidia"):
            with self.subTest(use=use):
                out, kv = self.postinst(use, setup=1)
                self.assertNotIn("tool: sync", out)
                self.assertNotIn("switches to", out)
                self.assertIn("To set up the EAC boot entry, follow:", out)

    def test_entry_on_a_newer_installed_kernel_is_kept(self):
        """Rebuilding an older installed slot doesn't move the entry back."""
        _, kv = self.postinst("")
        newer = self.newer_kv(kv)
        out, _ = self.postinst("", entry=newer, installed=(kv, newer))
        self.assertNotIn("tool: sync", out)
        self.assertIn(f"The EAC boot entry boots {newer}, which is newer than {kv}", out)
        self.assertIn(f"cachyos-eac sync {kv}", out)

    def test_entry_on_a_newer_kernel_that_is_gone_is_synced(self):
        _, kv = self.postinst("")
        out, _ = self.postinst("", entry=self.newer_kv(kv), installed=(kv,))
        self.assertIn(f"tool: sync {kv}", out)

    def test_entry_on_an_older_kernel_is_synced(self):
        _, kv = self.postinst("")
        older = self.newer_kv(kv, -1)
        out, _ = self.postinst("", entry=older, installed=(kv, older))
        self.assertIn(f"tool: sync {kv}", out)

    def test_installing_into_root_leaves_the_entry_alone(self):
        for use in ("", "nvidia"):
            with self.subTest(use=use):
                out, kv = self.postinst(use, root="/mnt/gentoo/")
                self.assertNotIn("tool:", out)
                self.assertIn(f"run: cachyos-eac sync {kv}", out)


class NvidiaPostinst(KernelPostinst):
    """The NVIDIA ebuild's pkg_postinst, with the same stubs."""

    def postinst(self, *args, **kwargs):
        return super().postinst(*args, cp=NVIDIA, **kwargs)

    def test_without_nvidia_syncs(self):
        out, kv = self.postinst("")
        self.assertIn(f"tool: sync {kv}", out)

    # The kernel-only cases don't apply to the NVIDIA ebuild
    test_nvidia_new_version_leaves_the_sync_to_the_nvidia_package = None
    test_nvidia_same_version_reinstall_syncs_and_asks_for_the_modules = None
    test_nvidia_same_version_without_its_modules_waits_for_them = None

    def test_not_set_up_shows_the_setup_link(self):
        out, kv = self.postinst("", setup=1)
        self.assertNotIn("tool: sync", out)
        self.assertIn(f"NVIDIA modules for {kv} installed. To set up the EAC boot entry", out)

    def test_esp_not_mounted_asks_to_sync(self):
        out, kv = self.postinst("", setup=2)
        self.assertNotIn("tool: sync", out)
        self.assertIn(f"Mount the ESP and run: cachyos-eac sync {kv}", out)


class NvidiaPostrm(unittest.TestCase):
    """The NVIDIA ebuild's pkg_postrm: it deletes the modules Portage leaves
    (UNINSTALL_IGNORE), except a reinstall's and the running kernel's."""

    def postrm(self, running=False, replaced_by="", root=""):
        pn = NVIDIA.split("/")[1]
        eb = newest_ebuild(NVIDIA)
        pv = eb.stem[len(pn) + 1:]
        kv = f"{pv.rsplit('_p', 1)[0]}-{pv.rsplit('_p', 1)[1]}-cachyos-eac"
        eroot = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, eroot)
        extra = eroot / "lib" / "modules" / kv / "extramodules"
        extra.mkdir(parents=True)
        for m in ("nvidia.ko.zst", "nvidia-uvm.ko.zst"):
            (extra / m).touch()
        stubs = KernelPostinst.STUBS + 'uname() { echo "${RUNNING_KV}"; }\n'
        script = stubs + f'source "{eb}"\npkg_postrm\n'
        env = {"PATH": "/usr/bin:/bin", "PV": pv, "P": f"{pn}-{pv}", "USE_FLAGS": "",
               "REPLACED_BY_VERSION": replaced_by, "ROOT": root, "EROOT": str(eroot),
               "RUNNING_KV": kv if running else "6.0.0-gentoo"}
        out = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True,
                             check=True).stdout
        return out, kv, sorted(p.name for p in extra.glob("*")) if extra.exists() else None

    def test_removes_the_modules_of_another_kernel(self):
        out, _, left = self.postrm()
        self.assertIn(left, (None, []))
        self.assertNotIn("running kernel", out)

    def test_keeps_the_running_kernels_modules(self):
        """Modules loaded on demand later in this boot (nvidia_uvm for CUDA)
        must still be there, as the kernel's pkg_postrm keeps its files."""
        out, kv, left = self.postrm(running=True)
        self.assertEqual(left, ["nvidia-uvm.ko.zst", "nvidia.ko.zst"])
        self.assertIn(f"{kv} is the running kernel, so its NVIDIA modules", out)
        self.assertIn(f"depmod -a {kv}", out)

    def test_reinstall_keeps_the_modules(self):
        _, _, left = self.postrm(replaced_by="7.3.9_p1")
        self.assertEqual(left, ["nvidia-uvm.ko.zst", "nvidia.ko.zst"])

    def test_other_root_removes_them_even_with_the_same_running_kernel(self):
        """In another ROOT the running kernel isn't the one being removed."""
        out, _, left = self.postrm(running=True, root="/mnt/x")
        self.assertIn(left, (None, []))
        self.assertNotIn("running kernel", out)


class ToolsPrerm(unittest.TestCase):
    """cachyos-eac-tools' pkg_prerm: removing the tools while the EAC entry is
    set up leaves its firmware entry and ESP files, which only "cachyos-eac
    remove" deletes."""

    TOOLS = "app-admin/cachyos-eac-tools"

    def prerm(self, setup=0, replaced_by="", root=""):
        eb = newest_ebuild(self.TOOLS)
        script = KernelPostinst.STUBS + f'source "{eb}"\npkg_prerm\n'
        env = {"PATH": "/usr/bin:/bin", "USE_FLAGS": "systemd", "TOOL_SETUP": str(setup),
               "REPLACED_BY_VERSION": replaced_by, "ROOT": root, "EROOT": root}
        return subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True,
                              check=True).stdout

    def test_set_up_names_cachyos_eac_remove(self):
        for setup in (0, 2):
            with self.subTest(is_set_up=setup):
                out = self.prerm(setup=setup)
                self.assertIn("The EAC boot entry is still set up.", out)
                self.assertIn("emerge -1 app-admin/cachyos-eac-tools && cachyos-eac remove", out)

    def test_not_set_up_says_nothing(self):
        self.assertEqual(self.prerm(setup=1), "")

    def test_update_says_nothing(self):
        self.assertEqual(self.prerm(replaced_by="0.14"), "")

    def test_other_root_says_nothing(self):
        self.assertEqual(self.prerm(root="/mnt/x"), "")


class SdbootPostinst(unittest.TestCase):
    """The systemd-boot ebuild's pkg_postinst, with KernelPostinst's stubs."""

    def postinst(self, setup=0, root=""):
        eb = newest_ebuild(SDBOOT)
        script = KernelPostinst.STUBS + f'source "{eb}"\npkg_postinst\n'
        env = {"PATH": "/usr/bin:/bin", "TOOL_SETUP": str(setup), "ROOT": root}
        return subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True,
                              check=True).stdout

    def test_set_up_updates_the_loader(self):
        self.assertIn("tool: sync-loader", self.postinst())

    def test_esp_not_mounted_asks_to_update_the_loader(self):
        out = self.postinst(setup=2)
        self.assertNotIn("tool: sync-loader", out)
        self.assertIn("Mount the ESP and run:", out)

    def test_installing_into_root_leaves_the_esp_alone(self):
        """With emerge --root, the host's cachyos-eac would copy the host's
        loader to the host's ESP: nothing runs, and the hint names the
        command for the other system."""
        out = self.postinst(root="/mnt/gentoo/")
        self.assertNotIn("tool:", out)
        self.assertIn("In that system, run: cachyos-eac sync-loader", out)


class SigningKeyPrepare(unittest.TestCase):
    """The signing-key ebuild's src_prepare: the .crt has the pinned
    fingerprint, and the .der, which sbctl enrolls, is the same certificate.
    A throwaway CA stands in, with CA_FPR set to its fingerprint."""

    def prepare(self, der_from_other=False):
        work = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, work)
        ca = work / "usr" / "share" / "cachyos-eac"
        ca.mkdir(parents=True)

        def cert(name):
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-subj", f"/CN={name}",
                            "-days", "1", "-keyout", str(work / f"{name}.key"), "-out", str(work / f"{name}.crt")],
                           check=True, capture_output=True)
            return work / f"{name}.crt"
        crt = cert("ca")
        (ca / "cachyos-eac-ca.crt").write_bytes(crt.read_bytes())
        der_src = cert("other") if der_from_other else crt
        subprocess.run(["openssl", "x509", "-in", str(der_src), "-outform", "DER",
                        "-out", str(ca / "cachyos-eac-ca.der")], check=True)
        fpr = subprocess.run(["openssl", "x509", "-in", str(crt), "-noout", "-fingerprint", "-sha256"],
                             check=True, capture_output=True, text=True).stdout.strip().split("=", 1)[1]
        script = (KernelPostinst.STUBS + 'default() { :; }\ndie() { echo "die: $*"; exit 1; }\n'
                  + f'source "{newest_ebuild(KEY)}"\nCA_FPR="{fpr}"\ncd "{work}"\nsrc_prepare\necho prepared\n')
        return subprocess.run(["bash", "-c", script], env={"PATH": "/usr/bin:/bin"}, capture_output=True, text=True)

    def test_matching_der_passes(self):
        r = self.prepare()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("prepared", r.stdout)

    def test_der_of_another_certificate_fails(self):
        """A package with the genuine .crt but another .der would have sbctl
        enroll that other certificate into db."""
        r = self.prepare(der_from_other=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("die: cachyos-eac-ca.der is not the pinned CA certificate", r.stdout)

class KernelPretend(unittest.TestCase):
    """The kernel ebuild with NVIDIA_MODULES=0 (the bump added it before
    CachyOS published its NVIDIA modules) or 1: its PDEPEND, and pkg_pretend."""

    def run_ebuild(self, modules, use):
        src = newest_ebuild(KERNEL)
        text, n = re.subn(r"^NVIDIA_MODULES=\d$", f"NVIDIA_MODULES={modules}", src.read_text(), flags=re.M)
        self.assertEqual(n, 1)
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        (tmp / src.name).write_text(text)
        pv = src.stem[len("cachyos-eac-kernel-bin-"):]
        script = (KernelPostinst.STUBS + 'eerror() { echo "eerror: $*"; }\ndie() { echo "die: $*"; exit 1; }\n'
                  + f'source "{tmp / src.name}" 2>/dev/null\necho "PDEPEND=${{PDEPEND-}}"\npkg_pretend\necho pretended\n')
        return subprocess.run(["bash", "-c", script], env={"PATH": "/usr/bin:/bin", "PV": pv, "USE_FLAGS": use},
                              capture_output=True, text=True)

    def test_without_modules_use_nvidia_dies_and_explains(self):
        r = self.run_ebuild(0, "nvidia")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("hasn't published NVIDIA modules for kernel", r.stdout)
        self.assertIn("USE=-nvidia", r.stdout)
        self.assertNotIn("pretended", r.stdout)

    def test_without_modules_no_nvidia_pdepend_and_use_minus_nvidia_passes(self):
        r = self.run_ebuild(0, "")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("PDEPEND=\n", r.stdout)
        self.assertIn("pretended", r.stdout)

    def test_with_modules_use_nvidia_passes_and_needs_the_nvidia_ebuild(self):
        r = self.run_ebuild(1, "nvidia")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("pretended", r.stdout)
        self.assertRegex(r.stdout, r"PDEPEND=nvidia\? \( ~x11-drivers/cachyos-eac-nvidia-bin-")

    def test_committed_kernel_has_its_nvidia_modules(self):
        self.assertEqual(bump.ebuild_nvidia_modules(newest_ebuild(KERNEL)), "1")
        self.assertRegex(newest_ebuild(KERNEL).read_text(), r"(?m)^NVIDIA_MODULES=1$")


class KernelPrerm(unittest.TestCase):
    """The kernel ebuild's pkg_prerm: its advice when the EAC entry boots the
    kernel being removed."""

    def prerm(self, entry_is_kv=True, setup=0, others=(), running=False):
        """others: other EAC kernels (KV) with a vmlinuz under EROOT"""
        pn = KERNEL.split("/")[1]
        eb = newest_ebuild(KERNEL)
        pv = eb.stem[len(pn) + 1:]
        kv = f"{pv.rsplit('_p', 1)[0]}-{pv.rsplit('_p', 1)[1]}-cachyos-eac"
        eroot = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, eroot)
        for k in (kv, *others):
            (eroot / "lib" / "modules" / k).mkdir(parents=True)
            (eroot / "lib" / "modules" / k / "vmlinuz").touch()
        stubs = KernelPostinst.STUBS + 'uname() { echo "${RUNNING_KV}"; }\n'
        script = stubs + f'source "{eb}"\npkg_prerm\n'
        env = {"PATH": "/usr/bin:/bin", "PV": pv, "P": f"{pn}-{pv}", "USE_FLAGS": "",
               "REPLACED_BY_VERSION": "", "ROOT": "", "EROOT": str(eroot),
               "TOOL_SETUP": str(setup), "TOOL_ENTRY": kv if entry_is_kv else "",
               "RUNNING_KV": kv if running else "6.0.0-gentoo"}
        out = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True,
                             check=True).stdout
        return out, kv

    def test_names_the_newest_other_kernel(self):
        out, kv = self.prerm(others=("7.0.1-1-cachyos-eac", "7.0.10-1-cachyos-eac", "7.0.2-1-cachyos-eac"))
        self.assertIn(f"The EAC boot entry boots {kv}, which is being removed.", out)
        self.assertIn("Run: cachyos-eac sync 7.0.10-1-cachyos-eac", out)

    def test_running_kernel_explains_why_a_plain_sync_would_pick_it_again(self):
        """pkg_postrm keeps the running kernel's files, so newest_kv would
        choose the removed kernel again."""
        out, kv = self.prerm(others=("7.0.1-1-cachyos-eac",), running=True)
        self.assertIn("Run: cachyos-eac sync 7.0.1-1-cachyos-eac", out)
        self.assertIn(f"{kv} is the running kernel", out)

    def test_not_running_says_nothing_about_the_running_kernel(self):
        out, _ = self.prerm(others=("7.0.1-1-cachyos-eac",))
        self.assertNotIn("is the running kernel", out)

    def test_without_another_kernel_asks_for_one(self):
        out, _ = self.prerm()
        self.assertIn("Run: cachyos-eac sync (after installing another EAC kernel)", out)

    def test_without_another_kernel_names_cachyos_eac_remove(self):
        """Removing the last EAC kernel may mean removing the whole setup:
        cachyos-eac remove must run before cachyos-eac-tools goes."""
        out, _ = self.prerm()
        self.assertIn("unmerging app-admin/cachyos-eac-tools: cachyos-eac remove", out)
        out, _ = self.prerm(setup=2)
        self.assertIn("unmerging app-admin/cachyos-eac-tools: cachyos-eac remove", out)

    def test_with_another_kernel_says_nothing_about_remove(self):
        out, _ = self.prerm(others=("7.0.1-1-cachyos-eac",))
        self.assertNotIn("cachyos-eac remove", out)
        out, _ = self.prerm(setup=2, others=("7.0.1-1-cachyos-eac",))
        self.assertNotIn("cachyos-eac remove", out)

    def test_esp_not_mounted_names_the_other_kernel(self):
        out, _ = self.prerm(setup=2, others=("7.0.1-1-cachyos-eac",))
        self.assertIn("Mount the ESP and run: cachyos-eac sync 7.0.1-1-cachyos-eac", out)

    def test_entry_on_another_kernel_says_nothing(self):
        out, _ = self.prerm(entry_is_kv=False, others=("7.0.1-1-cachyos-eac",))
        self.assertEqual(out.strip(), "tool: is-set-up")


class RepoParsing(unittest.TestCase):
    def test_versions_and_depends(self):
        mirror = Mirror({
            "linux-cachyos-eac": ("7.3.7-3", ["coreutils", "kmod"]),
            "systemd-boot-cachyos-signed": ("1:262.2_1-1", []),   # epoch is dropped
        })
        with mock.patch.object(bump.urllib.request, "urlopen", mirror):
            v = bump.repo_versions("x86_64/cachyos")
        self.assertEqual(v["linux-cachyos-eac"], "7.3.7-3")
        self.assertEqual(v["systemd-boot-cachyos-signed"], "262.2_1-1")
        self.assertEqual(bump.DEPENDS["x86_64/cachyos"]["linux-cachyos-eac"], ["coreutils", "kmod"])


@unittest.skipUnless(shutil.which("zstd"), "zstd not installed")
class ZstdDatabase(unittest.TestCase):
    def test_zstd_compressed_db(self):
        # Real CachyOS databases are zstd tarballs; build one with the zstd tool
        raw = io.BytesIO()
        with tarfile.open(fileobj=raw, mode="w") as t:
            data = b"%NAME%\nlinux-cachyos-eac\n\n%VERSION%\n7.3.7-3\n"
            info = tarfile.TarInfo("linux-cachyos-eac-7.3.7-3/desc")
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
        zst = subprocess.run(["zstd", "-q", "-c"], input=raw.getvalue(), capture_output=True, check=True).stdout
        with mock.patch.object(bump.tarfile, "open", self.no_zstd_open):
            with mock.patch.object(bump.urllib.request, "urlopen", lambda r, timeout=None: FakeResponse(zst)):
                self.assertEqual(bump.repo_versions("x86_64/cachyos")["linux-cachyos-eac"], "7.3.7-3")

    # Behave like Python < 3.14: no zstd support in tarfile
    real_open = staticmethod(tarfile.open)

    def no_zstd_open(self, *a, fileobj=None, **kw):
        head = fileobj.read(4); fileobj.seek(0)
        if head == b"\x28\xb5\x2f\xfd":
            raise tarfile.ReadError("zstd not supported")
        return self.real_open(*a, fileobj=fileobj, **kw)


class MirrorHas(unittest.TestCase):
    URL = "https://mirror.example/x.pkg.tar.zst"

    def check(self, code):
        def fail(req, timeout=None):
            raise http_error(self.URL, code)
        with mock.patch.object(bump.urllib.request, "urlopen", fail):
            return bump.mirror_has(self.URL)

    def test_present(self):
        with mock.patch.object(bump.urllib.request, "urlopen", lambda r, timeout=None: FakeResponse(b"")):
            self.assertTrue(bump.mirror_has(self.URL))

    def test_html_page_means_gone(self):
        # mirror.cachyos.org answers 200 with an HTML page for missing files
        page = lambda r, timeout=None: FakeResponse(b"", content_type="text/html")
        with mock.patch.object(bump.urllib.request, "urlopen", page):
            self.assertFalse(bump.mirror_has(self.URL))

    def test_404_and_410_mean_gone(self):
        self.assertFalse(self.check(404))
        self.assertFalse(self.check(410))

    def test_other_errors_raise(self):
        for code in (403, 500, 502, 503):
            with self.assertRaises(bump.MirrorError, msg=code):
                self.check(code)

    def test_network_errors_raise(self):
        def fail(req, timeout=None):
            raise urllib.error.URLError("no route")
        with mock.patch.object(bump.urllib.request, "urlopen", fail):
            with self.assertRaises(bump.MirrorError):
                bump.mirror_has(self.URL)


class InstallTestMirrorProbe(unittest.TestCase):
    """test_install.sh's on_mirror decides which kernel builds Install and
    remove tests. Only an answer that the file is gone skips a build; when the
    mirror can't be checked (a timeout, a 5xx, a broken bump.py), the test stops
    with an error instead of passing without testing that build. The function
    is taken from the script and run with a stand-in bump.py; nothing else of
    the script runs."""

    STUB = """
import os
class MirrorError(Exception):
    pass
def ebuild_v3_repo(path):
    return "x86_64_v3/cachyos-v3"
def upstream_urls(cp, pv, v3_repo):
    if os.environ["MODE"] == "broken":
        raise ValueError("cannot read the ebuild")
    return ["https://mirror.example/generic.pkg.tar.zst", "https://mirror.example/v3.pkg.tar.zst"]
def mirror_has(url):
    print("asked " + url)
    mode = os.environ["MODE"]
    if mode == "error":
        raise MirrorError(url + ": HTTP 503")
    return mode == "has"
"""

    @classmethod
    def setUpClass(cls):
        text = (ROOT / "scripts" / "tests" / "test_install.sh").read_text()
        start = text.index("\non_mirror() {\n") + 1
        cls.function = text[start:text.index("\n}\n", start) + 3]

    def probe(self, mode, variant="x86-64-v3"):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "scripts").mkdir()
            (Path(tmp) / "scripts" / "bump.py").write_text(self.STUB)
            script = (f"set -euo pipefail\nKPV=7.3.9_p1 OVERLAY={tmp}\n{self.function}\n"
                      f"if on_mirror {variant}; then echo result=on; else echo result=gone; fi\n")
            return subprocess.run(["bash", "-c", script], capture_output=True, text=True,
                                  env={"PATH": "/usr/bin:/bin", "MODE": mode})

    def test_on_the_mirror(self):
        r = self.probe("has")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("asked https://mirror.example/v3.pkg.tar.zst", r.stdout)
        self.assertIn("result=on", r.stdout)

    def test_generic_asks_for_the_generic_file(self):
        r = self.probe("has", "generic")
        self.assertIn("asked https://mirror.example/generic.pkg.tar.zst", r.stdout)

    def test_gone_from_the_mirror(self):
        r = self.probe("gone")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("result=gone", r.stdout)

    def test_mirror_error_stops_the_test(self):
        r = self.probe("error")
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("result=", r.stdout)
        self.assertIn("::error::Could not check CachyOS's mirror", r.stdout)
        self.assertIn("MirrorError", r.stderr)

    def test_broken_bump_script_stops_the_test(self):
        r = self.probe("broken")
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("result=", r.stdout)
        self.assertIn("ValueError", r.stderr)


class OverlayCase(unittest.TestCase):
    """Runs main() against a temporary copy of the overlay."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        for cp in bump.PACKAGES:
            shutil.copytree(ROOT / cp, self.tmp / cp)
        # Its package table gets the new versions (bump.update_docs)
        shutil.copy(ROOT / "README.md", self.tmp / "README.md")
        self.addCleanup(shutil.rmtree, self.tmp)
        bump.DEPENDS.clear()
        bump.VERSIONS.clear()
        bump.BUILDDATES.clear()

    def ebuilds(self, cp):
        pn = cp.split("/")[1]
        return sorted(p.name for p in (self.tmp / cp).glob(f"{pn}-*.ebuild"))

    def current(self, cp):
        """The newest version this overlay has, as upstream spells it."""
        pn = cp.split("/")[1]
        pv = max((p.stem[len(pn) + 1:] for p in (ROOT / cp).glob(f"{pn}-*.ebuild")), key=bump.vkey)
        return pv

    def upstream_of(self, cp, pv):
        base, rel = pv.rsplit("_p", 1)
        if cp == SDBOOT:
            head, tail = base.rsplit(".", 1)
            return f"{head}_{tail}-{rel}"
        return f"{base}-{rel}"

    def run_main(self, mirror, *args):
        with mock.patch.object(bump, "ROOT", self.tmp), \
             mock.patch.object(bump.urllib.request, "urlopen", mirror), \
             mock.patch.object(bump.sys, "argv", ["bump.py", *args]), \
             mock.patch("builtins.print"):
            return bump.main()

    def packages(self, kernel_ver, nvidia_ver=None, open_utils="620.85.02", legacy_utils="580.196.07"):
        nvidia_ver = nvidia_ver or kernel_ver
        return {
            "linux-cachyos-eac": (kernel_ver, []),
            "systemd-boot-cachyos-signed": (self.upstream_of(SDBOOT, self.current(SDBOOT)), []),
            "cachyos-eac-signing-key": (self.upstream_of(KEY, self.current(KEY)), []),
            "linux-cachyos-eac-nvidia-open": (nvidia_ver, [f"nvidia-utils={open_utils}"]),
            "linux-cachyos-eac-nvidia-580xx": (nvidia_ver, [f"nvidia-580xx-utils={legacy_utils}"]),
        }

    def all_urls(self, kernel_pv):
        urls = set()
        for cp in bump.PACKAGES:
            pv = kernel_pv if cp in (KERNEL, NVIDIA) else self.current(cp)
            urls.update(bump.upstream_urls(cp, pv))
        return urls

    def next_kernel(self):
        pv = self.current(KERNEL)
        base, rel = pv.rsplit("_p", 1)
        return f"{base}_p{int(rel) + 1}", f"{base}-{int(rel) + 1}"


class Overlay(OverlayCase):
    def test_up_to_date_changes_nothing(self):
        before = {cp: self.ebuilds(cp) for cp in bump.PACKAGES}
        pv = self.current(KERNEL)
        mirror = Mirror(self.packages(self.upstream_of(KERNEL, pv)), present=self.all_urls(pv))
        self.run_main(mirror, "--prune")
        self.assertEqual({cp: self.ebuilds(cp) for cp in bump.PACKAGES}, before)

    def test_new_release_copies_newest_ebuild_and_keeps_old(self):
        new_pv, new_ver = self.next_kernel()
        old = self.ebuilds(KERNEL)
        # The overlay's newest ebuild may be a fallback one (V3_REPO generic),
        # whose copy gets V3_REPO back; test_new_release_copies_a_fallback_ebuild
        # covers that case
        bump.set_v3_repo(self.tmp / KERNEL / old[-1], bump.V3_REPO)
        mirror = Mirror(self.packages(new_ver, open_utils="621.1.1", legacy_utils="580.200.1"),
                        present=self.all_urls(new_pv) | self.all_urls(self.current(KERNEL)))
        self.run_main(mirror)
        new = f"cachyos-eac-kernel-bin-{new_pv}.ebuild"
        self.assertEqual(self.ebuilds(KERNEL), sorted(old + [new]))
        src = (self.tmp / KERNEL / old[-1]).read_text()
        self.assertEqual((self.tmp / KERNEL / new).read_text(), src)
        nv = (self.tmp / NVIDIA / f"cachyos-eac-nvidia-bin-{new_pv}.ebuild").read_text()
        self.assertIn('NV_OPEN_VER="621.1.1"', nv)
        self.assertIn('NV_580_VER="580.200.1"', nv)

    def test_incomplete_upload_is_skipped(self):
        new_pv, new_ver = self.next_kernel()
        # The generic package is there, the x86-64-v3 one is not yet
        present = {u for u in self.all_urls(new_pv) if "/cachyos-v3/" not in u}
        before = self.ebuilds(KERNEL)
        self.run_main(Mirror(self.packages(new_ver), present=present))
        self.assertEqual(self.ebuilds(KERNEL), before)

    def v3_ahead(self, new_ver, v3_ver):
        """The generic repository has new_ver, the x86-64-v3 one already v3_ver."""
        v3 = self.packages(v3_ver)
        return {bump.V3_REPO: v3}, self.packages(new_ver)

    def test_release_skipped_by_v3_uses_generic_build(self):
        new_pv, new_ver = self.next_kernel()
        # x86-64-v3 went past new_ver without building it
        base = new_ver.rsplit("-", 1)[0]
        later_ver = f"{base}-{int(new_ver.rsplit('-', 1)[1]) + 1}"
        repos, packages = self.v3_ahead(new_ver, later_ver)
        present = {u for u in self.all_urls(new_pv) if "/cachyos-v3/" not in u}
        present |= self.all_urls(self.current(KERNEL))
        self.run_main(Mirror(packages, present=present, repos=repos), "--prune")
        for cp in (KERNEL, NVIDIA):
            pn = cp.split("/")[1]
            eb = self.tmp / cp / f"{pn}-{new_pv}.ebuild"
            self.assertTrue(eb.exists(), cp)
            self.assertEqual(bump.ebuild_v3_repo(eb), bump.GENERIC_REPO, cp)
            # Kept by --prune, since its files are on the mirror
            self.assertIn(eb.name, self.ebuilds(cp))
        # The other packages are untouched
        for cp in (SDBOOT, KEY):
            self.assertEqual(bump.ebuild_v3_repo(self.tmp / cp / self.ebuilds(cp)[-1]), bump.V3_REPO)

    def test_lagging_v3_repository_is_waited_for(self):
        new_pv, new_ver = self.next_kernel()
        # x86-64-v3 still has the previous release: late, not skipped
        repos, packages = self.v3_ahead(new_ver, self.upstream_of(KERNEL, self.current(KERNEL)))
        present = {u for u in self.all_urls(new_pv) if "/cachyos-v3/" not in u}
        before = {cp: self.ebuilds(cp) for cp in (KERNEL, NVIDIA)}
        self.run_main(Mirror(packages, present=present, repos=repos))
        self.assertEqual({cp: self.ebuilds(cp) for cp in (KERNEL, NVIDIA)}, before)

    def test_next_release_after_a_fallback_uses_v3_again(self):
        new_pv, new_ver = self.next_kernel()
        # The newest ebuild used the generic fallback
        for cp in (KERNEL, NVIDIA):
            bump.set_v3_repo(self.tmp / cp / self.ebuilds(cp)[-1], bump.GENERIC_REPO)
        self.run_main(Mirror(self.packages(new_ver), present=self.all_urls(new_pv)))
        for cp in (KERNEL, NVIDIA):
            pn = cp.split("/")[1]
            self.assertEqual(bump.ebuild_v3_repo(self.tmp / cp / f"{pn}-{new_pv}.ebuild"), bump.V3_REPO)

    def test_new_release_copies_a_fallback_ebuild(self):
        # Copied byte for byte from a fallback ebuild, except V3_REPO
        new_pv, new_ver = self.next_kernel()
        old = self.ebuilds(KERNEL)
        bump.set_v3_repo(self.tmp / KERNEL / old[-1], bump.GENERIC_REPO)
        src = (self.tmp / KERNEL / old[-1]).read_text()
        self.run_main(Mirror(self.packages(new_ver), present=self.all_urls(new_pv)))
        new = (self.tmp / KERNEL / f"cachyos-eac-kernel-bin-{new_pv}.ebuild").read_text()
        self.assertEqual(new, src.replace(f'V3_REPO="{bump.GENERIC_REPO}"', f'V3_REPO="{bump.V3_REPO}"'))
        self.assertNotEqual(new, src)

    def test_prune_uses_the_ebuilds_v3_repo(self):
        new_pv, new_ver = self.next_kernel()
        old = self.current(KERNEL)
        for cp in (KERNEL, NVIDIA):
            bump.set_v3_repo(self.tmp / cp / self.ebuilds(cp)[-1], bump.GENERIC_REPO)
        # The old release's generic files are still there, its v3 ones never were
        present = self.all_urls(new_pv) | {u for u in self.all_urls(old) if "/cachyos-v3/" not in u}
        self.run_main(Mirror(self.packages(new_ver), present=present), "--prune")
        self.assertIn(f"cachyos-eac-kernel-bin-{old}.ebuild", self.ebuilds(KERNEL))
        self.assertIn(f"cachyos-eac-nvidia-bin-{old}.ebuild", self.ebuilds(NVIDIA))

    def test_prune_removes_only_versions_that_are_gone(self):
        new_pv, new_ver = self.next_kernel()
        old = self.ebuilds(KERNEL)
        # Only the new release is on the mirror
        self.run_main(Mirror(self.packages(new_ver), present=self.all_urls(new_pv)), "--prune")
        self.assertEqual(self.ebuilds(KERNEL), [f"cachyos-eac-kernel-bin-{new_pv}.ebuild"])
        self.assertNotEqual(old, self.ebuilds(KERNEL))

    def test_prune_never_removes_the_last_ebuild(self):
        new_pv, new_ver = self.next_kernel()
        newest = self.ebuilds(KERNEL)[-1]
        # The new release is only half uploaded and the old one is already gone
        present = {u for u in self.all_urls(new_pv) if "/cachyos-v3/" not in u}
        self.run_main(Mirror(self.packages(new_ver), present=present), "--prune")
        self.assertIn(newest, self.ebuilds(KERNEL))
        self.assertNotIn(f"cachyos-eac-kernel-bin-{new_pv}.ebuild", self.ebuilds(KERNEL))

    def test_dry_run_changes_nothing(self):
        new_pv, new_ver = self.next_kernel()
        before = {cp: self.ebuilds(cp) for cp in bump.PACKAGES}
        self.run_main(Mirror(self.packages(new_ver), present=self.all_urls(new_pv)), "--dry-run", "--prune")
        self.assertEqual({cp: self.ebuilds(cp) for cp in bump.PACKAGES}, before)

    def test_prune_keeps_everything_on_mirror_errors(self):
        new_pv, new_ver = self.next_kernel()
        before = {cp: self.ebuilds(cp) for cp in bump.PACKAGES}
        old_url = bump.upstream_urls(KERNEL, self.current(KERNEL))[0]
        mirror = Mirror(self.packages(new_ver), present=self.all_urls(new_pv), errors={old_url: 403})
        with self.assertRaises(bump.MirrorError):
            self.run_main(mirror, "--prune")
        # The run aborts (so CI opens no pull request) and nothing was pruned
        for eb in before[KERNEL]:
            self.assertIn(eb, self.ebuilds(KERNEL))


class HealthChecks(OverlayCase):
    """Problems main() reports, so the daily run fails instead of passing."""

    def built(self, packages, days_ago):
        """packages with the kernel and NVIDIA packages built days_ago."""
        when = int(time.time() - days_ago * 86400)
        return {n: (v, d, when) if n.startswith("linux-") else (v, d)
                for n, (v, d) in packages.items()}

    def test_healthy_run_reports_nothing(self):
        pv = self.current(KERNEL)
        mirror = Mirror(self.packages(self.upstream_of(KERNEL, pv)), present=self.all_urls(pv))
        self.assertEqual(self.run_main(mirror, "--prune"), [])

    def test_newest_ebuild_gone_is_a_problem(self):
        # Up to date with CachyOS, but its generic kernel file is gone
        pv = self.current(KERNEL)
        gone = bump.upstream_urls(KERNEL, pv)[0]
        mirror = Mirror(self.packages(self.upstream_of(KERNEL, pv)), present=self.all_urls(pv) - {gone})
        problems = self.run_main(mirror, "--prune")
        self.assertEqual(len(problems), 1, problems)
        self.assertIn(f"{KERNEL}: no installable version", problems[0])
        self.assertIn(gone, problems[0])

    def v3_gone(self):
        """Up to date with the generic repository, whose newest release the
        x86-64-v3 repository deleted after moving on."""
        pv = self.current(KERNEL)
        for cp in (KERNEL, NVIDIA):
            bump.set_v3_repo(self.tmp / cp / self.ebuilds(cp)[-1], bump.V3_REPO)
        _, later_ver = self.next_kernel()
        repos, packages = self.v3_ahead(self.upstream_of(KERNEL, pv), later_ver)
        present = {u for u in self.all_urls(pv) if "/cachyos-v3/" not in u}
        return pv, Mirror(packages, present=present, repos=repos)

    def v3_ahead(self, new_ver, v3_ver):
        return {bump.V3_REPO: self.packages(v3_ver)}, self.packages(new_ver)

    def test_v3_file_gone_switches_to_the_generic_build(self):
        pv, mirror = self.v3_gone()
        self.assertEqual(self.run_main(mirror, "--prune"), [])
        for cp in (KERNEL, NVIDIA):
            pn = cp.split("/")[1]
            eb = self.tmp / cp / f"{pn}-{pv}.ebuild"
            self.assertEqual(bump.ebuild_v3_repo(eb), bump.GENERIC_REPO, cp)
            # Only V3_REPO changed
            self.assertEqual(eb.read_text().replace(f'V3_REPO="{bump.GENERIC_REPO}"', f'V3_REPO="{bump.V3_REPO}"'),
                             (ROOT / cp / eb.name).read_text().replace(f'V3_REPO="{bump.GENERIC_REPO}"', f'V3_REPO="{bump.V3_REPO}"'), cp)

    def test_v3_file_gone_manifest_uses_the_generic_hashes(self):
        pv, mirror = self.v3_gone()
        self.run_main(mirror)
        for cp in (KERNEL, NVIDIA):
            pn = cp.split("/")[1]
            dist = {f[1]: f[2:] for f in (l.split() for l in (self.tmp / cp / "Manifest").read_text().splitlines())
                    if f[0] == "DIST" and f[1].startswith(f"{pn}-{pv}-")}
            v3 = [n for n in dist if n.endswith("-x86-64-v3.tar.zst")]
            self.assertTrue(v3, cp)
            for n in v3:
                self.assertEqual(dist[n], dist[n.replace("-x86-64-v3.tar.zst", "-x86-64.tar.zst")], n)
            # Nothing else in the Manifest changed
            orig = (ROOT / cp / "Manifest").read_text().splitlines()
            new = (self.tmp / cp / "Manifest").read_text().splitlines()
            self.assertEqual([l for l in new if "-x86-64-v3.tar.zst" not in l],
                             [l for l in orig if "-x86-64-v3.tar.zst" not in l], cp)

    def test_v3_file_gone_dry_run_changes_nothing(self):
        pv, mirror = self.v3_gone()
        self.assertEqual(self.run_main(mirror, "--dry-run"), [])
        for cp in (KERNEL, NVIDIA):
            self.assertEqual(bump.ebuild_v3_repo(self.tmp / cp / self.ebuilds(cp)[-1]), bump.V3_REPO, cp)
            self.assertEqual((self.tmp / cp / "Manifest").read_text(), (ROOT / cp / "Manifest").read_text(), cp)

    def test_v3_and_generic_files_gone_is_still_a_problem(self):
        pv, mirror = self.v3_gone()
        gone = bump.upstream_urls(KERNEL, pv)[0]
        mirror.present.discard(gone)
        problems = self.run_main(mirror)
        self.assertTrue(any(f"{KERNEL}: no installable version" in p and gone in p for p in problems), problems)
        # Nothing to fall back to: the kernel keeps V3_REPO
        self.assertEqual(bump.ebuild_v3_repo(self.tmp / KERNEL / self.ebuilds(KERNEL)[-1]), bump.V3_REPO)

    def test_v3_file_present_keeps_v3(self):
        pv = self.current(KERNEL)
        for cp in (KERNEL, NVIDIA):
            bump.set_v3_repo(self.tmp / cp / self.ebuilds(cp)[-1], bump.V3_REPO)
        mirror = Mirror(self.packages(self.upstream_of(KERNEL, pv)), present=self.all_urls(pv))
        self.assertEqual(self.run_main(mirror), [])
        for cp in (KERNEL, NVIDIA):
            self.assertEqual(bump.ebuild_v3_repo(self.tmp / cp / self.ebuilds(cp)[-1]), bump.V3_REPO, cp)

    def test_new_release_replacing_a_gone_one_reports_nothing(self):
        # The old release is gone, the new one is complete: the bump fixes it
        new_pv, new_ver = self.next_kernel()
        mirror = Mirror(self.packages(new_ver), present=self.all_urls(new_pv))
        self.assertEqual(self.run_main(mirror, "--prune"), [])

    def test_dry_run_does_not_report_the_release_it_would_add(self):
        new_pv, new_ver = self.next_kernel()
        mirror = Mirror(self.packages(new_ver), present=self.all_urls(new_pv))
        self.assertEqual(self.run_main(mirror, "--dry-run", "--prune"), [])

    def test_release_incomplete_past_stuck_days_is_a_problem(self):
        new_pv, new_ver = self.next_kernel()
        missing = {u for u in self.all_urls(new_pv) if "/cachyos-v3/" in u}
        present = (self.all_urls(new_pv) - missing) | self.all_urls(self.current(KERNEL))
        packages = self.built(self.packages(new_ver), bump.STUCK_DAYS + 2)
        problems = self.run_main(Mirror(packages, present=present))
        stuck = [p for p in problems if "still not complete" in p]
        self.assertEqual({p.split(":")[0] for p in stuck}, {KERNEL, NVIDIA}, problems)
        for p in stuck:
            self.assertIn("/cachyos-v3/", p)
        self.assertEqual(len(problems), 2, problems)

    def test_recently_built_incomplete_release_is_waited_for(self):
        new_pv, new_ver = self.next_kernel()
        present = {u for u in self.all_urls(new_pv) if "/cachyos-v3/" not in u}
        present |= self.all_urls(self.current(KERNEL))
        packages = self.built(self.packages(new_ver), bump.STUCK_DAYS - 2)
        self.assertEqual(self.run_main(Mirror(packages, present=present)), [])

    def nv_var_root(self, pv, var):
        text = (ROOT / NVIDIA / f"cachyos-eac-nvidia-bin-{pv}.ebuild").read_text()
        return re.search(rf'^{var}="([^"]*)"', text, re.M).group(1)

    def nv_var(self, pv, var):
        text = (self.tmp / NVIDIA / f"cachyos-eac-nvidia-bin-{pv}.ebuild").read_text()
        return re.search(rf'^{var}="([^"]*)"', text, re.M).group(1)

    def test_new_release_without_exact_utils_version_is_a_problem(self):
        # CachyOS changes the 580xx modules' dependency to a range: the new
        # ebuild would keep the previous release's exact pin
        new_pv, new_ver = self.next_kernel()
        old = self.nv_var_root(self.current(NVIDIA), "NV_580_VER")
        packages = self.packages(new_ver)
        packages["linux-cachyos-eac-nvidia-580xx"] = (new_ver, ["nvidia-580xx-utils>=580"])
        problems = self.run_main(Mirror(packages, present=self.all_urls(new_pv)))
        self.assertEqual(len(problems), 1, problems)
        self.assertTrue(problems[0].startswith(f"{NVIDIA}: no nvidia-580xx-utils="), problems)
        self.assertIn("NV_580_VER", problems[0])
        self.assertEqual(self.nv_var(new_pv, "NV_580_VER"), old)

    def test_new_release_with_nvidia_variant_at_another_version_is_a_problem(self):
        # The 580xx package on the mirror is a different build than the
        # kernel's (its file for this release is still there)
        new_pv, new_ver = self.next_kernel()
        packages = self.packages(new_ver)
        packages["linux-cachyos-eac-nvidia-580xx"] = (self.upstream_of(KERNEL, self.current(KERNEL)),
                                                      ["nvidia-580xx-utils=580.196.07"])
        problems = self.run_main(Mirror(packages, present=self.all_urls(new_pv)))
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("linux-cachyos-eac-nvidia-580xx is at", problems[0])
        self.assertIn(f"not {new_ver}", problems[0])

    def test_up_to_date_nvidia_without_exact_utils_version_is_not_a_problem(self):
        # Only checked, nothing written: printed to the log, not a problem
        pv = self.current(KERNEL)
        packages = self.packages(self.upstream_of(KERNEL, pv))
        packages["linux-cachyos-eac-nvidia-580xx"] = (packages["linux-cachyos-eac-nvidia-580xx"][0],
                                                      ["nvidia-580xx-utils>=580"])
        self.assertEqual(self.run_main(Mirror(packages, present=self.all_urls(pv))), [])

    def test_dropped_nvidia_variant_is_a_problem_once_stuck(self):
        # CachyOS stops building the 580xx modules: its file never comes
        new_pv, new_ver = self.next_kernel()
        present = {u for u in self.all_urls(new_pv) if "-580xx-" not in u}
        present |= self.all_urls(self.current(KERNEL))
        packages = self.built(self.packages(new_ver), bump.STUCK_DAYS + 2)
        del packages["linux-cachyos-eac-nvidia-580xx"]
        problems = self.run_main(Mirror(packages, present=present))
        self.assertEqual(len(problems), 1, problems)
        self.assertTrue(problems[0].startswith(f"{NVIDIA}: "), problems)
        self.assertIn("-580xx-", problems[0])
        # The kernel is added without its NVIDIA modules, and the problem is
        # reported once, by the NVIDIA package
        self.assertEqual(self.kernel_modules(new_pv), "0")

    def kernel_modules(self, pv):
        """The NVIDIA_MODULES value of the kernel ebuild pv in the temporary overlay."""
        return bump.ebuild_nvidia_modules(self.tmp / KERNEL / f"cachyos-eac-kernel-bin-{pv}.ebuild")

    def without_580xx(self, new_pv):
        """The mirror files with new_pv's 580xx NVIDIA modules not there yet."""
        present = {u for u in self.all_urls(new_pv) if "-580xx-" not in u}
        return present | self.all_urls(self.current(KERNEL))

    def test_kernel_without_nvidia_modules_is_added_with_nvidia_modules_0(self):
        """CachyOS publishes a kernel before its NVIDIA modules: the kernel is
        added at once with NVIDIA_MODULES=0, which drops its NVIDIA PDEPEND, so
        pkgcheck passes without the NVIDIA ebuild of its version."""
        new_pv, new_ver = self.next_kernel()
        before = self.ebuilds(NVIDIA)
        problems = self.run_main(Mirror(self.built(self.packages(new_ver), 1), present=self.without_580xx(new_pv)))
        self.assertEqual(problems, [])
        self.assertIn(f"cachyos-eac-kernel-bin-{new_pv}.ebuild", self.ebuilds(KERNEL))
        self.assertEqual(self.kernel_modules(new_pv), "0")
        self.assertEqual(self.ebuilds(NVIDIA), before)
        self.assertTrue(any("added without NVIDIA modules" in n for n in bump.NOTES.get(KERNEL, [])))

    def test_complete_release_is_added_with_nvidia_modules_1(self):
        new_pv, new_ver = self.next_kernel()
        bump.set_nvidia_modules(newest_ebuild(KERNEL, self.tmp), "0")
        self.run_main(Mirror(self.packages(new_ver), present=self.all_urls(new_pv)))
        self.assertEqual(self.kernel_modules(new_pv), "1")

    def test_nvidia_modules_arriving_add_the_nvidia_ebuild_and_set_1(self):
        new_pv, new_ver = self.next_kernel()
        present = self.without_580xx(new_pv)
        self.run_main(Mirror(self.built(self.packages(new_ver), 1), present=present))
        self.assertEqual(self.kernel_modules(new_pv), "0")
        problems = self.run_main(Mirror(self.packages(new_ver), present=self.all_urls(new_pv) | present))
        self.assertEqual(problems, [])
        self.assertIn(f"cachyos-eac-nvidia-bin-{new_pv}.ebuild", self.ebuilds(NVIDIA))
        self.assertEqual(self.kernel_modules(new_pv), "1")
        self.assertIn(f"{new_pv}'s NVIDIA modules arrived: `USE=nvidia` installs them", bump.NOTES.get(KERNEL, []))

    def test_nvidia_modules_arriving_dry_run_changes_nothing(self):
        new_pv, new_ver = self.next_kernel()
        present = self.without_580xx(new_pv)
        self.run_main(Mirror(self.built(self.packages(new_ver), 1), present=present))
        self.run_main(Mirror(self.packages(new_ver), present=self.all_urls(new_pv) | present), "--dry-run")
        self.assertEqual(self.kernel_modules(new_pv), "0")

    def test_kernel_without_nvidia_is_one_problem_once_stuck(self):
        new_pv, new_ver = self.next_kernel()
        problems = self.run_main(Mirror(self.built(self.packages(new_ver), bump.STUCK_DAYS + 2),
                                        present=self.without_580xx(new_pv)))
        self.assertEqual(len(problems), 1, problems)
        self.assertTrue(problems[0].startswith(f"{NVIDIA}: "), problems)
        self.assertEqual(self.kernel_modules(new_pv), "0")

    def test_nvidia_package_never_moving_is_a_problem_once_stuck(self):
        """CachyOS builds no NVIDIA modules for the new kernel at all: the
        NVIDIA package stays at the old version, so only the kernel can tell."""
        new_pv, new_ver = self.next_kernel()
        old_ver = self.upstream_of(KERNEL, self.current(KERNEL))
        present = {u for u in self.all_urls(new_pv) if "-nvidia-" not in u} | self.all_urls(self.current(KERNEL))
        problems = self.run_main(Mirror(self.built(self.packages(new_ver, nvidia_ver=old_ver), bump.STUCK_DAYS + 2),
                                        present=present))
        self.assertEqual(len(problems), 1, problems)
        self.assertTrue(problems[0].startswith(f"{KERNEL}: {new_pv} was built"), problems)
        self.assertIn("hasn't published its NVIDIA modules", problems[0])
        self.assertEqual(self.kernel_modules(new_pv), "0")

    def test_nvidia_package_not_moved_yet_is_waited_for(self):
        new_pv, new_ver = self.next_kernel()
        old_ver = self.upstream_of(KERNEL, self.current(KERNEL))
        present = {u for u in self.all_urls(new_pv) if "-nvidia-" not in u} | self.all_urls(self.current(KERNEL))
        problems = self.run_main(Mirror(self.built(self.packages(new_ver, nvidia_ver=old_ver), bump.STUCK_DAYS - 2),
                                        present=present))
        self.assertEqual(problems, [])
        self.assertEqual(self.kernel_modules(new_pv), "0")

    def test_nvidia_utils_version_that_is_not_a_version_is_a_problem(self):
        """A string from cachyos.db goes into the ebuild only if it is a version."""
        new_pv, new_ver = self.next_kernel()
        old = self.nv_var_root(self.current(NVIDIA), "NV_OPEN_VER")
        problems = self.run_main(Mirror(self.packages(new_ver, open_utils='621.1"; rm -rf / #'),
                                        present=self.all_urls(new_pv)))
        self.assertEqual(len(problems), 1, problems)
        self.assertTrue(problems[0].startswith(f"{NVIDIA}: no nvidia-utils="), problems)
        self.assertEqual(self.nv_var(new_pv, "NV_OPEN_VER"), old)

    def test_upstream_version_that_is_not_a_version_is_a_problem(self):
        new_pv, new_ver = self.next_kernel()
        bad = new_ver.replace("-", "/../x-")
        before = self.ebuilds(KERNEL)
        packages = self.packages(self.upstream_of(KERNEL, self.current(KERNEL)))
        packages["linux-cachyos-eac"] = (bad, [])
        problems = self.run_main(Mirror(packages, present=self.all_urls(self.current(KERNEL))))
        self.assertEqual(len(problems), 1, problems)
        self.assertTrue(problems[0].startswith(f"{KERNEL}: CachyOS version {bad!r}"), problems)
        self.assertEqual(self.ebuilds(KERNEL), before)

    def test_v3_file_gone_without_nvidia_generic_files_switches_neither(self):
        """The kernel never switches without its NVIDIA modules: both, or neither."""
        pv, mirror = self.v3_gone()
        gone = bump.upstream_urls(NVIDIA, pv, bump.GENERIC_REPO)[0]
        mirror.present.discard(gone)
        problems = self.run_main(mirror)
        for cp in (KERNEL, NVIDIA):
            self.assertEqual(bump.ebuild_v3_repo(self.tmp / cp / self.ebuilds(cp)[-1]), bump.V3_REPO, cp)
            self.assertEqual((self.tmp / cp / "Manifest").read_text(), (ROOT / cp / "Manifest").read_text(), cp)
            self.assertTrue(any(p.startswith(f"{cp}: no installable version") for p in problems), (cp, problems))

    def sdboot_release(self, upstream):
        """A mirror that is up to date except for systemd-boot release `upstream`."""
        pv = self.current(KERNEL)
        packages = self.packages(self.upstream_of(KERNEL, pv))
        packages["systemd-boot-cachyos-signed"] = (upstream, [])
        return Mirror(packages, present=self.all_urls(pv))

    def test_sdboot_version_that_does_not_map_back_is_a_problem(self):
        """A systemd-boot version without the _<n> part is reported, not a crash."""
        for upstream in ("264-1", "263.1-1"):
            with self.subTest(upstream=upstream):
                before = self.ebuilds(SDBOOT)
                problems = self.run_main(self.sdboot_release(upstream))
                self.assertEqual(len(problems), 1, problems)
                self.assertIn(f"{SDBOOT}: CachyOS version {upstream} isn't of the form", problems[0])
                self.assertEqual(self.ebuilds(SDBOOT), before)

    def test_sdboot_version_that_does_not_map_back_exits_3(self):
        self.assertEqual(self.run_script(self.sdboot_release("264-1")), 3)

    def test_new_version_that_sorts_below_the_newest_ebuild_is_a_problem(self):
        """CachyOS's 263_2-1 maps to 263.2_p1, which sorts above 263.1_1-1's
        263.1.1_p1: such a release is reported, not added where Portage
        would never pick it."""
        current = self.current(SDBOOT)
        major = current.split(".", 1)[0]
        upstream = f"{int(major) - 1}_9-1"
        before = self.ebuilds(SDBOOT)
        problems = self.run_main(self.sdboot_release(upstream))
        self.assertEqual(len(problems), 1, problems)
        self.assertIn(f"{SDBOOT}: CachyOS version {upstream} maps to {bump.sdboot_pv(upstream)}, "
                      f"which sorts below the overlay's {current}", problems[0])
        self.assertEqual(self.ebuilds(SDBOOT), before)

    def test_each_repository_database_is_downloaded_once(self):
        """Every package reads the same snapshot of a repository, so the
        NVIDIA pins can't come from a newer database than the kernel."""
        pv = self.current(KERNEL)
        mirror = Mirror(self.packages(self.upstream_of(KERNEL, pv)), present=self.all_urls(pv))
        calls = []
        real = bump.repo_versions
        def counting(repo):
            calls.append(repo)
            return real(repo)
        with mock.patch.object(bump, "repo_versions", counting):
            self.run_main(mirror)
        self.assertEqual(sorted(calls), sorted(set(calls)), calls)
        self.assertIn(bump.GENERIC_REPO, calls)

    def test_package_missing_from_the_repository_is_a_problem(self):
        pv = self.current(KERNEL)
        packages = self.packages(self.upstream_of(KERNEL, pv))
        del packages["cachyos-eac-signing-key"]
        problems = self.run_main(Mirror(packages, present=self.all_urls(pv)))
        self.assertEqual(problems, [f"{KEY}: cachyos-eac-signing-key not found in x86_64/cachyos; "
                                    "CachyOS may have renamed or dropped it"])

    def run_script(self, mirror, *args):
        """Runs bump.py as a script from the temporary overlay, so its ROOT is
        the copy. Returns the exit status."""
        (self.tmp / "scripts").mkdir()
        shutil.copy(ROOT / "scripts" / "bump.py", self.tmp / "scripts" / "bump.py")
        with mock.patch("urllib.request.urlopen", mirror), \
             mock.patch.object(bump.sys, "argv", ["bump.py", *args]), \
             mock.patch("builtins.print"):
            try:
                runpy.run_path(str(self.tmp / "scripts" / "bump.py"), run_name="__main__")
            except SystemExit as e:
                return e.code
        return 0

    def test_script_exits_3_on_problems(self):
        pv = self.current(KERNEL)
        gone = bump.upstream_urls(KERNEL, pv)[0]
        mirror = Mirror(self.packages(self.upstream_of(KERNEL, pv)), present=self.all_urls(pv) - {gone})
        self.assertEqual(self.run_script(mirror, "--prune"), 3)

    def test_script_exits_0_when_healthy(self):
        pv = self.current(KERNEL)
        mirror = Mirror(self.packages(self.upstream_of(KERNEL, pv)), present=self.all_urls(pv))
        self.assertEqual(self.run_script(mirror, "--prune"), 0)


class Docs(OverlayCase):
    """The versions the docs list, and the summary table for the pull request."""

    NV_README = NVIDIA + "/README.md"

    def readme_row(self, cp):
        return next(l for l in (self.tmp / "README.md").read_text().splitlines()
                    if l.startswith(f"| [`{cp}`]"))

    def test_docs_follow_a_new_release(self):
        new_pv, new_ver = self.next_kernel()
        mirror = Mirror(self.packages(new_ver, open_utils="621.1.1", legacy_utils="580.200.1"),
                        present=self.all_urls(new_pv))
        self.assertEqual(self.run_main(mirror, "--prune"), [])
        for cp in (KERNEL, NVIDIA):
            self.assertIn(f") | {new_pv} | ", self.readme_row(cp))
        for cp in (SDBOOT, KEY):
            self.assertIn(f") | {self.current(cp)} | ", self.readme_row(cp))
        nv = (self.tmp / self.NV_README).read_text()
        self.assertIn("| Required `nvidia-drivers` (exact) | 621.1.1 | 580.200.1 |", nv)
        self.assertIn(f"These are the versions for EAC kernel {new_ver};", nv)

    def test_dry_run_leaves_docs_alone(self):
        new_pv, new_ver = self.next_kernel()
        before = [(self.tmp / f).read_text() for f in ("README.md", self.NV_README)]
        self.run_main(Mirror(self.packages(new_ver), present=self.all_urls(new_pv)), "--dry-run")
        self.assertEqual([(self.tmp / f).read_text() for f in ("README.md", self.NV_README)], before)

    def test_docs_update_is_stable(self):
        # A second run with nothing new changes nothing more
        pv = self.current(KERNEL)
        mirror = Mirror(self.packages(self.upstream_of(KERNEL, pv)), present=self.all_urls(pv))
        self.run_main(mirror)
        first = [(self.tmp / f).read_text() for f in ("README.md", self.NV_README)]
        self.run_main(mirror)
        self.assertEqual([(self.tmp / f).read_text() for f in ("README.md", self.NV_README)], first)

    def test_missing_table_row_is_a_problem(self):
        readme = self.tmp / "README.md"
        row = self.readme_row(KERNEL)
        readme.write_text(readme.read_text().replace(row + "\n", ""))
        pv = self.current(KERNEL)
        mirror = Mirror(self.packages(self.upstream_of(KERNEL, pv)), present=self.all_urls(pv))
        problems = self.run_main(mirror)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn(f"no row for {KERNEL}", problems[0])

    def test_missing_nvidia_versions_table_is_a_problem(self):
        doc = self.tmp / self.NV_README
        doc.write_text(doc.read_text().replace("| Required `nvidia-drivers` (exact) |", "| Required |"))
        pv = self.current(KERNEL)
        mirror = Mirror(self.packages(self.upstream_of(KERNEL, pv)), present=self.all_urls(pv))
        problems = self.run_main(mirror)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("nvidia-drivers versions table", problems[0])

    def summary(self, mirror, *args):
        path = self.tmp / "summary.md"
        problems = self.run_main(mirror, "--summary", str(path), *args)
        return path.read_text(), problems

    def test_summary_table_for_a_fallback_release(self):
        new_pv, new_ver = self.next_kernel()
        old = self.current(KERNEL)
        later = f"{new_ver.rsplit('-', 1)[0]}-{int(new_ver.rsplit('-', 1)[1]) + 1}"
        present = {u for u in self.all_urls(new_pv) if "/cachyos-v3/" not in u}
        mirror = Mirror(self.packages(new_ver, open_utils="621.1.1"), present=present,
                        repos={bump.V3_REPO: self.packages(later)})
        text, problems = self.summary(mirror, "--prune")
        self.assertEqual(problems, [])
        lines = text.splitlines()
        self.assertEqual(lines[0], "| Package | Before | After | Notes |")
        kernel = next(l for l in lines if l.startswith(f"| `{KERNEL}` |"))
        self.assertTrue(kernel.startswith(f"| `{KERNEL}` | {old} | **{new_pv}** | "), kernel)
        self.assertIn(f"x86-64-v3 repository skipped {new_ver}", kernel)
        self.assertIn(f"Removed {old}: no longer on the mirror", kernel)
        nvidia = next(l for l in lines if l.startswith(f"| `{NVIDIA}` |"))
        self.assertIn("Requires `nvidia-drivers` 621.1.1 (`USE=kernel-open`)", nvidia)
        sdboot = next(l for l in lines if l.startswith(f"| `{SDBOOT}` |"))
        self.assertIn("Up to date", sdboot)
        self.assertNotIn("**", sdboot)

    def test_summary_lists_problems(self):
        pv = self.current(KERNEL)
        gone = bump.upstream_urls(KERNEL, pv)[0]
        mirror = Mirror(self.packages(self.upstream_of(KERNEL, pv)), present=self.all_urls(pv) - {gone})
        text, problems = self.summary(mirror)
        self.assertEqual(len(problems), 1)
        self.assertIn("**Problems**", text)
        self.assertIn(f"- {problems[0]}", text)


class ProblemDocs(unittest.TestCase):
    """The two lists of the bump problems that fail the run (the kernel
    README's "When something is wrong" and the tests README's step 5) name
    every kind of problem bump.py reports. Each kind is matched by a phrase
    of its message in bump.py and a phrase in each list; a new problem()
    call without an entry here fails the count, so it gets documented."""

    # phrase in bump.py's message: (tests README label, kernel README phrase)
    KINDS = {
        "no installable version": ("No installable version", "can no longer be downloaded"),
        "and is still not complete": ("Stuck release", "stayed incomplete on the mirror"),
        "CachyOS may have renamed or dropped it": ("Missing package", "has gone from CachyOS's repository"),
        "isn't of the form <systemd version>": ("systemd-boot version", "systemd-boot version isn't of the form"),
        "which sorts below the overlay's": ("Version order", "sorts below the newest one the overlay has"),
        "s DEPENDS; ": ("NVIDIA versions", "exact `nvidia-drivers` versions"),
        "no row for {cp} in the package table": ("Package table", "has no row for one of the packages"),
        "the nvidia-drivers versions table or its kernel line": ("NVIDIA versions table",
                                                                 "no `nvidia-drivers` versions table"),
        "is not a version this script": ("Unexpected version", "isn't a version (digits, dots"),
        "published its NVIDIA modules yet": ("NVIDIA modules missing", "NVIDIA modules stayed unpublished"),
    }

    @staticmethod
    def section(path, start, end):
        text = (ROOT / path).read_text()
        return text[text.index(start):text.index(end, text.index(start))]

    def test_every_problem_kind_is_in_both_lists(self):
        source = (ROOT / "scripts" / "bump.py").read_text()
        # problem() calls, plus update_nvidia_versions' report, which is
        # problem for a new release; its two messages are one kind
        calls = len(re.findall(r"^\s*problem\(f?\"", source, re.M)) + 1
        self.assertIn("report = problem if new else", source)
        self.assertEqual(calls, len(self.KINDS))
        tests = self.section("scripts/tests/README.md", "5. Fails the run if", "Each problem is shown")
        kernel = self.section("sys-kernel/cachyos-eac-kernel-bin/README.md",
                              "**When something is wrong**", "A complete release still gets")
        self.assertEqual(len(re.findall(r"^   - \*\*", tests, re.M)), len(self.KINDS))
        self.assertEqual(len(re.findall(r"^- ", kernel, re.M)), len(self.KINDS))
        for phrase, (label, wording) in self.KINDS.items():
            with self.subTest(problem=label):
                self.assertIn(phrase, source)
                self.assertIn(f"   - **{label}:**", tests)
                self.assertIn(wording, kernel)


if __name__ == "__main__":
    unittest.main()
