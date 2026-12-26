# UI tests for the "Mirror of" display settings patch

- [Summary](#summary)
- [What the patch changes](#what-the-patch-changes)
- [Results](#results)
- [How the tests work](#how-the-tests-work)
- [Layouts](#layouts)
- [X11 cases](#x11-cases)
- [Wayland cases](#wayland-cases)
- [Results per case](#results-per-case)
- [Not covered](#not-covered)
- [Running the tests](#running-the-tests)
- [Files](#files)

## Summary

These tests open the xfce4-settings display dialog on virtual displays and use it the way a user does: they select outputs, choose items in combo boxes, press Apply and "Keep this configuration", drag outputs in the layout preview, and connect a new output. Results come from `xrandr` (X11) or `wlr-randr` (Wayland) and from the dialog's own widgets.

The patch under test adds a per-output **Mirror of:** row to the display dialog. It also changes `xfsettingsd`, the settings daemon, for outputs connected while "mirror" is chosen for new displays. It was written for [xfce4-settings#241](https://gitlab.xfce.org/xfce/xfce4-settings/-/work_items/241), mirroring two of three displays, and first proposed as [!233](https://gitlab.xfce.org/xfce/xfce4-settings/-/merge_requests/233). The version tested here follows the review of !233. The patch is `xfce4-settings-<version>-display-settings-mirror-of.patch` in [the package's `files/`](../../../xfce-base/xfce4-settings/files/), against the release the ebuild packages; [`ci.sh`](ci.sh) reads that version from the ebuild.

Every case runs against two builds of the same release:

| Build | What |
|---|---|
| `stock` | the xfce4-settings release tarball of the ebuild's version from archive.xfce.org, unchanged |
| `patched` | the same tarball plus the patch |

Stock is the baseline. Where both builds behave the same, the patch changed nothing there. Where stock fails a check, the patch fixes something.

The tests run in this overlay's CI ([workflow](../../../.github/workflows/xfce4-settings-ci.yml), jobs **UI tests (X11)** and **UI tests (Wayland)**) on every pull request that changes the package or the tests. The same script runs them locally with Docker; see [Running the tests](#running-the-tests).

## What the patch changes

| Change | Cases |
|---|---|
| **Mirror of:** per output. Choosing an output gives the selected one the same origin, rotation, reflection and scale, and a mode of the same size, keeping the refresh rate closest to its current one. Only outputs it can match are listed | X2, X3, X5, X14, X15, W1, W2, W4, W5, W6 |
| **None** moves the output to the right of the rest of the layout | X4, X16, W3, W7 |
| The **Mirror displays** checkbox is gone; mirroring all outputs is choosing the same output in each **Mirror of:** | X1, X2, X14, W5, W9, W12 |
| Mirroring is in the display settings backends (`xfce_display_settings_mirror_output()` and its X11 and Wayland class methods). Mirroring all outputs, the quick-setup popup's Mirror button, goes through the same code | X21, X23, W11 |
| Outputs sharing an origin don't count as overlapping, and dragging one output of a mirror moves all of them | X6, X7, X8, X17 |
| `xfsettingsd` with "mirror" for new displays: a new output joins an existing mirror, else the primary output, else the output at the origin, in a mode of the same size; without such a mode it stays at the origin in its preferred mode, as before | X12, X18, X19, X20 |
| Unchanged behaviour that must keep working: restore after Apply, saved across restarts, "extend" for new displays | X9, X10, X13, W8, W10 |

## Results

Latest full run: [CI run 51923233518](https://github.com/irregularthanis/gentoo-overlay/actions/runs/51923233518), 2026-12-26, the patch as of commit `6acba06`. The X11 job took 12 minutes and the Wayland job 6.

| Job | Build | Pass | Fail | Info |
|---|---|---|---|---|
| X11 | stock | 25 | 3 | 41 |
| X11 | patched | 53 | 0 | 41 |
| Wayland | stock | 8 | 0 | 8 |
| Wayland | patched | 25 | 0 | 26 |

Stock fails three checks, all of which the patch fixes:

| Case | Check | What stock does |
|---|---|---|
| X6 | C right of the pair | The drop is refused and C stays where it was. Stock counts two mirrored outputs as overlapping, so with a mirror in the layout no other output can be dragged into place |
| X12 | no overlap | With "mirror" for new displays, the new output goes to 0,0 in its preferred mode (1920x1200), on top of C, not onto the mirrored pair |
| X17 | the group moved right of D | The drop is refused for the same reason as X6; the group stays where it was |

Each run's job summary has the same tables. Its artifacts (`ui-x11-results`, `ui-wayland-results`) hold every case's log and, on X11, a screenshot of the screen at the end of the case. GitHub keeps them for 90 days; [Results per case](#results-per-case) below keeps the layouts.

## How the tests work

**Builds.** `ci.sh` reads the version from the overlay's ebuild and downloads the release tarball from archive.xfce.org. It checks the tarball against the SHA512 in the overlay's Manifest. It builds `stock` from the tarball and `patched` from the tarball plus the patch, with `./configure --enable-xrandr --enable-wayland` and `make`, into `/opt/stock` and `/opt/patched`. The build container is Xfce's own CI image, [`xfce/xfce-build`](https://hub.docker.com/r/xfce/xfce-build) (Ubuntu with the Xfce 4.21 development stack), pinned by digest, plus Xorg's dummy driver, labwc, xdotool and AT-SPI. Both builds give the same 27 compiler warnings.

**A session per case.** Every case starts a fresh container (2 CPUs, 4 GB) with:

- on X11, Xorg with the dummy driver and three connected outputs (see [Layouts](#layouts)); on Wayland, labwc's headless backend with three outputs;
- a D-Bus session bus, the accessibility bus and `xfconfd`, so settings start empty;
- the build's `xfsettingsd`, with `XFSETTINGSD_DEBUG=displays`, so its decisions are logged;
- the build's `xfce4-display-settings`.

No state carries from one case to the next.

**Driving the dialog.** `ui.py` finds widgets on the accessibility bus by role and name, the way a screen reader does. It finds combo boxes by the label they're labelled by ("Mirror of:"), selects outputs through the output combo box, and presses buttons by name: "Apply", "Keep this configuration", "Restore the previous configuration", "Mirror displays". The quick-setup popup's buttons have no accessible names, so each is found by the label or combo box under it: "Mirror Displays", the extend combo box, "Only DUMMY0 (1)".

**Dragging.** The layout preview has no accessible children, so drags go through xdotool. `ui.py drag` takes a point in layout pixels and a distance. It maps them onto the preview the way `main.c` paints it: the layout's bounding box from `xrandr`, scaled to fit inside the preview's `MARGIN` of 16 pixels and centered. Then it presses, moves in ten steps and releases. Every drag is followed by Apply, so the result is read from `xrandr`, not from the preview.

**New outputs (X11).** The dummy driver's fourth output, DUMMY3, starts disconnected. A case connects it the way a monitor connects: a mode set connects it, and switching it off at once leaves a connected output without a CRTC. `xfsettingsd` reloads with `XRRGetScreenResourcesCurrent`, which doesn't ask the driver for connection changes. So the runner polls once (`xrandr -q`) and changes the screen size once, to send the screen-change event a real hotplug sends. The "when new displays are connected" choice is set in xfconf (`/Notify`: 2 mirror, 3 extend) before the output connects.

**Checks.** Each check is a comparison on the resulting layout, and every case logs the layout before and after:

- "B has A's geometry" means equal `WxH+X+Y`.
- "no overlap" means no two outputs overlap, where two outputs with the same origin and size count as a mirror, not as an overlap (`layout.py`).
- "Mirror of shows A" reads the combo box's current item.

Each line is PASS, FAIL or INFO. INFO lines record what happened without judging it: layouts, combo box items, `xfsettingsd`'s log lines, and cases that don't apply to a build (stock has no **Mirror of:**). A job fails when any check fails on `patched`.

## Layouts

X11 uses Xorg's dummy driver with three connected outputs, laid out like the desktop the patch was written for, where a capture card mirrors the main monitor and a third monitor is extended beside them:

| Name | Output | Mode | Position | Role |
|---|---|---|---|---|
| C | DUMMY2 | 1680x1200 (a custom mode only C has) | 0,0 | extended, left |
| A | DUMMY0 | 1920x1080, primary | 1680,0 | main monitor |
| B | DUMMY1 | 1920x1080 | 3600,0 | capture card, to mirror A |

The dummy driver can't rotate outputs (the real desktop's third monitor is rotated), so C differs from A and B by size instead. Its custom mode also gives a target A and B can't mirror. The pair sits away from the origin on purpose: code that assumes a mirror is at 0,0 shows up there. Two more layouts:

- `LAYOUT=origin`: A at 0,0, B at 1920,0, C at 3840,0, the pair at the origin.
- `LAYOUT=three`: all three 1920x1080 side by side (A 0,0, B 1920,0, C 3840,0), so any output can mirror any other.

All dummy outputs also have the driver's standard modes, so a size every output has always exists: the popup's Mirror button is always available. With no other common size, mirroring all three uses 2048x1536.

Wayland uses labwc's headless backend with three outputs. Headless outputs have only custom modes: output 3 gets 1680x1200, outputs 1 and 2 get 1920x1080, laid out like X11 (3 at 0,0, 2 at 1680,0, 1 at 3600,0). Output 1 (HEADLESS-1) plays B, output 2 A and output 3 C. `LAYOUT=origin` and `LAYOUT=three` lay them out as on X11; with `three`, output 3 gets 1920x1080 too. A headless output has only the mode it's given, so mirroring all three needs `three`.

## X11 cases

"Apply" means pressing Apply and then "Keep this configuration". Positions are layout pixels. On stock, which has no **Mirror of:**, cases that need it only log an INFO line. Where a case needs a mirrored pair on stock, `xrandr` makes it and the dialog is reopened.

| # | Case | Steps | Expected |
|---|---|---|---|
| X1 | Mirror all, then extend | Stock: check "Mirror displays", Apply; uncheck it, Apply | All three at one origin with one size; afterwards nothing overlaps. Patched has no checkbox: see X14 and X21 |
| X2 | Mirror B of A, pair away from the origin | Select B, **Mirror of** A, Apply | B has A's position (1680,0) and mode; C unchanged; no overlap; no "Mirror displays" checkbox; B's and A's **Mirror of** show each other |
| X3 | Mirror B of A, pair at the origin | `LAYOUT=origin`, then as X2 | A and B at 0,0 with A's mode; no overlap |
| X4 | Stop mirroring | After X2: B, **Mirror of** None, Apply | B right of the rest (3600,0); no overlap |
| X5 | A target with no mode of the same size | Select B, list **Mirror of** | A offered, C (1680x1200 only) not |
| X6 | Drag the third output around the pair | After X2: drag C from left of the pair to its right, Apply | C right of the pair; B still mirrors A; no overlap |
| X7 | Drag one output of the pair | After X2: drag the pair's middle 600 down, Apply | The pair moves together to 1680,600; no overlap. Both outputs are under the pointer and the drag takes the one drawn on top |
| X8 | Drag C onto the pair | After X2: drop C on the pair's middle, Apply | C doesn't end up overlapping the pair; B still mirrors A |
| X9 | Restore instead of keep | After X2: **Mirror of** None, Apply, "Restore the previous configuration". Stock: "Mirror displays" applied and kept, then unchecked, Apply, Restore | Apply changes the layout; after Restore the kept mirror is back |
| X10 | Saved across a restart | After X2: move B with `xrandr`, restart `xfsettingsd`; then close and reopen the dialog | `xrandr` moves B; `xfsettingsd` restores the mirror; B's **Mirror of** still shows A |
| X12 | New output, "mirror" for new displays | After X2: connect a fourth output | Patched: it joins the pair at 1680,0; the pair stays mirrored; no overlap |
| X13 | New output, "extend" for new displays | As X12 with "extend" | Placed right of the others; the pair stays mirrored; no overlap |
| X14 | Mirror all three with **Mirror of** | `LAYOUT=three`: B **Mirror of** A, Apply; C **Mirror of** A, Apply | All three at A's position; C's **Mirror of** shows A |
| X15 | Mirror an output that mirrors another | `LAYOUT=three`: B **Mirror of** A, Apply; C **Mirror of** B, Apply | C joins A and B; B still mirrors A |
| X16 | One of three stops mirroring | After X14: B **Mirror of** None, Apply | A and C still mirrored; B right of them (1920,0); no overlap |
| X17 | Drag a group of three | After X14, with a fourth output D at 1920,0: drag the group right by 3840, Apply | The three stay mirrored and end up right of D; no overlap. Stock: the group made with `xrandr` |
| X18 | New output, "mirror", no mirror, primary set | `LAYOUT=three`, B primary: connect a fourth output | Patched: it mirrors the primary output (B, 1920,0) |
| X19 | New output, "mirror", no mirror, no primary | `LAYOUT=three`, no primary: connect a fourth output | At the origin, on A, as stock |
| X20 | New output, "mirror", target's mode missing | C (1680x1200, which the new output lacks) primary: connect a fourth output | At the origin in its preferred mode, as stock; `xfsettingsd` logs why |
| X21 | Mirror all from the quick-setup popup | `LAYOUT=three`, `xfce4-display-settings -m` (opens with Extend selected): press Mirror | All three at 0,0 with one size, as stock. Patched: reopened, the dialog shows A in B's and C's **Mirror of** |
| X23 | Popup: Mirror, then Extend | As X21, then press Extend | Mirrored first, then side by side again, as stock |

There is no X11: it checked "Mirror displays" over a pair made with **Mirror of**, which needs both, and no build has both (stock has no **Mirror of**, the patch removes the checkbox), so it never ran. There is no X22: it tested the popup with no common size, which the dummy driver can't produce (see [Layouts](#layouts)).

## Wayland cases

labwc leaves an output automatically placed until a configuration sets its position. wlroots moves automatically placed outputs right of the others on every layout change (`output_config_apply()` in labwc's `src/output.c`). `xfsettingsd` sends every output, so in a fresh session any change that moves one output moves the others too, on stock as well. `restart-wl.sh` therefore moves every output away and back first, so all three have set positions.

| # | Case | Expected |
|---|---|---|
| W0 | Stock only: the dialog lists the three outputs | Three outputs, no **Mirror of** |
| W1 | **Mirror of** offered | Output 2 (same mode) offered to output 1, output 3 (1680x1200 only) not |
| W2 | Output 1 **Mirror of** output 2, Apply | Output 1 at output 2's position (1680,0); output 3 unchanged; output 1's **Mirror of** shows output 2 |
| W3 | Stop mirroring | Output 1 right of the rest (3600,0); the others unchanged |
| W4 | As X3: `LAYOUT=origin`, output 1 **Mirror of** output 2 | Outputs 1 and 2 at 0,0 in 1920x1080; output 3 unchanged at 3840,0 |
| W5 | As X14: `LAYOUT=three`, outputs 1 and 3 **Mirror of** output 2 | All three at output 2's position; output 3's **Mirror of** shows output 1. It shows the first output, in the dialog's order, that the selected one mirrors, and output 3 now mirrors output 1 too (on X11, X14's A comes first) |
| W6 | As X15: `LAYOUT=three`, output 1 **Mirror of** output 2, output 3 **Mirror of** output 1 | Output 3 joins outputs 1 and 2; output 1 still mirrors output 2 |
| W7 | As X16: after W5, output 1 **Mirror of** None | Outputs 2 and 3 still mirrored; output 1 right of them (1920,0) |
| W8 | As X9: after W2 (kept), output 1 **Mirror of** None, Apply, "Restore the previous configuration" | Apply changes the layout; after Restore the kept mirror is back |
| W9 | As X2: after W2 | Output 2's **Mirror of** shows output 1; no "Mirror displays" checkbox |
| W10 | As X10: after W2, move output 1 with `wlr-randr`, restart `xfsettingsd`; close and reopen the dialog | `wlr-randr` moves output 1; `xfsettingsd` restores the mirror; output 1's **Mirror of** still shows output 2 |
| W11 | As X21 and X23, both builds: `LAYOUT=three`, `xfce4-display-settings -m`, press Mirror, then Extend | All three at one origin with one size, then outputs 1 and 2 apart |
| W12 | As X1, stock only: `LAYOUT=three`, check "Mirror displays", Apply; uncheck it, Apply | If stock has the checkbox on Wayland: all three at one origin, then apart. Otherwise logged |

## Results per case

From [CI run 49011364206](https://github.com/irregularthanis/gentoo-overlay/actions/runs/49011364206); W4–W12 from [CI run 51819713185](https://github.com/irregularthanis/gentoo-overlay/actions/runs/51819713185), where the other cases had the same results. Layouts are `xrandr` geometry (on Wayland, `wlr-randr` positions) after the case; "—" means the case doesn't apply to that build.

| # | Stock | Patched |
|---|---|---|
| X1 | Mirrored: all three 2048x1536 at 0,0. Extended: 0, 2048, 4096; no overlap | — (no checkbox) |
| X2 | — | A and B 1920x1080+1680+0, C unchanged at 0,0; both **Mirror of** show each other; no checkbox |
| X3 | — | A and B at 0,0; C at 3840,0 |
| X4 | — | B at 3600,0; no overlap |
| X5 | — | B's **Mirror of** lists None and A |
| X6 | **Fail**: C stays at 0,0, left of the pair (drop refused) | C 1680x1200+1920+0, the pair at 0,120; still mirrored. The dialog keeps the layout's left edge at 0 |
| X7 | A moves alone to 1680,1080; the mirror ends | A and B together at 1680,600; still mirrored |
| X8 | Drop refused; nothing moves | C below the pair at 0,1080, the pair at 0,0; still mirrored |
| X9 | Restored to all three at 0,0 (mirror all) | Restored to A and B at 1680,0 |
| X10 | — | `xfsettingsd` restores B to 1680,0; reopened dialog shows A |
| X12 | **Fail**: DUMMY3 1920x1200+0+0, on C; pair unchanged | DUMMY3 1920x1080+1680+0, with the pair |
| X13 | DUMMY3 at 5520,0 (a 1920 gap after the pair) | DUMMY3 at 3600,0, right after the pair |
| X14 | — | All three at 0,0; C shows A |
| X15 | — | All three at 0,0 |
| X16 | — | A and C at 0,0, B at 1920,0 |
| X17 | **Fail**: drop refused; group and D unchanged | Group at 1920,0, D at 0,0; still mirrored. The dialog keeps the layout's left edge at 0 |
| X18 | DUMMY3 at 0,0, on A (B is primary) | DUMMY3 at 1920,0, on B; log: `DUMMY3 mirrors CRTC 63 at 1920,0 (1920x1080)` |
| X19 | DUMMY3 at 0,0, on A | DUMMY3 at 0,0, on A; log: `DUMMY3 mirrors CRTC 62 at 0,0 (1920x1080)` |
| X20 | DUMMY3 1920x1200+0+0 | DUMMY3 1920x1200+0+0; log: `DUMMY3 can't mirror CRTC 64: no mode of 1680x1200 or rotation` |
| X21 | All three 2048x1536 at 0,0 | All three 2048x1536 at 0,0; B and C show A |
| X23 | Mirrored, then 0, 2048, 4096 | Mirrored, then 0, 2048, 4096 |
| W0 | Three outputs, no **Mirror of** | — |
| W1 | — | Output 1 is offered None and output 2 |
| W2 | — | Outputs 1 and 2 at 1680,0, output 3 at 0,0 |
| W3 | — | Output 1 at 3600,0 |
| W4 | — | Outputs 1 and 2 at 0,0, output 3 at 3840,0 |
| W5 | — | All three at 0,0; output 3's **Mirror of** shows output 1 |
| W6 | — | All three at 0,0 |
| W7 | — | Outputs 2 and 3 at 0,0, output 1 at 1920,0 |
| W8 | — | Restored to outputs 1 and 2 at 1680,0 |
| W9 | — | Output 2's **Mirror of** shows output 1; no checkbox |
| W10 | — | `xfsettingsd` restores output 1 to 1680,0; reopened dialog shows output 2 |
| W11 | All three at 0,0, then the start layout again (output 2 at 0,0, output 1 at 1920,0, output 3 at 3840,0) | All three at 0,0, then the start layout again (output 2 at 0,0, output 1 at 1920,0, output 3 at 3840,0) |
| W12 | Stock has the checkbox on Wayland: all three at 0,0, then output 1 at 0,0, output 2 at 1920,0, output 3 at 3840,0 | — |

## Not covered

- **Rotation, reflection and scale of a mirror target.** The dummy driver can't rotate outputs. The patch was tested by hand on X11 with a rotated monitor extended beside a mirrored pair (an Elgato capture card mirroring a Samsung monitor), on 2026-12-12.
- **Drags on Wayland.** There's no pointer automation in labwc's headless backend.
- **The `xfsettingsd` change on Wayland.** labwc's headless outputs can't be connected at runtime, so that path is compiled but not run.
- **Real hotplug with EDIDs.** The dummy outputs have no EDID. The fourth output connects through a mode set, as described in [How the tests work](#how-the-tests-work).
- **Restore on a session's first Apply.** A fresh profile has no saved configuration, so "Restore the previous configuration" changes nothing, on stock too. X9 starts from a kept configuration.
- **Upstream master.** The patch is against the release the ebuild packages. These tests build release tarballs, not git checkouts.

## Running the tests

Requires Docker, about 4 GB of disk for the image and builds, and network access for the tarball and image. From the overlay's root:

```sh
scripts/tests/xfce4-settings-ui/ci.sh x11            # everything the X11 job runs
scripts/tests/xfce4-settings-ui/ci.sh x11 X2 X7      # some cases, still both builds
scripts/tests/xfce4-settings-ui/ci.sh wayland        # everything the Wayland job runs
```

`ci.sh` builds both versions every time. Once built, the runners rerun cases without building:

```sh
scripts/tests/xfce4-settings-ui/run-x11.sh patched X14 X17
scripts/tests/xfce4-settings-ui/run-x11.sh "stock patched" X6
scripts/tests/xfce4-settings-ui/run-wl.sh patched
```

- Results go to `scripts/tests/xfce4-settings-ui/results/<build>/<case>.txt` on X11, with `.png` screenshots, and to `results/wl-<build>/<case>.txt` on Wayland; the tarball goes to `dist/`. Both are ignored by git.
- To test another patch against the same release, replace the patch in `xfce-base/xfce4-settings/files/`.
- Don't edit `run-x11.sh` or `run-wl.sh` while they run: bash reads a script as it runs it.
- The dialog's process name is cut to 15 characters, so the runners match it as `xfce4-display-s` and wait for it to exit before opening it again.

## Files

| File | What |
|---|---|
| `ci.sh` | Downloads and checks the tarball, builds the image and both builds, runs the cases, writes the summary |
| `Dockerfile` | `xfce/xfce-build` (pinned) plus Xorg's dummy driver, labwc, xdotool and AT-SPI |
| `build.sh` | Builds a tarball, optionally patched, into `/opt/<build>` (in the container) |
| `x11-session.sh`, `restart.sh` | An X11 session with three dummy outputs; a fresh one with the dialog open |
| `wl-session.sh`, `restart-wl.sh` | The same for labwc's headless backend |
| `run-x11.sh`, `run-wl.sh` | The cases. `run-wl.sh`'s layout helpers (`pos`, `geom`, `apart`) print `missing:<output>` for an output `wlr-randr` doesn't list with a mode and position, so a check comparing two outputs fails when `wlr-randr` fails or an output is off. `run-x11.sh`'s `geom` does the same for an output `layout.py` doesn't list (no CRTC, or the session is gone), `active` and `apart` build on it, and `overlaps` reports a failed or empty `layout.py`, so "no overlap" doesn't pass in a dead session. A case that undoes a change (X9, X10, W8, W10) first checks that the change took effect. [`test_xfce4_settings_ui.py`](../test_xfce4_settings_ui.py) checks the helpers against sample output, without Docker, and that `run-x11.sh` runs every case it defines |
| `ui.py` | Drives the dialog through AT-SPI: combo boxes, buttons, the popup's buttons, output selection, drags |
| `layout.py` | Reads the layout from `xrandr` and reports overlapping outputs |
| `xorg-dummy.conf` | The dummy driver with four outputs |
