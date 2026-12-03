# CachyOS EAC kernel packages

These packages repackage CachyOS's signed EAC kernel (`linux-cachyos-eac`) and its signed boot files. The goal is to meet Easy Anti-Cheat Linux v2's requirements (needed for Fortnite on Linux) from a separate boot entry on a Gentoo system.

> **Status: experimental.** The packages install, and the signed files are byte-identical to CachyOS's. No one has tested this overlay against EAC yet. This project is not affiliated with CachyOS, Epic Games or Gentoo.

## Contents

- [Approach](#approach)
- [Packages](#packages)
- [Setup](#setup)
- [Versions](#versions)
- [Caveats](#caveats)

## Approach

EAC Linux v2 requires the following:
- a kernel and modules signed with a key Epic recognizes
- Secure Boot using keys Epic recognizes
- TPM 2.0 with Measured Boot
- an IOMMU
- kernel lockdown in integrity mode
- kexec disabled
- the BPF LSM

CachyOS ships a kernel and a systemd-boot binary that meet these requirements, both signed with the CachyOS EAC CA. This overlay installs those files unmodified, with no stripping and no recompression, so the signatures stay intact. It also provides tools to set up a separate firmware boot entry for them. Your normal Gentoo kernel stays the default.

## Packages

| Package | Purpose |
|---|---|
| `sys-kernel/cachyos-eac-kernel-bin` | Signed `linux-cachyos-eac` kernel and in-tree modules. Slotted per version. `USE=x86-64-v3` selects the v3 build |
| `sys-boot/systemd-boot-cachyos-signed-bin` | CachyOS-signed systemd-boot EFI binary |
| `app-crypt/cachyos-eac-signing-key` | CachyOS EAC CA certificate, for enrolling in the Secure Boot db |
| `app-admin/cachyos-eac-tools` | `cachyos-eac`: sets up the EFI partition and boot entry, builds the initramfs with dracut, and checks the boot (`cachyos-eac status`) |

## Setup

Run the firmware steps yourself, in this order. If Secure Boot is turned on before your normal boot chain is signed, your system will not boot until you turn it off again.

1. Enable the overlay (see the [README](README.md)) and run `emerge sys-kernel/cachyos-eac-kernel-bin`. This also pulls in the other packages.
2. Mount the ESP and run `cachyos-eac setup`. It copies the signed systemd-boot, kernel and initramfs to the ESP and creates a firmware boot entry and adds it to the end of `BootOrder`. Your normal boot stays first, and the entry shows up in the firmware's one-time boot menu. To boot it once without the menu, run `cachyos-eac boot`.
3. Enable the firmware TPM (fTPM or PTT) in your firmware settings.
4. Sign your normal boot chain with your own key. Create keys with `sbctl create-keys`, then sign your bootloader and kernel. GRUB needs `--disable-shim-lock` and its modules built into the EFI image.
5. In Setup Mode, run `sbctl enroll-keys --microsoft --custom`. This enrolls your key, the Microsoft keys and the CachyOS EAC CA. Never enroll the CachyOS EAC CA as a MOK key.
6. Enable Secure Boot. Check that your normal entry still boots.
7. Run `cachyos-eac boot` to boot the EAC entry once, then `cachyos-eac status` to check it.

### Mounting the ESP

The packages never mount filesystems or edit `/etc/fstab`. `cachyos-eac` uses the first mounted vfat filesystem it finds at `/efi`, `/boot/efi` or `/boot`, or the `ESP=` setting in `/etc/cachyos-eac.conf`. If the EAC entry is set up but the ESP is not mounted when a kernel or systemd-boot update installs, the ebuild warns that the entry was not updated. Mount the ESP and run `cachyos-eac sync` or `cachyos-eac sync-loader`.

### Where the EAC kernel goes

`cachyos-eac sync` copies the kernel and its initramfs to the ESP, because the CachyOS-signed systemd-boot can only read the ESP. The package itself installs the kernel to `/lib/modules/<version>-cachyos-eac/vmlinuz`.

By default, the copy goes to `<ESP>/<machine-id>/linux-cachyos-eac/`, the Boot Loader Specification layout that systemd and CachyOS also use. To put it somewhere else, set `KERNEL_DIR` in `/etc/cachyos-eac.conf` to a directory relative to the ESP root:

```sh
KERNEL_DIR=cachyos-eac      # if the ESP is mounted at /boot: /boot/cachyos-eac/{vmlinuz,initramfs}
```

- It must be a subdirectory. The ESP root itself is refused, so existing `vmlinuz` or `initramfs` files there are never overwritten.
- Keep the EAC kernel out of GRUB's view. `grub-mkconfig` scans `/boot` for `kernel-*` and `vmlinuz-*`, and an EAC kernel started from GRUB does not pass EAC. Any subdirectory is safe.
- After changing it, run `cachyos-eac sync` and delete the old directory.
- `cachyos-eac remove` only deletes the files it created, then the directories if they are empty.

## Versions

Every CachyOS release of `linux-cachyos-eac` gets its own ebuild and slot, so several versions can be installed side by side. `scripts/bump.py` reads the CachyOS repository databases and adds ebuilds for new versions without removing old ones. The overlay follows upstream: once CachyOS removes a version's package file from its mirror, `scripts/bump.py --prune` removes that ebuild too. Installed versions are not affected.

## Caveats

- **NVIDIA is not supported yet.** The proprietary and open NVIDIA drivers are out-of-tree modules. Gentoo's `nvidia-drivers` builds them locally, so they are unsigned and won't load under `module.sig_enforce=1`. CachyOS publishes signed NVIDIA modules for each EAC kernel (`linux-cachyos-eac-nvidia-open` for Turing and newer, `linux-cachyos-eac-nvidia-580xx` for Maxwell to Volta). NVIDIA's userspace libraries must be the exact same version as the module, though. Supporting them would mean pinning `x11-drivers/nvidia-drivers` to the version CachyOS built against. For the 7.3.7-2 kernel, that's 620.85.02 for the open modules (not in Gentoo yet) and 580.196.07 for 580xx (available in Gentoo). The NVIDIA modules for your normal kernel would be unaffected.
- Only kernel modules signed when CachyOS built the kernel will load. DKMS and other out-of-tree modules will not.
- Adding the CachyOS key to the Secure Boot db may trigger BitLocker recovery on Windows dual-boot systems.
- Whether Epic accepts this setup on a non-CachyOS system has not been verified.

