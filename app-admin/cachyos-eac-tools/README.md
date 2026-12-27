# `app-admin/cachyos-eac-tools`

`cachyos-eac` sets up, updates and checks the separate Easy Anti-Cheat Linux v2 boot entry that runs CachyOS's signed kernel on Gentoo. For the full setup, see the [end-to-end guide](../../sys-kernel/cachyos-eac-kernel-bin/README.md).

It never changes firmware keys, never mounts filesystems and never edits `/etc/fstab`.

## Contents

- [Commands](#commands)
- [Example output](#example-output)
- [Settings](#settings)
- [Without systemd](#without-systemd)
- [What status checks](#what-status-checks)
- [Files it writes](#files-it-writes)
- [Changes](#changes)
- [Dependencies](#dependencies)

## Commands

Run as root.

| Command | What it does |
|---|---|
| `cachyos-eac setup` | Copies the signed systemd-boot, the kernel and a dracut-built initramfs to the ESP. Writes the loader entry and creates a firmware boot entry at the end of `BootOrder`, so your normal boot stays the default and the entry shows up in firmware boot menus that only list `BootOrder` entries (e.g. ASUS). An entry that already starts `\EFI\cachyos-eac\systemd-bootx64.efi`, under any name (e.g. from an earlier manual setup), is reused instead of adding a second one (since 0.11). If the firmware rejects the change to `BootOrder`, it warns and finishes (since 0.11). Safe to re-run. |
| `cachyos-eac sync [version] [--force]` | Rebuilds the initramfs for the newest (or the given) EAC kernel and updates its copy on the ESP and the loader entry. The kernel ebuild runs this after an update. Refuses to move the entry from a kernel with NVIDIA modules to one without, and keeps the current kernel; `--force` switches anyway. |
| `cachyos-eac sync-loader` | Updates the signed systemd-boot on the ESP. The systemd-boot ebuild runs this after an update. |
| `cachyos-eac boot` | Sets `BootNext` to the EAC entry and reboots, for one boot: with `systemctl reboot`, or `reboot` with `USE=-systemd` (see [Without systemd](#without-systemd)). |
| `cachyos-eac entry-version` | Prints the kernel version the EAC entry boots, from the loader entry. Exits 1 if there is none. Used by the kernel ebuild before removing a version. |
| `cachyos-eac status` | Checks the current boot against EAC Linux v2's requirements. Exits 1 if any check fails. |
| `cachyos-eac is-set-up` | Exits 0 if set up and the ESP is mounted, 2 if the firmware entry exists but the ESP isn't mounted, 1 if not set up. Used by the ebuilds. |
| `cachyos-eac remove` | Deletes the files it created on the ESP, then their directories if empty, including `loader/entries/` and `loader/` (since 0.10), and the firmware entry. |

Before copying anything, `setup`, `sync` and `sync-loader` check that the kernel and systemd-boot carry exactly one signature, made by the CachyOS EAC CA.

## Example output

Output from the test machine (ESP mounted at `/boot`, EAC kernel 7.3.7-2, AMD GPU). The final summary lines of `status`, the "from the normal boot" example, the `The EAC entry boots` line (added in 0.9), the `Firmware boot entry` line (added in 0.14) and the NVIDIA refusal are written from the tool's messages rather than copied from a run.

### `cachyos-eac setup`

```
Updated /boot/EFI/cachyos-eac/systemd-bootx64.efi
Building initramfs for 7.3.7-2-cachyos-eac
Updated /boot/2ef8c4a198df41c981a5346dd04115fb/linux-cachyos-eac and loader/entries/cachyos-eac.conf (7.3.7-2-cachyos-eac)
Created firmware boot entry "Easy Anti-Cheat (CachyOS kernel)"
Added 0005 to the end of BootOrder (0002,0000,0005)
Setup done. Enroll the CachyOS EAC CA and enable Secure Boot (see README), then: cachyos-eac boot
```

Run again, `setup` only updates the files. It doesn't create a second firmware entry or add it to `BootOrder` twice. When the entry already exists, it prints `Using the existing firmware boot entry 0005` instead of `Created firmware boot entry …`.

If the firmware rejects the new `BootOrder`, `setup` still finishes and prints (to stderr):

```
cachyos-eac: warning: the firmware did not accept the new BootOrder 0002,0000,0005.
cachyos-eac: warning: Boot0005 is set up but not in BootOrder; "cachyos-eac boot" still works on most firmware. If it doesn't, add the entry to the boot order in the firmware setup.
```

### `cachyos-eac sync`

```
Building initramfs for 7.3.7-2-cachyos-eac
Updated /boot/2ef8c4a198df41c981a5346dd04115fb/linux-cachyos-eac and loader/entries/cachyos-eac.conf (7.3.7-2-cachyos-eac)
```

The loader entry it writes (`/boot/loader/entries/cachyos-eac.conf`):

```
title   Easy Anti-Cheat (CachyOS kernel)
version 7.3.7-2-cachyos-eac
linux   /2ef8c4a198df41c981a5346dd04115fb/linux-cachyos-eac/vmlinuz
initrd  /2ef8c4a198df41c981a5346dd04115fb/linux-cachyos-eac/initramfs
options root=UUID=... ro <your options> lockdown=integrity lsm=landlock,lockdown,yama,integrity,bpf iommu.passthrough=0 intel_iommu=on module.sig_enforce=1 sysctl.kernel.kexec_load_disabled=1
```

### `cachyos-eac boot`

```
BootNext set to 0005; rebooting
```

### `cachyos-eac status`, everything in place

Run in the EAC boot, with Secure Boot on and the CA enrolled:

```
[ OK ] Secure Boot is enabled
[ OK ] Setup Mode is off
[ OK ] TPM 2.0 present
[ OK ] SHA-256 PCR bank active
[ OK ] CachyOS EAC CA is enrolled in db
[ OK ] /boot/EFI/cachyos-eac/systemd-bootx64.efi: CachyOS signature only
[ OK ] /boot/2ef8c4a198df41c981a5346dd04115fb/linux-cachyos-eac/vmlinuz: CachyOS signature only
[ OK ] Firmware boot entry "Easy Anti-Cheat (CachyOS kernel)"
[ OK ] The EAC entry boots 7.3.7-2-cachyos-eac
[ OK ] lockdown=integrity
[ OK ] lsm=landlock,lockdown,yama,integrity,bpf
[ OK ] iommu.passthrough=0
[ OK ] intel_iommu=on
[ OK ] module.sig_enforce=1
[ OK ] sysctl.kernel.kexec_load_disabled=1
[ OK ] Lockdown: integrity
[ OK ] BPF LSM active
[ OK ] Module signatures enforced
[ OK ] kexec disabled
[ OK ] BTF available
[WARN] IOMMU group 27 (AMD GPU) is identity-mapped (kernel default)
[ OK ] IOMMU translating
[ OK ] Boot verified by the CachyOS EAC CA (PCR 7 event log)

No failures, 1 warning(s)
```

The AMD GPU warning is expected: the kernel leaves AMD GPUs with PASID support identity-mapped.

### `cachyos-eac status`, before enrolling keys

In the EAC boot with Secure Boot still off, the kernel checks pass and these fail:

```
[FAIL] Secure Boot is disabled
[FAIL] CachyOS EAC CA is not enrolled in db
[FAIL] PCR 7 event log does not show the CachyOS EAC CA verifying this boot
```

### `cachyos-eac status` from the normal boot

Outside the EAC entry, `status` checks only the firmware and the boot files, then stops:

```
[ OK ] Secure Boot is enabled
[ OK ] Setup Mode is off
[ OK ] TPM 2.0 present
[ OK ] SHA-256 PCR bank active
[ OK ] CachyOS EAC CA is enrolled in db
[ OK ] /boot/EFI/cachyos-eac/systemd-bootx64.efi: CachyOS signature only
[ OK ] /boot/2ef8c4a198df41c981a5346dd04115fb/linux-cachyos-eac/vmlinuz: CachyOS signature only
[ OK ] Firmware boot entry "Easy Anti-Cheat (CachyOS kernel)"
[ OK ] The EAC entry boots 7.3.7-2-cachyos-eac

Not running the EAC kernel; boot it with: cachyos-eac boot

All checks passed
```

### Common errors

| Output | Meaning |
|---|---|
| `cachyos-eac: no mounted ESP found; mount it or set ESP= in /etc/cachyos-eac.conf` | Mount the ESP, or set `ESP=` |
| `cachyos-eac: must be run as root` | Use `sudo` or a root shell |
| `[FAIL] intel_iommu=on missing from the command line` | The EAC entry predates tools 0.7: run `sync` and reboot into it |
| `[FAIL] …: 2 signatures, EAC needs the CachyOS signature only` | Something re-signed an EAC file: run `sync` and `sync-loader` |
| `[FAIL] The EAC entry boots <version>, which is no longer installed; run: cachyos-eac sync` | That kernel was removed (usually `emerge --depclean` while the ESP wasn't mounted). Run `sync` |
| `[WARN] A newer EAC kernel is installed (<version>); switch with: cachyos-eac sync` | The ESP wasn't mounted during the update. Run `sync` |
| `[WARN] A newer EAC kernel is installed (<version>), but without NVIDIA modules yet; the entry stays on <old>` | Install `x11-drivers/cachyos-eac-nvidia-bin` for the new version |
| `cachyos-eac: the EAC entry boots <old>, which has NVIDIA modules, but <new> has none. …` | `sync` refused to switch. Install the matching `cachyos-eac-nvidia-bin`, or use `--force` |

## Settings

`/etc/cachyos-eac.conf` is a shell fragment; every setting is optional.

| Setting | Default | Meaning |
|---|---|---|
| `ESP` | first mounted vfat at `/efi`, `/boot/efi`, `/boot` | Mount point of the ESP. An automounted ESP (`x-systemd.automount`, or systemd's GPT automount for `/efi` and `/boot`) is found too (since 0.13) |
| `KERNEL_DIR` | `<machine-id>/linux-cachyos-eac` | Where the kernel and initramfs go on the ESP, **relative to the ESP root**, e.g. `KERNEL_DIR=cachyos-eac`. Must be a subdirectory. Keep it out of GRUB's view: `grub-mkconfig` scans `/boot` for `kernel-*` and `vmlinuz-*`, and the EAC kernel started from GRUB does not pass EAC. After changing it, run `sync` and delete the old directory. |
| `CMDLINE` | the running command line | Base kernel command line for the EAC entry. Options that conflict with EAC's (`lockdown`, `lsm`, `iommu*`, `module.sig_enforce`, …) are dropped, and EAC's own are appended. Must contain `root=`: without it, `setup` and `sync` stop with `no root= in the command line; set CMDLINE= in /etc/cachyos-eac.conf` before they change anything on the ESP (since 0.12). Set it when the running command line has no `root=`, e.g. with GPT root auto-discovery or genkernel's `real_root=`. |
| `DRACUT_ARGS` | none | Extra `dracut` arguments for the EAC initramfs, as a bash array. `dracut` always runs with `--no-uefi` (since 0.11): with `uefi="yes"` in `dracut.conf` it would otherwise write a unified kernel image, which the EAC entry can't boot as its initramfs |

The EAC options always appended: `lockdown=integrity lsm=landlock,lockdown,yama,integrity,bpf iommu.passthrough=0 intel_iommu=on module.sig_enforce=1 sysctl.kernel.kexec_load_disabled=1`. `intel_iommu=on` is added on every CPU, as CachyOS's `eac-setup` does. It has no effect on AMD hardware, but EAC refuses to start a game without it.

## Without systemd

Set `USE=-systemd` on OpenRC and other inits (since 0.11):

```sh
echo 'app-admin/cachyos-eac-tools -systemd' >> /etc/portage/package.use/cachyos-eac
emerge -1 app-admin/cachyos-eac-tools
```

The only difference is how `cachyos-eac boot` reboots: `reboot` instead of `systemctl reboot`. Nothing else in the tools uses systemd. The flag is on by default, so systemd users need no change. The package doesn't depend on `sys-apps/systemd`, which OpenRC systems can't install next to `sys-apps/systemd-utils`. Installed with `USE=systemd` on a system that isn't running systemd, it prints a warning that says to set the flag.

**Booting works on OpenRC; games don't yet.** A user confirmed on OpenRC that `setup`, the initramfs and `status` work from a clean Secure Boot setup ([#1](https://github.com/irregularthanis/gentoo-overlay/issues/1)). Games still fail: the anti-cheat service Epic installs on the host (`/usr/local/bin/easyanticheat_eos`) is started by systemd through a socket, links `libsystemd.so.0` (`sd_notify`, `sd_listen_fds`, `sd_is_socket_unix`), and its setup program runs `systemctl`. This overlay doesn't provide a replacement yet; see [#23](https://github.com/irregularthanis/gentoo-overlay/issues/23). [eac-openrc](https://github.com/firesand/Gentoo-EAC-v2-Fortnite/tree/main/eac-openrc), a separate project, runs that service under OpenRC.

## What status checks

| Check | Passes when |
|---|---|
| Secure Boot, Setup Mode | `SecureBoot` = 1 and `SetupMode` = 0 (EFI variables) |
| TPM | `/sys/class/tpm/tpm0` is TPM 2.0 with an active SHA-256 PCR bank |
| CA in db | the exact CachyOS EAC CA certificate is in the firmware's `db` variable. Without a `db` variable (keys cleared, Setup Mode), it says so |
| Boot files | systemd-boot and the kernel on the ESP each carry **one** signature, and its certificate chains to the CachyOS EAC CA |
| Firmware entry | the firmware has the EAC boot entry (a BIOS update or CMOS reset can delete it; `setup` creates it again). Missing, it is a warning: the EAC entry still boots from the firmware's boot menu if listed there, and only `cachyos-eac boot` needs it |
| Loader entry | the kernel version the entry boots is still installed; a warning if a newer EAC kernel is installed (with a note when the NVIDIA guard holds it back) |
| Command line | each EAC option is present with the right value (only checked in the EAC boot) |
| Kernel | lockdown is `integrity`, `bpf` is an active LSM, `sig_enforce` is `Y`, `kexec_load_disabled` is 1, BTF exists |
| IOMMU | every IOMMU group translates. AMD GPUs in identity mode are a warning: the kernel's default for GPUs with PASID |
| PCR 7 | the TPM event log shows the CachyOS EAC CA verifying this boot |

The signature check uses `sbverify` only for integrity (the image hash matches the signature) and `openssl verify` for who signed it. `sbverify --cert` alone can accept an unrelated certificate; see [FINDINGS.md](../../sys-kernel/cachyos-eac-kernel-bin/FINDINGS.md#verifying-signatures).

## Files it writes

On the ESP:
- `EFI/cachyos-eac/systemd-bootx64.efi`
- `<KERNEL_DIR>/vmlinuz` and `<KERNEL_DIR>/initramfs`
- `loader/entries/cachyos-eac.conf`

In firmware NVRAM: a boot entry labelled "Easy Anti-Cheat (CachyOS kernel)", appended to `BootOrder`, plus `BootNext` for `boot`.

## Changes

- **0.14:** A failed copy to the ESP (a full ESP: an update needs room for the old and new kernel side by side) removes its partial `.new` files and says so; the entry keeps booting the old kernel. 0.13 left them, which kept the ESP full. `remove` deletes such leftovers too, and stops before deleting anything when it can't read the firmware's boot entries (no efivarfs), where 0.13 deleted the files and said the firmware entry was gone too. `status` checks the firmware boot entry, which a BIOS update can delete (a warning when missing), and `boot` says to run `setup` again when it's missing.
- **0.13:** An automounted ESP is found. With `x-systemd.automount`, or the automount systemd's GPT auto-generator sets up for `/efi` and `/boot`, `findmnt` lists an `autofs` entry for the mount point before the vfat one, and 0.12 looked only at the first: `setup`, `sync` and `sync-loader` said "no mounted ESP found", `is-set-up` returned 2, and the ebuilds asked you to mount an ESP that was mounted. `setup` also checks that the ESP has a device before it copies anything. Removing the package while the EAC entry is set up warns that the firmware entry and the files on the ESP stay, and how to remove them with `cachyos-eac remove`.
- **0.12:** `setup` and `sync` fail when the command line has no `root=`, before they change anything on the ESP. 0.11 printed the error, then replaced the kernel and initramfs, wrote the loader entry with an empty `options` line (no root and none of the EAC options) and exited 0, so the ebuilds' "sync failed" warning never showed.
- **0.11:** `USE=-systemd` for OpenRC and other inits: `boot` reboots with `reboot` ([Without systemd](#without-systemd)). `dracut` runs with `--no-uefi`, so `uefi="yes"` in `dracut.conf` no longer turns the initramfs into a unified kernel image, which made the EAC kernel panic. `setup` reuses an existing firmware entry for the EAC loader under another name instead of adding a second one, and warns instead of failing when the firmware rejects the new `BootOrder`. `status` says when there is no `db` variable at all (Secure Boot keys cleared) instead of calling it unreadable. All reported in [#1](https://github.com/irregularthanis/gentoo-overlay/issues/1).
- **0.10:** `setup` exited with `tmp: unbound variable` and status 1 after finishing its work; it now exits 0. `remove` also deletes `loader/entries/` and `loader/` when they're empty. Both were found by the [install test](../../scripts/tests/README.md#test_installsh).
- **0.9:** `sync` refuses to move from a kernel with NVIDIA modules to one without (`--force` overrides). Added `entry-version`, and the entry checks in `status`.

## Dependencies

`sbsigntools` and `openssl` (signature checks), `dracut` (initramfs), `efibootmgr` (firmware entry), `tpm2-tools` (PCR 7 check), `vim-core` for `xxd` (db check), `util-linux` (`findmnt`, `lsblk`), and `sbctl` for the key steps in the guide.
