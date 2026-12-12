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

All packages are keyworded `~amd64`. To accept them from this overlay only:

```sh
echo '*/*::irregularthanis ~amd64' > /etc/portage/package.accept_keywords/irregularthanis
```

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
| [`sys-kernel/cachyos-eac-kernel-bin`](sys-kernel/cachyos-eac-kernel-bin/README.md) | 7.3.7_p3 | CachyOS kernel signed for Easy Anti-Cheat Linux v2 |
| [`sys-boot/systemd-boot-cachyos-signed-bin`](sys-boot/systemd-boot-cachyos-signed-bin/README.md) | 262.2.1_p1 | systemd-boot signed by CachyOS, for the EAC boot entry |
| [`app-crypt/cachyos-eac-signing-key`](app-crypt/cachyos-eac-signing-key/README.md) | 1_p2 | CachyOS EAC CA certificate |
| [`x11-drivers/cachyos-eac-nvidia-bin`](x11-drivers/cachyos-eac-nvidia-bin/README.md) | 7.3.7_p3 | **Beta, untested:** CachyOS-signed NVIDIA modules for the EAC kernel |
| [`app-admin/cachyos-eac-tools`](app-admin/cachyos-eac-tools/README.md) | 0.10 | `cachyos-eac`: sets up and checks the EAC boot entry |
| [`xfce-base/xfce4-settings`](xfce-base/xfce4-settings/README.md) | 4.20.5-r100 | Gentoo's Xfce settings with a "Mirror of" option: mirror some displays, extend the others |
| [`app-misc/openrgb-plugin-effects`](app-misc/openrgb-plugin-effects/README.md) | 1.1-r100 | Gentoo's OpenRGB Effects plugin with the Sequence effect's one-frame flash fixed |
| [`sys-kernel/gentoo-sources`](sys-kernel/gentoo-sources/README.md) | 7.3.8-r100 | Gentoo's kernel sources with the amdgpu fix for cursor stutter on two or more displays (in mainline from 7.4-rc7) |

## Guides

- **[Easy Anti-Cheat Linux v2 on Gentoo](sys-kernel/cachyos-eac-kernel-bin/README.md)**: play EAC Linux v2 games such as Fortnite from a separate boot entry, using the four `cachyos-eac` packages. It covers the install, signing your normal boot chain and enrolling Secure Boot keys, with the expected output at each step. Works with Fortnite on the test machine (AMD GPU). NVIDIA support is beta and untested. Experimental, and not affiliated with CachyOS, Epic Games or Gentoo.

## Maintenance

Each group of packages has its own CI and bump workflows, which run only when its files change.

### CachyOS EAC packages

