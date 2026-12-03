# cachyos-eac overlay

An unofficial Gentoo overlay that repackages CachyOS's signed EAC kernel (`linux-cachyos-eac`) and its signed boot files. The goal is to meet Easy Anti-Cheat Linux v2's requirements (needed for Fortnite on Linux) from a separate boot entry on a Gentoo system.

> **Status: work in progress, nothing installable yet.** No one has tested this approach against EAC. This project is not affiliated with CachyOS, Epic Games or Gentoo.

## Contents

- [Approach](#approach)
- [Planned packages](#planned-packages)
- [Enabling the overlay](#enabling-the-overlay)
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

## Planned packages

| Package | Purpose |
|---|---|
| `sys-kernel/cachyos-eac-kernel-bin` | Signed `linux-cachyos-eac` kernel and in-tree modules (x86-64-v3) |
| `sys-boot/systemd-boot-cachyos-signed-bin` | CachyOS-signed systemd-boot EFI binary |
| `app-crypt/cachyos-eac-signing-key` | CachyOS EAC CA certificate, for enrolling in the Secure Boot db |
| `app-admin/cachyos-eac-tools` | Sets up the EFI partition and boot entry, and checks the boot state (`eac-status`) |

## Enabling the overlay

```sh
eselect repository add cachyos-eac git https://github.com/irregularthanis/cachyos-eac-overlay.git
emaint sync -r cachyos-eac
```

## Caveats

- Only kernel modules signed when CachyOS built the kernel will load. DKMS and other out-of-tree modules will not.
- Adding the CachyOS key to the Secure Boot db may trigger BitLocker recovery on Windows dual-boot systems.
- Whether Epic accepts this setup on a non-CachyOS system has not been verified.

## License

The ebuilds and scripts are licensed under GPL-2.0, like Gentoo itself. Each repackaged binary keeps its upstream license.
