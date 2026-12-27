# Tests

- [What runs where](#what-runs-where)
- [Running them locally](#running-them-locally)
- [test_bump.py](#test_bumppy)
- [test_cachyos_eac.sh](#test_cachyos_eacsh)
- [test_install.sh](#test_installsh)
- [test_vm_boot.sh](#test_vm_bootsh)
- [verify_signatures.sh](#verify_signaturessh)
- [Checks in the CachyOS bump workflow](#checks-in-the-cachyos-bump-workflow)
- [xfce4-settings](#xfce4-settings)
  - [test_xfce4_settings_bump.py](#test_xfce4_settings_bumppy)
  - [test_xfce4_settings.sh](#test_xfce4_settingssh)
  - [UI tests](#ui-tests)
- [openrgb-plugin-effects](#openrgb-plugin-effects)
  - [test_openrgb_plugin_effects_bump.py](#test_openrgb_plugin_effects_bumppy)
  - [test_openrgb_plugin_effects.sh](#test_openrgb_plugin_effectssh)
- [gentoo-sources](#gentoo-sources)
  - [test_gentoo_sources_bump.py](#test_gentoo_sources_bumppy)
  - [test_gentoo_sources.sh](#test_gentoo_sourcessh)
- [Workflows](#workflows)
  - [test_workflows.py](#test_workflowspy)
- [pkgcheck exceptions](#pkgcheck-exceptions)
- [Adding tests](#adding-tests)

The tests are grouped like the packages, and each group has its own CI workflow that runs only when that group's files change.

- **CachyOS EAC packages.** The tests cover the two pieces of code that can do damage if they are wrong. `scripts/bump.py` decides which ebuilds exist. The `cachyos-eac` tool decides what goes onto the ESP and whether a file counts as CachyOS-signed.
- **xfce4-settings**, **openrgb-plugin-effects** and **gentoo-sources.** Each has its own bump script, which keeps the overlay's copy of Gentoo's ebuild and its patch current, and a build test that checks the result still matches Gentoo's ebuild and builds.

The ebuilds themselves are checked by pkgcheck. The workflows are checked by `test_workflows.py`, in their own [Workflows CI](../../.github/workflows/workflows-ci.yml).

[Repository CI](../../.github/workflows/repo-ci.yml) runs on every pull request and push to `main`, whatever it changes: every `test_*.py` (the bump scripts' unit tests, `test_workflows.py` and `test_xfce4_settings_ui.py`), shellcheck on every shell script, and pkgcheck on every package with the [exceptions](#pkgcheck-exceptions) below. It reports the two checks the rules for `main` require, so a pull request that only touches repository-wide files, such as the README, whose package table the bump scripts' tests read, still gets them. The bump workflows start it on their pull requests.

## What runs where

**CachyOS EAC packages**

| Check | [CachyOS EAC CI](../../.github/workflows/cachyos-eac-ci.yml) (pushes and pull requests that change them) | [CachyOS EAC bump](../../.github/workflows/cachyos-eac-bump.yml) (daily, before opening a pull request) |
|---|---|---|
| `test_bump.py` | ✅ | ✅ |
| `test_cachyos_eac.sh` | ✅ | |
| `test_install.sh` (install, check, remove, depclean, check for leftovers) | ✅ pull requests and manual runs | ✅ starts CI on its pull request |
| `test_vm_boot.sh` (the EAC entry booted in a VM under Secure Boot; `USE=systemd` build, no init system) | ✅ pull requests and manual runs | ✅ starts CI on its pull request |
| shellcheck (tool, scripts, tests) | ✅ | |
| pkgcheck (dependency checks relaxed for the NVIDIA package, see below) | ✅ | ✅ |
| `verify_signatures.sh` on the downloaded packages | | ✅ |
| Every downloaded file is a zstd package, not an HTML page | | ✅ |
| Regenerated Manifests match the committed ones | | ✅ (verify mode only) |

**xfce4-settings**

| Check | [xfce4-settings CI](../../.github/workflows/xfce4-settings-ci.yml) (pushes and pull requests that change it) | [xfce4-settings bump](../../.github/workflows/xfce4-settings-bump.yml) (daily, before opening a pull request) |
|---|---|---|
| `test_xfce4_settings_bump.py` | ✅ | ✅ |
| `test_xfce4_settings_ui.py` (the UI tests' layout helpers and case list, offline) | ✅ | |
| `test_xfce4_settings.sh drift` (the ebuild is Gentoo's plus the patch) | ✅ pull requests and manual runs | ✅ |
| `test_xfce4_settings.sh` build (emerge picks it, build, installed dialog) | ✅ pull requests and manual runs | ✅ starts CI on its pull request |
| shellcheck (`test_xfce4_settings.sh`, the UI tests' scripts) | ✅ | |
| UI tests, X11 and Wayland, stock against patched (`xfce4-settings-ui/ci.sh`) | ✅ pull requests and manual runs | ✅ starts CI on its pull request |
| pkgcheck (overriding Gentoo's package allowed, see below) | ✅ | ✅ |

**openrgb-plugin-effects**

| Check | [openrgb-plugin-effects CI](../../.github/workflows/openrgb-plugin-effects-ci.yml) (pushes and pull requests that change it) | [openrgb-plugin-effects bump](../../.github/workflows/openrgb-plugin-effects-bump.yml) (daily, before opening a pull request) |
|---|---|---|
| `test_openrgb_plugin_effects_bump.py` | ✅ | ✅ |
| `test_openrgb_plugin_effects.sh drift` (the ebuild and `files/` are Gentoo's plus the patch) | ✅ pull requests and manual runs | ✅ |
| `test_openrgb_plugin_effects.sh` build (emerge picks it, build, installed plugin, fixed source) | ✅ pull requests and manual runs | ✅ starts CI on its pull request |
| shellcheck (`test_openrgb_plugin_effects.sh`) | ✅ | |
| pkgcheck (overriding Gentoo's package allowed, see below) | ✅ | ✅ |

**gentoo-sources**

| Check | [gentoo-sources CI](../../.github/workflows/gentoo-sources-ci.yml) (pushes and pull requests that change it) | [gentoo-sources bump](../../.github/workflows/gentoo-sources-bump.yml) (daily, before opening a pull request) |
|---|---|---|
| `test_gentoo_sources_bump.py` | ✅ | ✅ |
| The patch applies with no fuzz to the tree Portage prepares from Gentoo's new ebuild | | ✅ (new kernel versions) |
| `test_gentoo_sources.sh drift` (the ebuild is Gentoo's plus the patch) | ✅ pull requests and manual runs | ✅ |
| `test_gentoo_sources.sh` install (emerge picks it, install, the fix in the installed tree) | ✅ pull requests and manual runs | ✅ starts CI on its pull request |
| `test_gentoo_sources.sh compile` (the amdgpu driver compiles, no warning in the patched file) | ✅ pull requests and manual runs | ✅ starts CI on its pull request |
| shellcheck (`test_gentoo_sources.sh`) | ✅ | |
| pkgcheck (overriding Gentoo's package allowed, see below) | ✅ | ✅ |

## Running them locally

From the repository root:

```sh
# CachyOS EAC packages
python3 -m unittest discover -s scripts/tests -p test_bump.py -v
scripts/tests/test_cachyos_eac.sh
shellcheck app-admin/cachyos-eac-tools/files/cachyos-eac scripts/ci-manifest.sh scripts/tests/test_cachyos_eac.sh scripts/tests/test_install.sh scripts/tests/test_vm_boot.sh scripts/tests/verify_signatures.sh

# xfce4-settings
python3 -m unittest discover -s scripts/tests -p test_xfce4_settings_bump.py -v
scripts/tests/test_xfce4_settings.sh drift
shellcheck scripts/tests/test_xfce4_settings.sh
shellcheck -S warning scripts/tests/xfce4-settings-ui/*.sh
python3 -m unittest discover -s scripts/tests -p test_xfce4_settings_ui.py -v
scripts/tests/xfce4-settings-ui/ci.sh x11   # Docker; also: wayland

# openrgb-plugin-effects
python3 -m unittest discover -s scripts/tests -p test_openrgb_plugin_effects_bump.py -v
scripts/tests/test_openrgb_plugin_effects.sh drift
shellcheck scripts/tests/test_openrgb_plugin_effects.sh

# gentoo-sources
python3 -m unittest discover -s scripts/tests -p test_gentoo_sources_bump.py -v
scripts/tests/test_gentoo_sources.sh drift
shellcheck scripts/tests/test_gentoo_sources.sh

# Workflows
python3 -m unittest discover -s scripts/tests -p test_workflows.py -v

pkgcheck scan
```

`pkgcheck scan` reports `MasterPackageClobbered` for `xfce-base/xfce4-settings`, `app-misc/openrgb-plugin-effects` and `sys-kernel/gentoo-sources`, which is expected (see [pkgcheck exceptions](#pkgcheck-exceptions)).

- `test_bump.py`, `test_xfce4_settings_bump.py`, `test_openrgb_plugin_effects_bump.py` and `test_gentoo_sources_bump.py` need only Python 3 (and `patch` for the last three) and run offline. The zstd test also uses the `zstd` command and is skipped without it.
- `test_cachyos_eac.sh` needs `openssl`, `sbsigntools` (`sbsign`, `sbverify`, `sbattach`), `curl`, `tar` with zstd support, `python3`, `xxd` and `tpm2-tools` (`tpm2_eventlog`). It downloads CachyOS's signed systemd-boot and the CA package (about 200 KB). Without the signature tools, it skips the signature tests; without `tpm2_eventlog`, the `status` tests. It says so either way.
- `test_install.sh`, `test_xfce4_settings.sh`, `test_openrgb_plugin_effects.sh` and `test_gentoo_sources.sh` need root on a Gentoo system you can throw away; see below. Their `drift` phase is the exception: it only reads files and runs anywhere with Gentoo's repository (`GENTOO`, default `/var/db/repos/gentoo`).
- Nothing else needs root. Nothing touches `/boot`, the ESP, EFI variables or `/etc`.

## test_bump.py

Offline unit tests for `scripts/bump.py`. A fake mirror stands in for `mirror.cachyos.org` and answers from a generated repository database.

| Area | What is checked |
|---|---|
| Version mapping | `7.3.7-2` → `7.3.7_p2`, `262.2_1-1` → `262.2.1_p1`, `263_1-1` → `263.1_p1`, and back for three- and two-part systemd-boot versions; the systemd-boot ebuild's own `MY_PV` gives the same file name; the URLs computed back from an ebuild version for each package, including both NVIDIA variants and the x86-64-v3 repository; numeric version ordering (`7.3.10` after `7.3.7`) |
| Repository database | Versions and dependencies are read from the database; epochs are dropped; zstd databases work on Pythons whose `tarfile` can't read zstd |
| Mirror answers | A file counts as present only for a real download. 404, 410 and the HTML page the mirror sends for missing files count as gone. 403, 5xx and network errors stop the run |
| Install test mirror probe | `test_install.sh`'s `on_mirror`, run with a stand-in `bump.py`: asks for the x86-64-v3 or the generic file; a file on the mirror tests that build, a file gone skips it; a mirror error or a broken `bump.py` stops the test with an error instead of skipping the build |
| Bumping | A new release copies the newest ebuild and updates the NVIDIA driver versions; older ebuilds stay; nothing changes when up to date or with `--dry-run`; a release missing any file (e.g. the x86-64-v3 build) is skipped while the x86-64-v3 repository is behind; a release that repository skipped (it already has a newer kernel) gets kernel and NVIDIA ebuilds with the generic build for `USE=x86-64-v3`, and the next release goes back to the x86-64-v3 repository; when the x86-64-v3 build of the newest release is deleted later, its kernel and NVIDIA ebuilds switch to the generic build in place and their `-x86-64-v3` Manifest entries get the generic hashes (not with `--dry-run`; nothing switches while the x86-64-v3 file is there, or when the generic files of either package are gone, which stays a problem for both: the kernel never switches without its NVIDIA modules); `--prune` checks each ebuild's own `V3_REPO` |
| Kernel before its NVIDIA modules | A kernel release whose NVIDIA module files aren't all on the mirror yet adds the kernel ebuild with `NVIDIA_MODULES=0`, no NVIDIA ebuild, and reports nothing; a complete release gets `NVIDIA_MODULES=1`, also when the ebuild it is copied from has 0; once the modules arrive, the run adds the NVIDIA ebuild and sets the kernel's `NVIDIA_MODULES=1` (not with `--dry-run`); three days after the build, the NVIDIA package reports its release as stuck, once; when the NVIDIA package's version in the database never moved to the new kernel's, the kernel reports it instead after three days, and not before |
| Pruning | Removes versions the mirror no longer has; never removes the newest ebuild, even when the new release is incomplete and the old one is gone; removes nothing on a mirror error |
| Newest ebuild | The ebuild tests (kernel and NVIDIA `pkg_postinst`, kernel `pkg_prerm`, systemd-boot) source the newest ebuild by version, as Portage orders them: as text, `7.3.9_p1` would sort above `7.3.10_p1`, so once a bump leaves two side by side they would test the older one; no test picks an ebuild by name |
| Kernel `pkg_postinst` | Run in bash with Portage's helpers and `cachyos-eac` stubbed: without `USE=nvidia` it syncs the EAC entry; with it, a new version leaves the sync to the NVIDIA package; a reinstall at the same version with its NVIDIA package installed syncs and asks for the NVIDIA package to be reinstalled; without it, it waits for it; before setup it points to the guide, with or without `USE=nvidia`; an entry on a newer installed kernel is kept, one on an older kernel or on a newer one that is gone is synced; with `ROOT` set it calls no `cachyos-eac` command |
| NVIDIA `pkg_postinst` | The same stubs: it syncs the EAC entry when set up, asks to mount the ESP when it isn't mounted, points to the guide before setup, keeps an entry on a newer installed kernel, and leaves the entry alone with `ROOT` set |
| systemd-boot `pkg_postinst` | The same stubs: it updates the signed loader when set up, asks to mount the ESP when it isn't mounted, and with `ROOT` set calls no `cachyos-eac` command and names `cachyos-eac sync-loader` for that system |
| Kernel `NVIDIA_MODULES` | The kernel ebuild sourced in bash with `NVIDIA_MODULES` set: with 0 it has no PDEPEND, and `pkg_pretend` dies with `USE=nvidia`, saying CachyOS hasn't published the modules and naming `USE=-nvidia`, and passes without it; with 1 it passes with `USE=nvidia` and its PDEPEND needs the NVIDIA ebuild of its version; the committed kernel ebuild has 1 |
| Signing key `src_prepare` | With a throwaway CA as the pinned fingerprint: a `.der` that is the `.crt` in DER form passes; the `.der` of another certificate dies (sbctl enrolls the `.der`) |
| Kernel `pkg_prerm` | The same stubs, with a fake `uname`: when the EAC entry boots the kernel being removed, the advice names the newest other installed EAC kernel (`cachyos-eac sync <version>`), also when the ESP isn't mounted; when the removed kernel is the running one, it says why a plain `cachyos-eac sync` would pick it again (`pkg_postrm` keeps its files); without another EAC kernel it asks for one first and names `cachyos-eac remove` for removing the EAC setup altogether (not when another is installed); an entry on another kernel gets no warning |
| NVIDIA `pkg_postrm` | The same stubs: it deletes the NVIDIA modules of a removed kernel, keeps them on a reinstall, and keeps the running kernel's (modules loaded on demand later in that boot, like `nvidia_uvm`, must still be there) with the command to remove them after a reboot; in another ROOT the running kernel doesn't count |
| Tools `pkg_prerm` | Removing `cachyos-eac-tools` while the EAC entry is set up (or its ESP unmounted) warns that its firmware entry and ESP files stay and names `cachyos-eac remove`; an update, another ROOT or no setup says nothing |
| Docs and summary | After a new release, the README's package table and the NVIDIA README's `nvidia-drivers` versions and kernel line show the new versions; nothing changes with `--dry-run` or on a second run; a missing table row or versions table is a problem; `--summary` writes the old and new version of each package with notes (x86-64-v3 fallback, removed versions, required `nvidia-drivers`) and lists the problems |
| Health checks | A package whose newest ebuild's files are gone, a release still incomplete more than `STUCK_DAYS` after its build date (including a dropped NVIDIA variant), and a package missing from the repository database are reported as problems, and the script exits with status 3; a new release replacing a gone one, a recently built incomplete release and a `--dry-run` that would add a release report nothing; a systemd-boot version that doesn't map back (`264-1`, `263.1-1`: not `<systemd version>_<n>-<release>`) is a problem, exit status 3, not a crash; a new NVIDIA ebuild whose module package has no exact `nvidia-utils=`/`nvidia-580xx-utils=` dependency (it keeps the previous pin) or is at another version than the kernel is a problem, while the same on an ebuild that is only checked is just logged; a new upstream version whose ebuild version sorts below the newest ebuild (systemd-boot `262_9-1` → `262.9_p1` below `263.1_p1`) is a problem and adds nothing, since Portage would never install it; each repository database is downloaded once per run, so the NVIDIA pins come from the same snapshot as the kernel; a version string from the database that isn't a version (`7.3.10/../x-1`, an `nvidia-utils=` version with a quote and a command) is a problem and is written into no ebuild or file name |
| Documented problems | The kernel README's "When something is wrong" list and the bump workflow's step 5 in [Checks in the CachyOS bump workflow](#checks-in-the-cachyos-bump-workflow) each name every kind of problem `bump.py` reports, one entry per kind; a new `problem()` call fails the test until both lists and the test's table of kinds name it |

The tests run `main()` against a temporary copy of the overlay's packages, so they also check the real ebuild files.

## test_cachyos_eac.sh

Loads the tool's functions without running a command, then checks them. 144 checks. Every reboot and power command (`systemctl`, `reboot`, `shutdown`, `poweroff`, `halt`, `loginctl`) and the real `efibootmgr` are replaced by functions that refuse and log the call, so no version of the tool can restart or change the machine running the tests; the last check fails if any test reached one.

- **Kernel command line** (`eac_cmdline`): keeps `root=` and the user's options; removes every option that conflicts with EAC (`lockdown`, `lsm`, `security`, `iommu*`, `module.sig_enforce`, `kexec_load_disabled`, `BOOT_IMAGE`, `initrd`); removes only exact option names; appends the EAC options; refuses a command line without `root=`.
- **ESP directory** (`entry_dir`): the default `<machine-id>/linux-cachyos-eac`; accepts subdirectories with or without slashes; rejects `.`, `/`, `..`, and paths containing `..` or `.`.
- **Finding the ESP** (`find_esp`, `esp_source`), with a stand-in `findmnt` that, like the real one, prints only the first entry for a mount point with `-f`: an automounted ESP (`x-systemd.automount`, systemd's GPT automount), where `findmnt` lists an `autofs` entry before the vfat one, is found, and its device is the vfat one's; also a plain mount and a filesystem mounted twice; an `autofs` entry with nothing on it, or no mount at all, is skipped; nothing mounted isn't an error under `set -e`; `is-set-up` gives 0 with the entry on an automounted ESP and 2 with only the `autofs` entry.
- **Loader entry and NVIDIA guard**, against a fake modules directory and ESP: `entry_kv` reads the entry's `version` line, and fails without an entry or version; `has_nvidia` finds `extramodules/nvidia.ko*`; `newest_kv` picks the newest installed EAC kernel. `nvidia_guard` refuses to move from a kernel with NVIDIA modules to one without. It allows NVIDIA → NVIDIA, a kernel without NVIDIA → anything, re-syncing the same kernel, and the first sync.
- **`cachyos-eac sync` end to end**, against the fake ESP with root, the signature check and dracut stubbed: the NVIDIA refusal fails, leaves the entry unchanged and copies nothing; `--force` switches; without a version it picks the newest kernel; unknown options are rejected. dracut runs with `--no-uefi`, and `DRACUT_ARGS` still reach it. Without `root=` in the command line, `sync` fails before dracut runs and leaves the loader entry and the kernel on the ESP unchanged (0.11 wrote the entry with an empty `options` line and exited 0), and `setup` fails before it copies the loader; these run with `set -e`, as the tool does. When copying the new kernel or initramfs to the ESP fails (a full ESP), `sync` fails, the entry still boots the old kernel, the old kernel's files are unchanged and no `*.new` file is left; the same for `sync-loader` and the loader.
- **`cachyos-eac remove`**, with `fake-efibootmgr`: deletes the EAC files on the ESP, `*.new` leftovers included, and the firmware entry; when the firmware's boot variables can't be read (no efivarfs), it fails and deletes nothing.
- **Firmware entry** (`firmware_entry`, `append_boot_order`), with [`fake-efibootmgr`](fake-efibootmgr): finds the entry by its label, or else by its loader path under another name, without case; prefers the labelled entry; ignores other loaders; adds an entry found by its loader to `BootOrder`. When the firmware rejects `BootOrder`, setup doesn't fail, `BootOrder` is unchanged, and the warning says what to do.
- **Real `efibootmgr` output:** `firmware_entry` and `append_boot_order` against output recorded from efibootmgr 18 on the test machine: the entry by label, by loader path under another name, inactive (no `*`), and `BootOrder` read past `BootCurrent` and `Timeout`. With efibootmgr 17's label-only output, the label still works and an entry under another name can't be found. The stand-in's entries have the same shape.
- **`status`, the CA in `db`** (`check_db`): found, missing, no `db` variable at all (keys cleared: says so), and an unreadable CA.
- **`status` end to end**, against a fake `/sys` and `/proc` (the tool's `SYSROOT`) with the ESP side stubbed. The PCR 7 check runs the real `tpm2_eventlog` on a binary TCG2 event log built by the test.

  | Case | Expected |
  |---|---|
  | A passing EAC boot | every check `[ OK ]` (also `Firmware boot entry`), `All checks passed`, exit 0 |
  | No firmware boot entry | fails, saying to run `cachyos-eac setup` again |
  | PCR 7: the CA as `EV_EFI_VARIABLE_AUTHORITY` | passes |
  | PCR 7: another CA; the CA only as `db`'s contents (`EV_EFI_VARIABLE_DRIVER_CONFIG`); an empty log | fails |
  | IOMMU: an identity-mapped AMD GPU | warning, exit 0 |
  | IOMMU: an identity-mapped AMD device that isn't a GPU; other identity-mapped groups | fails, listing the groups |
  | IOMMU: no groups | `IOMMU disabled` |
  | Command line: an option given twice | judged by its last value, like the kernel |
  | Command line: a missing EAC option; a longer option name | fails |
  | Lockdown `none`, no BPF LSM, an LSM named like `bpf`, unenforced module signatures, kexec enabled, no BTF | each fails, and the failures are counted |
  | Secure Boot off, Setup Mode on, no `SecureBoot` variable, no SHA-256 PCR bank, TPM 1.2 | each fails |
  | Not running the EAC kernel | says how to boot it, skips the kernel checks |
- **`cachyos-eac boot` and `USE=-systemd`:** the default reboot command is `systemctl reboot`; `boot` sets `BootNext`, then runs the reboot command. Without the firmware entry, `boot` says to run `cachyos-eac setup` again. The ebuild's `USE=-systemd` edit, applied to the tool, gives `REBOOT=(reboot)` and changes no other line.
- **Signature check** (`signed_by_ca`), the check `setup` and `sync` run before copying anything to the ESP:

| File | CA | Expected |
|---|---|---|
| CachyOS's signed systemd-boot | CachyOS EAC CA | accepted |
| Same file with the signature removed | CachyOS EAC CA | rejected |
| Signed by a test CA | CachyOS EAC CA | rejected |
| CachyOS's file with a second signature added | CachyOS EAC CA | rejected |
| Signed by another CA's leaf, with its intermediate embedded (the case `sbverify --cert` alone gets wrong) | CachyOS EAC CA | rejected |
| Signed by the test CA | test CA | accepted |
| CachyOS's file | test CA | rejected |
| Signed by the test CA, one byte changed | test CA | rejected |
| Leaf under an intermediate | that chain's root | accepted |

The test certificates are generated for each run and deleted afterwards.

## test_install.sh

Installs the packages on a real Gentoo system, checks them, removes them and checks that nothing is left. The CI job **Install and remove** runs it in Gentoo's official `gentoo/stage3` container image, one step per phase, on pull requests and manual runs. It takes about ten minutes, although the dependencies come prebuilt from Gentoo's binary package server.

For each kernel build (x86-64-v3, then generic) whose files are still on CachyOS's mirror. Only the mirror's answer that a file is gone skips a build; when it can't be checked (a timeout, a 5xx, any other error), setup stops with an error instead of passing without testing that build. For a release CachyOS's x86-64-v3 repository skipped, the ebuild's `V3_REPO` points `USE=x86-64-v3` at the generic file, and that is what the x86-64-v3 case installs:

| Step | What happens |
|---|---|
| Set up | Gentoo repository (`emerge-webrsync`), the overlay, `~amd64` for it, prebuilt dependencies. Updates any installed package that installing the four would upgrade or downgrade, such as the stage3's glibc once Gentoo masks it, because removing them wouldn't undo that. Then records every path on the system, the world file, `/etc/fstab`, `/boot` and `/efi` |
| Install | `emerge` the signing key, systemd-boot, `cachyos-eac-tools` and the kernel, as the guide does |
| Check the installed packages | All four are installed. The tool runs, and reports "not set up" without an ESP. `/etc/cachyos-eac.conf` has only comments. The CA has the pinned fingerprint, and its DER and sbctl copies are the same certificate. systemd-boot and every kernel file are byte-identical to CachyOS's package. Both carry only the CachyOS EAC CA signature (the tool's own check). depmod ran, and kmod reads the zstd-compressed modules. The kernel's install step pointed to the guide. `/etc/fstab`, `/boot` and `/efi` are unchanged |
| Remove | `emerge --unmerge` the four packages |
| Depclean | `emerge --depclean`, which removes the dependencies they pulled in |
| Check for leftovers | None of the packages is installed, `/lib/modules/<version>` is gone, no path was added or removed compared with the start, and the world file, `/etc/fstab`, `/boot` and `/efi` are as before |

Two differences come from Gentoo's own packages and are allowed by name in the script: the `/etc/passwd-`-style backups written when a dependency adds the `tss` user, and the empty `/usr/src`, which stage3 has and a dependency's removal deletes.

**The `cachyos-eac` commands** run last, against a real FAT ESP. The job's container is privileged, so it can mount a disk image through a loop device. A stand-in for `efibootmgr` ([`fake-efibootmgr`](fake-efibootmgr)) keeps the firmware boot entries in a file, because a container has no EFI variables. A stand-in for `systemctl` records the reboot.

| Step | What is checked |
|---|---|
| Prepare a FAT ESP at /efi | A 256 MiB GPT disk image with one FAT32 EFI system partition, mounted at `/efi`, with a GRUB file and a normal firmware boot entry already there |
| Install | The four packages, as above |
| `cachyos-eac setup`, `status` | Before setup, `is-set-up` says 1; after it, 0. The loader entry boots the installed kernel, points to the kernel and initramfs in `<machine-id>/linux-cachyos-eac`, keeps `root=`, drops `BOOT_IMAGE` and `initrd`, and has the EAC options. The kernel and systemd-boot on the ESP are identical to the installed ones. The initramfs isn't an EFI program (a unified kernel image) and has the modules of the entry's kernel (`lsinitrd`). There is one firmware entry, for `\EFI\cachyos-eac\systemd-bootx64.efi` on the ESP partition, last in `BootOrder`, and the normal entry is kept. Running setup again adds no second entry. `status` passes the ESP checks (CachyOS signature only, the entry's kernel) and stops at "Not running the EAC kernel", with exit 1 because there is no Secure Boot |
| `cachyos-eac boot`, `sync`, `sync-loader` | `boot` sets `BootNext` and reboots. With `USE=-systemd`, the reinstalled tool's `boot` sets `BootNext` and reboots with `reboot` (a stand-in too), not `systemctl`; the default `USE` is then restored. `sync-loader` and `sync` replace changed copies on the ESP. With `uefi="yes"` in a dracut drop-in, `sync` still writes a plain initramfs. `sync` refuses a kernel that isn't installed and leaves the entry alone. `sync-loader` refuses an unsigned systemd-boot and leaves the ESP alone |
| Ebuild reinstall, unmounted ESP, kernel removal | Reinstalling the kernel re-syncs the entry without the removal warning and keeps its files. Reinstalling systemd-boot updates its ESP copy. With the ESP unmounted, `is-set-up` says 2, and both reinstalls warn instead of failing, writing nothing. Removing the kernel the entry boots warns first and deletes its files, and `status` then reports that the entry's kernel is no longer installed. Installing the kernel again repairs the entry |
| `cachyos-eac remove` | The ESP's file list and the firmware entries are back to what they were before setup, and `is-set-up` says 1 |
| Remove, Depclean, Check for leftovers | As above |

This part found two bugs, fixed in `cachyos-eac` 0.10: `setup` exited with an error after finishing its work, and `remove` left an empty `loader/entries/`.

A separate step, before the ESP steps, checks `USE=nvidia` without installing drivers. For both the 580xx and the open modules, `emerge --pretend` must pull in the exact `nvidia-drivers` version and the NVIDIA modules package, with the kernel merged first. If Gentoo doesn't have that driver version, it must refuse instead, naming the version.

The test found that Gentoo never deletes files under `/lib/modules` on removal, so the kernel was left on disk after depclean. The kernel and NVIDIA packages now delete their own files (see the [guide's package details](../../sys-kernel/cachyos-eac-kernel-bin/README.md#package-details)).

To run it by hand, use a container you delete afterwards:

```sh
docker run --rm -v "$PWD:/overlay:ro" docker.io/gentoo/stage3:latest \
  bash -c 'emerge-webrsync --quiet && OVERLAY=/overlay bash /overlay/scripts/tests/test_install.sh all'
```

## test_vm_boot.sh

Boots the EAC entry in a virtual machine the way firmware does on real hardware, and checks it with `cachyos-eac status` inside the machine. Nothing else in the tests boots it. It covers the boot chain: the firmware's Secure Boot check, CachyOS's signed systemd-boot and kernel, the dracut initramfs and the EAC kernel options. It also covers `cachyos-eac` itself, running against real firmware boot variables, a real TPM event log and a real IOMMU.

**A systemd build, without an init system.** The packages are installed with their default USE flags, so `cachyos-eac` is the `USE=systemd` build: `boot` restarts with `systemctl reboot`. The machine doesn't run systemd or OpenRC. Its PID 1 is the test script below, and a stand-in for `systemctl` (and `reboot`) restarts the machine through sysrq. So nothing that needs a running init system is tested here, including EAC's host service and its systemd socket. Systems without systemd (`USE=-systemd`, OpenRC; see [#23](https://github.com/irregularthanis/gentoo-overlay/issues/23)) get their own test later.

**The disks** are built in Gentoo's stage3 image (privileged, for the loop device):

1. The packages are installed as in [test_install.sh](#test_installsh), with the x86-64-v3 kernel build if CachyOS's mirror has it, else the generic one.
2. `cachyos-eac setup` writes the EAC entry to a 512 MiB GPT disk image with one FAT32 partition (the ESP). It uses a generic initramfs (`--no-hostonly`, for the machine's drivers), and the kernel command line is `/etc/cachyos-eac.conf`'s `CMDLINE`: the root filesystem, the serial console with every kernel message (`ignore_loglevel`), `panic=-1` and the test script as `init=`. The install test's stand-in `efibootmgr` takes the firmware entry, so this image has no firmware entry. The firmware starts systemd-boot from the removable-media path, a copy at `EFI/BOOT/BOOTX64.EFI`.
3. Changed copies of that ESP make the cases that must fail (see the table).
4. The container becomes the ext4 root filesystem image, without the Gentoo repository, the caches, and the install test's stand-ins for `efibootmgr`, `systemctl` and `reboot`. The real `efibootmgr` is used in the machine.

**PID 1** (`/usr/local/sbin/eac-vm-check`, written by the script) mounts what `status` reads (`/proc`, `/sys`, securityfs, efivarfs), loads the TPM and FAT drivers by hand (there is no udev), mounts the ESP read-only at `/efi` and prints the kernel version and command line. Then it runs `cachyos-eac status` between `EAC-VM status begin` and `EAC-VM status end rc=N` lines on the serial console, and powers off. Two marker files on the ESP add steps:

- `eac-vm-setup`: before the status check, `setup` with the real `efibootmgr`, then deleting `EFI/BOOT/BOOTX64.EFI` (so the next boot can only come from the firmware entries), then `boot`.
- `eac-vm-remove`: after the status check, `remove`, then the firmware entries and the files left on the ESP.

**The machine** is QEMU with KVM on the runner (q35, 2 CPUs, 3 GiB, no network):

- OVMF's Secure Boot build, with test PK and KEK keys and only the CachyOS EAC CA in `db`, made with `virt-fw-vars` (no Microsoft keys);
- swtpm as a TPM 2.0, so the firmware writes a real PCR 7 event log;
- QEMU's Intel IOMMU (`intel-iommu`);
- the ESP and the root filesystem as virtio disks, with the root filesystem never written (`snapshot=on`);
- the serial console written to `run-*/serial.log`, which the checks read.

Each boot has a time limit. A machine the firmware refuses waits in its boot menu until the limit (QEMU exits with 124); a machine that boots powers itself off.

| Boot | ESP and firmware | Limit | Expected |
|---|---|---|---|
| The EAC entry | As `setup` wrote it | 10 min | The firmware starts systemd-boot, which starts the EAC kernel; the machine reaches its root filesystem, and `status` passes every check (Secure Boot, the CA in `db`, the signatures, the command line, lockdown, module signatures, kexec, BTF, IOMMU translating, PCR 7) and exits 0 |
| `db` without the CachyOS EAC CA | `db` holds a throwaway CA instead | 1 min | The firmware refuses systemd-boot (`Access Denied`); no kernel starts |
| The kernel signed only by another key | CachyOS's signature removed (`sbattach --remove`), signed by a test key (`sbsign`) | 1 min | systemd-boot starts; the firmware refuses the kernel (`Access denied`) |
| The kernel with a second signature next to CachyOS's | Signed again by the test key | 10 min | The firmware starts it; `status` fails it (`2 signatures, EAC needs the CachyOS signature only`) and exits 1 |
| An EFI program as the initramfs, like the unified kernel image of [#1](https://github.com/irregularthanis/gentoo-overlay/issues/1) | The kernel copied over the initramfs | 5 min | The kernel starts, can't unpack the initramfs and panics without a root filesystem |
| `setup`, `boot` and `remove` with the firmware's boot variables (two boots) | Both markers; the ESP and OVMF's variables are kept from the first boot to the second | 10 min each | First boot: `setup` creates the firmware entry `Easy Anti-Cheat (CachyOS kernel)` and puts it last in `BootOrder`, and `boot` sets `BootNext` to it and restarts through `systemctl reboot`. Second boot: `BootCurrent` is the new entry and `BootNext` is used up. The entry is still in `BootOrder` (OVMF reorders it at boot, so "last" is checked after `setup`). `status` passes, and `remove` deletes the firmware entry and the EAC files from the ESP |

The boots that must be clean (the EAC entry, the double-signed kernel and both firmware-variable boots) are also checked for kernel faults on the serial console: a `WARN()` (`[ cut here ]`, `WARNING: CPU:`), `Call Trace:`, `BUG:`, `Oops:` or `Kernel panic`. One of them fails the run.

The serial console logs are kept as the run's `vm-boot-serial` artifact.

**Failures and warnings in a passing run.** The job's log shows some failures on purpose, and some warnings that don't concern the boot. None of them fails the run:

| In the log | From | Why |
|---|---|---|
| `Kernel panic - not syncing: VFS: Unable to mount root fs`, after `Initramfs unpacking failed: invalid magic` | An EFI program as the initramfs | The expected result: the check `it panics` passes on it |
| `Error loading EFI binary …\vmlinuz: Access denied` and `BdsDxe: failed to start … Access Denied` | The kernel signed only by another key | The firmware refusing the kernel, which the check expects |
| `BdsDxe: failed to load … Access Denied` | `db` without the CachyOS EAC CA | The firmware refusing systemd-boot, which the check expects |
| `[FAIL]` lines and `1 check(s) failed` from `cachyos-eac status` | The kernel with a second signature | `status` reporting the second signature, which the check expects |
| `QEMU exited with 124` | The two refused boots | The firmware waits in its boot menu until the time limit |
| `Speculative Return Stack Overflow: WARNING: See …` | Every boot | A notice about a mitigation setting of the runner's AMD CPU, not a kernel fault |
| `panic=-1`, `drm panic` | Every boot | The command line option the test sets, and the name of a kernel feature |
| `perl: warning: Setting locale failed`, `DeprecationWarning: Implicit None …`, git's `hint:` lines | Building the image, installing `virt-firmware` | Setup tools; the container has no locales configured |

The other jobs' logs have their own: `cachyos-eac status` in [test_install.sh](#test_installsh) prints `[FAIL]` lines for Secure Boot, the TPM and `db`, because a container has none of them.


Not covered: Epic's own check of the boot (it needs Epic's servers and a running game), EAC's host service (see above), and real hardware's firmware, which can differ from OVMF (Microsoft keys in `db`, its own `BootOrder` handling).

To run it locally (Docker, QEMU with KVM, OVMF, swtpm, openssl and `virt-fw-vars` from `pipx install virt-firmware`; the images need about 3 GB):

```sh
mkdir -p /tmp/vm
docker run --rm --privileged -v "$PWD:/overlay:ro" -v /tmp/vm:/out docker.io/gentoo/stage3:latest \
  bash -c 'emerge-webrsync --quiet && OVERLAY=/overlay bash /overlay/scripts/tests/test_vm_boot.sh image /out'
scripts/tests/test_vm_boot.sh boot /tmp/vm
```

## verify_signatures.sh

```sh
scripts/tests/verify_signatures.sh DISTDIR
```

Checks every EAC kernel and systemd-boot package file in `DISTDIR` with the tool's own `signed_by_ca`. The CA is taken from CachyOS's signing-key package and must match the SHA-256 fingerprint pinned in the signing-key ebuild, and the package's `.der`, which `sbctl` enrolls, must be the same certificate. The bump workflow runs it on the files it just downloaded. If CachyOS ever signs a release with another key, the workflow fails instead of opening a pull request.

## Checks in the CachyOS bump workflow

Before it opens a pull request, the bump workflow:

1. Adds ebuilds only for releases whose files are all on the mirror.
2. Generates the Manifests in a Gentoo container and refuses any downloaded file that isn't zstd data. The mirror answers 200 with an HTML page for files it doesn't have.
3. Runs `verify_signatures.sh`, `test_bump.py` and pkgcheck on the result.
4. After opening or updating the pull request, starts CI on it. GitHub doesn't start CI by itself for pull requests opened by a workflow, and the branch rules for main need CI's checks before merging.
5. Fails the run if `bump.py` found a problem (exit status 3), after the pull request steps, so a complete release still gets its pull request:
   - **No installable version:** a package's newest ebuild has files the mirror no longer serves. Portage picks the newest version, so the package can't be installed.
   - **Stuck release:** a release still incomplete on the mirror more than `STUCK_DAYS` (3) days after CachyOS built it, from the build date in the repository database. Its files are probably never coming, for example because a repository skipped the release or CachyOS dropped or renamed an NVIDIA variant.
   - **Missing package:** a package isn't in CachyOS's repository database any more.
   - **systemd-boot version:** CachyOS's systemd-boot version isn't of the form `<systemd version>_<n>-<release>`, which the ebuild's version is mapped from.
   - **Version order:** a new upstream version maps to an ebuild version that sorts below the newest one the overlay has, so Portage would never install it (systemd-boot's `263_2-1` maps to `263.2_p1`, which sorts above `263.1_1-1`'s `263.1.1_p1`). Nothing is added; map it by hand.
   - **NVIDIA versions:** a new NVIDIA ebuild can't take `NV_OPEN_VER` or `NV_580_VER` from its module package: the package has no exact `nvidia-utils=` (`nvidia-580xx-utils=`) dependency on a dotted version, or it is at another version than the kernel. The ebuild would otherwise keep the previous release's exact `nvidia-drivers` pin.
   - **Package table:** the [package table](../../README.md#packages) has no row for a package, so its version wasn't updated.
   - **NVIDIA versions table:** the NVIDIA package's README has no `nvidia-drivers` versions table or kernel line to update.
   - **Unexpected version:** a package's version in the repository database isn't digits, dots and underscores followed by `-<release>`. It would go into an ebuild's file name, so the package is skipped. (An `nvidia-utils=` version that isn't dotted digits counts as **NVIDIA versions**.)
   - **NVIDIA modules missing:** the newest kernel was added with `NVIDIA_MODULES=0` and its NVIDIA modules are still not published `STUCK_DAYS` days after CachyOS built it, while the NVIDIA package's version in the database is not that kernel's (when it is, its own files are reported as a **Stuck release**).

   Each problem is shown as an error annotation on the run, and GitHub emails failed scheduled runs. Until 2026-12-10 these only showed in the log, and the overlay was left with no installable kernel for days while every run passed.

Started by hand with **verify**, it also re-downloads the files of every ebuild and fails if a Manifest no longer matches. This catches files CachyOS replaced or removed. On 2026-12-04, the first verify run found the generic 7.3.7-2 packages already gone from the mirror.

## xfce4-settings

### test_xfce4_settings_bump.py

Offline unit tests for `scripts/xfce4_settings_bump.py`. Each test copies the overlay's real `xfce4-settings` package and README into a temporary overlay, builds a fake Gentoo repository from the real ebuild, and serves made-up release tarballs instead of downloading. The patch in the temporary overlay is a small stand-in, so releases where it applies, applies with an offset, doesn't apply or is already in can be made up.

| Area | What is checked |
|---|---|
| Versions | Gentoo version order (`_alpha` to `_p`, revisions, `4.20.10` after `4.20.9`); Gentoo's revision N is the overlay's 100 + N, and back; a revision below 100 is refused |
| The committed package | The script turns Gentoo's ebuild into exactly the committed ebuild; the patch is named for the version, says so in its header and touches the dialog's two files; the README's package table and the package README's "Current version" line and "Changes" list carry the committed version; the release URL is computed from `SRC_URI` |
| Following Gentoo | Up to date: nothing changes and nothing is downloaded. A newer `~amd64`-only ebuild is ignored. Gentoo changing its ebuild in place: the overlay's ebuild is rewritten, the docs keep their version. A new revision: new ebuild, same patch, nothing downloaded, docs updated, the old metadata cache entry removed |
| New versions | The patch applying with an offset is written again so it applies with no offset, under the new version's name, with its header updated. A patch that doesn't apply: status 3, the new ebuild with the old patch, and the patch's output in the summary. A release that already has the change: status 3, the package, its cache entries and its table row removed |
| Problems | No stable ebuild, a stable ebuild older than the overlay's base, Gentoo setting `PATCHES` itself, and a missing docs line each give status 3; the first three change nothing. `--dry-run` changes nothing |

The tests found that `patch --batch` applies a patch backwards when it looks already applied, which would have turned "Xfce has the change" into a patch removing it. The script uses `--force`, like Gentoo's `eapply`.

### test_xfce4_settings.sh

Builds [`xfce-base/xfce4-settings`](../../xfce-base/xfce4-settings/README.md) and checks the result. The version under test is the overlay's only `xfce4-settings` ebuild; Gentoo's matching ebuild is the one with the revision lowered by 100. The **Build** job of the xfce4-settings CI runs it in Gentoo's `gentoo/stage3` container, one step per phase, on pull requests and manual runs. The bump workflow runs the drift phase before opening its pull request.

| Step | What is checked |
|---|---|
| Set up Portage | The overlay, `~amd64` for it, the desktop profile (its USE flags match more of Gentoo's prebuilt GTK packages), prebuilt dependencies, the USE flags of the machine the patch was tested on (`X`, no `wayland`), and `dev-util/glib-utils`. Gentoo's ebuild doesn't list `glib-utils`, but the build needs its `glib-mkenums`; desktop systems have it installed already, a bare stage3 doesn't |
| The ebuild is Gentoo's plus the patch (`drift`) | Gentoo's ebuild without its `KEYWORDS` line is the overlay's ebuild without its `KEYWORDS` line and its `# Overlay:` comment and `PATCHES` block. Fails with the difference when Gentoo changes its ebuild, and with a message when Gentoo drops that version |
| emerge picks the overlay's version (`resolve`) | `emerge --pretend` resolves `xfce-base/xfce4-settings` to the overlay's version, `::irregularthanis`, over Gentoo's |
| Build (`build`) | `emerge` builds it, and the build log shows the patch being applied |
| Check the installed dialog (`check-installed`) | The installed package comes from the overlay. The dialog's layout, extracted from `/usr/bin/xfce4-display-settings` with `gresource`, has the **Mirror _of:** label and its combo box, the label's shortcut opens the combo box, both share a row below **Reflection** with **Apply** below them, no two widgets share a cell of the grid, and the **Mirror displays** checkbox is gone. `/usr/bin/xfsettingsd` has the code that mirrors a new output onto an existing mirror (its debug message) |

It doesn't open the dialog or test mirroring: the [UI tests](#ui-tests) do.

To run it by hand, use a container you delete afterwards:

```sh
docker run --rm -v "$PWD:/overlay:ro" docker.io/gentoo/stage3:latest \
  bash -c 'emerge-webrsync --quiet && OVERLAY=/overlay bash /overlay/scripts/tests/test_xfce4_settings.sh all'
```

### UI tests

[`xfce4-settings-ui/`](xfce4-settings-ui/README.md) opens the display settings dialog on virtual displays (Xorg's dummy driver, labwc's headless backend) and drives it through the accessibility bus: mirroring with **Mirror of**, stopping, dragging mirrored groups, restoring, restarting `xfsettingsd`, new displays and the quick-setup popup. Every case runs against the release tarball (`stock`) and the tarball plus the overlay's patch (`patched`). The **UI tests (X11)** and **UI tests (Wayland)** jobs of the xfce4-settings CI run `ci.sh` on pull requests and manual runs, upload logs and screenshots, and fail when a check fails on `patched`. Wayland covers the same cases as X11 except drags and new displays, which labwc's headless backend can't drive.

## openrgb-plugin-effects

### test_openrgb_plugin_effects_bump.py

Offline unit tests for `scripts/openrgb_plugin_effects_bump.py`, built like `test_xfce4_settings_bump.py`: a temporary overlay with the real package and README, a fake Gentoo repository made from the real ebuild, and made-up release tarballs. The overlay's patch and Gentoo's two patches are small stand-ins.

| Area | What is checked |
|---|---|
| Versions | Version order and the revision + 100 mapping, as for xfce4-settings |
| The committed package | The script turns Gentoo's ebuild into exactly the committed ebuild, with `PATCHES+=` after Gentoo's `PATCHES` and before `src_prepare`; the patches Gentoo's ebuild names are in `files/`; the patch is named for the version, says so in its header and touches only `Effects/Sequence/Sequence.cpp`; the docs carry the committed version; the release URL is the first `SRC_URI` entry |
| Placing the patch | Without a Gentoo `PATCHES` list, `PATCHES+=` goes before `src_prepare`; a second Gentoo `PATCHES=` list is refused |
| Following Gentoo | Up to date: nothing changes and nothing is downloaded. A newer `~amd64`-only ebuild is ignored. Gentoo changing its ebuild in place updates the overlay's ebuild and keeps the docs. Gentoo changing, removing or adding files in `files/` updates the overlay's copies and keeps the overlay's patch. A new revision: new ebuild, same patch, nothing downloaded, docs updated, the old metadata cache entry removed and other packages' entries kept |
| New versions | Gentoo's patches are applied first, then this patch; one applying with an offset is written again so it applies with none, under the new name and header. A patch that doesn't apply: status 3 and the patch's output in the summary. A Gentoo patch that doesn't apply: status 3, reported as Gentoo's, still a new ebuild for the draft. A release that already has the fix: status 3, the package, its cache entries and its table row removed |
| Problems | No stable ebuild and a stable ebuild older than the overlay's base give status 3 and change nothing; a missing docs line gives status 3; `--dry-run` changes nothing |

### test_openrgb_plugin_effects.sh

Builds [`app-misc/openrgb-plugin-effects`](../../app-misc/openrgb-plugin-effects/README.md) in Gentoo's `gentoo/stage3` container, like `test_xfce4_settings.sh`. The **Build** job of the openrgb-plugin-effects CI runs it on pull requests and manual runs; the bump workflow runs the drift phase before opening its pull request.

| Step | What is checked |
|---|---|
| Set up Portage | The overlay, `~amd64` for it, the desktop profile (its USE flags match more of Gentoo's prebuilt Qt packages), prebuilt dependencies, and `FEATURES=keepwork` so the built sources stay for the last step |
| The ebuild is Gentoo's plus the patch (`drift`) | Gentoo's ebuild without its `KEYWORDS` line is the overlay's ebuild without its `KEYWORDS` line and its `# Overlay:` comment and `PATCHES+=` block; every file in Gentoo's `files/` is in the overlay's unchanged, and the overlay's `files/` has nothing else but the patch |
| emerge picks the overlay's version (`resolve`) | `emerge --pretend` resolves the package to the overlay's version, `::irregularthanis` |
| Build (`build`) | `emerge` builds it (OpenRGB itself too, if the binary package server doesn't have it), and the build log shows the patch being applied |
| Check the installed plugin (`check-installed`) | The installed package comes from the overlay and owns `libOpenRGBEffectsPlugin.so`, a shared library. The `Sequence.cpp` it was built from splits the position with a `double` whole part, takes the color index from it, and has no `float` whole part left |

It doesn't run OpenRGB or the effect; that needs RGB hardware. See the [package README](../../app-misc/openrgb-plugin-effects/README.md#tests) for how the fix was checked.

To run it by hand, use a container you delete afterwards:

```sh
docker run --rm -v "$PWD:/overlay:ro" docker.io/gentoo/stage3:latest \
  bash -c 'emerge-webrsync --quiet && OVERLAY=/overlay bash /overlay/scripts/tests/test_openrgb_plugin_effects.sh all'
```

## gentoo-sources

### test_gentoo_sources_bump.py

Offline unit tests for `scripts/gentoo_sources_bump.py`, built like `test_openrgb_plugin_effects_bump.py` but for an overlay that can carry several versions: a temporary overlay with the real package and README and a fake Gentoo repository made from the real ebuild. Instead of Portage preparing a kernel tree, a stand-in returns a made-up tree that holds only `amdgpu_dm_ism.c`. The overlay's patch is a small stand-in.

| Area | What is checked |
|---|---|
| Versions | Version order and the revision + 100 mapping |
| Preparing the tree | `prepare_tree` gives `PORTAGE_TMPDIR` mode 0755, so the unpack phase, run as the portage user with `FEATURES=userpriv`, can reach it (a 0700 directory broke 7.3.9), and finds the unpacked tree at `portage/<category>/<PF>/work` |
| The committed package | The script turns Gentoo's ebuild into exactly the committed ebuild, with `PATCHES+=` after `inherit` and before `src_prepare`, which calls `kernel-2_src_prepare`; the patch is named for the version, says so in its header, touches only `amdgpu_dm_ism.c` and names the upstream commit, issue and review; it is the upstream change (the `HYSTERESIS_BUSY` case, 17 added lines, nothing removed, without the pre-review guard); the docs carry the committed versions, the "Gentoo versions with the fix" line and the upstream references; one patch per version |
| Placing the patch | After a Gentoo `PATCHES` list if there is one; a second Gentoo `PATCHES=` list is refused; any `KEYWORDS` becomes `~amd64` |
| Following Gentoo | Up to date: nothing changes and nothing is prepared, also with several versions. A newer `~amd64` ebuild is followed (Gentoo's 7.x kernels are `~amd64` only) and the older version is kept while Gentoo has it; one without amd64 is ignored; older kernels are never added. Gentoo changing its ebuild in place updates the overlay's ebuild and keeps the docs. A new revision: new ebuild, same patch, nothing prepared, docs updated, the old metadata cache entry removed and other packages' entries kept |
| Kept versions | A version Gentoo removed is retired with its patch and cache entry, and the Changes list says so; Gentoo replacing 7.3.8 with 7.3.10 retires one and ports to the other; with 7.4 carried, a new 7.3 point release is still added; a series Gentoo drops is retired; a revision of an older kept version replaces it without preparing anything |
| New versions | Gentoo's own ebuild is prepared; a patch applying with an offset is written again so it applies with none, under the new name and header; a new kernel series is followed the same way. A patch that doesn't apply, or a kernel without the file: status 3 and the patch's output in the summary. Portage failing to prepare: status 3, nothing changed, its output in the summary. A kernel that already has the fix: not added, the kept version stays, the version is recorded, and a later version of that series isn't prepared again; a fix recorded for one series doesn't stop a new series from being added. Gentoo removing the last version the overlay carries: status 3, the package, its cache entries and its table row removed |
| Problems | No amd64 ebuild, and Gentoo having only older versions of a carried series, give status 3 and change nothing; a missing docs line gives status 3; `--dry-run` changes nothing |

### test_gentoo_sources.sh

Installs [`sys-kernel/gentoo-sources`](../../sys-kernel/gentoo-sources/README.md) in Gentoo's `gentoo/stage3` container and compiles the amdgpu driver from it. The drift phase checks every version the overlay carries; the other phases install and check the newest, which emerge picks. The **Install and compile** job of the gentoo-sources CI runs it on pull requests and manual runs; the bump workflow runs the drift phase before opening its pull request.

| Step | What is checked |
|---|---|
| Set up Portage | The overlay, `~amd64` for it, prebuilt packages, and `bc`, `flex`, `bison` and `elfutils` for the kernel build |
| The ebuilds are Gentoo's plus the patch (`drift`) | For each overlay version, Gentoo's ebuild of that version without its `KEYWORDS` line is the overlay's ebuild without its `KEYWORDS` line and its `# Overlay:` comment and `PATCHES+=` block; the overlay's `files/` has Gentoo's files (none today) and one patch per version |
| emerge picks the overlay's version (`resolve`) | `emerge --pretend` resolves the package to the overlay's version, `::irregularthanis` |
| Install (`install`) | `emerge` installs it, and the log shows the patch being applied |
| Check the installed tree (`check-installed`) | The installed package comes from the overlay; the tree is `/usr/src/linux-<version>-gentoo-r100` and its `EXTRAVERSION` carries the revision; the package owns `amdgpu_dm_ism.c`, which has the `HYSTERESIS_BUSY` case that disallows idle when a cursor update starts in `HYSTERESIS_WAITING` |
| Compile (`compile`) | `defconfig` plus `DRM_AMDGPU=m` and `DRM_AMD_DC=y`, built out of tree in `BUILD_DIR`; the amdgpu driver's directory compiles, `amdgpu_dm_ism.o` is built, and the compiler printed no warning or error for `amdgpu_dm_ism.c` |

It doesn't boot the kernel or run the driver; that needs the GPU. See the [package README](../../sys-kernel/gentoo-sources/README.md#tests) for how the fix was checked.

To run it by hand, use a container you delete afterwards (it downloads about 165 MB and compiles amdgpu):

```sh
docker run --rm -v "$PWD:/overlay:ro" docker.io/gentoo/stage3:latest \
  bash -c 'emerge-webrsync --quiet && OVERLAY=/overlay bash /overlay/scripts/tests/test_gentoo_sources.sh all'
```

## Workflows

### test_workflows.py

Offline checks of the workflow files, run by the [Workflows CI](../../.github/workflows/workflows-ci.yml) when any workflow changes, and by Repository CI on every pull request.

| Area | What is checked |
|---|---|
| Exit status through a pipe | GitHub runs a step without its own `shell:` as `bash -e`, with no pipefail. A step that pipes a script into `tee` and records `rc=$?` must set `set -o pipefail`, or it records `tee`'s status instead of the script's. A step is exempt when its workflow, or its own job, sets `shell: bash` (which adds pipefail); one job's default doesn't exempt the workflow's other jobs |
| Bump workflows | Every `*-bump.yml` has one script step that records its status, and it sets pipefail, so exit status 3 opens a draft pull request and fails the run; its pull request step sets `draft` to `always-true` on problems, and its unit test and pkgcheck steps are allowed to fail then, so the draft is still opened |
| Drafts on update | Every bump workflow's `draft` is `always-true` on problems and `false` otherwise: create-pull-request v8 applies plain `true` only when it creates the pull request, so an open bump pull request a later run finds problems in would stay ready for review |
| CI runs | Each package group's CI, Repository CI and Workflows CI cancel an older run of the same branch (`concurrency` per `github.ref`) on pull requests and manual runs, never on `main`, so two quick merges each get their run; every job that runs only on pull requests and by hand (builds, installs, boot tests) sets `timeout-minutes`, and so does every other job, bump jobs included |
| Downloads | Every `curl` in the scripts and their tests sets `--max-time` |
| Required checks | [Repository CI](../../.github/workflows/repo-ci.yml) has a job for each check the rules for `main` require (`Scripts and tool tests`, `pkgcheck`) and runs on every pull request, with no path filter; every package group's CI reports both too; every bump workflow starts Repository CI on its pull request whenever it opens or updates it, also when the package is being retired |
| Build output | Every test script that sets up Portage for CI (`test_install.sh`, `test_gentoo_sources.sh`, `test_xfce4_settings.sh`, `test_openrgb_plugin_effects.sh`) builds with `--quiet-build=n` and without `--jobs`, so a package compiled from source prints its build to the job log instead of minutes of silence |
| Run summary | Every bump workflow copies the script's summary to the run page in a `Run summary` step with `if: always()` |
| CachyOS bump steps | With no package to update, the package list is empty (not one space), so the Manifest, signature and cache steps are skipped; `ci-manifest.sh` refuses to run without a package (with none, `egencache` would regenerate every package's cache entries); the pull request is titled after the kernel's version, not systemd-boot's (`263_2-1` sorts above `7.3.10-1`) |
| Gentoo bump titles | The xfce4-settings and openrgb-plugin-effects bumps title their pull request after the `new version X` note, not after a problem line that also says "new version" (a patch to port, a README without a Changes list) |
| Scripts run as commands | Every `scripts/<name>.py` that a README or AGENTS.md tells you to run directly (not through `python3`) is executable in git |
| Package groups | `GROUPS` lists every package in the overlay. Each group with a package left has its CI and bump workflows and its CI test script, and a retired one has none of them; the CI workflows are exactly those of the groups present plus Repository CI and Workflows CI, and the build-output scripts those of the groups present. So retiring a package as [AGENTS.md](../../AGENTS.md#retiring-a-package) says needs no edit here, and a file left behind fails |
| Workflow paths | Every `scripts/` path a workflow names, in a step or a path filter, exists (output paths under `results/` excepted), so a retirement can't leave a step that fails on a removed file |
| Doc links | Every relative link in every Markdown file names a file or directory that exists (anchors aren't checked; web and `mailto:` links are skipped) |

## pkgcheck exceptions

The CachyOS EAC workflows run pkgcheck twice. The first run covers their packages except `x11-drivers/cachyos-eac-nvidia-bin`, with all checks.

**The NVIDIA package.** The second run covers it with `NonsolvableDepsInDev`, `NonsolvableDepsInStable` and `NonexistentDeps` turned off. It requires the exact `nvidia-drivers` versions CachyOS builds against. Gentoo may not have them yet, or only as `~amd64`, and the musl and x32 profiles have no `nvidia-drivers` at all. Those results are expected and documented in the package's README. Every other check still applies to it, and the kernel's `USE=nvidia` dependency on it is checked in full.

**`xfce4-settings`, `openrgb-plugin-effects` and `gentoo-sources`.** Their workflows run pkgcheck on them with `MasterPackageClobbered` turned off. That check reports an overlay package with the same name as a Gentoo package, which is what these packages are for: patched copies of Gentoo's ebuilds that take precedence over Gentoo's. Every other check applies.

## Adding tests

Add new cases next to the existing ones rather than changing what an existing test asserts. When you fix a bug, add the test that would have caught it.
