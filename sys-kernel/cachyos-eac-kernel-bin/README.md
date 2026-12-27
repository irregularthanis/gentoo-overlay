# Easy Anti-Cheat Linux v2 on Gentoo (`sys-kernel/cachyos-eac-kernel-bin`)

This package installs CachyOS's signed `linux-cachyos-eac` kernel, unmodified, so a Gentoo system can meet Easy Anti-Cheat (EAC) Linux v2's requirements from a **separate boot entry**. Your normal kernel and boot loader stay the default. This page is the end-to-end guide for the four packages involved, with the output to expect at each step.

> **Status: experimental.** On the test machine (Gentoo, 2026-12-03), the EAC entry boots under Secure Boot, passes every `cachyos-eac status` check, and **Fortnite launches with EAC Linux v2** through Heroic and Proton. It's one machine, and Epic's published key list doesn't name the CachyOS EAC CA, so acceptance could change with any EAC update. This project is not affiliated with CachyOS, Epic Games or Gentoo.

## Contents

- [How it works](#how-it-works)
- [Requirements](#requirements)
- [Before you start](#before-you-start)
- [Stage A: install and test-boot the EAC kernel](#stage-a-install-and-test-boot-the-eac-kernel)
- [Stage B: sign your normal boot chain](#stage-b-sign-your-normal-boot-chain)
- [Stage C: enroll keys and enable Secure Boot](#stage-c-enroll-keys-and-enable-secure-boot)
- [Stage D: play](#stage-d-play)
- [Daily use](#daily-use)
- [Updates](#updates)
- [Uninstalling](#uninstalling)
- [Recovery](#recovery)
- [Troubleshooting](#troubleshooting)
- [Package details](#package-details)
- [Maintenance](#maintenance)
- [Further reading](#further-reading)

## How it works

EAC Linux v2 does not load a kernel driver. Instead, it requires a boot that it can trust, checked through the TPM:

- a kernel and modules signed with a key Epic recognizes
- Secure Boot, with that key verifying the boot
- TPM 2.0 with Measured Boot
- an IOMMU
- kernel lockdown in integrity mode
- kexec disabled
- the BPF LSM

CachyOS builds a kernel and a systemd-boot binary for this, both signed with the **CachyOS EAC CA**. This overlay installs them byte for byte, so the signatures stay intact. The boot chain for games is:

```
firmware (Secure Boot, CachyOS EAC CA in db)
  └─ CachyOS-signed systemd-boot  (its own firmware boot entry)
       └─ CachyOS-signed linux-cachyos-eac + an initramfs built on your machine
```

Your normal chain (for example firmware → GRUB → your kernel) gets signed with **your own** key, so it keeps booting with Secure Boot on.

| Package | Role |
|---|---|
| `sys-kernel/cachyos-eac-kernel-bin` (this one) | The signed kernel and its in-tree modules |
| [`sys-boot/systemd-boot-cachyos-signed-bin`](../../sys-boot/systemd-boot-cachyos-signed-bin/README.md) | The CachyOS-signed boot loader |
| [`app-crypt/cachyos-eac-signing-key`](../../app-crypt/cachyos-eac-signing-key/README.md) | The CA certificate to enroll |
| [`app-admin/cachyos-eac-tools`](../../app-admin/cachyos-eac-tools/README.md) | `cachyos-eac`: setup, updates and the `status` check |

## Requirements

- x86-64 UEFI machine with TPM 2.0 (firmware TPM is fine: AMD fTPM, Intel PTT)
- **AMD or Intel GPU.** NVIDIA support is in beta and untested; see [GPU support](#gpu-support).
- No out-of-tree modules needed for booting. DKMS, ZFS and `ryzen_smu` don't load in the EAC entry.
- An ESP (FAT EFI partition) with about 100 MB free: the EAC entry takes about 50 MB, and during an update the old and new kernel are on it side by side
- `sys-apps/kmod` with `zstd`, which is the default
- The ability to change Secure Boot keys in your firmware settings
- **systemd.** On OpenRC, the EAC boot entry works with `USE=-systemd` on `app-admin/cachyos-eac-tools`, but games need Epic's anti-cheat service, which expects systemd; see [Without systemd](../../app-admin/cachyos-eac-tools/README.md#without-systemd) and [#23](https://github.com/irregularthanis/gentoo-overlay/issues/23).
- `sys-apps/flatpak` on the host, or the Steam client running, when the game runs in the Steam Runtime container (Heroic, Steam). Epic's setup uses it to install its service on the host. The test machine has `sys-apps/flatpak`.

The guide is written for **GRUB with Gentoo's `installkernel`** (`USE="grub dracut"`). Other boot loaders need different commands for [stage B](#stage-b-sign-your-normal-boot-chain); see the [Gentoo wiki](https://wiki.gentoo.org/wiki/Secure_Boot).

Tested on: ASUS ROG STRIX X570-I, Ryzen 7 5800X3D, Radeon RX 9070 XT, GRUB 2.16 on a FAT `/boot` that is also the ESP, Windows on a second ESP, sbctl 0.16.

## Before you start

Run everything as root. Paste one block at a time: a pasted block that contains an interactive prompt (like `emerge -a`) will feed the following lines to that prompt.

1. **Find your ESP** and mount it. The packages never mount filesystems or edit `/etc/fstab`.

   ```sh
   lsblk -o NAME,FSTYPE,PARTTYPENAME,MOUNTPOINTS
   mount /dev/<esp> /boot          # or /efi, wherever your boot loader lives
   ```

2. **Windows dual boot:** check BitLocker in Windows (`manage-bde -status C:` in an admin terminal). If protection is on, save the recovery key (`manage-bde -protectors -get C:` or https://account.microsoft.com/devices/recoverykey) before changing Secure Boot keys.

3. **Windows dual boot:** make Windows keep the hardware clock in UTC like Linux. Otherwise every Windows boot shifts the Linux clock by your UTC offset, and wrong time breaks logins and certificate checks in game launchers. In an admin terminal in Windows:

   ```powershell
   reg add "HKLM\SYSTEM\CurrentControlSet\Control\TimeZoneInformation" /v RealTimeIsUniversal /t REG_DWORD /d 1 /f
   ```

## Stage A: install and test-boot the EAC kernel

Secure Boot stays **off**. Nothing here changes your normal boot.

### A1. Install

```sh
echo 'sys-kernel/cachyos-eac-kernel-bin x86-64-v3' > /etc/portage/package.use/cachyos-eac   # AVX2 CPUs; omit for generic x86-64
echo 'app-admin/cachyos-eac-tools -systemd' >> /etc/portage/package.use/cachyos-eac      # OpenRC and other inits only
emerge -av sys-kernel/cachyos-eac-kernel-bin
```

**With an NVIDIA GPU,** run the [NVIDIA package's](../../x11-drivers/cachyos-eac-nvidia-bin/README.md#install) `package.use` and `package.mask` lines after the two `echo` lines above (the first replaces the file) and before the `emerge`, so it installs the NVIDIA modules with the kernel. Otherwise the test boot in A3 has no NVIDIA driver, and possibly no graphical session; a normal reboot goes back to your usual kernel.

Expected: the four `::irregularthanis` packages plus `sbctl`, `sbsigntools`, `tpm2-tools` and their dependencies (five with `USE=nvidia`, plus `nvidia-drivers` at its required version). A warning that `CONFIG_TCG_TPM` is not set comes from `tpm2-tss` checking *your* kernel's sources. It's harmless; the EAC kernel has TPM support.

**Validate:**

```sh
ls /lib/modules/ | grep cachyos-eac          # e.g. 7.3.7-2-cachyos-eac
sbverify --list /lib/modules/*-cachyos-eac/vmlinuz | grep -c '^signature'    # 1
```

### A2. Set up the EAC entry

```sh
cachyos-eac setup
```

Expected:

```
Updated /boot/EFI/cachyos-eac/systemd-bootx64.efi
Building initramfs for 7.3.7-2-cachyos-eac
Updated /boot/<machine-id>/linux-cachyos-eac and loader/entries/cachyos-eac.conf (7.3.7-2-cachyos-eac)
Created firmware boot entry "Easy Anti-Cheat (CachyOS kernel)"
Added 0005 to the end of BootOrder (0002,0000,0005)
Setup done. Enroll the CachyOS EAC CA and enable Secure Boot (see README), then: cachyos-eac boot
```

**Validate:**

```sh
cat /boot/loader/entries/cachyos-eac.conf
efibootmgr | grep -E 'BootOrder|Easy Anti-Cheat'
```

- The loader entry has your `root=` and other options, followed by `lockdown=integrity lsm=landlock,lockdown,yama,integrity,bpf iommu.passthrough=0 intel_iommu=on module.sig_enforce=1 sysctl.kernel.kexec_load_disabled=1`.
- `BootOrder` still starts with your normal entry, and the EAC entry is last.

### A3. Test boot

```sh
cachyos-eac boot        # reboots now, into the EAC entry, once
```

You can also press your firmware's boot menu key (F8 on ASUS, F11/F12 on others) and pick "Easy Anti-Cheat (CachyOS kernel)". Afterwards, a normal reboot goes back to your usual boot loader.

**Validate** in the EAC boot:

```sh
uname -r                # 7.3.7-2-cachyos-eac
mount /dev/<esp> /boot
cachyos-eac status
```

Expected at this stage: every kernel check is `[ OK ]` (the six command-line options, lockdown, BPF LSM, module signatures, kexec, BTF, IOMMU). These fail until stage C:

```
[FAIL] Secure Boot is disabled
[FAIL] CachyOS EAC CA is not enrolled in db
[FAIL] PCR 7 event log does not show the CachyOS EAC CA verifying this boot
```

If you cleared the Secure Boot keys before starting, the firmware is in Setup Mode with no `db` at all: `[FAIL] Firmware is in Setup Mode` and `[FAIL] No Secure Boot db (keys cleared?)` (tools 0.10 and older: `Secure Boot db variable not readable`) appear in place of the `db` line. That's fine; stage C enrolls the keys.

`No TPM 2.0` also fails if your firmware TPM is off; turn it on in the firmware settings. `[WARN] IOMMU group N (AMD GPU) is identity-mapped` is normal for AMD GPUs.

Also check your hardware: network, audio, GPU (`glxinfo -B`), displays and mounts.

## Stage B: sign your normal boot chain

Secure Boot stays **off**. You can do this from either kernel. At the end, your normal entry is ready for Secure Boot.

### B1. Create your keys

```sh
sbctl create-keys
sbctl status
```

Expected: `Secure boot keys created!`, then `Installed: ✓ sbctl is installed`. Back up `/var/lib/sbctl/keys` somewhere private, such as an encrypted USB stick. Anyone with the private key can sign software your firmware will trust.

### B2. Reinstall GRUB for Secure Boot without shim

Without shim, GRUB under Secure Boot won't load modules from disk, so they're built into the EFI image. `--disable-shim-lock` lets the firmware verify the kernel's signature. `--no-nvram` leaves firmware boot entries alone.

```sh
cp /boot/EFI/gentoo/grubx64.efi /boot/EFI/gentoo/grubx64.efi.bak
grub-install --target=x86_64-efi --efi-directory=/boot --bootloader-id=gentoo \
  --no-nvram --disable-shim-lock \
  --modules="part_gpt part_msdos fat ext2 normal boot linux chain configfile echo test \
search search_fs_uuid search_fs_file search_label loadenv gzio all_video efi_gop \
gfxterm gfxterm_background gfxmenu font png jpeg tga regexp probe tpm minicmd sleep \
reboot halt true cat ls keystatus bli gettext efibootnext"
grub-mkconfig -o /boot/grub/grub.cfg
```

`efibootnext` provides the `bootnext` command. GRUB 2.16's `31_efi_bootnext` script uses it to add an "(EFI BootNext)" menu entry for each firmware boot entry, including the EAC one. Picking that entry sets the firmware's `BootNext` and reboots, so the EAC boot itself never runs through GRUB. Adjust `--efi-directory` and `--bootloader-id` to your setup. Add any modules your `grub.cfg` loads with `insmod` that aren't listed. Root on Btrfs, LVM or LUKS needs `btrfs`, `lvm` or `cryptodisk luks2`.

**Validate:**

```
Installing for x86_64-efi platform.
Installation finished. No error reported.
```

`ls -la /boot/EFI/gentoo/` shows the new `grubx64.efi`, about 1.1 MB because the modules are built in, next to the `.bak`.

### B3. Sign GRUB and your kernels

```sh
sbctl sign -s /boot/EFI/gentoo/grubx64.efi
sbctl sign -s /boot/kernel-<version>        # every kernel you want to keep bootable
sbctl list-files
```

Expected: `✓ Signed <file>` for each, and `Signed: ✓ Signed` for each in `list-files`.

The kernel file names here and in B4 are those of `sys-kernel/installkernel` with `USE=systemd`, the default on systemd profiles. On OpenRC (`installkernel` with `USE=-systemd`), kernels are installed as `/boot/vmlinuz-<version>`: sign those instead.

### B4. Sign future kernels automatically

sbctl's own kernel-install hook expects the Boot Loader Specification layout (`<entry>/linux`), not `/boot/kernel-<version>`. Disable it and add one for this layout:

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

**On OpenRC** (`installkernel` with `USE=-systemd`), skip this step. `installkernel` doesn't go through `kernel-install` there: it installs `/boot/vmlinuz-<version>` and runs the hooks in `/etc/kernel/postinst.d` and `/usr/lib/kernel/postinst.d`, where sbctl's own `91-sbctl.install` already signs the installed kernel. The EAC kernel isn't installed through `installkernel`, so that hook never touches it. Check after the next kernel install with `sbctl list-files`.

Gentoo distribution kernels (`sys-kernel/gentoo-kernel`) can sign themselves instead, with `USE=secureboot` and `SECUREBOOT_SIGN_KEY`/`SECUREBOOT_SIGN_CERT`; see the [Gentoo wiki](https://wiki.gentoo.org/wiki/Secure_Boot).

### B5. Validate and reboot

```sh
ESP_PATH=/boot sbctl verify
cachyos-eac status | grep -E 'systemd-boot|vmlinuz'
```

Expected:
- `✓ … is signed` for GRUB and your kernels.
- `✗ … is not signed` for the EAC files (`EFI/cachyos-eac/systemd-bootx64.efi`, `<machine-id>/linux-cachyos-eac/vmlinuz`). That's correct: they carry CachyOS's signature, not yours. **Never `sbctl sign` them.** A second signature makes EAC reject the boot.
- Other `✗` lines for old boot loaders, `.bak` files or GRUB's `core.efi` are harmless. Under Secure Boot they just won't run.
- Both `cachyos-eac status` lines say `CachyOS signature only`.

Reboot. Your usual GRUB menu should appear with no error, and your kernel should boot. If GRUB doesn't start, see [Recovery](#recovery).

## Stage C: enroll keys and enable Secure Boot

### C1. Clear the factory keys (Setup Mode)

In the firmware settings, keep Secure Boot off and clear its keys. On ASUS boards that's Advanced Mode (F7) → Boot → Secure Boot → Key Management → **Clear Secure Boot Keys**. Save and boot your normal entry.

**Validate:**

```sh
sbctl status        # Setup Mode: ✗ Enabled
```

### C2. Enroll keys

```sh
ESP_PATH=/boot sbctl enroll-keys --microsoft --custom
sbctl status
```

Expected:

```
Enrolling keys to EFI variables...
With vendor keys from microsoft...
With custom keys...✓
Enrolled keys to the EFI variables!
...
Vendor Keys:	microsoft custom
```

- `--microsoft` is needed on almost every PC. Windows and most GPU option ROMs are signed by Microsoft. Without these keys, Windows won't boot, and a dedicated GPU may show nothing until Linux starts.
- `--custom` enrolls the CachyOS EAC CA, which `app-crypt/cachyos-eac-signing-key` placed in `/var/lib/sbctl/keys/custom/db/`. Never enroll it as a MOK key.
- Avoid `--firmware-builtin` on ASUS and Gigabyte boards: it can create duplicate entries and Secure Boot violations.
- `Setup Mode` may still read `Enabled` until the next reboot.

**Validate the db:**

```sh
xxd -p /sys/firmware/efi/efivars/db-d719b2cb-3d3a-4596-a3bc-dad00e67656f | tr -d '\n' \
  | grep -qF "$(xxd -p /usr/share/cachyos-eac/cachyos-eac-ca.der | tr -d '\n')" && echo "CachyOS EAC CA enrolled"
```

### C3. Check what Microsoft keys you need (dual boot, GPU)

sbctl 0.17 and newer (Gentoo's stable sbctl is 0.18) include Microsoft's 2023 certificates with the 2011 ones, and `--microsoft` enrolls both. **sbctl 0.16 enrolls only the 2011 certificates**, and files signed only by the 2023 ones won't run under those keys. With sbctl 0.16, check before turning Secure Boot on:

```sh
mkdir -p /mnt/winesp && mount -o ro /dev/<windows-esp> /mnt/winesp
sbverify --list /mnt/winesp/EFI/Microsoft/Boot/bootmgfw.efi | grep issuer
umount /mnt/winesp
```

Expected: an issuer of `Microsoft Windows Production PCA 2011`. If it says `Windows UEFI CA 2023`, update sbctl to 0.17 or newer and enroll the keys again, or enroll that certificate by hand.

The GPU's option ROM is harder to check, because its UEFI driver is stored compressed. The test machine's RX 9070 XT is signed via `Microsoft Corporation UEFI CA 2011`. If your CPU has no integrated graphics, the GPU option ROM is your only display before Linux starts. If it were rejected, you would need to clear the CMOS to get Secure Boot off again; see [Recovery](#recovery).

### C4. Enable Secure Boot

In the firmware, turn Secure Boot on. On ASUS that means setting **OS Type** to **Windows UEFI mode**. Save.

**Validate** in your normal entry:

```sh
sbctl status        # Setup Mode: ✓ Disabled   Secure Boot: ✓ Enabled
```

Then boot Windows once, if you dual boot. Expect a one-time BitLocker prompt if it's on.

### C5. Validate the EAC entry

Boot the EAC entry (firmware boot menu, or `cachyos-eac boot`), then:

```sh
mount /dev/<esp> /boot
cachyos-eac status
```

Expected, all `[ OK ]` except the AMD GPU warning:

```
[ OK ] Secure Boot is enabled
[ OK ] Setup Mode is off
[ OK ] TPM 2.0 present
[ OK ] SHA-256 PCR bank active
[ OK ] CachyOS EAC CA is enrolled in db
[ OK ] /boot/EFI/cachyos-eac/systemd-bootx64.efi: CachyOS signature only
[ OK ] /boot/<machine-id>/linux-cachyos-eac/vmlinuz: CachyOS signature only
[ OK ] The EAC entry boots <version>-cachyos-eac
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
```

The last line is the one that matters most. It reads the firmware's TPM event log, the same evidence EAC checks, and confirms that the CachyOS EAC CA verified this boot.

The AMD GPU warning is expected. The kernel leaves AMD GPUs that support PASID (used by ROCm and shared virtual memory) identity-mapped even with `iommu.passthrough=0`, so the IOMMU translates every device except the GPU. CachyOS's check treats this as a warning too, and it appears on every AMD system. Forcing translation would mean unbinding `amdgpu` and can hurt GPU performance, so leave it.

## Stage D: play

Tested with Heroic (native `games-util/heroic-bin` 2.22.4) and Fortnite.

### D1. Install the launcher and the game

Heroic 2.22.4 or newer is required. The Flathub build may lag behind and needs Epic's helper installed by hand, so the native package is simpler:

```sh
echo 'games-util/heroic-bin ~amd64' > /etc/portage/package.accept_keywords/heroic
emerge -av games-util/heroic-bin
```

Raise the memory map limit. Gentoo keeps the kernel default of 65530. Fortnite under Proton goes over it when leaving a Battle Royale match, and the game crashes on the way back to the lobby. Arch, Fedora and Ubuntu ship 1048576, and SteamOS and CachyOS ship more:

```sh
echo 'vm.max_map_count = 1048576' > /etc/sysctl.d/80-game-compat.conf
sysctl --system
sysctl vm.max_map_count                       # vm.max_map_count = 1048576
```

In Heroic:

1. Log in to Epic.
2. **Settings → Advanced → "Allow installation of games with broken or denied anticheat".** Heroic's anti-cheat list may still mark Fortnite as unsupported, which blocks the install.
3. **Settings → Wine Manager:** download a current GE-Proton, or use Proton Experimental. Plain Wine doesn't work.
4. Install Fortnite into a folder your user can write to. The optional mode packs, such as Save the World and LEGO Fortnite content, aren't needed to play Battle Royale.
5. In the game's settings, select that Proton version.

### D2. First launch

Boot the EAC entry, then check:

```sh
grep -o 'intel_iommu=on' /proc/cmdline        # intel_iommu=on
sysctl vm.max_map_count                       # 1048576 or more
timedatectl                                   # correct local time
cachyos-eac status                            # all [ OK ]
```

Launch Fortnite. On the first launch, EAC's installer asks for your password through polkit, so a polkit authentication agent must be running in your session. It installs:

- `/usr/local/bin/easyanticheat_eos`
- `/usr/lib/systemd/system/easyanticheat_eos.service` and `.socket`

**Validate:**

```sh
systemctl status easyanticheat_eos.socket --no-pager | head -3
```

Expected: `Active: active (listening)`. The socket starts the anti-cheat service when a protected game launches, and it stops again with the game.

If the game shows **"This game requires iommu.passthrough=0 and intel_iommu=on at boot"**, the running boot is missing `intel_iommu=on`, which EAC requires even on AMD. See [Troubleshooting](#troubleshooting).

## Daily use

- **Normal boot:** just boot. Your usual boot loader is still first in `BootOrder`.
- **To play:** pick "Easy Anti-Cheat (CachyOS kernel)" in the firmware boot menu, "Easy Anti-Cheat (CachyOS kernel) (EFI BootNext)" in the GRUB menu (GRUB 2.16+, with `efibootnext` built in), or run `cachyos-eac boot` from Linux. All three start a fresh boot straight into the EAC entry.
- **Mount the ESP before updates** when it isn't in fstab. The ebuilds warn if they couldn't update the EAC entry.

## Updates

- **The EAC kernel:** see [Updating the EAC kernel](#updating-the-eac-kernel) below.
- **Your own kernels:** `make install` runs `installkernel`, which copies the kernel to `/boot`, regenerates `grub.cfg` and, through the B4 hook, signs it. Check with `sbctl list-files`. A kernel copied by hand needs `sbctl sign -s`.
- **GRUB:** a `sys-boot/grub` update doesn't change the EFI image; only `grub-install` does. If you re-run it, use the B2 command, then `sbctl sign-all`.
- **Firmware keys** don't need to change for any of these.

### Updating the EAC kernel

New CachyOS releases reach the overlay through a pull request a day or so after CachyOS publishes all their builds. Then, as root:

```sh
mount /dev/<esp> /boot                 # so the EAC entry can be updated
emaint sync -r irregularthanis
emerge -uDN @world
cachyos-eac status                     # "The EAC entry boots <new version>"
emerge --depclean                      # removes the previous EAC kernel
```

What happens:

1. Each release is its own slot, so the new kernel installs next to the old one.
2. The new kernel's ebuild runs `cachyos-eac sync <new version>`. That copies the new kernel to the ESP, rebuilds the initramfs and points the EAC entry at it. The old kernel stays installed, so you can switch back with `cachyos-eac sync <old version>`. With an NVIDIA GPU, that only holds while both releases use the same `nvidia-drivers` version (see below).
3. `emerge --depclean` removes the old slot. Before it does, the ebuild warns if the EAC entry still boots that version, or if the ESP isn't mounted so it can't check. Afterwards it deletes `/lib/modules/<old version>`, which Portage itself never deletes (see [Package details](#package-details)). If you're running the EAC kernel being removed, its files stay and it prints the `rm -r` command to run after booting another kernel.

systemd-boot and the CA certificate have one slot each. They're simply replaced, and systemd-boot's ebuild updates its copy on the ESP (`cachyos-eac sync-loader`).

**If the ESP wasn't mounted during the update,** the entry still boots the old kernel. Mount the ESP and run `cachyos-eac sync` **before** `emerge --depclean`. Otherwise depclean deletes the modules of the kernel the entry boots, and the EAC boot fails. `cachyos-eac status` reports this case as `The EAC entry boots <version>, which is no longer installed`. `cachyos-eac sync` fixes it as long as any EAC kernel is installed.

**With an NVIDIA GPU,** a new kernel is only useful once its matching [`cachyos-eac-nvidia-bin`](../../x11-drivers/cachyos-eac-nvidia-bin/README.md) is installed. That can lag behind: CachyOS may build against an `nvidia-drivers` version Gentoo doesn't have yet. Two things protect you:

- **`USE=nvidia` on the kernel** (recommended for NVIDIA users) makes each kernel version require its NVIDIA modules. When they aren't available, `emerge` stops with an error naming the missing package instead of installing the kernel. When CachyOS hasn't published them at all yet, the overlay adds the kernel anyway, with `NVIDIA_MODULES=0` in its ebuild: with `USE=nvidia` it then stops before building, saying so; `USE=-nvidia` installs it. A later bump adds the NVIDIA ebuild and sets `NVIDIA_MODULES=1`. To update everything else in the meantime, mask the new kernel version, e.g. `echo '>=sys-kernel/cachyos-eac-kernel-bin-<new version>' >> /etc/portage/package.mask/cachyos-eac`, and remove the mask once the driver arrives.
- **`cachyos-eac sync` refuses** to move the entry from a kernel with NVIDIA modules to one without, and keeps the current kernel. `cachyos-eac sync <version> --force` switches anyway.

**When the new release moves to another `nvidia-drivers` version,** the old and new kernels can't stay installed together. Each `cachyos-eac-nvidia-bin` version requires its exact `nvidia-drivers`, and only one `nvidia-drivers` can be installed. `emerge -uDN @world` then stops on a conflict with the installed `cachyos-eac-nvidia-bin-<old version>`, or skips the new kernel. Remove the old versions first, then update:

```sh
emerge -a --depclean =x11-drivers/cachyos-eac-nvidia-bin-<old version> =sys-kernel/cachyos-eac-kernel-bin-<old version>
emerge -uDN @world                     # the new kernel, its NVIDIA modules and nvidia-drivers
cachyos-eac status
```

Between the two commands the EAC entry boots a removed kernel, so don't boot it until the update has finished. Your normal boot is unaffected. Do this from your normal kernel: when you're running the EAC kernel being removed, its files are kept until you delete them by hand. After the update, switching back to the old release isn't possible, as its NVIDIA modules would need the old driver.

### Cleaning old kernels with eclean-kernel

`app-admin/eclean-kernel` needs care once the EAC entry exists:

- **Pass `-L std` if your normal kernels are `/boot/kernel-<version>`** (GRUB, as in this guide). The EAC entry creates `<ESP>/loader/entries/`. eclean-kernel looks for a `loader` directory in `/boot/EFI`, `/boot/efi`, `/boot` and `/efi`, so wherever the ESP is mounted, its automatic layout detection then picks the Boot Loader Specification layout, finds none of your `/boot/kernel-<version>` images, and aborts with `No vmlinuz found`. `-L std` makes it read `/boot` the classic way. To make that permanent, put the options in `/etc/xdg/eclean-kernel.rc`, which eclean-kernel reads before its command line: `echo '-L std -A' > /etc/xdg/eclean-kernel.rc`. Keep the `-A`: without it, a bare `eclean-kernel` deletes the EAC kernel (next point) without asking.
- **If your normal kernels use the Boot Loader Specification layout or UKIs** (systemd-boot, or `installkernel` with `USE=uki`), don't pass `-L std`: the automatic detection is right for them. It then also reads the EAC entry's directory, `<ESP>/<machine-id>/linux-cachyos-eac/`, as a kernel named `linux-cachyos-eac`. Its files are `vmlinuz` and `initramfs`, not `linux` and `initrd`, so that "kernel" has no image and is stray as well: a run that doesn't ask deletes the EAC entry's kernel and initramfs from the ESP. The EAC kernel is then listed twice, and the same rule applies to both.
- **Keep it away from the EAC kernel.** eclean-kernel doesn't know that `/lib/modules/<version>-cachyos-eac` belongs to a package. Its image is in the modules directory, not `/boot`, so it shows up as a stray kernel without a `vmlinuz`. Stray kernels are removed by **every** run that doesn't ask, with or without `-n`: a bare `eclean-kernel -L std` deletes the EAC modules, and the EAC kernel then can't load its modules: `/boot` (vfat) doesn't mount and the EAC boot fails. Only run it with `-p` (preview) or `-A` (ask), and answer no for the EAC kernel.

```sh
eclean-kernel -L std -n 2 -p      # preview; the EAC kernel is always listed
eclean-kernel -L std -n 2 -A      # ask per kernel; answer no for *-cachyos-eac (and linux-cachyos-eac)
```

Without `-L std` (Boot Loader Specification or UKI kernels), the same commands without it.

Remove old EAC kernel versions with Portage instead, naming the exact version: `emerge -a --depclean =sys-kernel/cachyos-eac-kernel-bin-<old version>`. Without a version, `--depclean sys-kernel/cachyos-eac-kernel-bin` selects every installed version, the current one included, because a package named on the command line isn't protected by the world file. If eclean-kernel deleted the EAC modules, reinstall the version the entry boots, `emerge -1 =sys-kernel/cachyos-eac-kernel-bin-<version>`, before rebooting; `cachyos-eac status` then shows the entry's kernel as installed again. The NVIDIA modules were in the same directory, so with [`cachyos-eac-nvidia-bin`](../../x11-drivers/cachyos-eac-nvidia-bin/README.md) installed, reinstall it as well: `emerge -1 =x11-drivers/cachyos-eac-nvidia-bin-<version>`. If it deleted the EAC entry's kernel and initramfs on the ESP, `cachyos-eac sync <version>` writes them again.

## Uninstalling

Remove the EAC entry **before** the packages: once `app-admin/cachyos-eac-tools` is gone, nothing can remove it, and the firmware entry would stay in the boot menu, pointing at a kernel whose modules are deleted. From your normal kernel, as root:

```sh
mount /dev/<esp> /boot          # if your ESP isn't mounted
cachyos-eac remove              # "Removed the EAC files and firmware entry"
emerge -a --depclean sys-kernel/cachyos-eac-kernel-bin x11-drivers/cachyos-eac-nvidia-bin \
  sys-boot/systemd-boot-cachyos-signed-bin app-crypt/cachyos-eac-signing-key app-admin/cachyos-eac-tools
```

`cachyos-eac remove` deletes only what `setup` and `sync` created: the EAC kernel and initramfs on the ESP, the signed systemd-boot under `EFI/cachyos-eac/`, `loader/entries/cachyos-eac.conf` (and `loader/` itself if nothing else is in it), and the firmware boot entry. The packages' ebuilds then remove the kernel modules.

What stays:

- **The CachyOS EAC CA in the firmware's `db`**, and your own keys from stage C. Your normal boot keeps working with Secure Boot on. To take the CA out, clear the keys in the firmware (Setup Mode, as in C1) and enroll again without it: `sbctl enroll-keys --microsoft`.
- **`/etc/cachyos-eac.conf`**, if you changed it: Portage keeps changed configuration files. Delete it by hand.
- The lines for these packages in `/etc/portage/package.accept_keywords`, `package.use` and `package.mask`.

## Recovery

- **Something doesn't boot with Secure Boot on:** turn Secure Boot off in the firmware (on ASUS, OS Type → Other OS). Everything boots as before. Nothing on disk changes.
- **No display at all after enabling Secure Boot** (usually a dedicated GPU whose option ROM isn't covered by the enrolled keys): clear the CMOS with the board's jumper or button, or by removing the battery. This resets Secure Boot to the factory state.
- **New GRUB doesn't start** (stage B): boot the EAC entry from the firmware boot menu, then `cp /boot/EFI/gentoo/grubx64.efi.bak /boot/EFI/gentoo/grubx64.efi`.
- **Lost `/var/lib/sbctl/keys`:** files you already signed keep booting, but you can't sign new ones. Clear the Secure Boot keys in the firmware, then repeat B1, B3 and C2.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| The EAC entry is missing from the firmware's one-time boot menu | Some firmware (ASUS/AMI) only lists `BootOrder` entries. `cachyos-eac setup` (tools 0.4 or newer) adds it at the end. Re-run it. |
| `cachyos-eac: no mounted ESP found` | Mount the ESP at `/efi`, `/boot/efi` or `/boot`, or set `ESP=` in `/etc/cachyos-eac.conf`. With tools 0.7 or older, this also happens when the ESP is mounted several times on the same mount point (each repeated `mount` stacks another); update to 0.8 or `umount` the extra mounts. |
| sbctl: `failed to find EFI system partition` | The ESP's partition type isn't "EFI System" (`lsblk -o NAME,PARTTYPENAME`). Prefix sbctl commands with `ESP_PATH=/boot`, or change the type: `sgdisk -t <n>:ef00 /dev/<disk>`. |
| GRUB: `error: file '/grub/x86_64-efi/efi_uga.mod' not found`, then "press any key" | `grub.cfg` was generated by an older GRUB. Run `grub-mkconfig -o /boot/grub/grub.cfg`. |
| `status`: `… N signatures, EAC needs the CachyOS signature only` | Something re-signed an EAC file, often an sbctl hook. Run `cachyos-eac sync` and `cachyos-eac sync-loader` to restore clean copies, and remove those files from sbctl's list (`sbctl remove-file <path>`). |
| `status`: `CachyOS EAC CA is not enrolled in db` with tools 0.5 or older | A tool bug. Update to `cachyos-eac-tools-0.6`. |
| Clock is hours off after booting Windows | Set `RealTimeIsUniversal` in Windows ([Before you start](#before-you-start)), then in Linux sync once with `ntpd -gq` (or `chronyc makestep`) and run `hwclock --systohc --utc`. |
| Game: "This game requires iommu.passthrough=0 and intel_iommu=on at boot" | The running boot lacks `intel_iommu=on`, even on AMD. Update to tools 0.7 or newer, run `cachyos-eac sync`, and reboot into the EAC entry. `grep intel_iommu=on /proc/cmdline` must match. |
| Fortnite closes or freezes when leaving a Battle Royale match for the lobby (Creative is fine) | `vm.max_map_count` is at the kernel default of 65530. With `PROTON_LOG=1`, `~/steam-0.log` ends with `create_view: Assertion '!((UINT_PTR)base & host_page_mask)' failed`. Raise the limit as in [D1](#d1-install-the-launcher-and-the-game). The freeze is systemd-coredump saving the crash dump. |
| `status`: `intel_iommu=on missing from the command line` | The EAC entry was set up with tools 0.6 or older. Run `cachyos-eac sync` with the ESP mounted, then reboot into the entry. |
| `status`: `The EAC entry boots <version>, which is no longer installed` | The kernel the entry boots was removed, usually by `emerge --depclean` while the ESP wasn't mounted. Mount the ESP and run `cachyos-eac sync`. |
| `status`: `A newer EAC kernel is installed (…)` | The ESP wasn't mounted during the update, or the NVIDIA guard kept the entry on the old kernel (the warning says which). Mount the ESP and run `cachyos-eac sync`, or install the matching `cachyos-eac-nvidia-bin` first. |
| `cachyos-eac sync`: `the EAC entry boots …, which has NVIDIA modules, but … has none` | The new kernel's NVIDIA modules aren't installed. Install `x11-drivers/cachyos-eac-nvidia-bin` of the same version. If Gentoo lacks the `nvidia-drivers` version it needs, wait for it; `--force` switches without NVIDIA modules. |
| `emerge`: no ebuilds to satisfy `~x11-drivers/cachyos-eac-nvidia-bin-<version>` or `~x11-drivers/nvidia-drivers-<version>` | `USE=nvidia` stopped a kernel update because its NVIDIA modules or driver aren't available yet. Mask the new kernel version until they are; see [Updating the EAC kernel](#updating-the-eac-kernel). |
| `emerge`: `CachyOS hasn't published NVIDIA modules for kernel <version> yet` | The overlay has this kernel, but not its NVIDIA modules yet. Mask the new kernel version until a bump adds them, or install it with `USE=-nvidia` if you don't need the NVIDIA driver; see [Updating the EAC kernel](#updating-the-eac-kernel). |
| eclean-kernel: `No vmlinuz found … Aborting` | Its layout detection switched to BLS because of `<ESP>/loader/entries/`. Use `eclean-kernel -L std`; see [Cleaning old kernels with eclean-kernel](#cleaning-old-kernels-with-eclean-kernel). |
| The EAC kernel panics early, unable to mount the root filesystem, with `uefi="yes"` in `dracut.conf` | Tools 0.10 and older let dracut write a unified kernel image as the EAC initramfs. Update to `cachyos-eac-tools-0.11` and run `cachyos-eac sync`. |
| `cachyos-eac setup` or `sync`: `no root= in the command line; set CMDLINE= in /etc/cachyos-eac.conf` | The running command line has no `root=` (GPT root auto-discovery, or genkernel's `real_root=`), so the EAC entry wouldn't find its root filesystem. Set `CMDLINE=` in `/etc/cachyos-eac.conf` to a command line with `root=`, then run the command again. Tools 0.11 and older wrote the entry anyway, with an empty `options` line: if `/proc/cmdline` has no `root=`, check `options` in `loader/entries/cachyos-eac.conf` on the ESP, update to 0.12, set `CMDLINE=` as above, and run `cachyos-eac sync`. |
| `cachyos-eac boot`: `systemctl: command not found` | The system doesn't use systemd. Set `USE=-systemd` on `app-admin/cachyos-eac-tools`; see [Without systemd](../../app-admin/cachyos-eac-tools/README.md#without-systemd). |
| Two firmware entries start `\EFI\cachyos-eac\systemd-bootx64.efi` | An earlier manual setup made one, and tools 0.10 or older added their own. Keep one: `efibootmgr` lists them; delete the other with `efibootmgr -b <number> -B`. Tools 0.11 reuse an existing entry. |
| Heroic: "Easy Anti-Cheat service operation failed in a Steam Runtime container. Ensure that the host either has Flatpak installed or the Steam client running." | Epic's setup can't reach the host from the game's container to install its service. Install `sys-apps/flatpak` (Epic's setup uses `flatpak-spawn --host`) or start the Steam client, then launch the game again. |
| "Easy Anti-Cheat requires a Linux system that uses a current version of systemd." | The system doesn't run systemd. Epic's anti-cheat service needs it; see [#23](https://github.com/irregularthanis/gentoo-overlay/issues/23). |
| `ryzen_smu`, ZFS or another module is missing in the EAC boot | Out-of-tree modules are unsigned and can't load. Use the normal entry for anything that needs them. |

## Package details

- Installs to `/lib/modules/<version>-cachyos-eac/` (kernel image `vmlinuz` plus modules), byte-identical to CachyOS's package. `RESTRICT="strip binchecks"`, no recompression.
- One slot per CachyOS release, so versions install side by side.
- `USE=x86-64-v3` selects CachyOS's x86-64-v3 build (AVX2: Intel Haswell, AMD Zen and newer). CachyOS doesn't build every release for x86-64-v3: for a release its x86-64-v3 repository skipped, the ebuild's `V3_REPO` is `x86_64/cachyos` and `USE=x86-64-v3` installs the generic build of that version, and says so when it is installed (the NVIDIA package does the same, so the modules always match the kernel). The same happens to an ebuild already in the overlay when CachyOS later deletes its x86-64-v3 build: its x86-64-v3 repository has moved on to a release the generic repository doesn't have yet, so that build is gone for good. Both builds carry the CachyOS EAC CA's signature, and the difference in speed is small: the kernel can't use AVX2 in most of its code, and the code that can (crypto, RAID, checksums) picks its AVX2 version at boot in both builds. The overlay follows the generic repository's releases: one that only the x86-64-v3 repository has is not added, and the overlay moves on with the next release the generic repository gets.
- `USE=nvidia` requires `x11-drivers/cachyos-eac-nvidia-bin` of the same version and build, so the kernel isn't installed before its NVIDIA modules are available. A kernel the bump added before CachyOS published its NVIDIA modules has `NVIDIA_MODULES=0`: no such dependency, and `pkg_pretend` stops `USE=nvidia` with an explanation until a later bump sets it to 1. See [Updating the EAC kernel](#updating-the-eac-kernel).
- `pkg_postinst` runs `depmod`, then `cachyos-eac sync` if the EAC entry is set up and its ESP is mounted, or warns if the ESP isn't mounted. With `USE=nvidia`, the NVIDIA package's `pkg_postinst` does the sync instead, once the modules are in place. A reinstall at the same version is the exception: the NVIDIA package isn't reinstalled with it, so the kernel syncs itself and asks for the NVIDIA package to be reinstalled too, because the build can change at the same version (see `USE=x86-64-v3` above).
  - Neither package moves the entry back to an older kernel: when the entry already boots a newer installed EAC kernel, as when an older installed slot is rebuilt after a USE change, it is kept, and the message says how to switch by hand (`cachyos-eac sync <version>`).
  - Before setup, both packages point to this guide, also with `USE=nvidia`.
  - Installed into another root (`emerge --root`), they run `depmod` there and leave the EAC entry alone: it belongs to the running system. `pkg_prerm` skips its check of the entry then too.
- `pkg_prerm` warns when the version being removed is the one the EAC entry boots, or when the ESP isn't mounted and it can't check. Its advice names the newest other installed EAC kernel (`cachyos-eac sync <version>`): when the removed kernel is the running one, `pkg_postrm` keeps its files, and a plain `cachyos-eac sync` would pick it again.
- `pkg_postrm` deletes `/lib/modules/<version>-cachyos-eac`. Gentoo profiles set `UNINSTALL_IGNORE="/lib/modules/* /usr/lib/modules/*"`, so Portage never deletes files there, and Gentoo's own `gentoo-kernel-bin` leaves its modules behind. This package deletes them, because that directory holds only CachyOS's files and the NVIDIA modules that belong to the same version. It skips a reinstall of the same version and the running kernel; for the running kernel it prints the `rm -r` command to run later. It also removes `/lib/modules` if that's left empty.
- Versions follow CachyOS's mirror: `scripts/bump.py` adds new releases, and `--prune` drops ebuilds whose files CachyOS no longer serves.

### GPU support

AMD and Intel GPUs work, because their drivers are part of the kernel.

**NVIDIA (beta, untested):** Gentoo's `nvidia-drivers` builds its modules locally, so they're unsigned and won't load under `module.sig_enforce=1`. [`x11-drivers/cachyos-eac-nvidia-bin`](../../x11-drivers/cachyos-eac-nvidia-bin/README.md) installs CachyOS's signed NVIDIA modules for the EAC kernel instead. They must match the EAC kernel build exactly, and `nvidia-drivers` must be exactly the version CachyOS built them for. The versions for the current kernel are in that package's README. Nobody has booted them on Gentoo yet, so read that package's README first. NVIDIA users should set `USE=nvidia` on this package; see [Updating the EAC kernel](#updating-the-eac-kernel).

## Maintenance

This covers the four packages repackaged from CachyOS (this one, [`systemd-boot-cachyos-signed-bin`](../../sys-boot/systemd-boot-cachyos-signed-bin/README.md), [`cachyos-eac-signing-key`](../../app-crypt/cachyos-eac-signing-key/README.md) and [`cachyos-eac-nvidia-bin`](../../x11-drivers/cachyos-eac-nvidia-bin/README.md)) and the [`cachyos-eac`](../../app-admin/cachyos-eac-tools/README.md) tool, which share one bump workflow and one CI.

**Following CachyOS.** A [daily workflow](../../.github/workflows/cachyos-eac-bump.yml) runs `scripts/bump.py --prune`:

- It adds each package's ebuild for a CachyOS release once all of that package's files are on the mirror: the kernel's generic and x86-64-v3 builds, both NVIDIA variants in both builds. The kernel doesn't wait for its NVIDIA modules: if their files aren't there yet, the kernel is added with `NVIDIA_MODULES=0` (no dependency on the NVIDIA ebuild, and `USE=nvidia` stops in `pkg_pretend`), and the run that adds the NVIDIA ebuild sets it to 1. If they haven't come three days after the kernel's build, that is reported (below): by the NVIDIA package as a stuck release when CachyOS has a NVIDIA package of that version, otherwise by the kernel.
- If CachyOS's x86-64-v3 repository skipped the release (it already has a newer kernel), the new ebuilds set `V3_REPO` to the generic repository, so `USE=x86-64-v3` installs the generic build of that version instead of the overlay waiting forever.
- If CachyOS deletes the x86-64-v3 build of the overlay's newest release (its x86-64-v3 repository moved on to a release the generic one doesn't have yet), it switches that release's kernel and NVIDIA ebuilds to the generic repository in place. The kernel's file decides for both, so they always switch together. The Manifest entries of the `-x86-64-v3` distfiles get the generic files' size and hashes, because the workflow keeps existing entries without downloading them again. The next release goes back to the x86-64-v3 repository.
- Releases are followed from the generic repository, so one that only the x86-64-v3 repository has is never added.
- It updates the versions in the [package table](../../README.md#packages) and the `nvidia-drivers` versions in the NVIDIA package's README.

The workflow then regenerates the Manifests and metadata cache in a Gentoo container and checks that the new kernel and systemd-boot carry only the CachyOS EAC CA's signature (CA fingerprint pinned). It runs pkgcheck and the tests, opens a pull request with a table of the old and new versions, and starts the [CachyOS EAC CI](../../.github/workflows/cachyos-eac-ci.yml) on it. Nothing is merged automatically. Run by hand with **verify**, it re-downloads every package file and checks all Manifests and signatures.

**When something is wrong**, the daily run fails and GitHub emails it:

- a package's newest version can no longer be downloaded;
- a CachyOS release has stayed incomplete on the mirror for more than three days;
- a package has gone from CachyOS's repository;
- a systemd-boot version isn't of the form `<systemd version>_<n>-<release>` the ebuild's version is mapped from;
- a new NVIDIA ebuild can't take its exact `nvidia-drivers` versions from CachyOS's module packages;
- the [package table](../../README.md#packages) has no row for one of the packages, so its version wasn't updated;
- the NVIDIA package's README has no `nvidia-drivers` versions table or kernel line to update;
- a new version maps to an ebuild version that sorts below the newest one the overlay has, so Portage would never install it;
- a version in CachyOS's repository database isn't a version (digits, dots and underscores, then `-<release>`), so it is not written into an ebuild;
- the newest kernel's NVIDIA modules stayed unpublished for more than three days after CachyOS built it, while the NVIDIA package isn't at that kernel version.

A complete release still gets its pull request first, as a draft; a bump pull request that is already open is turned into one. A later run without problems leaves it a draft: mark it ready for review by hand. `bump.py` exits with status 3 in these cases. Details: [Checks in the bump workflow](../../scripts/tests/README.md#checks-in-the-cachyos-bump-workflow).

**By hand:** `scripts/bump.py [--dry-run] [--prune]` adds ebuilds for new releases. `--prune` removes ebuilds whose package files CachyOS no longer serves, but never the newest one, and stops on any mirror error instead of treating it as "file gone". Then regenerate the Manifest and the package's metadata cache entries as in [AGENTS.md, step 7](../../AGENTS.md#7-manifest-and-metadata-cache): run plainly, `egencache` regenerates the synced copy in `/var/db/repos/irregularthanis` on a machine with the overlay enabled, not your checkout.

**Tests.** The [CachyOS EAC CI](../../.github/workflows/cachyos-eac-ci.yml) runs on pushes and pull requests that change these packages, `cachyos-eac`, `bump.py` or their tests:

- `test_bump.py`: `bump.py`, offline.
- `test_cachyos_eac.sh`: the tool's command line handling, signature check and `status`, against CachyOS's real files and test certificates.
- shellcheck and pkgcheck.
- On pull requests, `test_install.sh` in a Gentoo container: installs the packages, checks them, removes them, runs depclean and checks that nothing is left.
- On pull requests, `test_vm_boot.sh` (job **Boot test (VM, USE=systemd)**): boots the installed EAC entry in a virtual machine with Secure Boot and runs `cachyos-eac status` there.

What each test checks and how to run them: [scripts/tests/README.md](../../scripts/tests/README.md).

## Further reading

- [FINDINGS.md](FINDINGS.md): how the CachyOS packages, signatures and checks were verified
- [CachyOS wiki: Easy Anti-Cheat (Linux v2)](https://wiki.cachyos.org/configuration/easy_anti_cheat/): the upstream setup this follows
- [Gentoo wiki: Secure Boot](https://wiki.gentoo.org/wiki/Secure_Boot)
- [sbctl](https://github.com/Foxboron/sbctl)
- [Epic: Easy Anti-Cheat Linux v2](https://onlineservices.epicgames.com/news/introducing-easy-anti-cheat-linux-v2) (needs an Epic account)
