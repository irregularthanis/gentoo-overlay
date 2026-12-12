# xfce4-settings UI tests

- [What runs](#what-runs)
- [Setup](#setup)
- [X11 cases](#x11-cases)
- [Wayland cases](#wayland-cases)
- [Expected results](#expected-results)
- [Not covered](#not-covered)
- [Running](#running)
- [Files](#files)

The display settings dialog of [`xfce-base/xfce4-settings`](../../../xfce-base/xfce4-settings/README.md), opened and driven the way a user drives it, on virtual displays. Each case runs against two builds of the release the overlay's ebuild packages:

| Build | What |
|---|---|
| `stock` | the release tarball, as Xfce ships it |
| `patched` | the tarball plus the overlay's patch, as the ebuild builds it |

Stock is the baseline: its results show what the patch changes.

## What runs

The [xfce4-settings CI](../../../.github/workflows/xfce4-settings-ci.yml) has two jobs, **UI tests (X11)** and **UI tests (Wayland)**, on pull requests that change the package or these tests, and on manual runs. Each runs `ci.sh`:

1. Takes the version from the overlay's ebuild, downloads its tarball from archive.xfce.org and checks it against the Manifest's SHA512.
2. Builds the test image from Xfce's own CI image, `xfce/xfce-build`, pinned by digest.
3. Builds `stock` and `patched` with autotools, in containers capped at 2 CPUs and 4 GB.
4. Runs the cases against both builds and writes a table of passed, failed and informational checks to the job summary.
5. Fails if a check fails on `patched`. Failures on `stock` are expected where the patch fixes something (see [Expected results](#expected-results)) and don't fail the job.

Logs, screenshots and xfsettingsd's debug output are uploaded as the job's artifact (`ui-x11-results`, `ui-wayland-results`).

## Setup

X11 runs Xorg's dummy driver with three connected outputs, laid out like a desktop where a capture card mirrors the main monitor and a third monitor is extended:

| Name | Output | Mode | Position | Role |
|---|---|---|---|---|
| C | DUMMY2 | 1680x1200 (custom, only C has it) | 0,0 | extended, left |
| A | DUMMY0 | 1920x1080 | 1680,0 | main monitor |
| B | DUMMY1 | 1920x1080 | 3600,0 | capture card, to mirror A |

The dummy driver can't rotate outputs, so C differs from A and B by size instead of by rotation. C's custom mode also gives a target that A and B can't mirror. `LAYOUT=origin` puts the pair at the origin instead: A at 0,0, B at 1920,0, C at 3840,0. `LAYOUT=three` gives all three 1920x1080, side by side (A 0,0, B 1920,0, C 3840,0), so any of them can mirror any other.

The dialog is driven through the accessibility bus (`ui.py`), and drags through xdotool on the preview, using the preview's scale from `main.c`. Results are read from `xrandr`, xfconf and screenshots. Each case starts a fresh session: Xorg, D-Bus, xfconfd, the accessibility bus and the build's `xfsettingsd`.

## X11 cases

"Apply" means pressing Apply and then "Keep this configuration". Positions are layout pixels. Cases that need "Mirror of" record only an INFO line on stock; on stock, the mirrored pair is made with xrandr where a case needs one.

| # | Case | Steps | Expected |
|---|---|---|---|
| X1 | Mirror all, then extend | Stock: check "Mirror displays", Apply. Uncheck it, Apply | All three outputs at one origin with one size; afterwards no two outputs overlap. Patched has no checkbox: see X14 and X21 |
| X2 | Mirror B of A, pair away from the origin | Select B, "Mirror of" A, Apply | B has A's position (1680,0) and mode; C unchanged; no "Mirror displays" checkbox; B's and A's "Mirror of" show each other |
| X3 | Mirror B of A, pair at the origin | `LAYOUT=origin`, then as X2 | B at 0,0 with A's mode; C unchanged |
| X4 | Stop mirroring | After X2: select B, "Mirror of" None, Apply | B placed right of the rest (3600,0), nothing overlaps |
| X5 | Target with no common mode | Select B, list "Mirror of" | C isn't offered; A is |
| X6 | Drag the third output around the pair | After X2: drag C from the left of the pair to its right, Apply | C snapped right of the pair, no overlap; B still mirrors A |
| X7 | Drag one of the pair | After X2: drag the pair's middle down by 600, Apply | Patched: the pair moves together to 1680,600; nothing overlaps |
| X8 | Drag C onto the pair | After X2: drag C onto the pair's middle, Apply | C doesn't end up overlapping the pair |
| X9 | Restore instead of keep | After X2: "Mirror of" None, Apply, "Restore the previous configuration". Stock: "Mirror displays" kept, unchecked, Apply, Restore | The kept mirror is back |
| X10 | Saved across a restart | After X2: restart xfsettingsd; close and reopen the dialog | xrandr unchanged; B's "Mirror of" still shows A |
| X11 | Mirror all over a partial mirror | Stock only, which has the checkbox | Recorded |
| X12 | New output, "mirror" set for new outputs | After X2: connect a fourth output (see [Not covered](#not-covered)) | Patched: joins the pair at 1680,0. Stock: at 0,0, on C |
| X13 | New output, "extend" set for new outputs | As X12 with "extend" | Placed right of everything, nothing overlaps |
| X14 | Mirror all three with "Mirror of" | `LAYOUT=three`: B "Mirror of" A, Apply; C "Mirror of" A, Apply | All three at A's position; C's "Mirror of" shows A |
| X15 | Mirror an output that mirrors another | `LAYOUT=three`: B "Mirror of" A, Apply; C "Mirror of" B, Apply | C joins A and B; B still mirrors A |
| X16 | Stop one of three mirroring | After X14: B "Mirror of" None, Apply | A and C still mirrored; B right of them (1920,0); nothing overlaps |
| X17 | Drag a group of three | After X14, a fourth output D at 1920,0: drag the group right by 3840, Apply | The three stay mirrored, right of D; nothing overlaps |
| X18 | New output, "mirror", no mirror, primary set | `LAYOUT=three`, B primary: connect a fourth output | Patched: mirrors the primary (B, 1920,0) |
| X19 | New output, "mirror", no mirror, no primary | `LAYOUT=three`, no primary: connect a fourth output | At the origin, on A, as stock |
| X20 | New output, "mirror", target's mode missing | C (custom 1680x1200 mode) primary: connect a fourth output | Falls back to the origin in its preferred mode, as stock; xfsettingsd logs why |
| X21 | Mirror all from the quick-setup popup | `LAYOUT=three`, `xfce4-display-settings -m` (opens with Extend selected): press Mirror | All three at 0,0 with one size, the first mode they all have (2048x1536 on the dummy driver), as stock. With "Mirror of": reopening the dialog, B's and C's "Mirror of" show A |
| X23 | Popup: mirror, then extend | As X21, then press Extend | Mirrored first; then A and B apart again, side by side, as stock |

## Wayland cases

labwc's headless backend with three outputs, the dialog using wlr-output-management. Results are read with `wlr-randr`. Headless outputs have only custom modes: output 3 gets 1680x1200, outputs 1 and 2 get 1920x1080.

labwc leaves an output automatically placed until a configuration changes its position, and wlroots moves automatically placed outputs right of the others on every layout change. xfsettingsd sends every output, so in a fresh session any change that moves one output would move the others too, stock included. `restart-wl.sh` moves every output away and back first, so all three keep their positions.

| # | Case | Expected |
|---|---|---|
| W0 | Stock only: the dialog lists the three outputs | Three outputs, no "Mirror of" |
| W1 | Patched: "Mirror of" offered | Output 2 (same mode) offered to output 1, output 3 (1680x1200 only) not |
| W2 | Mirror output 1 of output 2, Apply | Output 1 at output 2's position with its mode; output 3 unchanged |
| W3 | Stop mirroring | Output 1 right of the rest; the others unchanged |

## Expected results

On `patched`, every check passes. On `stock`, these fail, as they show what the patch fixes:

| Case | Check | Why |
|---|---|---|
| X6 | C right of the pair | After the drag, stock leaves C where it was, at 0,0, left of the pair |
| X12 | no overlap | With "mirror" set for new outputs, stock puts a new output at 0,0, on C, not on the pair |
| X17 | the group moved right of D | Stock drags one output of the group, not the group |

Stock was last run in full on 2026-12-12 (`xfce4-settings-4.20.5`, these three failures, every other check passing).

Exact counts are in each run's job summary.

## Not covered

- Rotation, reflection and scale of a mirror target: the dummy driver can't rotate. Tested by hand on a desktop with a rotated monitor.
- Drags on Wayland: no pointer automation in the headless compositor.
- The patch's change to xfsettingsd for new outputs on Wayland: labwc's headless outputs can't be connected at runtime and have only custom modes, so that path is compiled but not run.
- Real hotplug with EDIDs: the dummy outputs have none. The fourth output is connected by a mode set and switched off at once, so xfsettingsd sees a connected output without a CRTC, as on a hotplug. xfsettingsd reloads with `XRRGetScreenResourcesCurrent`, which doesn't ask the driver for connection changes, so the runner then polls once (`xrandr -q`) and sends one more screen change (a larger screen) for xfsettingsd to see the output.
- Restore on a session's first Apply: a fresh profile has no saved configuration, so "Restore the previous configuration" changes nothing, on stock too. X9 starts from a kept configuration.

## Running

Locally, with Docker, from the overlay's root:

```sh
scripts/tests/xfce4-settings-ui/ci.sh x11            # what the X11 job runs
scripts/tests/xfce4-settings-ui/ci.sh x11 X2 X7      # some cases
scripts/tests/xfce4-settings-ui/ci.sh wayland        # what the Wayland job runs
```

Results go to `scripts/tests/xfce4-settings-ui/results/<build>/<case>.txt` (and `.png` on X11), the tarball to `dist/`; both are ignored by git. Once built, `run-x11.sh patched X14` and `run-wl.sh patched` rerun cases without building again. Don't edit `run-x11.sh` or `run-wl.sh` while they run: bash reads a script as it runs it. The dialog's process name is cut to 15 characters, so the runners match it as `xfce4-display-s` and wait for it to exit before opening it again.

## Files

| File | What |
|---|---|
| `ci.sh` | Downloads and checks the tarball, builds the image and both builds, runs the cases, writes the summary |
| `Dockerfile` | `xfce/xfce-build` plus Xorg's dummy driver, labwc, xdotool, AT-SPI |
| `build.sh` | Builds a tarball, optionally patched, into `/opt/<build>` (in the container) |
| `x11-session.sh`, `restart.sh` | An X11 session with three dummy outputs; a fresh one with the dialog open |
| `wl-session.sh`, `restart-wl.sh` | The same for labwc's headless backend |
| `run-x11.sh`, `run-wl.sh` | The cases |
| `ui.py` | Drives the dialog through AT-SPI: combo boxes, buttons, the popup's radio buttons (found by the label under each), output selection, drags |
| `layout.py` | Reads the layout from xrandr and reports overlapping outputs |
| `xorg-dummy.conf` | The dummy driver with four outputs |