- **Following CachyOS:** a [daily workflow](.github/workflows/cachyos-eac-bump.yml) runs `scripts/bump.py --prune`. When a CachyOS release is complete on the mirror (generic and x86-64-v3 builds, and both NVIDIA variants), it adds the ebuilds. If CachyOS's x86-64-v3 repository skipped the release (it already has a newer kernel), the new ebuilds set `V3_REPO` to the generic repository, so `USE=x86-64-v3` installs the generic build of that version instead of the overlay waiting forever. Releases are followed from the generic repository, so one that only the x86-64-v3 repository has is never added. It also updates the versions in the package table above and the `nvidia-drivers` versions in the NVIDIA package's README. The workflow regenerates the Manifests and metadata cache in a Gentoo container. It then checks that the new kernel and systemd-boot carry only the CachyOS EAC CA's signature (CA fingerprint pinned), runs pkgcheck and the tests, opens a pull request with a table of the old and new versions, and starts the [CachyOS EAC CI](.github/workflows/cachyos-eac-ci.yml) on it. Nothing is merged automatically. Running it by hand with "verify" re-downloads every package file and checks all Manifests and signatures.
- **When something is wrong:** the daily run fails, and GitHub emails it, when a package's newest version can no longer be downloaded, a CachyOS release has stayed incomplete on the mirror for more than three days, or a package has gone from CachyOS's repository. A complete release still gets its pull request first. `bump.py` exits with status 3 in these cases. Details: [Checks in the bump workflow](scripts/tests/README.md#checks-in-the-cachyos-bump-workflow).
- **By hand:** `scripts/bump.py [--dry-run] [--prune]` adds ebuilds for new releases. `--prune` removes ebuilds whose package files CachyOS no longer serves, but never the newest one, and stops on any mirror error instead of treating it as "file gone". Then run `ebuild <new ebuild> manifest` and `egencache --update --repo irregularthanis`.
- **Tests** ([CachyOS EAC CI](.github/workflows/cachyos-eac-ci.yml), on pushes and pull requests that change these packages, `cachyos-eac`, `bump.py` or their tests): `python3 -m unittest discover -s scripts/tests -p test_bump.py` (bump.py, offline), `scripts/tests/test_cachyos_eac.sh` (the tool's command line handling and signature check, against CachyOS's real files and test certificates), shellcheck and pkgcheck. Pull requests also run `scripts/tests/test_install.sh` in a Gentoo container: it installs the packages, checks them, removes them, runs depclean and checks that nothing is left.

### xfce4-settings

- **Following Gentoo:** a [daily workflow](.github/workflows/xfce4-settings-bump.yml) runs `scripts/xfce4_settings_bump.py` against Gentoo's repository. When Gentoo's newest amd64-stable `xfce4-settings` ebuild changes, it updates the overlay's copy (Gentoo's ebuild plus the patch), writes the patch again against a new release, updates the version in the package table above and in the package README, regenerates the Manifest and metadata cache, runs the checks below, opens a pull request and starts the [xfce4-settings CI](.github/workflows/xfce4-settings-ci.yml) on it. Nothing is merged automatically.
- **When something is wrong:** if the patch doesn't apply to a new version, or Xfce's release already has the change, the pull request is a draft and the run fails, so GitHub emails it. Details: [Following Gentoo](xfce-base/xfce4-settings/README.md#following-gentoo).
- **By hand:** `scripts/xfce4_settings_bump.py [--gentoo DIR] [--dry-run]` (default `/var/db/repos/gentoo`). Then run `ebuild <new ebuild> manifest` and `egencache --update --repo irregularthanis xfce-base/xfce4-settings`.
- **Tests** ([xfce4-settings CI](.github/workflows/xfce4-settings-ci.yml), on pushes and pull requests that change the package, its scripts or its tests): `python3 -m unittest discover -s scripts/tests -p test_xfce4_settings_bump.py` (the bump script, offline), shellcheck and pkgcheck. Pull requests also run `scripts/tests/test_xfce4_settings.sh` in a Gentoo container: it checks the ebuild against Gentoo's, builds the package and checks the patched dialog.

### openrgb-plugin-effects

- **Following Gentoo:** a [daily workflow](.github/workflows/openrgb-plugin-effects-bump.yml) runs `scripts/openrgb_plugin_effects_bump.py` against Gentoo's repository, the same way as for xfce4-settings. Gentoo's ebuild applies patches from its `files/`, so the overlay keeps copies of those and the workflow keeps them in sync. For a new release the patch is tried after Gentoo's patches, as Portage applies them. Each pull request updates the version in the package table above and in the package README, and starts the [openrgb-plugin-effects CI](.github/workflows/openrgb-plugin-effects-ci.yml). Nothing is merged automatically.
- **When something is wrong:** as for xfce4-settings, a patch that doesn't apply, a release that already has the fix, or a Gentoo patch that no longer applies gives a draft pull request and a failed run. Details: [Following Gentoo](app-misc/openrgb-plugin-effects/README.md#following-gentoo).
- **By hand:** `scripts/openrgb_plugin_effects_bump.py [--gentoo DIR] [--dry-run]`, then `ebuild <new ebuild> manifest` and `egencache --update --repo irregularthanis app-misc/openrgb-plugin-effects`.
- **Tests** ([openrgb-plugin-effects CI](.github/workflows/openrgb-plugin-effects-ci.yml), on pushes and pull requests that change the package, its scripts or its tests): `python3 -m unittest discover -s scripts/tests -p test_openrgb_plugin_effects_bump.py`, shellcheck and pkgcheck. Pull requests also run `scripts/tests/test_openrgb_plugin_effects.sh` in a Gentoo container: it checks the ebuild and `files/` against Gentoo's, builds the plugin and checks it was built from the fixed source.

### gentoo-sources

- **Following Gentoo:** a [daily workflow](.github/workflows/gentoo-sources-bump.yml) runs `scripts/gentoo_sources_bump.py` in Gentoo's stage3 container. It compares the overlay's versions with Gentoo's `gentoo-sources` keyworded for amd64, stable or `~amd64`, since Gentoo's 7.x kernels are `~amd64` only. Unlike the other patched packages, the overlay can carry several versions: it keeps each one while Gentoo has it, follows each kernel series it carries, and adds a newer series. For a version to add, Portage prepares Gentoo's own ebuild (kernel tarball plus genpatches) and the patch is tried on that tree. A kernel that already has the fix is not added, and is recorded in the package README so the series isn't checked again. Each pull request updates the versions in the package table above and in the package README, and starts the [gentoo-sources CI](.github/workflows/gentoo-sources-ci.yml). Nothing is merged automatically.
- **When something is wrong:** a patch that doesn't apply, an ebuild Portage can't prepare, Gentoo keeping only older versions of a series, or the last version retiring gives a draft pull request and a failed run. Details: [Following Gentoo](sys-kernel/gentoo-sources/README.md#following-gentoo).
- **By hand:** `scripts/gentoo_sources_bump.py [--gentoo DIR] [--dry-run]` as root on Gentoo (a new version needs `ebuild … prepare`), then `ebuild <new ebuild> manifest` and `egencache --update --repo irregularthanis sys-kernel/gentoo-sources`.
- **Tests** ([gentoo-sources CI](.github/workflows/gentoo-sources-ci.yml), on pushes and pull requests that change the package, its scripts or its tests): `python3 -m unittest discover -s scripts/tests -p test_gentoo_sources_bump.py`, shellcheck and pkgcheck. Pull requests also run `scripts/tests/test_gentoo_sources.sh` in a Gentoo container: it checks the ebuild against Gentoo's, installs the sources, checks the fix is in the installed tree and compiles the amdgpu driver from it.

To add a package of this kind, see [AGENTS.md](AGENTS.md#adding-a-patched-gentoo-package).

What each test covers and how to run them: [scripts/tests/README.md](scripts/tests/README.md).

- Bug reports: [GitHub issues](https://github.com/irregularthanis/gentoo-overlay/issues).

## Credits

- **[CachyOS](https://cachyos.org/)** builds, signs and maintains the EAC kernel, the signed systemd-boot and the signed NVIDIA modules these packages repackage, and worked with Epic on EAC Linux v2. Their [EAC wiki page](https://wiki.cachyos.org/configuration/easy_anti_cheat/) and setup tools are the reference this overlay follows. Please support them; none of this would exist without their work.
- **[nonetrix/nix-cachyos-kernel-eac](https://github.com/nonetrix/nix-cachyos-kernel-eac)**, a NixOS port of the same kernel, first showed that a non-CachyOS system can pass EAC with it.
- **[Heroic Games Launcher](https://heroicgameslauncher.com/)** and **[sbctl](https://github.com/Foxboron/sbctl)** make the launcher and Secure Boot sides of this practical on Linux.
- **Epic Games** for shipping EAC Linux v2 without a kernel driver.

This overlay is not affiliated with or endorsed by any of them.

## License

The ebuilds and scripts are licensed under GPL-2.0, like Gentoo itself. Repackaged binaries keep their upstream licenses.
