# Tests

- [What runs where](#what-runs-where)
- [Running them locally](#running-them-locally)
- [test_bump.py](#test_bumppy)
- [test_cachyos_eac.sh](#test_cachyos_eacsh)
- [verify_signatures.sh](#verify_signaturessh)
- [Checks in the bump workflow](#checks-in-the-bump-workflow)
- [pkgcheck and the NVIDIA package](#pkgcheck-and-the-nvidia-package)
- [Adding tests](#adding-tests)

The tests cover the two pieces of code in this overlay that can do damage if they are wrong. `scripts/bump.py` decides which ebuilds exist. The `cachyos-eac` tool decides what goes onto the ESP and whether a file counts as CachyOS-signed. The ebuilds themselves are checked by pkgcheck.

## What runs where

| Check | [CI](../../.github/workflows/ci.yml) (every push and pull request) | [Bump workflow](../../.github/workflows/bump.yml) (daily, before opening a pull request) |
|---|---|---|
| `test_bump.py` | ✅ | ✅ |
| `test_cachyos_eac.sh` | ✅ | |
| shellcheck (tool, scripts, tests) | ✅ | |
| pkgcheck (dependency availability checks relaxed for the NVIDIA package only, see below) | ✅ | ✅ |
| `verify_signatures.sh` on the downloaded packages | | ✅ |
| Every downloaded file is a zstd package, not an HTML page | | ✅ |
| Regenerated Manifests match the committed ones | | ✅ (verify mode only) |

## Running them locally

From the repository root:

```sh
python3 -m unittest discover -s scripts/tests -v
scripts/tests/test_cachyos_eac.sh
shellcheck app-admin/cachyos-eac-tools/files/cachyos-eac scripts/*.sh scripts/tests/*.sh
pkgcheck scan
```

- `test_bump.py` needs only Python 3 and runs offline. The zstd test also uses the `zstd` command and is skipped without it.
- `test_cachyos_eac.sh` needs `openssl`, `sbsigntools` (`sbsign`, `sbverify`, `sbattach`), `curl`, `tar` with zstd support and `python3`. It downloads CachyOS's signed systemd-boot and the CA package (about 200 KB). Without the signature tools, it skips the signature tests and says so.
- Nothing needs root. Nothing touches `/boot`, the ESP, EFI variables or `/etc`.

## test_bump.py

Offline unit tests for `scripts/bump.py`. A fake mirror stands in for `mirror.cachyos.org` and answers from a generated repository database.

| Area | What is checked |
|---|---|
| Version mapping | `7.3.7-2` → `7.3.7_p2`, `262.2_1-1` → `262.2.1_p1`; the URLs computed back from an ebuild version for each package, including both NVIDIA variants and the x86-64-v3 repository; numeric version ordering (`7.3.10` after `7.3.7`) |
| Repository database | Versions and dependencies are read from the database; epochs are dropped; zstd databases work on Pythons whose `tarfile` can't read zstd |
| Mirror answers | A file counts as present only for a real download. 404, 410 and the HTML page the mirror sends for missing files count as gone. 403, 5xx and network errors stop the run |
| Bumping | A new release copies the newest ebuild and updates the NVIDIA driver versions; older ebuilds stay; nothing changes when up to date or with `--dry-run`; a release missing any file (e.g. the x86-64-v3 build) is skipped |
| Pruning | Removes versions the mirror no longer has; never removes the newest ebuild, even when the new release is incomplete and the old one is gone; removes nothing on a mirror error |

The tests run `main()` against a temporary copy of the overlay's packages, so they also check the real ebuild files.

## test_cachyos_eac.sh

Loads the tool's functions without running a command, then checks them. 43 checks:

- **Kernel command line** (`eac_cmdline`): keeps `root=` and the user's options; removes every option that conflicts with EAC (`lockdown`, `lsm`, `security`, `iommu*`, `module.sig_enforce`, `kexec_load_disabled`, `BOOT_IMAGE`, `initrd`); removes only exact option names; appends the EAC options; refuses a command line without `root=`.
- **ESP directory** (`entry_dir`): the default `<machine-id>/linux-cachyos-eac`; accepts subdirectories with or without slashes; rejects `.`, `/`, `..`, and paths containing `..` or `.`.
- **Loader entry and NVIDIA guard**, against a fake modules directory and ESP: `entry_kv` reads the entry's `version` line, and fails without an entry or version; `has_nvidia` finds `extramodules/nvidia.ko*`; `newest_kv` picks the newest installed EAC kernel. `nvidia_guard` refuses to move from a kernel with NVIDIA modules to one without. It allows NVIDIA → NVIDIA, a kernel without NVIDIA → anything, re-syncing the same kernel, and the first sync.
- **`cachyos-eac sync` end to end**, against the fake ESP with root, the signature check and dracut stubbed: the NVIDIA refusal fails, leaves the entry unchanged and copies nothing; `--force` switches; without a version it picks the newest kernel; unknown options are rejected.
- **Signature check** (`signed_by_ca`), the check `setup` and `sync` run before copying anything to the ESP:

| File | CA | Expected |
|---|---|---|
| CachyOS's signed systemd-boot | CachyOS EAC CA | accepted |
| Same file with the signature removed | CachyOS EAC CA | rejected |
| Signed by a test CA | CachyOS EAC CA | rejected |
| CachyOS's file with a second signature added | CachyOS EAC CA | rejected |
| Signed by another CA's leaf, with its intermediate embedded (the case `sbverify --cert` alone gets wrong) | CachyOS EAC CA | rejected |
| Signed by the test CA | test CA | accepted |
| CachyOS's file | test CA | rejected |
| Signed by the test CA, one byte changed | test CA | rejected |
| Leaf under an intermediate | that chain's root | accepted |

The test certificates are generated for each run and deleted afterwards.

## verify_signatures.sh

```sh
scripts/tests/verify_signatures.sh DISTDIR
```

Checks every EAC kernel and systemd-boot package file in `DISTDIR` with the tool's own `signed_by_ca`. The CA is taken from CachyOS's signing-key package and must match the SHA-256 fingerprint pinned in the signing-key ebuild. The bump workflow runs it on the files it just downloaded. If CachyOS ever signs a release with another key, the workflow fails instead of opening a pull request.

## Checks in the bump workflow

Before it opens a pull request, the bump workflow:

1. Adds ebuilds only for releases whose files are all on the mirror.
2. Generates the Manifests in a Gentoo container and refuses any downloaded file that isn't zstd data. The mirror answers 200 with an HTML page for files it doesn't have.
3. Runs `verify_signatures.sh`, `test_bump.py` and pkgcheck on the result.
4. After opening or updating the pull request, starts CI on it. GitHub doesn't start CI by itself for pull requests opened by a workflow, and the branch rules for main need CI's checks before merging.

Started by hand with **verify**, it also re-downloads the files of every ebuild and fails if a Manifest no longer matches. This catches files CachyOS replaced or removed. On 2026-12-04, the first verify run found the generic 7.3.7-2 packages already gone from the mirror.

## pkgcheck and the NVIDIA package

Both workflows run pkgcheck twice. The first run covers every package except `x11-drivers/cachyos-eac-nvidia-bin`, with all checks. The second covers that package with `NonsolvableDepsInDev`, `NonsolvableDepsInStable` and `NonexistentDeps` turned off. It requires the exact `nvidia-drivers` versions CachyOS builds against. Gentoo may not have them yet (`USE=kernel-open` needs 620.85.02), and the musl and x32 profiles have no `nvidia-drivers` at all. Those results are expected and documented in the package's README. Every other check still applies to it, and the kernel's `USE=nvidia` dependency on it is checked in full.

## Adding tests

Add new cases next to the existing ones rather than changing what an existing test asserts. When you fix a bug, add the test that would have caught it.
