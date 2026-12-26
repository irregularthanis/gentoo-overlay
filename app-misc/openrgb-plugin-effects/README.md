# `app-misc/openrgb-plugin-effects`

Gentoo's OpenRGB Effects plugin with one patch. It fixes the **Sequence** effect showing the previous color for one frame at the end of a fade. Everything else is Gentoo's ebuild unchanged, and the overlay follows Gentoo's stable version automatically.

Current version: **1.1-r100**, from Gentoo's `openrgb-plugin-effects-1.1.ebuild`.

## Contents

- [The bug](#the-bug)
- [What the patch changes](#what-the-patch-changes)
- [Installing](#installing)
- [How it replaces Gentoo's package](#how-it-replaces-gentoos-package)
- [Following Gentoo](#following-gentoo)
- [Upstream](#upstream)
- [Tests](#tests)
- [Changes](#changes)

## The bug

After the Sequence effect has run for a while, the last frame of each fade can show the previous color. With two colors, blue flashes to magenta and magenta to blue, which looks like the LEDs switching off for a moment. Once it starts it happens on almost every color change. Changing Speed or Fade time, or restarting the effect, usually stops it for a while.

## What the patch changes

The effect tracks its position in a number that keeps growing. It split that number into whole and fractional parts with `std::modf` on a `float`. Once the number was large, the last fade frame rounded up to the next whole number, so the color index moved on one frame before the fade did.

The patch splits the position in double precision, takes the color index from the same whole part, and keeps the position within one pass over the colors so it never grows large. Only `Effects/Sequence/Sequence.cpp` changes.

## Installing

With the overlay enabled (see [Enabling the overlay](../../README.md#enabling-the-overlay)), accept this package from it. It isn't in that section's list, so only those who want the patched build get it:

```sh
echo 'app-misc/openrgb-plugin-effects::irregularthanis ~amd64' >> /etc/portage/package.accept_keywords/irregularthanis
```

Then:

```sh
emerge -1av app-misc/openrgb-plugin-effects
```

The list shows the current version above with `::irregularthanis`. Then restart OpenRGB.

If the list shows a newer version from `::gentoo` instead, your system accepts `~amd64` for every package (`ACCEPT_KEYWORDS="~amd64"`), and Gentoo has a testing release newer than the stable one the overlay follows, without the patch. Mask Gentoo's copy and run the `emerge` again:

```sh
echo 'app-misc/openrgb-plugin-effects::gentoo' >> /etc/portage/package.mask/openrgb-plugin-effects
```

If you applied the patch yourself through `/etc/portage/patches`, delete that copy first. Otherwise Portage applies the same changes twice and the build fails:

```sh
rm -r /etc/portage/patches/app-misc/openrgb-plugin-effects*
```

To go back to Gentoo's version, mask this one and reinstall:

```sh
echo 'app-misc/openrgb-plugin-effects::irregularthanis' >> /etc/portage/package.mask/openrgb-plugin-effects
emerge -1av app-misc/openrgb-plugin-effects
```

## How it replaces Gentoo's package

The overlay has a package with the same name as Gentoo's. It's not a new slot: the plugin has a single slot (`SLOT="0"`), so only one copy is ever installed. Portage looks at the versions from every repository together and installs the highest version that your keywords allow.

The overlay's version is Gentoo's newest amd64-stable version with the revision raised by 100:

| Gentoo | Overlay |
|---|---|
| `openrgb-plugin-effects-X.Y.ebuild` | `openrgb-plugin-effects-X.Y-r100.ebuild` |
| `openrgb-plugin-effects-X.Y-r1.ebuild` | `openrgb-plugin-effects-X.Y-r101.ebuild` |

So it is higher than every Gentoo revision of the same version and wins without repository priorities or masks.

The ebuild is Gentoo's with two changes: `KEYWORDS="~amd64"`, like every package in this overlay, and a `PATCHES+=` line, with a comment, right after Gentoo's own `PATCHES`. It adds `files/openrgb-plugin-effects-X.Y-sequence-previous-color-flash.patch`, which starts with a description of the change. Gentoo's ebuild applies patches from its own `files/` directory, so the overlay's `files/` also holds unchanged copies of those.

## Following Gentoo

A [daily workflow](../../.github/workflows/openrgb-plugin-effects-bump.yml) runs [`scripts/openrgb_plugin_effects_bump.py`](../../scripts/openrgb_plugin_effects_bump.py) against Gentoo's repository and compares the overlay's ebuild and `files/` with Gentoo's newest amd64-stable ones:

| Gentoo's newest stable ebuild | Pull request |
|---|---|
| The same as the overlay's base, same `files/` | None |
| Same version, ebuild or `files/` changed | The overlay's ebuild or copies updated to match |
| A new revision of the same version | The new ebuild, same patch |
| A new version, and the patch applies with no fuzz after Gentoo's patches | The new ebuild, and the patch written again against the new release |
| A new version, and the patch doesn't apply | **Draft**, with the patch's output: the patch needs porting. The run fails, so GitHub emails the owner |
| A new version, and one of Gentoo's patches doesn't apply to it | **Draft**: Gentoo's ebuild needs a look before this patch can be tried. The run fails too |
| A new version that already has the change (the patch applies in reverse) | **Draft** removing the package. The run fails too |

A bump pull request that is already open is turned into a draft too when a later run finds a problem. A later run without problems leaves it a draft: mark it ready for review by hand.

For a new version, the patch is tried the way Portage builds it: Gentoo's patches first, with the fuzz `eapply` allows, then this one with no fuzz.

Each pull request also updates the version in the [package table](../../README.md#packages), the "Current version" line above and the [Changes](#changes) list. The workflow regenerates the Manifest and metadata cache, checks the ebuild and `files/` against Gentoo's and runs pkgcheck, then starts the [package's CI](../../.github/workflows/openrgb-plugin-effects-ci.yml) on the pull request, which builds it. Nothing is merged automatically.

To run it by hand: `scripts/openrgb_plugin_effects_bump.py [--gentoo DIR] [--dry-run]` (default `--gentoo /var/db/repos/gentoo`), then regenerate the Manifest and this package's metadata cache entries as in [AGENTS.md, step 7](../../AGENTS.md#7-manifest-and-metadata-cache). Run plainly, `egencache` regenerates the synced copy in `/var/db/repos/irregularthanis` on a machine with the overlay enabled, not your checkout.

Between Gentoo stabilizing a new version and that pull request being merged, Gentoo's version is the higher one, and `emerge -uDN @world` would install it without the patch. To always get the overlay's version, mask Gentoo's:

```sh
echo 'app-misc/openrgb-plugin-effects::gentoo' >> /etc/portage/package.mask/openrgb-plugin-effects
```

Remove that mask if the overlay drops the package.

## Upstream

The fix is proposed upstream as [OpenRGBEffectsPlugin!364](https://gitlab.com/OpenRGBDevelopers/OpenRGBEffectsPlugin/-/merge_requests/364), against `master`. The merge request describes the bug, the setup it was seen on and how it was checked.

| | |
|---|---|
| Status | Open since 2026-12-10, ready for review, no review yet (checked 2026-12-11) |
| Upstream branch | `master`; the patch here is the same change against the 1.1 release |

Once a release with the fix is stable in Gentoo, the daily workflow notices that this patch applies in reverse and opens the pull request that removes this package. If review changed the code, the patch may simply stop applying instead; that gives a draft pull request too, and the package is then removed by hand (see [AGENTS.md](../../AGENTS.md#retiring-a-package)).

## Tests

The package's [CI](../../.github/workflows/openrgb-plugin-effects-ci.yml) runs when the package, its scripts or its workflows change:

- `scripts/tests/test_openrgb_plugin_effects_bump.py`: the bump script, offline, against a fake Gentoo repository and release tarballs.
- pkgcheck.
- `scripts/tests/test_openrgb_plugin_effects.sh`, in Gentoo's stage3 container, on pull requests and manual runs. It checks that the ebuild and `files/` are still Gentoo's apart from the two changes above, that `emerge` picks it over Gentoo's version, that the patch is applied and the package builds, and that the installed plugin comes from the overlay and was built from the fixed `Sequence.cpp`.

Details: [scripts/tests/README.md](../../scripts/tests/README.md#openrgb-plugin-effects).

How the fix was checked, from the merge request: a frame-by-frame simulation of the effect over 12 hours shows the wrong-color frames with the original code and none with the patch. The patched build, Gentoo's 1.1 with this patch through `/etc/portage/patches`, runs on the owner's desktop (ASUS Aura mainboard and its addressable header, SteelSeries Apex 7 TKL), where a video of the original build showed one wrong-color frame at every color change. The merge request reports the long-run result.

## Changes

- **1.1-r100:** first version, Gentoo's `openrgb-plugin-effects-1.1.ebuild` with the Sequence fix.
