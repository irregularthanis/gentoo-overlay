# CachyOS EAC kernel packages

These packages repackage CachyOS's signed EAC kernel (`linux-cachyos-eac`) and its signed boot files. The goal is to meet Easy Anti-Cheat Linux v2's requirements (needed for Fortnite on Linux) from a separate boot entry on a Gentoo system.

> **Status: experimental.** On one Gentoo machine, the EAC entry boots under Secure Boot and passes every `cachyos-eac status` check, including the firmware's record that the CachyOS EAC CA verified the boot. An EAC-protected game has not been launched yet; see [Setup](#setup) for each step's status. This project is not affiliated with CachyOS, Epic Games or Gentoo.

## Contents

- [Approach](#approach)
- [Packages](#packages)
- [Setup](#setup)
- [Versions](#versions)
- [Caveats](#caveats)
- [Further reading](#further-reading)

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

Setup has three stages, from safest to riskiest. Secure Boot stays off until stage C. If you turn it on before your normal boot chain is signed (stage B), your normal entry won't boot until you turn it off again. Nothing is lost, but it's a scare you can avoid.

Status of each step on a real machine (Gentoo, GRUB on a FAT `/boot` that is also the ESP, AMD GPU):

| Stage | Tested |
|---|---|
| A. Install and boot the EAC kernel with Secure Boot off | ✅ |
| B. Sign your normal boot chain | ✅ |
| C. Enroll keys and enable Secure Boot | ✅ normal entry and EAC entry boot; `cachyos-eac status` passes, including the PCR 7 check. ⏳ Windows under Secure Boot |

### Stage A: install and boot the EAC kernel

Run as root:

```sh
emerge sys-kernel/cachyos-eac-kernel-bin     # pulls in the other packages
mount /dev/<esp> /boot                       # or /efi; see "Mounting the ESP"
cachyos-eac setup
cachyos-eac boot                             # one boot only; or pick the entry in the firmware boot menu
```

`cachyos-eac setup` copies the signed systemd-boot, the kernel and a dracut-built initramfs to the ESP. It also creates a firmware boot entry at the end of `BootOrder`, so your normal boot stays the default. In the EAC boot, `cachyos-eac status` should pass every kernel check (lockdown, BPF LSM, module signatures, kexec, BTF, IOMMU). Only the Secure Boot, db and PCR 7 checks fail until stage C.

Check that your hardware works there: network, audio, GPU, mounts. Modules from outside the kernel tree (DKMS, `ryzen_smu`, NVIDIA's driver) won't load.

### Stage B: sign your normal boot chain

This part depends on your boot loader. The commands below are for **GRUB with Gentoo's `installkernel`** (`USE="grub dracut"`), with kernels at `/boot/kernel-<version>`. For other setups, see the [Gentoo wiki's Secure Boot page](https://wiki.gentoo.org/wiki/Secure_Boot).

1. **Create your keys** and back up `/var/lib/sbctl/keys` somewhere private, such as an encrypted USB stick. Anyone with the private key can sign software your firmware will trust.

   ```sh
   sbctl create-keys
   ```

2. **Reinstall GRUB for Secure Boot without shim.** Without shim, GRUB under Secure Boot won't load modules from disk, so build the ones you need into the EFI image. `--disable-shim-lock` lets the firmware verify the kernel's signature instead. `--no-nvram` leaves your firmware boot entries alone. Keep a backup of the old image.

   ```sh
   cp /boot/EFI/gentoo/grubx64.efi /boot/EFI/gentoo/grubx64.efi.bak
   grub-install --target=x86_64-efi --efi-directory=/boot --bootloader-id=gentoo \
     --no-nvram --disable-shim-lock \
     --modules="part_gpt part_msdos fat ext2 normal boot linux chain configfile echo test \
   search search_fs_uuid search_fs_file search_label loadenv gzio all_video efi_gop \
   gfxterm gfxterm_background gfxmenu font png jpeg tga regexp probe tpm minicmd sleep \
   reboot halt true cat ls keystatus bli gettext"
   ```

   Add modules your `grub.cfg` needs that aren't listed (check its `insmod` lines). Root on Btrfs, LVM or LUKS needs `btrfs`, `lvm` or `cryptodisk luks2`.

   `grub-install` also replaces the module folder (`/boot/grub/x86_64-efi/`) with the current GRUB's modules. If your `grub.cfg` was generated by an older GRUB, it may load a module that no longer exists. GRUB then shows `error: file '/grub/x86_64-efi/<module>.mod' not found` and waits for a key before the menu. With GRUB 2.16 this happens with `efi_uga`. Regenerate the config with the current templates to fix it:

   ```sh
   grub-mkconfig -o /boot/grub/grub.cfg
   ```

3. **Sign GRUB and your kernels.** `-s` adds them to sbctl's list, so `sbctl sign-all` can re-sign them later.

   ```sh
   sbctl sign -s /boot/EFI/gentoo/grubx64.efi
   sbctl sign -s /boot/kernel-<version>          # each kernel you want to keep bootable
   ```

4. **Sign future kernels automatically.** sbctl's own kernel-install hook expects the Boot Loader Specification layout (`<entry>/linux`), not `/boot/kernel-<version>`, so disable it and add one for this layout:

   ```sh
   ln -sf /dev/null /etc/kernel/install.d/91-sbctl.install
   cat > /etc/kernel/install.d/95-sbctl-gentoo.install <<'EOF'
   #!/bin/sh
   # Sign Gentoo kernels installed to /boot/kernel-<version> with the sbctl db key.
   # Never touches *-cachyos-eac kernels: those must keep the CachyOS signature only.
   [ "$1" = add ] || exit 0
   case "$2" in *-cachyos-eac) exit 0 ;; esac
   img="/boot/kernel-$2"
   [ -f "$img" ] || exit 0
   sbctl sign -s "$img"
   EOF
   chmod +x /etc/kernel/install.d/95-sbctl-gentoo.install
   ```

   Gentoo distribution kernels (`sys-kernel/gentoo-kernel`) can sign themselves instead: set `USE=secureboot` and `SECUREBOOT_SIGN_KEY`/`SECUREBOOT_SIGN_CERT`, as described on the wiki page above.

5. **Check, then reboot through the new GRUB** with Secure Boot still off. Your usual menu should come up and boot your kernel.

   ```sh
   sbctl verify                                  # lists the EAC files as unsigned: correct, leave them alone
   cachyos-eac status | grep -E 'systemd-boot|vmlinuz'   # must still say "CachyOS signature only"
   ```

   If GRUB doesn't start, boot the EAC entry from the firmware boot menu and restore `grubx64.efi.bak`.

   If sbctl says `failed to find EFI system partition`, your ESP's partition type is probably not "EFI System" (check with `lsblk -o NAME,PARTTYPENAME`). The firmware still boots from it, but sbctl finds the ESP by its type. Tell sbctl where it is with `ESP_PATH=/boot sbctl verify`, or change the type with `sgdisk -t <n>:ef00 /dev/<disk>`. `cachyos-eac` doesn't depend on the partition type.

**Never run `sbctl sign` on the EAC files** (the signed systemd-boot or the EAC kernel on the ESP). A second signature makes EAC reject the boot. `cachyos-eac status` checks for this.

### Stage C: enroll keys and enable Secure Boot

1. Enable the firmware TPM (fTPM or PTT) if `/dev/tpm0` doesn't exist in the EAC boot.
2. If Windows uses BitLocker, save its recovery key first. Changing Secure Boot keys triggers a recovery prompt.
3. In the firmware settings, clear the Secure Boot keys to enter Setup Mode.
4. Boot your normal entry, then enroll your key, Microsoft's keys and the CachyOS EAC CA:

   ```sh
   sbctl enroll-keys --microsoft --custom
   ```

   `--microsoft` is required on most PCs. GPU option ROMs and Windows are signed by Microsoft, and without its keys you may get no display before the OS loads. Never enroll the CachyOS EAC CA as a MOK key.
5. Enable Secure Boot in the firmware. Check that your normal entry and Windows still boot.
6. Boot the EAC entry and run `cachyos-eac status`. All checks should pass.

### Kernel and GRUB updates

- **Your own kernels:** `make install` (through `installkernel`) copies the kernel to `/boot`, regenerates `grub.cfg` and, with the stage B hook, signs it. `/boot` must be mounted. A kernel copied by hand must be signed with `sbctl sign -s`. Check with `sbctl list-files`.
- **GRUB:** updating `sys-boot/grub` doesn't change the EFI image; only `grub-install` does. If you run it again, use the stage B command, then `sbctl sign-all`. `grub-mkconfig` alone needs nothing.
- **The EAC kernel:** new versions come in through `emerge` as new slots. With the ESP mounted, the ebuild runs `cachyos-eac sync`, which copies the new kernel to the ESP and rebuilds its initramfs. Otherwise it warns you to run that later. It is never signed with your key.
- **Firmware keys** don't need to change for any of these.

### Losing your keys

Files you've already signed keep booting, because the firmware holds your certificate, not `/var/lib/sbctl`. You can't sign new kernels or GRUB images, though. To recover, clear the Secure Boot keys in the firmware, then run stage B steps 1 and 3 and stage C steps 4 and 5 again. Disabling Secure Boot also lets everything boot again, but EAC won't pass until you're done.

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

## Further reading

- [CachyOS wiki: Easy Anti-Cheat (Linux v2)](https://wiki.cachyos.org/configuration/easy_anti_cheat/): the upstream setup this overlay follows
- [Gentoo wiki: Secure Boot](https://wiki.gentoo.org/wiki/Secure_Boot): keys, signing and boot loaders on Gentoo
- [sbctl](https://github.com/Foxboron/sbctl): the Secure Boot key manager used here
- [Epic: Easy Anti-Cheat Linux v2](https://onlineservices.epicgames.com/news/introducing-easy-anti-cheat-linux-v2): the requirements (needs an Epic account to read)
- [CACHYOS-EAC-FINDINGS.md](CACHYOS-EAC-FINDINGS.md): how the CachyOS packages were checked

