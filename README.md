# irregularthanis Gentoo overlay

irregularthanis's personal Gentoo overlay. Each package has its own README in its directory. This page lists them and the guides that span several packages.

## Contents

- [Enabling the overlay](#enabling-the-overlay)
- [Updating only this overlay's packages](#updating-only-this-overlays-packages)
- [Packages](#packages)
- [Guides](#guides)
- [Maintenance](#maintenance)
- [Credits](#credits)
- [License](#license)

## Enabling the overlay

The overlay is in Gentoo's [overlay list](https://repos.gentoo.org/), so `eselect repository` knows it by name:

```sh
eselect repository enable irregularthanis
emaint sync -r irregularthanis
```

If you added it earlier with `eselect repository add` and the GitHub URL, nothing needs to change: `eselect repository list` shows it as enabled (`*`), the same as `enable` would.

All packages are keyworded `~amd64`. For the CachyOS EAC packages (the [EAC guide](sys-kernel/cachyos-eac-kernel-bin/README.md)), accept them from this overlay:

```sh
cat > /etc/portage/package.accept_keywords/irregularthanis <<'EOF'
app-admin/cachyos-eac-tools::irregularthanis ~amd64
app-crypt/cachyos-eac-signing-key::irregularthanis ~amd64
sys-boot/systemd-boot-cachyos-signed-bin::irregularthanis ~amd64
sys-kernel/cachyos-eac-kernel-bin::irregularthanis ~amd64
x11-drivers/cachyos-eac-nvidia-bin::irregularthanis ~amd64
EOF
```

The overlay also carries patched builds of three Gentoo packages: [gentoo-sources](sys-kernel/gentoo-sources/README.md), [xfce4-settings](xfce-base/xfce4-settings/README.md) and [openrgb-plugin-effects](app-misc/openrgb-plugin-effects/README.md). Their versions are higher than Gentoo's, so accepting one replaces Gentoo's build on the next `emerge -uDN @world`. Each has its own accept line in its README, so nobody gets a patched build without asking for it. Don't accept `*/*::irregularthanis`: that accepts all three as well.

## Updating only this overlay's packages

`emerge -uDN @world` updates them along with everything else. To update just the packages installed from this overlay, as root:

```sh
mount /dev/<esp> /boot      # if your ESP isn't mounted, so the EAC entry can be updated
emaint sync -r irregularthanis
emerge -uav --oneshot $(qlist -IR | grep '::irregularthanis$')
cachyos-eac status          # after a kernel update: "The EAC entry boots <new version>"
emerge --depclean           # removes the previous EAC kernel
```

- `qlist -IR` (from `app-portage/portage-utils`) lists installed packages with their repository; the `::irregularthanis` suffix keeps emerge on this overlay's versions.
- `--oneshot` leaves your world file as it is.
- More on kernel updates, including what to do when `USE=nvidia` holds one back: [Updating the EAC kernel](sys-kernel/cachyos-eac-kernel-bin/README.md#updating-the-eac-kernel).

## Packages

| Package | Version | Summary |
|---|---|---|
| [`sys-kernel/cachyos-eac-kernel-bin`](sys-kernel/cachyos-eac-kernel-bin/README.md) | 7.3.9_p1 | CachyOS kernel signed for Easy Anti-Cheat Linux v2 |
| [`sys-boot/systemd-boot-cachyos-signed-bin`](sys-boot/systemd-boot-cachyos-signed-bin/README.md) | 263.1_p1 | systemd-boot signed by CachyOS, for the EAC boot entry |
| [`app-crypt/cachyos-eac-signing-key`](app-crypt/cachyos-eac-signing-key/README.md) | 1_p2 | CachyOS EAC CA certificate |
| [`x11-drivers/cachyos-eac-nvidia-bin`](x11-drivers/cachyos-eac-nvidia-bin/README.md) | 7.3.9_p1 | **Beta, untested:** CachyOS-signed NVIDIA modules for the EAC kernel |
| [`app-admin/cachyos-eac-tools`](app-admin/cachyos-eac-tools/README.md) | 0.12 | `cachyos-eac`: sets up and checks the EAC boot entry |
| [`xfce-base/xfce4-settings`](xfce-base/xfce4-settings/README.md) | 4.20.5-r100 | Gentoo's Xfce settings with a "Mirror of" option: mirror some displays, extend the others |
| [`app-misc/openrgb-plugin-effects`](app-misc/openrgb-plugin-effects/README.md) | 1.1-r100 | Gentoo's OpenRGB Effects plugin with the Sequence effect's one-frame flash fixed |
| [`sys-kernel/gentoo-sources`](sys-kernel/gentoo-sources/README.md) | 7.3.9-r100 | Gentoo's kernel sources with the amdgpu fix for cursor stutter on two or more displays (in Linux from 7.3.10 and 7.4-rc7, so Gentoo's newer kernels have it) |

## Guides

- **[Easy Anti-Cheat Linux v2 on Gentoo](sys-kernel/cachyos-eac-kernel-bin/README.md)**: play EAC Linux v2 games such as Fortnite from a separate boot entry, using the four `cachyos-eac` packages. It covers the install, signing your normal boot chain and enrolling Secure Boot keys, with the expected output at each step. Works with Fortnite on the test machine (AMD GPU). NVIDIA support is beta and untested. Experimental, and not affiliated with CachyOS, Epic Games or Gentoo.

## Maintenance

Each package follows its source through a daily bump workflow. When the source changes, the workflow updates the ebuilds, regenerates the Manifests and metadata cache, runs the checks, opens a pull request and starts the package's CI on it. Nothing is merged automatically. When something needs a person, such as a patch that no longer applies or a version that can no longer be downloaded, the run fails and GitHub emails it. A package's CI runs only when that package's files change; [Repository CI](.github/workflows/repo-ci.yml) runs the unit tests, shellcheck and pkgcheck on every pull request.

| Packages | Follows | Workflows | Details |
|---|---|---|---|
| The CachyOS EAC packages | CachyOS's package mirror | [bump](.github/workflows/cachyos-eac-bump.yml), [CI](.github/workflows/cachyos-eac-ci.yml) | [Maintenance](sys-kernel/cachyos-eac-kernel-bin/README.md#maintenance) |
| `xfce4-settings` | Gentoo's newest amd64-stable ebuild, plus the patch | [bump](.github/workflows/xfce4-settings-bump.yml), [CI](.github/workflows/xfce4-settings-ci.yml) | [Following Gentoo](xfce-base/xfce4-settings/README.md#following-gentoo), [Tests](xfce-base/xfce4-settings/README.md#tests) |
| `openrgb-plugin-effects` | Gentoo's newest amd64-stable ebuild and its patches, plus the patch | [bump](.github/workflows/openrgb-plugin-effects-bump.yml), [CI](.github/workflows/openrgb-plugin-effects-ci.yml) | [Following Gentoo](app-misc/openrgb-plugin-effects/README.md#following-gentoo), [Tests](app-misc/openrgb-plugin-effects/README.md#tests) |
| `gentoo-sources` | Each kernel series in Gentoo (amd64 or `~amd64`), plus the patch | [bump](.github/workflows/gentoo-sources-bump.yml), [CI](.github/workflows/gentoo-sources-ci.yml) | [Following Gentoo](sys-kernel/gentoo-sources/README.md#following-gentoo), [Tests](sys-kernel/gentoo-sources/README.md#tests) |

What each test covers and how to run them: [scripts/tests/README.md](scripts/tests/README.md). To add a patched Gentoo package: [AGENTS.md](AGENTS.md#adding-a-patched-gentoo-package).

- Bug reports: [GitHub issues](https://github.com/irregularthanis/gentoo-overlay/issues).

## Credits

- **[CachyOS](https://cachyos.org/)** builds, signs and maintains the EAC kernel, the signed systemd-boot and the signed NVIDIA modules these packages repackage, and worked with Epic on EAC Linux v2. Their [EAC wiki page](https://wiki.cachyos.org/configuration/easy_anti_cheat/) and setup tools are the reference this overlay follows. Please support them; none of this would exist without their work.
- **[nonetrix/nix-cachyos-kernel-eac](https://github.com/nonetrix/nix-cachyos-kernel-eac)**, a NixOS port of the same kernel, first showed that a non-CachyOS system can pass EAC with it.
- **[Heroic Games Launcher](https://heroicgameslauncher.com/)** and **[sbctl](https://github.com/Foxboron/sbctl)** make the launcher and Secure Boot sides of this practical on Linux.
- **Epic Games** for shipping EAC Linux v2 without a kernel driver.

This overlay is not affiliated with or endorsed by any of them.

## License

The ebuilds and scripts are licensed under GPL-2.0, like Gentoo itself. Repackaged binaries keep their upstream licenses.
