# `app-admin/cachyos-eac-tools`

`cachyos-eac` sets up, updates and checks the separate Easy Anti-Cheat Linux v2 boot entry that runs CachyOS's signed kernel on Gentoo. For the full setup, see the [end-to-end guide](../../sys-kernel/cachyos-eac-kernel-bin/README.md).

It never changes firmware keys, never mounts filesystems and never edits `/etc/fstab`.

## Contents

- [Commands](#commands)
- [Settings](#settings)
- [What status checks](#what-status-checks)
- [Files it writes](#files-it-writes)
- [Dependencies](#dependencies)

## Commands

Run as root.

| Command | What it does |
|---|---|
| `cachyos-eac setup` | Copies the signed systemd-boot, the kernel and a dracut-built initramfs to the ESP. Writes the loader entry and creates a firmware boot entry at the end of `BootOrder`, so your normal boot stays the default and the entry shows up in firmware boot menus that only list `BootOrder` entries (e.g. ASUS). Safe to re-run. |
| `cachyos-eac sync [version]` | Rebuilds the initramfs for the newest (or the given) EAC kernel and updates its copy on the ESP and the loader entry. The kernel ebuild runs this after an update. |
| `cachyos-eac sync-loader` | Updates the signed systemd-boot on the ESP. The systemd-boot ebuild runs this after an update. |
| `cachyos-eac boot` | Sets `BootNext` to the EAC entry and reboots, for one boot. |
| `cachyos-eac status` | Checks the current boot against EAC Linux v2's requirements. Exits 1 if any check fails. |
| `cachyos-eac is-set-up` | Exits 0 if set up and the ESP is mounted, 2 if the firmware entry exists but the ESP isn't mounted, 1 if not set up. Used by the ebuilds. |
| `cachyos-eac remove` | Deletes the files it created on the ESP (then their directories, if empty) and the firmware entry. |

Before copying anything, `setup`, `sync` and `sync-loader` check that the kernel and systemd-boot carry exactly one signature, made by the CachyOS EAC CA.

## Settings

`/etc/cachyos-eac.conf` is a shell fragment; every setting is optional.

| Setting | Default | Meaning |
|---|---|---|
| `ESP` | first mounted vfat at `/efi`, `/boot/efi`, `/boot` | Mount point of the ESP |
| `KERNEL_DIR` | `<machine-id>/linux-cachyos-eac` | Where the kernel and initramfs go on the ESP, **relative to the ESP root**, e.g. `KERNEL_DIR=cachyos-eac`. Must be a subdirectory. Keep it out of GRUB's view: `grub-mkconfig` scans `/boot` for `kernel-*` and `vmlinuz-*`, and the EAC kernel started from GRUB does not pass EAC. After changing it, run `sync` and delete the old directory. |
| `CMDLINE` | the running command line | Base kernel command line for the EAC entry. Options that conflict with EAC's (`lockdown`, `lsm`, `iommu*`, `module.sig_enforce`, …) are dropped, and EAC's own are appended. Must contain `root=`. |
| `DRACUT_ARGS` | none | Extra `dracut` arguments for the EAC initramfs, as a bash array |

The EAC options always appended: `lockdown=integrity lsm=landlock,lockdown,yama,integrity,bpf iommu.passthrough=0 intel_iommu=on module.sig_enforce=1 sysctl.kernel.kexec_load_disabled=1`. `intel_iommu=on` is added on every CPU, as CachyOS's `eac-setup` does. It has no effect on AMD hardware, but EAC refuses to start a game without it.

## What status checks

| Check | Passes when |
|---|---|
| Secure Boot, Setup Mode | `SecureBoot` = 1 and `SetupMode` = 0 (EFI variables) |
| TPM | `/sys/class/tpm/tpm0` is TPM 2.0 with an active SHA-256 PCR bank |
| CA in db | the exact CachyOS EAC CA certificate is in the firmware's `db` variable |
| Boot files | systemd-boot and the kernel on the ESP each carry **one** signature, and its certificate chains to the CachyOS EAC CA |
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

## Dependencies

`sbsigntools` and `openssl` (signature checks), `dracut` (initramfs), `efibootmgr` (firmware entry), `tpm2-tools` (PCR 7 check), `vim-core` for `xxd` (db check), `util-linux` (`findmnt`, `lsblk`), and `sbctl` for the key steps in the guide.
