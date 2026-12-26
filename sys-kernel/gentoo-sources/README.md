# `sys-kernel/gentoo-sources`

Gentoo's kernel sources with one patch. It fixes the **amdgpu cursor stutter with two or more displays**. The fix is in mainline Linux, first in 7.4-rc7, and in the stable kernels from 7.3.10. Gentoo's gentoo-sources 7.3.10 and newer already have it, so this package is only needed for older versions. Everything else is Gentoo's ebuild unchanged, and the overlay follows Gentoo's kernels automatically, series by series.

Current versions: **7.3.9-r100** (from Gentoo's `gentoo-sources-7.3.9.ebuild`).

Gentoo versions with the fix: 7.3.10, 7.4.0.

## Contents

- [The bug](#the-bug)
- [What the patch changes](#what-the-patch-changes)
- [Upstream](#upstream)
- [Installing](#installing)
- [Building your kernel](#building-your-kernel)
- [How it sits next to Gentoo's package](#how-it-sits-next-to-gentoos-package)
- [Following Gentoo](#following-gentoo)
- [Tests](#tests)
- [Changes](#changes)

## The bug

On Xorg with two or more displays on an AMD GPU, the mouse cursor speeds up and slows down while the rest of the desktop is idle. It happens when one display is static and the cursor moves on another. Running anything that keeps the GPU busy, or turning the second display off, makes it smooth.

It was found on an RX 9070 XT (DCN401). Every GPU whose display driver uses the Idle State Manager can be affected. That code first shipped in Linux 7.1, so this package only carries kernels that have it.

## What the patch changes

Idle optimizations are one switch for the whole GPU, but the driver's Idle State Manager (ISM) runs per display. A static display's ISM turned idle on while the cursor display was still in its hysteresis period. Xorg's cursor updates hold no vblank reference, so nothing turned it off again. Every cursor update then left and re-entered idle through synchronous firmware (DMUB) commands, up to four per update, under the display lock.

The patch turns idle off when a cursor update starts on a display in hysteresis. That display's own hysteresis timer turns it back on once the cursor stops. Only `drivers/gpu/drm/amd/display/amdgpu_dm/amdgpu_dm_ism.c` changes, by one `case` in `dm_ism_dispatch_power_state()`. Measured on the test machine: none of 22732 cursor updates ran with idle allowed (9172 of 12675 did without the patch), and static desktop GPU power is unchanged.

The patch file is the `amdgpu_dm_ism.c` part of the upstream commit, without its KUnit test. Its header names the upstream commit and links the review.

## Upstream

The fix is in mainline Linux. Reviewed by Leo Li (AMD) and applied by Alex Deucher:

| Tree | Status (checked 2026-12-25) |
|---|---|
| Mainline | Merged on 2026-12-11 as [`7b7139e470ec`](https://github.com/torvalds/linux/commit/7b7139e470ec9e4d9901ba252c2e2bee22f5dbcb), in Dave Airlie's `drm-fixes-2026-12-12` pull, after 7.4-rc6. First release: 7.4-rc7, then 7.4 |
| Stable (7.3.y) | In [7.3.10](https://github.com/gregkh/linux/commit/ccc59de77a6a), released 2026-12-19, as stable commit `ccc59de77a6a`. The mainline commit carries `Cc: stable@vger.kernel.org` and a `Fixes:` tag. Its KUnit test didn't apply to 7.3.y, so Sasha Levin [posted the backport](https://lore.kernel.org/stable/20261215231715.13255-1-sashal@kernel.org/) without the test on 2026-12-15, with the same `amdgpu_dm_ism.c` change as this package's patch. Greg Kroah-Hartman [queued it](https://git.kernel.org/pub/scm/linux/kernel/git/stable/stable-queue.git/commit/?id=d31087a5612256cd5880fa4126f1e0903b525b55) on 2026-12-16 |
| AMD's `drm-next` (agd5f) | [`712a9f853a44`](https://gitlab.freedesktop.org/agd5f/linux/-/commit/712a9f853a44510de019e784e8ef272fabe9a46a), the commit the mainline one was cherry-picked from |
| `amd-staging-drm-next` | `c0819c15b0e8` |

Gentoo's gentoo-sources 7.3.10 and newer have it, and the daily workflow recorded them in the "Gentoo versions with the fix" line above. For those, use Gentoo's kernel: it needs no patch. This package still carries the older versions Gentoo keeps (7.3.9) until Gentoo removes them.

- Bug report: [drm/amd#6115](https://gitlab.freedesktop.org/drm/amd/-/issues/6115). [drm/amd#4906](https://gitlab.freedesktop.org/drm/amd/-/issues/4906) (RX 7900 XTX) likely has the same cause.
- Review: [v2 on amd-gfx](https://lore.kernel.org/r/20261116001151.28754-1-claudioforain@gmail.com/), the version applied. [v1](https://lore.kernel.org/r/20261109230147.16302-1-claudioforain@gmail.com/) took a different approach and was dropped.

Once a gentoo-sources version with the fix reaches Gentoo, the overlay stops adding versions of that kernel series and records it in the "Gentoo versions with the fix" line above. Its older versions stay until Gentoo removes them; the pull request that retires the last one removes this package (see [Following Gentoo](#following-gentoo)).

## Installing

Only for a kernel version older than the first in "Gentoo versions with the fix" above; from that version on, Gentoo's own gentoo-sources has the fix and is the one to install. If you masked `sys-kernel/gentoo-sources::gentoo` (see [Following Gentoo](#following-gentoo)), remove that mask.

With the overlay enabled (see [Enabling the overlay](../../README.md#enabling-the-overlay)), accept this package from it. It isn't in that section's list, so only those who want the patched build get it:

```sh
echo 'sys-kernel/gentoo-sources::irregularthanis ~amd64' >> /etc/portage/package.accept_keywords/irregularthanis
```

Then:

```sh
emerge -av sys-kernel/gentoo-sources
```

The list shows the newest of the current versions above with `::irregularthanis`. To install another one, name it: `emerge -av =sys-kernel/gentoo-sources-<version>-r100`. Portage installs the sources in `/usr/src/linux-<version>-gentoo-r100` and applies the patch; the emerge output shows `Applying gentoo-sources-<version>-amdgpu-cursor-idle.patch`.

If you applied the patch yourself through `/etc/portage/patches/sys-kernel/gentoo-sources`, delete that copy first. Otherwise Portage applies the same change twice and the install fails.

To check the fix is in the tree (prints `1`):

```sh
grep -c 'case DM_ISM_STATE_HYSTERESIS_BUSY:' \
  /usr/src/linux-<version>-gentoo-r100/drivers/gpu/drm/amd/display/amdgpu_dm/amdgpu_dm_ism.c
```

## Building your kernel

The package installs sources, like Gentoo's. You configure, build and install the kernel as you always do, for example:

```sh
eselect kernel set linux-<version>-gentoo-r100
cd /usr/src/linux
cp /path/to/your/.config .config
make olddefconfig
make -j"$(nproc)" && make modules_install && make install
```

The revision is part of the kernel's name: `uname -r` shows `<version>-gentoo-r100` (plus your `CONFIG_LOCALVERSION`), which also tells you the running kernel has the fix. Rebuild out-of-tree modules afterwards with `emerge @module-rebuild`.

## How it sits next to Gentoo's package

The overlay has a package with the same name as Gentoo's. gentoo-sources is different from most packages in one way: every version is its own slot, with the revision included (`SLOT="<version>-r100"`, e.g. `7.3.9-r100`). So the overlay's version doesn't replace Gentoo's `<version>`; both can be installed, in different directories under `/usr/src`.

When you ask for `sys-kernel/gentoo-sources`, Portage installs the highest version your keywords allow. Each overlay version is one of Gentoo's versions with the revision raised by 100:

| Gentoo | Overlay |
|---|---|
| `gentoo-sources-X.Y.Z.ebuild` | `gentoo-sources-X.Y.Z-r100.ebuild` |
| `gentoo-sources-X.Y.Z-r1.ebuild` | `gentoo-sources-X.Y.Z-r101.ebuild` |

So each is higher than every Gentoo revision of the same version and wins without repository priorities or masks. Gentoo's kernel series older than the first one the overlay carried (6.1, 6.6, 6.12, 6.18) stay Gentoo's: they don't have the code the fix changes.

The ebuild is Gentoo's with two changes: `KEYWORDS="~amd64"`, like every package in this overlay, and a `PATCHES+=` block, with a comment, before `src_prepare`. `kernel-2.eclass` applies it after Gentoo's genpatches. It adds `files/gentoo-sources-X.Y.Z-amdgpu-cursor-idle.patch`.

## Following Gentoo

A [daily workflow](../../.github/workflows/gentoo-sources-bump.yml) runs [`scripts/gentoo_sources_bump.py`](../../scripts/gentoo_sources_bump.py) in Gentoo's stage3 container and compares the overlay's versions with Gentoo's gentoo-sources ebuilds keyworded for amd64, stable or `~amd64` (Gentoo's 7.x kernels are `~amd64` only). The overlay can carry several versions, and follows each kernel series (7.3, 7.4, …) it carries:

| Gentoo | Pull request |
|---|---|
| Still has every version the overlay carries, unchanged, and nothing newer | None |
| Changed the ebuild of a version the overlay carries | That overlay version updated to match |
| A new revision of a version the overlay carries | That overlay version replaced by the new revision, same patch |
| Removed a version the overlay carries | That overlay version retired, its patch removed with it. Installed copies stay installed |
| A newer version in a series the overlay carries, whether or not the older one is still there | The new version added, with the series' patch written again against it |
| A newer version that starts a new series (7.4.1 when the overlay's newest is 7.3.x) | The new version added, with the newest patch written again against it |
| A version to add, and the patch doesn't apply | **Draft**, with the patch's output: the patch needs porting. The run fails, so GitHub emails the owner |
| A version to add, and Portage can't prepare Gentoo's ebuild | **Draft**: the patch couldn't be tried. The run fails too |
| A version to add that already has the fix (the patch applies in reverse) | Not added; the "Gentoo versions with the fix" line records it, and later versions of that series are skipped without being downloaded. Gentoo's own version is the higher one, so you get it |
| Removed the last version the overlay carries | **Draft** removing the package. The run fails too |
| Has only older versions of a series than the one the overlay carries | Nothing retired; the run fails, to be checked by hand |

A bump pull request that is already open is turned into a draft too when a later run finds a problem. A later run without problems leaves it a draft: mark it ready for review by hand.

A version is added only if it is newer than what the overlay carries in its series, or starts a newer series: the overlay never adds older kernels. For a version to add, Portage prepares Gentoo's own ebuild (`ebuild … prepare`: the kernel tarball plus Gentoo's genpatches, exactly as it installs them), and the patch is tried on that tree with no fuzz.

Each pull request also updates the versions in the [package table](../../README.md#packages), the "Current versions" and "Gentoo versions with the fix" lines above and the [Changes](#changes) list. The workflow regenerates the Manifest and metadata cache, checks the ebuild against Gentoo's and runs pkgcheck, then starts the [package's CI](../../.github/workflows/gentoo-sources-ci.yml) on the pull request. Nothing is merged automatically.

To run it by hand: `scripts/gentoo_sources_bump.py [--gentoo DIR] [--dry-run]` (default `--gentoo /var/db/repos/gentoo`), as root on Gentoo, since a new version needs `ebuild … prepare`, then regenerate the Manifest and this package's metadata cache entries as in [AGENTS.md, step 7](../../AGENTS.md#7-manifest-and-metadata-cache). Run plainly, `egencache` regenerates the synced copy in `/var/db/repos/irregularthanis` on a machine with the overlay enabled, not your checkout.

Between Gentoo adding a new version and that pull request being merged, Gentoo's version is the higher one, and `emerge -uDN @world` would install it without the patch. To always get the overlay's versions, mask Gentoo's:

```sh
echo 'sys-kernel/gentoo-sources::gentoo' >> /etc/portage/package.mask/gentoo-sources
```

Remove that mask once the "Gentoo versions with the fix" line above lists a version, or when the overlay drops the package: from then on Gentoo's newer kernels have the fix themselves.

## Tests

The package's [CI](../../.github/workflows/gentoo-sources-ci.yml) runs when the package, its scripts or its workflows change:

- `scripts/tests/test_gentoo_sources_bump.py`: the bump script, offline, against a fake Gentoo repository and made-up kernel trees.
- pkgcheck.
- `scripts/tests/test_gentoo_sources.sh`, in Gentoo's stage3 container, on pull requests and manual runs. It checks that the ebuild is still Gentoo's apart from the two changes above, that `emerge` picks it over Gentoo's version, that the patch is applied, and that the installed tree comes from the overlay and has the fix. Then it configures the installed tree for amdgpu and compiles the amdgpu driver, which includes the patched file, and fails on any compiler warning in it.

Details: [scripts/tests/README.md](../../scripts/tests/README.md#gentoo-sources).

How the fix was checked: ISM and DC traces while moving the cursor on the owner's desktop (RX 9070 XT, Xorg, a 240 Hz display and a rotated 60 Hz display), before and after, with static desktop power measured both ways; and the driver's ISM KUnit tests, including new ones for this case. The kernel used for that was built from this package's 7.3.9-r100.

## Changes

- **7.3.8-r100** retired: Gentoo removed `gentoo-sources-7.3.8.ebuild`.
- **7.3.9-r100:** Gentoo's `gentoo-sources-7.3.9.ebuild` with the patch, from the bump workflow.
- **7.3.8-r100:** first version, Gentoo's `gentoo-sources-7.3.8.ebuild` with the amdgpu cursor idle fix.
