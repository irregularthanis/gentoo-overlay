# `xfce-base/xfce4-settings`

Gentoo's `xfce4-settings` with one patch. It adds **Mirror of:** to the display settings, so some displays can mirror each other while the rest stay extended. Everything else is Gentoo's ebuild unchanged, and the overlay follows Gentoo's stable version automatically.

Current version: **4.20.5-r100**, from Gentoo's `xfce4-settings-4.20.5.ebuild`.

## Contents

- [Why](#why)
- [What the patch changes](#what-the-patch-changes)
- [Installing](#installing)
- [How it replaces Gentoo's package](#how-it-replaces-gentoos-package)
- [Following Gentoo](#following-gentoo)
- [Upstream](#upstream)
- [Tests](#tests)
- [Changes](#changes)

## Why

Xfce's **Mirror displays** checkbox mirrors all displays or none. With three displays you can't, for example, show the same picture on a monitor and a capture card while a second monitor stays extended beside them. Before this patch, the only way was `xrandr` by hand:

```sh
xrandr --output DisplayPort-1 --mode 1920x1080 --rotate right --pos 0x0 \
       --output DisplayPort-0 --mode 1920x1080 --rate 240 --primary --pos 1080x0 \
       --output HDMI-A-0     --mode 1920x1080 --rate 240 --pos 1080x0
```

The display settings dialog can't set up that layout itself.

## What the patch changes

In **Settings → Display → General**, each display gets a **Mirror of:** row below **Reflection** (shortcut Alt+O):

| Choice | What happens |
|---|---|
| **None** | The display isn't mirroring another. Choosing it after mirroring moves the display to the right of the rest of the layout. |
| Another display, e.g. **1 - Samsung Electric Company 27"** | The selected display takes that display's position, rotation, reflection and scale, and a resolution of the same size. Of the refresh rates at that size, it keeps the one closest to its current rate. |

Only displays the selected one can match are listed: they must be on, and the selected display must have a resolution of the same size and support the same rotation.

Click **Apply**, as for any other change. The layout can be saved as a display profile like any other.

The patch also fixes dragging in the layout. Once two displays mirrored each other, no other display could be dragged and snapped into place, because the mirrored pair counted as overlapping. Mirrored pairs are now allowed, except for the display you are dragging, so a drag still can't start a mirror by accident.

Only the display settings dialog changes. `xfsettingsd`, which applies the settings, already handles displays that share a position.

## Installing

With the overlay enabled and `~amd64` accepted from it (see [Enabling the overlay](../../README.md#enabling-the-overlay)):

```sh
emerge -1av xfce-base/xfce4-settings
```

The list shows the current version above with `::irregularthanis`. Then close and reopen the display settings.

If you applied the patch yourself through `/etc/portage/patches`, delete that copy first. Otherwise Portage applies the same changes twice and the build fails:

```sh
rm -r /etc/portage/patches/xfce-base/xfce4-settings*
```

To go back to Gentoo's version, mask this one and reinstall:

```sh
echo 'xfce-base/xfce4-settings::irregularthanis' >> /etc/portage/package.mask/xfce4-settings
emerge -1av xfce-base/xfce4-settings
```

## How it replaces Gentoo's package

The overlay has a package with the same name as Gentoo's. It's not a new slot: `xfce4-settings` has a single slot (`SLOT="0"`), so only one copy is ever installed. Portage looks at the versions from every repository together and installs the highest version that your keywords allow.

The overlay's version is Gentoo's newest amd64-stable version with the revision raised by 100:

| Gentoo | Overlay |
|---|---|
| `xfce4-settings-X.Y.Z.ebuild` | `xfce4-settings-X.Y.Z-r100.ebuild` |
| `xfce4-settings-X.Y.Z-r1.ebuild` | `xfce4-settings-X.Y.Z-r101.ebuild` |

So it is higher than every Gentoo revision of the same version, including `~amd64` ones, and wins without repository priorities or masks.

The ebuild is Gentoo's with two changes: `KEYWORDS="~amd64"`, like every package in this overlay, and a `PATCHES` line, with a comment, for `files/xfce4-settings-X.Y.Z-display-settings-mirror-of.patch`. The patch file starts with a description of the change.

## Following Gentoo

A [daily workflow](../../.github/workflows/xfce4-settings-bump.yml) runs [`scripts/xfce4_settings_bump.py`](../../scripts/xfce4_settings_bump.py) against Gentoo's repository and compares the overlay's ebuild with Gentoo's newest amd64-stable one:

| Gentoo's newest stable ebuild | Pull request |
|---|---|
| The same as the overlay's base | None |
| Same version, ebuild changed (e.g. a dependency) | The overlay's ebuild updated to match |
| A new revision of the same version | The new ebuild, same patch |
| A new version, and the patch applies with no fuzz | The new ebuild, and the patch written again against the new release |
| A new version, and the patch doesn't apply | **Draft**, with the patch's output: the patch needs porting. The run fails, so GitHub emails the owner |
| A new version that already has the change (the patch applies in reverse) | **Draft** removing the package. The run fails too |

Each pull request also updates the version in the [package table](../../README.md#packages), the "Current version" line above and the [Changes](#changes) list. The workflow regenerates the Manifest and metadata cache, checks the ebuild against Gentoo's and runs pkgcheck, then starts the [package's CI](../../.github/workflows/xfce4-settings-ci.yml) on the pull request, which builds it. Nothing is merged automatically.

Between Gentoo stabilizing a new version and that pull request being merged, Gentoo's version is the higher one, and `emerge -uDN @world` would install it without the patch. To always get the overlay's version, mask Gentoo's:

```sh
echo 'xfce-base/xfce4-settings::gentoo' >> /etc/portage/package.mask/xfce4-settings
```

Remove that mask if the overlay drops the package.

## Upstream

The request is [xfce4-settings#241](https://gitlab.xfce.org/xfce/xfce4-settings/-/work_items/241): "I have 4 displays, I only want 2 of them to show the same content". It had been open since 2020.

The change is proposed upstream as [xfce4-settings!233](https://gitlab.xfce.org/xfce/xfce4-settings/-/merge_requests/233), against Xfce's development branch (`master`, the 4.21 series):

| | |
|---|---|
| Status | Open, ready for review, no review yet (checked 2026-12-11) |
| Upstream CI | Passes: gcc and clang builds, clang-format, dist |
| Tested | X11, Xfce 4.20.5 on Gentoo, RX 9070 XT, three displays with an Elgato HD60 X capture card mirroring the main monitor; the MR lists the full system. Not tested on Wayland |

The MR's commit is this patch rebased on `master`, where it applied without changes. Review may still change it.

Once a release with the change is stable in Gentoo, the daily workflow notices that this patch applies in reverse and opens the pull request that removes this package. If review changed the code, the patch may simply stop applying instead; that gives a draft pull request too, and the package is then removed by hand (see [AGENTS.md](../../AGENTS.md#retiring-a-package)).

## Tests

The package's [CI](../../.github/workflows/xfce4-settings-ci.yml) runs when the package, its scripts or its workflows change:

- `scripts/tests/test_xfce4_settings_bump.py`: the bump script, offline, against a fake Gentoo repository and release tarballs.
- pkgcheck.
- `scripts/tests/test_xfce4_settings.sh`, in Gentoo's stage3 container, on pull requests and manual runs. It checks that the ebuild is still Gentoo's apart from the two changes above, that `emerge` picks it over Gentoo's version, that the patch applies and the package builds, and that the installed dialog has the **Mirror of:** row in its own row of the settings grid.

Details: [scripts/tests/README.md](../../scripts/tests/README.md#xfce4-settings).

Tested by hand on X11 with three outputs: an Elgato capture card on HDMI mirroring a Samsung monitor, with a rotated BenQ monitor extended beside them.

## Changes

- **4.20.5-r100:** first version, Gentoo's `xfce4-settings-4.20.5.ebuild` with the "Mirror of" patch.
