# irregularthanis Gentoo overlay

irregularthanis's personal Gentoo overlay.

## Contents

- [Enabling the overlay](#enabling-the-overlay)
- [Packages](#packages)
- [Maintenance](#maintenance)
- [License](#license)

## Enabling the overlay

```sh
eselect repository add irregularthanis git https://github.com/irregularthanis/gentoo-overlay.git
emaint sync -r irregularthanis
```

All packages are keyworded `~amd64`.

## Packages

| Package | Version | Summary |
|---|---|---|
| [`sys-kernel/cachyos-eac-kernel-bin`](#sys-kernelcachyos-eac-kernel-bin) | 7.3.7_p2 | CachyOS kernel signed for Easy Anti-Cheat Linux v2 |
| [`sys-boot/systemd-boot-cachyos-signed-bin`](#sys-bootsystemd-boot-cachyos-signed-bin) | 262.2.1_p1 | systemd-boot signed by CachyOS |
| [`app-crypt/cachyos-eac-signing-key`](#app-cryptcachyos-eac-signing-key) | 1_p2 | CachyOS EAC CA certificate |
| [`app-admin/cachyos-eac-tools`](#app-admincachyos-eac-tools) | 0.4 | Sets up and checks the EAC boot entry |

### Easy Anti-Cheat (CachyOS EAC kernel)

These four packages let you play Easy Anti-Cheat Linux v2 games, such as Fortnite, from a separate boot entry. Your normal kernel and boot entry stay as they are. EAC Linux v2 only accepts kernels signed with a key it recognizes, so these packages install CachyOS's signed EAC kernel and boot loader unmodified. Every file stays byte-identical to CachyOS's, so the signatures remain valid.

They are experimental and not affiliated with CachyOS, Epic Games or Gentoo. Read [CACHYOS-EAC.md](CACHYOS-EAC.md) before installing them: setting them up involves Secure Boot and firmware key changes. The investigation behind them is in [CACHYOS-EAC-FINDINGS.md](CACHYOS-EAC-FINDINGS.md).

> **GPU support:** AMD and Intel GPUs work, because their drivers are part of the kernel. **NVIDIA's driver is not supported yet.** Its modules are built outside the kernel, and the EAC kernel only loads modules CachyOS signed. NVIDIA users would get `nouveau` or no display in the EAC entry. CachyOS publishes signed NVIDIA modules for each EAC kernel, but they need a `nvidia-drivers` version that matches exactly. Support may be added later as an untested package; see [CACHYOS-EAC.md](CACHYOS-EAC.md#caveats).

Install the kernel package, which pulls in the other three:

```sh
emerge sys-kernel/cachyos-eac-kernel-bin
```

#### sys-kernel/cachyos-eac-kernel-bin

CachyOS's `linux-cachyos-eac` kernel and its in-tree modules, installed unmodified to `/lib/modules/<version>-cachyos-eac/`. The kernel and the CachyOS-signed systemd-boot carry a single CachyOS signature. All modules are signed when the kernel is built, and the kernel only loads signed modules.

- Each CachyOS release is its own slot, so several versions can be installed side by side.
- `USE=x86-64-v3` installs CachyOS's build for x86-64-v3 CPUs (AVX2: Intel Haswell, AMD Zen and newer). Without it, you get the generic x86-64 build.
- After installation, it runs `depmod`. If the EAC entry is already set up, it also runs `cachyos-eac sync` to rebuild the initramfs and update the copy on the ESP.
- Out-of-tree and DKMS modules (NVIDIA, ZFS, VirtualBox, `ryzen_smu`, etc.) do not load under this kernel.

#### sys-boot/systemd-boot-cachyos-signed-bin

The systemd-boot EFI binary signed by CachyOS, installed to `/usr/lib/cachyos-eac/systemd-bootx64.efi.signed`. The firmware starts it from its own boot entry, and it starts the EAC kernel. GRUB, rEFInd and Limine cannot be used here, because EAC checks which key verified the whole boot chain. If the EAC entry is already set up, updating the package also updates the copy on the ESP.

#### app-crypt/cachyos-eac-signing-key

The CachyOS EAC CA certificate, which the firmware uses to verify the kernel and boot loader. The ebuild checks its SHA-256 fingerprint. It installs the certificate to `/usr/share/cachyos-eac/` and to sbctl's custom db key directory, `/var/lib/sbctl/keys/custom/db/`. Nothing is enrolled automatically: you add it to the Secure Boot db yourself with `sbctl`. Never enroll it as a MOK key.

#### app-admin/cachyos-eac-tools

`cachyos-eac` manages the EAC boot entry. It never changes firmware keys.

| Command | What it does |
|---|---|
| `cachyos-eac setup` | Copies the signed systemd-boot, the kernel and a dracut-built initramfs to the ESP. Writes the loader entry with the EAC kernel options and adds a firmware boot entry at the end of `BootOrder`, so your normal boot stays the default and the entry appears in firmware boot menus that only list `BootOrder` entries (e.g. ASUS). |
| `cachyos-eac sync [version]` | Rebuilds the initramfs for the newest (or given) EAC kernel and updates the ESP copy. |
| `cachyos-eac sync-loader` | Updates the signed systemd-boot on the ESP. |
| `cachyos-eac boot` | Sets `BootNext` to the EAC entry and reboots, for one boot. |
| `cachyos-eac status` | Checks the current boot against EAC Linux v2's requirements: Secure Boot, Setup Mode, TPM 2.0, the CA in db, single CachyOS signatures, the kernel command line, lockdown, BPF LSM, module signature enforcement, kexec, BTF, IOMMU and the PCR 7 event log. |
| `cachyos-eac remove` | Removes the EAC files from the ESP and deletes the firmware entry. |

Settings are in `/etc/cachyos-eac.conf`: the ESP mount point (`ESP`), where on the ESP the EAC kernel goes (`KERNEL_DIR`, see [CACHYOS-EAC.md](CACHYOS-EAC.md#where-the-eac-kernel-goes)), the base kernel command line (`CMDLINE`) and extra dracut arguments (`DRACUT_ARGS`).

## Maintenance

- `scripts/bump.py [--dry-run] [--prune]` adds ebuilds for new CachyOS EAC releases. With `--prune`, it removes ebuilds whose package files are no longer on the CachyOS mirror.
- Bug reports: [GitHub issues](https://github.com/irregularthanis/gentoo-overlay/issues).

## License

The ebuilds and scripts are licensed under GPL-2.0, like Gentoo itself. Repackaged binaries keep their upstream licenses.
