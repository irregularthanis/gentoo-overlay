# irregularthanis Gentoo overlay

irregularthanis's personal Gentoo overlay. Each package has its own README in its directory. This page lists them and the guides that span several packages.

## Contents

- [Enabling the overlay](#enabling-the-overlay)
- [Packages](#packages)
- [Guides](#guides)
- [Maintenance](#maintenance)
- [License](#license)

## Enabling the overlay

```sh
eselect repository add irregularthanis git https://github.com/irregularthanis/gentoo-overlay.git
emaint sync -r irregularthanis
```

All packages are keyworded `~amd64`. To accept them from this overlay only:

```sh
echo '*/*::irregularthanis ~amd64' > /etc/portage/package.accept_keywords/irregularthanis
```

## Packages

| Package | Version | Summary |
|---|---|---|
| [`sys-kernel/cachyos-eac-kernel-bin`](sys-kernel/cachyos-eac-kernel-bin/README.md) | 7.3.7_p2 | CachyOS kernel signed for Easy Anti-Cheat Linux v2 |
| [`sys-boot/systemd-boot-cachyos-signed-bin`](sys-boot/systemd-boot-cachyos-signed-bin/README.md) | 262.2.1_p1 | systemd-boot signed by CachyOS, for the EAC boot entry |
| [`app-crypt/cachyos-eac-signing-key`](app-crypt/cachyos-eac-signing-key/README.md) | 1_p2 | CachyOS EAC CA certificate |
| [`x11-drivers/cachyos-eac-nvidia-bin`](x11-drivers/cachyos-eac-nvidia-bin/README.md) | 7.3.7_p2 | **Beta, untested:** CachyOS-signed NVIDIA modules for the EAC kernel |
| [`app-admin/cachyos-eac-tools`](app-admin/cachyos-eac-tools/README.md) | 0.8 | `cachyos-eac`: sets up and checks the EAC boot entry |

## Guides

- **[Easy Anti-Cheat Linux v2 on Gentoo](sys-kernel/cachyos-eac-kernel-bin/README.md)**: play EAC Linux v2 games such as Fortnite from a separate boot entry, using the four `cachyos-eac` packages. It covers the install, signing your normal boot chain and enrolling Secure Boot keys, with the expected output at each step. Works with Fortnite on the test machine (AMD GPU). NVIDIA support is beta and untested. Experimental, and not affiliated with CachyOS, Epic Games or Gentoo.

## Maintenance

- `scripts/bump.py [--dry-run] [--prune]` adds ebuilds for new CachyOS EAC releases. With `--prune`, it removes ebuilds whose package files are no longer on the CachyOS mirror.
- Bug reports: [GitHub issues](https://github.com/irregularthanis/gentoo-overlay/issues).

## License

The ebuilds and scripts are licensed under GPL-2.0, like Gentoo itself. Repackaged binaries keep their upstream licenses.
