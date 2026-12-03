# cachyos-eac overlay

An unofficial Gentoo overlay that repackages CachyOS's signed EAC kernel (`linux-cachyos-eac`) and its signed boot files. The goal is to meet Easy Anti-Cheat Linux v2's requirements (needed for Fortnite on Linux) from a separate boot entry on a Gentoo system.

> **Status: experimental.** The packages install, and the signed files are byte-identical to CachyOS's. No one has tested this overlay against EAC yet. This project is not affiliated with CachyOS, Epic Games or Gentoo.

## Contents

- [Approach](#approach)
- [Packages](#packages)
- [Enabling the overlay](#enabling-the-overlay)
- [Setup](#setup)
- [Versions](#versions)
- [Caveats](#caveats)
- [License](#license)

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

## Enabling the overlay

```sh
eselect repository add cachyos-eac git https://github.com/irregularthanis/cachyos-eac-overlay.git
emaint sync -r cachyos-eac
```

## Setup

Run the firmware steps yourself, in this order. If Secure Boot is turned on before your normal boot chain is signed, your system will not boot until you turn it off again.

1. `emerge sys-kernel/cachyos-eac-kernel-bin`. This also pulls in the other packages.
2. Mount the ESP and run `cachyos-eac setup`. It copies the signed systemd-boot, kernel and initramfs to the ESP and creates a firmware boot entry that is not added to BootOrder.
3. Enable the firmware TPM (fTPM or PTT) in your firmware settings.
4. Sign your normal boot chain with your own key. Create keys with `sbctl create-keys`, then sign your bootloader and kernel. GRUB needs `--disable-shim-lock` and its modules built into the EFI image.
5. In Setup Mode, run `sbctl enroll-keys --microsoft --custom`. This enrolls your key, the Microsoft keys and the CachyOS EAC CA. Never enroll the CachyOS EAC CA as a MOK key.
6. Enable Secure Boot. Check that your normal entry still boots.
7. Run `cachyos-eac boot` to boot the EAC entry once, then `cachyos-eac status` to check it.

## Versions

Every CachyOS release of `linux-cachyos-eac` gets its own ebuild and slot, so several versions can be installed side by side. `scripts/bump.py` reads the CachyOS repository databases and adds ebuilds for new versions without removing old ones. The overlay follows upstream: once CachyOS removes a version's package file from its mirror, `scripts/bump.py --prune` removes that ebuild too. Installed versions are not affected.

## Caveats

- Only kernel modules signed when CachyOS built the kernel will load. DKMS and other out-of-tree modules will not.
- Adding the CachyOS key to the Secure Boot db may trigger BitLocker recovery on Windows dual-boot systems.
- Whether Epic accepts this setup on a non-CachyOS system has not been verified.

## License

The ebuilds and scripts are licensed under GPL-2.0, like Gentoo itself. Each repackaged binary keeps its upstream license.
