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

| Package | Description |
|---|---|
| `sys-kernel/cachyos-eac-kernel-bin` | CachyOS kernel signed for Easy Anti-Cheat Linux v2 |
| `sys-boot/systemd-boot-cachyos-signed-bin` | systemd-boot signed by CachyOS, for the EAC boot entry |
| `app-crypt/cachyos-eac-signing-key` | CachyOS EAC CA certificate |
| `app-admin/cachyos-eac-tools` | `cachyos-eac`: sets up and checks the EAC boot entry |

The EAC packages let you play Easy Anti-Cheat Linux v2 games such as Fortnite from a separate boot entry. They are experimental and not affiliated with CachyOS, Epic Games or Gentoo. Read [CACHYOS-EAC.md](CACHYOS-EAC.md) before installing them: setting them up involves Secure Boot and firmware key changes. The investigation behind them is in [CACHYOS-EAC-FINDINGS.md](CACHYOS-EAC-FINDINGS.md).

## Maintenance

- `scripts/bump.py [--dry-run] [--prune]` adds ebuilds for new CachyOS EAC releases. With `--prune`, it removes ebuilds whose package files are no longer on the CachyOS mirror.
- Bug reports: [GitHub issues](https://github.com/irregularthanis/gentoo-overlay/issues).

## License

The ebuilds and scripts are licensed under GPL-2.0, like Gentoo itself. Repackaged binaries keep their upstream licenses.
