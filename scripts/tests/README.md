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
- [Workflows](#workflows)
  - [test_workflows.py](#test_workflowspy)
- [pkgcheck exceptions](#pkgcheck-exceptions)
- [Adding tests](#adding-tests)

The tests are grouped like the packages, and each group has its own CI workflow that runs only when that group's files change.

- **CachyOS EAC packages.** The tests cover the two pieces of code that can do damage if they are wrong. `scripts/bump.py` decides which ebuilds exist. The `cachyos-eac` tool decides what goes onto the ESP and whether a file counts as CachyOS-signed.
- **xfce4-settings** and **openrgb-plugin-effects.** Each has its own bump script, which keeps the overlay's copy of Gentoo's ebuild and its patch current, and a build test that checks the result still matches Gentoo's ebuild and builds.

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

# Workflows
python3 -m unittest discover -s scripts/tests -p test_workflows.py -v

pkgcheck scan
```

`pkgcheck scan` reports `MasterPackageClobbered` for `xfce-base/xfce4-settings` and `app-misc/openrgb-plugin-effects`, which is expected (see [pkgcheck exceptions](#pkgcheck-exceptions)).

- `test_bump.py`, `test_xfce4_settings_bump.py`, and `test_openrgb_plugin_effects_bump.py` need only Python 3 (and `patch` for the last two) and run offline. The zstd test also uses the `zstd` command and is skipped without it.
- `test_cachyos_eac.sh` needs `openssl`, `sbsigntools` (`sbsign`, `sbverify`, `sbattach`), `curl`, `tar` with zstd support, `python3`, `xxd` and `tpm2-tools` (`tpm2_eventlog`). It downloads CachyOS's signed systemd-boot and the CA package (about 200 KB). Without the signature tools, it skips the signature tests; without `tpm2_eventlog`, the `status` tests. It says so either way.
- `test_install.sh`, `test_xfce4_settings.sh` and `test_openrgb_plugin_effects.sh` need root on a Gentoo system you can throw away; see below. Their `drift` phase is the exception: it only reads files and runs anywhere with Gentoo's repository (`GENTOO`, default `/var/db/repos/gentoo`).
- Nothing else needs root. Nothing touches `/boot`, the ESP, EFI variables or `/etc`.

## test_bump.py

Offline unit tests for `scripts/bump.py`, run with `python3 -m unittest discover -s scripts/tests -p test_bump.py -v`. A fake mirror stands in for `mirror.cachyos.org` and answers from a generated repository database; the tests run `main()` against a temporary copy of the overlay's packages, so they also check the real ebuild files. The ebuild tests run the ebuild's phase in bash with Portage's helpers and `cachyos-eac` stubbed.

- `VersionMapping`: CachyOS versions to ebuild versions and back (`7.3.7-2` → `7.3.7_p2`, `263_1-1` → `263.1_p1`), the URLs computed from an ebuild, and numeric order (`test_kernel_pv`, `test_sdboot_pv`, `test_sdboot_two_part_version`, `test_sdboot_mapping_round_trips`, `test_sdboot_ebuild_agrees_with_the_mapping`, `test_upstream_urls_reverse_the_mapping`, `test_upstream_urls_with_generic_v3_repo`, `test_vkey_orders_numerically`).
- `NewestEbuild`: the ebuild tests source the newest ebuild by version, as Portage orders them (`7.3.10_p1` above `7.3.9_p1`) (`test_picks_by_version_not_by_name`).
- `KernelPostinst`: when the kernel's `pkg_postinst` syncs the EAC entry, leaves it to the NVIDIA package, or points to the guide (`test_without_nvidia_syncs`, `test_nvidia_new_version_leaves_the_sync_to_the_nvidia_package`, `test_nvidia_same_version_reinstall_syncs_and_asks_for_the_modules`, `test_nvidia_same_version_without_its_modules_waits_for_them`, `test_not_set_up_shows_the_setup_link`, `test_entry_on_a_newer_installed_kernel_is_kept`, `test_entry_on_a_newer_kernel_that_is_gone_is_synced`, `test_entry_on_an_older_kernel_is_synced`, `test_installing_into_root_leaves_the_entry_alone`).
- `NvidiaPostinst`: the same for the NVIDIA package's `pkg_postinst` (`test_without_nvidia_syncs`, `test_not_set_up_shows_the_setup_link`, `test_esp_not_mounted_asks_to_sync`).
- `NvidiaPostrm`: its `pkg_postrm` deletes the modules Portage leaves, except a reinstall's and the running kernel's (`test_removes_the_modules_of_another_kernel`, `test_keeps_the_running_kernels_modules`, `test_reinstall_keeps_the_modules`, `test_other_root_removes_them_even_with_the_same_running_kernel`).
- `ToolsPrerm`: removing `cachyos-eac-tools` while set up names `cachyos-eac remove` (`test_set_up_names_cachyos_eac_remove`, `test_not_set_up_says_nothing`, `test_update_says_nothing`, `test_other_root_says_nothing`).
- `SdbootPostinst`: systemd-boot's `pkg_postinst` updates the signed loader on the ESP (`test_set_up_updates_the_loader`, `test_esp_not_mounted_asks_to_update_the_loader`, `test_installing_into_root_leaves_the_esp_alone`).
- `SigningKeyPrepare`: the signing key's `src_prepare` checks that the `.der` sbctl enrolls is the pinned `.crt` (`test_matching_der_passes`, `test_der_of_another_certificate_fails`).
- `KernelPretend`: with `NVIDIA_MODULES=0` the kernel has no NVIDIA PDEPEND and `pkg_pretend` dies with `USE=nvidia`, naming `USE=-nvidia` (`test_without_modules_use_nvidia_dies_and_explains`, `test_without_modules_no_nvidia_pdepend_and_use_minus_nvidia_passes`, `test_with_modules_use_nvidia_passes_and_needs_the_nvidia_ebuild`, `test_committed_kernel_has_its_nvidia_modules`).
- `KernelPrerm`: the kernel's `pkg_prerm` advice when the EAC entry boots the kernel being removed (`test_names_the_newest_other_kernel`, `test_running_kernel_explains_why_a_plain_sync_would_pick_it_again`, `test_not_running_says_nothing_about_the_running_kernel`, `test_without_another_kernel_asks_for_one`, `test_without_another_kernel_names_cachyos_eac_remove`, `test_with_another_kernel_says_nothing_about_remove`, `test_esp_not_mounted_names_the_other_kernel`, `test_entry_on_another_kernel_says_nothing`).
- `RepoParsing` and `ZstdDatabase`: the repository database, also zstd-compressed (skipped without `zstd`) (`test_versions_and_depends`, `test_zstd_compressed_db`).
- `MirrorHas`: a file is present only for a real download; 404, 410 and the mirror's HTML page mean gone; other errors stop the run (`test_present`, `test_html_page_means_gone`, `test_404_and_410_mean_gone`, `test_other_errors_raise`, `test_network_errors_raise`).
- `InstallTestMirrorProbe`: `test_install.sh`'s `on_mirror` skips a build only when its file is gone (`test_on_the_mirror`, `test_generic_asks_for_the_generic_file`, `test_gone_from_the_mirror`, `test_mirror_error_stops_the_test`, `test_broken_bump_script_stops_the_test`).
- `Overlay`: adding releases (with the generic-build fallback when the x86-64-v3 repository skipped one) and `--prune` (`test_up_to_date_changes_nothing`, `test_new_release_copies_newest_ebuild_and_keeps_old`, `test_incomplete_upload_is_skipped`, `test_release_skipped_by_v3_uses_generic_build`, `test_lagging_v3_repository_is_waited_for`, `test_next_release_after_a_fallback_uses_v3_again`, `test_new_release_copies_a_fallback_ebuild`, `test_prune_uses_the_ebuilds_v3_repo`, `test_prune_removes_only_versions_that_are_gone`, `test_prune_never_removes_the_last_ebuild`, `test_dry_run_changes_nothing`, `test_prune_keeps_everything_on_mirror_errors`).
- `HealthChecks`: the problems that make the run exit 3, which the kernel README's [Maintenance](../../sys-kernel/cachyos-eac-kernel-bin/README.md#maintenance) section lists under "When something is wrong", and what is only waited for. Gone files and the generic-build switch (`test_healthy_run_reports_nothing`, `test_newest_ebuild_gone_is_a_problem`, `test_v3_file_gone_switches_to_the_generic_build`, `test_v3_file_gone_manifest_uses_the_generic_hashes`, `test_v3_file_gone_dry_run_changes_nothing`, `test_v3_and_generic_files_gone_is_still_a_problem`, `test_v3_file_present_keeps_v3`, `test_v3_file_gone_without_nvidia_generic_files_switches_neither`). Incomplete and stuck releases (`test_new_release_replacing_a_gone_one_reports_nothing`, `test_dry_run_does_not_report_the_release_it_would_add`, `test_release_incomplete_past_stuck_days_is_a_problem`, `test_recently_built_incomplete_release_is_waited_for`, `test_dropped_nvidia_variant_is_a_problem_once_stuck`). NVIDIA versions and modules (`test_new_release_without_exact_utils_version_is_a_problem`, `test_new_release_with_nvidia_variant_at_another_version_is_a_problem`, `test_up_to_date_nvidia_without_exact_utils_version_is_not_a_problem`, `test_kernel_without_nvidia_modules_is_added_with_nvidia_modules_0`, `test_complete_release_is_added_with_nvidia_modules_1`, `test_nvidia_modules_arriving_add_the_nvidia_ebuild_and_set_1`, `test_nvidia_modules_arriving_dry_run_changes_nothing`, `test_kernel_without_nvidia_is_one_problem_once_stuck`, `test_nvidia_package_never_moving_is_a_problem_once_stuck`, `test_nvidia_package_not_moved_yet_is_waited_for`). Versions, the database and the exit status (`test_nvidia_utils_version_that_is_not_a_version_is_a_problem`, `test_upstream_version_that_is_not_a_version_is_a_problem`, `test_sdboot_version_that_does_not_map_back_is_a_problem`, `test_sdboot_version_that_does_not_map_back_exits_3`, `test_new_version_that_sorts_below_the_newest_ebuild_is_a_problem`, `test_each_repository_database_is_downloaded_once`, `test_package_missing_from_the_repository_is_a_problem`, `test_script_exits_3_on_problems`, `test_script_exits_0_when_healthy`).
- `Docs`: the README's package table, the NVIDIA README and the `--summary` table follow a new release (`test_docs_follow_a_new_release`, `test_dry_run_leaves_docs_alone`, `test_docs_update_is_stable`, `test_missing_table_row_is_a_problem`, `test_missing_nvidia_versions_table_is_a_problem`, `test_summary_table_for_a_fallback_release`, `test_summary_lists_problems`).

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
  | No firmware boot entry | a warning, not a failure (the EAC boot works without it; only `cachyos-eac boot` needs it), saying to run `cachyos-eac setup` again |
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
| The EAC entry | As `setup` wrote it | 10 min | The firmware starts systemd-boot, which starts the EAC kernel; the machine reaches its root filesystem, and `status` passes every check (Secure Boot, the CA in `db`, the signatures, the command line, lockdown, module signatures, kexec, BTF, IOMMU translating, PCR 7) and exits 0, with one warning: this boot comes through the fallback loader with fresh firmware variables, so there is no EAC firmware entry |
| `db` without the CachyOS EAC CA | `db` holds a throwaway CA instead | 1 min | The firmware refuses systemd-boot (`Access Denied`); no kernel starts |
| The kernel signed only by another key | CachyOS's signature removed (`sbattach --remove`), signed by a test key (`sbsign`) | 1 min | systemd-boot starts; the firmware refuses the kernel (`Access denied`) |
| The kernel with a second signature next to CachyOS's | Signed again by the test key | 10 min | The firmware starts it; `status` fails it (`2 signatures, EAC needs the CachyOS signature only`) and exits 1 |
| An EFI program as the initramfs, like the unified kernel image of [#1](https://github.com/irregularthanis/gentoo-overlay/issues/1) | The kernel copied over the initramfs | 5 min | The kernel starts, can't unpack the initramfs and panics without a root filesystem |
| `setup`, `boot` and `remove` with the firmware's boot variables (two boots) | Both markers; the ESP and OVMF's variables are kept from the first boot to the second | 10 min each | First boot: `setup` creates the firmware entry `Easy Anti-Cheat (CachyOS kernel)` and puts it last in `BootOrder`, and `boot` sets `BootNext` to it and restarts through `systemctl reboot`. Second boot: `BootCurrent` is the new entry and `BootNext` is used up. The entry is still in `BootOrder` (OVMF reorders it at boot, so "last" is checked after `setup`). `status` passes and finds the firmware entry, and `remove` deletes the firmware entry and the EAC files from the ESP |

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
5. Fails the run if `bump.py` found a problem (exit status 3), after the pull request steps, so a complete release still gets its pull request. The kinds of problem are listed under "When something is wrong" in the kernel README's [Maintenance](../../sys-kernel/cachyos-eac-kernel-bin/README.md#maintenance) section.

   Each problem is shown as an error annotation on the run, and GitHub emails failed scheduled runs. Until 2026-12-10 these only showed in the log, and the overlay was left with no installable kernel for days while every run passed.

Started by hand with **verify**, it also re-downloads the files of every ebuild and fails if a Manifest no longer matches. This catches files CachyOS replaced or removed. On 2026-12-04, the first verify run found the generic 7.3.7-2 packages already gone from the mirror.

## xfce4-settings

### test_xfce4_settings_bump.py

Offline unit tests for `scripts/xfce4_settings_bump.py`, run with `python3 -m unittest discover -s scripts/tests -p test_xfce4_settings_bump.py -v` (needs `patch`). Each test copies the overlay's real `xfce4-settings` package and README into a temporary overlay, builds a fake Gentoo repository from the real ebuild, and serves made-up release tarballs; the patch there is a small stand-in, so releases where it applies, applies with an offset, doesn't apply or is already in can be made up.

- `TestVersions`: Gentoo version order and the overlay's revision 100 + N (`test_order`, `test_overlay_revision`).
- `TestRealFiles`: the committed package is what the script would write (`test_ebuild_is_gentoos_plus_the_overlay_block`, `test_patch_named_for_the_version`, `test_docs_carry_the_current_version`, `test_docs_track_the_upstream_merge_request`, `test_src_uri`).
- `TestBump`: following Gentoo's ebuild, new revisions and versions, and the cases that give status 3 (`test_up_to_date`, `test_ignores_newer_testing_ebuild`, `test_gentoo_changed_its_ebuild`, `test_new_revision`, `test_new_version_patch_applies_with_offset`, `test_new_version_patch_fails`, `test_new_version_already_upstream`, `test_no_stable_ebuild`, `test_gentoo_older_than_overlay`, `test_gentoo_sets_patches`, `test_dry_run`, `test_missing_docs_line_is_a_problem`).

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

`test_xfce4_settings_ui.py` checks the UI tests' shell helpers offline, against sample `wlr-randr` and `xrandr` output, and their case list; run it with `python3 -m unittest discover -s scripts/tests -p test_xfce4_settings_ui.py -v`.

- `LayoutHelpers`: the Wayland helpers in `run-wl.sh` (`test_disabled_sample_has_no_position_for_output_1`, `test_pos_and_geom_of_listed_outputs`, `test_disabled_output_does_not_take_the_next_ones_position`, `test_no_output_never_compares_equal`, `test_apart`).
- `X11LayoutHelpers`: the X11 helpers in `run-x11.sh` (`test_geom_of_listed_outputs`, `test_unlisted_output_is_missing`, `test_no_output_never_compares_equal`, `test_overlaps`, `test_no_overlap_does_not_pass_in_a_dead_session`, `test_active`, `test_apart`).
- `Cases`: the UI tests' case list (`test_x11_default_cases_are_the_defined_ones`, `test_restore_cases_check_their_change_first`).

## openrgb-plugin-effects

### test_openrgb_plugin_effects_bump.py

Offline unit tests for `scripts/openrgb_plugin_effects_bump.py`, run with `python3 -m unittest discover -s scripts/tests -p test_openrgb_plugin_effects_bump.py -v` (needs `patch`). They are built like `test_xfce4_settings_bump.py`: a temporary overlay with the real package and README, a fake Gentoo repository made from the real ebuild, and made-up release tarballs; the overlay's patch and Gentoo's two patches are small stand-ins.

- `TestVersions`: Gentoo version order and the overlay's revision 100 + N (`test_order`, `test_overlay_revision`).
- `TestRealFiles`: the committed package is what the script would write (`test_ebuild_is_gentoos_plus_the_overlay_block`, `test_overlay_patch_comes_after_gentoos`, `test_gentoo_patches_are_kept`, `test_patch_named_for_the_version`, `test_docs_carry_the_current_version`, `test_src_uri`).
- `TestMakeEbuild`: where `PATCHES+=` goes (`test_without_gentoo_patches`, `test_patches_set_twice`).
- `TestBump`: the same as for xfce4-settings, plus Gentoo's `files/` and Gentoo's patches applying first (`test_up_to_date`, `test_ignores_newer_testing_ebuild`, `test_gentoo_changed_its_ebuild`, `test_gentoo_changed_its_files`, `test_new_revision`, `test_new_version_patch_applies_with_offset`, `test_gentoo_patch_fails_on_new_release`, `test_new_version_patch_fails`, `test_new_version_already_upstream`, `test_no_stable_ebuild`, `test_gentoo_older_than_overlay`, `test_dry_run`, `test_missing_docs_line_is_a_problem`).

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

## Workflows

### test_workflows.py

Offline checks of the workflow files and the docs, run with `python3 -m unittest discover -s scripts/tests -p test_workflows.py -v`, by the [Workflows CI](../../.github/workflows/workflows-ci.yml) when any workflow changes, and by Repository CI on every pull request. All of them are in `TestWorkflows`:

- Exit status: a piped script's status needs pipefail (GitHub's default `bash -e` has none) unless the job or workflow sets `shell: bash`; bump workflows record it, open a draft on problems and write a run summary (`test_found_workflows`, `test_piped_status_needs_pipefail`, `test_pipefail_exemption_is_per_job`, `test_run_blocks_parser`, `test_bump_workflows_record_the_scripts_status`, `test_bump_workflows_open_a_draft_on_problems`, `test_bump_workflows_turn_an_updated_pull_request_into_a_draft`, `test_bump_workflows_write_a_run_summary`).
- CI: required checks on every pull request, cancelling superseded runs (never on `main`), timeouts, full build output and `curl --max-time` (`test_repo_ci_reports_the_required_checks_on_every_pull_request`, `test_ci_workflows_report_the_required_checks`, `test_bump_workflows_start_repo_ci`, `test_ci_workflows_cancel_superseded_runs`, `test_heavy_ci_jobs_have_a_timeout`, `test_every_job_has_a_timeout`, `test_ci_builds_print_their_output`, `test_test_downloads_have_a_time_limit`).
- Bump steps: an empty package list, `ci-manifest.sh` without a package, and pull request titles (`test_cachyos_bump_package_list_is_empty_without_packages`, `test_ci_manifest_refuses_no_package`, `test_cachyos_bump_title_names_the_kernel`, `test_gentoo_bump_titles_take_the_version_from_the_note`).
- Package groups: `GROUPS` matches the packages, workflows and CI scripts, so retiring a package as [AGENTS.md](../../AGENTS.md#retiring-a-package) says needs no edit here; workflow paths exist (`test_every_package_belongs_to_a_group`, `test_each_group_has_its_workflows_and_ci_script`, `test_every_package_is_accepted_in_exactly_one_place`, `test_paths_the_workflows_use_exist`).
- Docs: scripts the docs run directly are executable, relative links resolve (anchors aren't checked), and every test class and test in `scripts/tests/test_*.py` is named in this README (`test_scripts_the_docs_run_directly_are_executable`, `test_relative_doc_links_resolve`, `test_every_test_is_named_in_the_readme`).

## pkgcheck exceptions

The CachyOS EAC workflows run pkgcheck twice. The first run covers their packages except `x11-drivers/cachyos-eac-nvidia-bin`, with all checks.

**The NVIDIA package.** The second run covers it with `NonsolvableDepsInDev`, `NonsolvableDepsInStable` and `NonexistentDeps` turned off. It requires the exact `nvidia-drivers` versions CachyOS builds against. Gentoo may not have them yet, or only as `~amd64`, and the musl and x32 profiles have no `nvidia-drivers` at all. Those results are expected and documented in the package's README. Every other check still applies to it, and the kernel's `USE=nvidia` dependency on it is checked in full.

**A kernel before its NVIDIA modules.** CachyOS EAC CI then removes `x11-drivers/cachyos-eac-nvidia-bin` from its checkout and runs pkgcheck on the kernel twice, with all checks: with `NVIDIA_MODULES=1` it must fail (its `nvidia?` PDEPEND names an ebuild that isn't there), and with `NVIDIA_MODULES=0` it must pass, so a kernel the bump adds before CachyOS publishes its NVIDIA modules still gets its pull request.

**`xfce4-settings` and `openrgb-plugin-effects`.** Their workflows run pkgcheck on them with `MasterPackageClobbered` turned off. That check reports an overlay package with the same name as a Gentoo package, which is what these packages are for: patched copies of Gentoo's ebuilds that take precedence over Gentoo's. Every other check applies.

## Adding tests

Add new cases next to the existing ones rather than changing what an existing test asserts. When you fix a bug, add the test that would have caught it. Name a new Python test (and a new test class) in its file's section above, in backticks; `test_every_test_is_named_in_the_readme` fails until you do. Shell tests keep their step tables.
