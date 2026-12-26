# `sys-boot/systemd-boot-cachyos-signed-bin`

The systemd-boot EFI binary signed by CachyOS with the CachyOS EAC CA, repackaged unmodified from CachyOS's `systemd-boot-cachyos-signed`. It is part of the [Easy Anti-Cheat Linux v2 setup](../../sys-kernel/cachyos-eac-kernel-bin/README.md).

## Contents

- [What it does](#what-it-does)
- [Files](#files)
- [Notes](#notes)

## What it does

The firmware starts it from its own boot entry, and it starts the CachyOS EAC kernel. EAC checks which key verified the whole boot chain, so the boot loader must be signed by the CachyOS EAC CA. GRUB, rEFInd or Limine signed with your own key don't pass.

## Files

- `/usr/lib/cachyos-eac/systemd-bootx64.efi.signed`, byte-identical to CachyOS's file, with exactly one signature
- `cachyos-eac setup`/`sync-loader` copy it to `<ESP>/EFI/cachyos-eac/systemd-bootx64.efi`

After an update, the ebuild runs `cachyos-eac sync-loader` if the EAC entry is set up and the ESP is mounted. If the entry exists but the ESP isn't mounted, it warns you to mount it and run `cachyos-eac sync-loader`. If the entry isn't set up, or `cachyos-eac` isn't installed, it does nothing: `cachyos-eac setup` copies the loader when you set the entry up.

Installed into another root (`emerge --root`), it leaves the ESP alone, which belongs to the running system, and tells you to run `cachyos-eac sync-loader` in the system installed there, once it runs.

## Notes

- Never sign this file, or its copy on the ESP, with your own key. A second signature makes EAC reject the boot.
- It's an EFI binary only. It doesn't depend on, or replace, `sys-apps/systemd` or your system's boot loader.
- License: LGPL-2.1+ (systemd).
