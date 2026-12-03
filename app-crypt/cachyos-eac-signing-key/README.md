# `app-crypt/cachyos-eac-signing-key`

The CachyOS EAC CA certificate, which signs CachyOS's EAC kernel and systemd-boot. It is part of the [Easy Anti-Cheat Linux v2 setup](../../sys-kernel/cachyos-eac-kernel-bin/README.md).

## Contents

- [Files](#files)
- [Enrolling it](#enrolling-it)
- [Certificate](#certificate)

## Files

| Path | Used by |
|---|---|
| `/usr/share/cachyos-eac/cachyos-eac-ca.crt` and `.der` | `cachyos-eac` signature and status checks |
| `/var/lib/sbctl/keys/custom/db/cachyos-eac-ca.der` | `sbctl enroll-keys --custom` |

## Enrolling it

Nothing is enrolled automatically. Add it to the Secure Boot **db**, never as a MOK key: a MOK key is trusted for every boot, which EAC rejects.

- **New key set, firmware in Setup Mode** (the guide's stage C): `sbctl enroll-keys --microsoft --custom`
- **Existing sbctl keys**, append only this certificate: `sbctl enroll-keys --append --partial db --custom`

Check it's in the firmware's db:

```sh
xxd -p /sys/firmware/efi/efivars/db-d719b2cb-3d3a-4596-a3bc-dad00e67656f | tr -d '\n' \
  | grep -qF "$(xxd -p /usr/share/cachyos-eac/cachyos-eac-ca.der | tr -d '\n')" && echo enrolled
```

## Certificate

- Subject and issuer: `CN=CachyOS EAC CA, O=CachyOS`
- SHA-256 fingerprint: `2D:EC:B6:43:0E:3A:D1:22:1A:4E:6F:D3:20:00:29:7F:13:BE:51:DC:76:AB:76:F4:1F:26:FE:44:C5:E8:36:AD`
- Valid from 2026-10-31 to 2056-10-23

The ebuild checks the fingerprint and fails if it doesn't match. As of December 2026, Epic's published list of recognized keys doesn't name this CA, but Epic accepts CachyOS systems in practice. That could change with any EAC update.
