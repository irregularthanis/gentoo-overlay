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

Only displays the selected one can match are listed: they must be on, and the selected display must have a resolution of the same size and support the same rotation. To mirror every display, choose the same display in each one's **Mirror of:**. The **Mirror displays** checkbox below the layout is gone, as the upstream review asked; the quick setup for two displays (Fn+F7 or `xfce4-display-settings -m`) keeps its Mirror button. That button now goes through the same per-display mirroring: the first display goes to the top left corner in a resolution every display has, and each other display mirrors it, so the main dialog then shows the first display in each one's **Mirror of:**.

Click **Apply**, as for any other change. The layout can be saved as a display profile like any other.

Dragging in the layout works with mirrored displays. Dragging any display of a mirror moves all of them, and they stay mirrored. Before, once two displays mirrored each other, no other display could be dragged into place, because the mirrored pair counted as overlapping.

`xfsettingsd`, which applies the settings, changes for one case: **Settings → Display → Advanced → When new displays are connected: Mirror**. A newly connected display used to go to the top left corner in its own preferred resolution, which mirrors nothing unless every display is there with that resolution. Now it shows what an existing mirror shows (preferring the one with the primary display), else what the primary display shows, else what the top left display shows: same position, rotation and scale, and a resolution of the same size. Without such a resolution it goes to the top left corner as before. On Wayland there is no primary display, so the primary step is skipped.

In the code, mirroring one display is part of the display settings backends (`display-settings.c` and its X11 and Wayland versions), next to mirroring all of them, as the upstream review asked.

## Installing

With the overlay enabled (see [Enabling the overlay](../../README.md#enabling-the-overlay)), accept this package from it. It isn't in that section's list, so only those who want the patched build get it:

```sh
echo 'xfce-base/xfce4-settings::irregularthanis ~amd64' >> /etc/portage/package.accept_keywords/irregularthanis
```

Then:

```sh
emerge -1av xfce-base/xfce4-settings
```

The list shows the current version above with `::irregularthanis`. Then close and reopen the display settings, and restart `xfsettingsd` (`xfsettingsd --replace &`) or log out and in.

If the list shows a newer version from `::gentoo` instead, your system accepts `~amd64` for every package (`ACCEPT_KEYWORDS="~amd64"`), and Gentoo has a testing release newer than the stable one the overlay follows. That release doesn't have the patch. Mask Gentoo's copy, so the overlay's is used, and run the `emerge` again:

```sh
echo 'xfce-base/xfce4-settings::gentoo' >> /etc/portage/package.mask/xfce4-settings
```

Remove that line when the overlay retires the package.

The patch changed on 2026-12-12 without a new revision: the overlay's revision is always Gentoo's plus 100. If you installed 4.20.5-r100 before, `emerge -uDN @world` doesn't rebuild it; run the `emerge -1av` above again.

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

So it is higher than every Gentoo revision of the same version, including `~amd64` ones, and wins without repository priorities or masks. A newer Gentoo version is still higher; on a system that accepts it, see the mask in [Installing](#installing).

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

A bump pull request that is already open is turned into a draft too when a later run finds a problem. A later run without problems leaves it a draft: mark it ready for review by hand.

Each pull request also updates the version in the [package table](../../README.md#packages), the "Current version" line above and the [Changes](#changes) list. The workflow regenerates the Manifest and metadata cache, checks the ebuild against Gentoo's and runs pkgcheck, then starts the [package's CI](../../.github/workflows/xfce4-settings-ci.yml) on the pull request, which builds it. Nothing is merged automatically.

To run it by hand: `scripts/xfce4_settings_bump.py [--gentoo DIR] [--dry-run]` (default `--gentoo /var/db/repos/gentoo`), then regenerate the Manifest and this package's metadata cache entries as in [AGENTS.md, step 7](../../AGENTS.md#7-manifest-and-metadata-cache). Run plainly, `egencache` regenerates the synced copy in `/var/db/repos/irregularthanis` on a machine with the overlay enabled, not your checkout.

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
| Status | Draft (checked 2026-12-12). The maintainer reviewed it and plans to implement the feature in the 4.22 development cycle, using the MR as a starting point |
| Review | Put per-display mirroring into the display settings backends instead of `main.c`, and remove the **Mirror displays** checkbox. Code that assumes mirrored displays are at 0,0 must be checked, and dragging tested with three displays |
| Upstream CI | Passes: gcc and clang builds, clang-format, dist |

The MR holds this patch's first version (overlay 4.20.5-r100 before 2026-12-12). This version follows the review, and also fixes where `xfsettingsd` puts new displays (see [What the patch changes](#what-the-patch-changes)); it isn't on the MR.

Once a release with the change is stable in Gentoo, the daily workflow notices that this patch applies in reverse and opens the pull request that removes this package. If review changed the code, the patch may simply stop applying instead; that gives a draft pull request too, and the package is then removed by hand (see [AGENTS.md](../../AGENTS.md#retiring-a-package)).

## Tests

The package's [CI](../../.github/workflows/xfce4-settings-ci.yml) runs when the package, its scripts or its workflows change:

- `scripts/tests/test_xfce4_settings_bump.py`: the bump script, offline, against a fake Gentoo repository and release tarballs.
- pkgcheck.
- `scripts/tests/test_xfce4_settings.sh`, in Gentoo's stage3 container, on pull requests and manual runs. It checks that the ebuild is still Gentoo's apart from the two changes above, that `emerge` picks it over Gentoo's version, that the patch applies and the package builds, that the installed dialog has the **Mirror of:** row in its own row of the settings grid and no **Mirror displays** checkbox, and that the installed `xfsettingsd` has the new-display mirroring.
- `scripts/tests/test_xfce4_settings_ui.py`: the UI tests' layout helpers, offline, against sample `layout.py` and `wlr-randr` output, so a check can't pass when the session is gone, and the case lists.
- The UI tests, on pull requests and manual runs: the dialog on virtual displays, Xorg's dummy driver with three or four outputs and labwc's headless backend with three, driven through the accessibility bus and dragged in its layout. The cases cover mirroring two or three displays, stopping, restoring, dragging mirrored groups, restarting `xfsettingsd`, new displays with "Mirror" and "Extend", and the quick-setup popup, each against the stock release and the patched build. See [the cases](../../scripts/tests/xfce4-settings-ui/README.md).

Details: [scripts/tests/README.md](../../scripts/tests/README.md#xfce4-settings).

The first version was tested by hand on X11 with three outputs: an Elgato capture card on HDMI mirroring a Samsung monitor, with a rotated BenQ monitor extended beside them. This version: by hand on the same desktop on 2026-12-12, mirroring, stopping, dragging the mirrored pair, reopening the dialog, and the quick setup's Mirror and Extend.

## Changes

- **4.20.5-r100:** on 2026-12-12, the patch follows the upstream review: mirroring in the display settings backends, no **Mirror displays** checkbox, mirrored displays dragged together, the quick setup's Mirror button built on the same per-display mirroring; `xfsettingsd` mirrors a new display onto an existing mirror or the primary display. Same revision: reinstall with `emerge -1` (see [Installing](#installing)).
- **4.20.5-r100:** first version, Gentoo's `xfce4-settings-4.20.5.ebuild` with the "Mirror of" patch.
