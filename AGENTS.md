# Working on this overlay

Instructions for agents and contributors changing this repository. The [README](README.md) lists the packages; each package's README explains it to users.

## Contents

- [Ground rules](#ground-rules)
- [Repository layout](#repository-layout)
- [Adding a patched Gentoo package](#adding-a-patched-gentoo-package)
  - [1. Decide what to follow](#1-decide-what-to-follow)
  - [2. The package directory](#2-the-package-directory)
  - [3. The bump script](#3-the-bump-script)
  - [4. Unit tests for the bump script](#4-unit-tests-for-the-bump-script)
  - [5. The build test](#5-the-build-test)
  - [6. Workflows](#6-workflows)
  - [7. Manifest and metadata cache](#7-manifest-and-metadata-cache)
  - [8. Docs](#8-docs)
  - [9. Checks before the pull request](#9-checks-before-the-pull-request)
- [Retiring a package](#retiring-a-package)
- [Pitfalls](#pitfalls)

## Ground rules

- **Pull requests only.** `main` is protected: every change goes through a branch and a pull request, and CI must pass. Only the owner merges. When one change depends on another that isn't merged, branch from it and say so in the pull request.
- **Required checks.** The rules for `main` require `Scripts and tool tests` and `pkgcheck`. [Repository CI](.github/workflows/repo-ci.yml) reports both on every pull request, whatever it changes, so a pull request that only touches repository-wide files can be merged too. The package groups' CI workflows report the same two names, plus their builds, when their files change.
- **Commit identity:** `irregularthanis <343663069+irregularthanis@users.noreply.github.com>`. No AI attribution lines (`Co-Authored-By`, "Generated with …") in commits or pull requests.
- **Every package is keyworded `~amd64`.** Users accept the CachyOS EAC packages one by one, from the list in README.md's [Enabling the overlay](README.md#enabling-the-overlay), and each patched Gentoo package (xfce4-settings, openrgb-plugin-effects) from its own README, so nobody gets a patched build without asking. A new CachyOS EAC package goes into that list; a new patched Gentoo package gets its own accept line in its README.
- **Docs start with a linked table of contents**: a list before the first `##` heading, or a `## Contents` section as the first one. Every link must resolve.
- **Tests: add, never replace.** Extend coverage with new cases; don't change what an existing test asserts to make a change pass. A bug fix comes with the test that would have caught it.
- **Heavy work runs on CI.** Builds of large packages (kernels, Qt) run in the workflows' stage3 containers, not on a workstation.
- **Ask the owner first** before filing bugs with Gentoo or upstream.

## Repository layout

| Path | What it is |
|---|---|
| `<category>/<package>/` | Ebuilds, `files/`, a thin `Manifest` (only `DIST` lines), `metadata.xml` and a `README.md` |
| `metadata/md5-cache/` | The committed metadata cache, regenerated per package (see [step 7](#7-manifest-and-metadata-cache)) |
| `scripts/` | Bump scripts (`<package>_bump.py`, `bump.py` for the CachyOS group) and `ci-manifest.sh` |
| `scripts/tests/` | Unit tests, build tests and their [README](scripts/tests/README.md). Tests live here because top-level directories trip pkgcheck |
| `.github/workflows/` | One CI and one bump workflow per package or group, plus [Repository CI](.github/workflows/repo-ci.yml), which runs every script's unit tests, shellcheck and pkgcheck on every pull request, and [Workflows CI](.github/workflows/workflows-ci.yml), which checks the workflows themselves |

## Adding a patched Gentoo package

A patched Gentoo package is Gentoo's ebuild, copied unchanged except for `KEYWORDS` and one block that adds the patch, under a revision 100 above Gentoo's. It follows Gentoo automatically and goes away once upstream has the fix. The existing ones are the models:

| Package | Copy it when | What it adds |
|---|---|---|
| [`xfce-base/xfce4-settings`](xfce-base/xfce4-settings/README.md) | Gentoo's ebuild has no `PATCHES` list and no `files/` | The basic pattern: release tarball from `SRC_URI`, patch ported with no fuzz. Its bump script writes the block as `PATCHES=(` and stops with a problem if Gentoo's ebuild ever gets its own list; then port the `PATCHES+=(` placement from openrgb-plugin-effects |
| [`app-misc/openrgb-plugin-effects`](app-misc/openrgb-plugin-effects/README.md) | Gentoo's ebuild applies patches from its own `files/` | Copies of Gentoo's `files/`, kept in sync; Gentoo's patches applied before ours when porting |
| [`sys-kernel/gentoo-sources`](https://github.com/irregularthanis/gentoo-overlay/tree/b9e1fcb/sys-kernel/gentoo-sources) (retired once Gentoo's kernels had the fix; the link is its last version) | The sources are assembled by an eclass (genpatches), are too large to unpack in Python, or every version is its own slot | Porting on a tree Portage prepares (`ebuild … prepare`), so the bump script runs in the stage3 container; follows `~amd64`; keeps several versions, one per Gentoo version still in the tree, and follows each kernel series; a compile step in CI |

Do the steps below on one branch, in one pull request.

### 1. Decide what to follow

Ask the owner, with a recommendation, before you start:

- **Which Gentoo versions.** For a single-slot package, one version: Gentoo's newest amd64-stable ebuild (xfce4-settings, openrgb-plugin-effects). For a package where every version is its own slot, such as kernels, keep each overlay version while Gentoo has it and follow each series (as the retired gentoo-sources did), keyworded for amd64 stable or `~amd64` when Gentoo has it only as `~amd64`.
- **Which form of the patch.** Prefer the change exactly as upstream accepted it. The bump script detects that a release has the fix by applying the patch in reverse, which only works if the patch matches upstream's code.
- **How far CI goes.** Build and install the package, and check the fix in what was built, not just that the patch applied.

### 2. The package directory

`<category>/<package>/`, next to Gentoo's name so it takes precedence:

- **The ebuild** is `<package>-<version>-r<100 + Gentoo's revision>.ebuild`: Gentoo's `1.1` becomes `1.1-r100`, Gentoo's `1.1-r2` becomes `1.1-r102`. A package that keeps several versions has one ebuild and one patch file per version. Generate it with the bump script's `make_ebuild()` from Gentoo's ebuild, never by hand. It changes `KEYWORDS` to `"~amd64"` and adds this block after Gentoo's `PATCHES=( … )` list, or before `src_prepare` when there is none:

  ```sh
  # Overlay: Gentoo's <package>-<version>.ebuild plus this patch. It fixes
  # <what it fixes> (<upstream link>).
  PATCHES+=(
  	"${FILESDIR}"/${P}-<patch-name>.patch
  )
  ```

  The drift test removes exactly the `KEYWORDS` line and the lines from `# Overlay:` to the closing `)`, so keep that shape.
- **`files/`** holds the patch, `<package>-<version>-<patch-name>.patch`, and unchanged copies of every file in Gentoo's `files/`. Thin Manifests mean `${FILESDIR}` is the overlay's own directory, so Gentoo's patches must be copied.
- **The patch** starts with a plain-text header: what it fixes, the upstream commit or merge request, and a last line `Against <package> <version>.`. The bump script rewrites that line when it ports the patch. Below the header is a `diff --git` diff that applies with `patch -p1` and no fuzz.
- **`Manifest`:** Gentoo's `DIST` lines for this version only.
- **`metadata.xml`:** maintainer `irregularthanis` (`evil.arthanis@gmail.com`), a `longdescription` saying it is Gentoo's package plus the fix, Gentoo's `<use>` flags and `<upstream>` remote-ids.
- **`README.md`** with a linked ToC and these lines, which the bump script and its tests rely on:
  - ``Current version: **<pvr>**, from Gentoo's `<gentoo ebuild name>`.`` For a package keeping several versions (the retired gentoo-sources): ``Current versions: **<pvr>** (from Gentoo's `<name>`), …`` and `Gentoo versions with the fix: none yet.`
  - A `## Changes` list whose first entry is `- **<pvr>:** …`. A package keeping several versions (the retired gentoo-sources) can also start it with `- **<pvr>** retired: …`, when the bump retires a version and adds none; it still has a `- **<pvr>:**` entry for its newest version.

  Model it on an existing package README. Cover the bug, what the patch changes, where it is upstream (links to the commit or merge request, issue and review, and its status with a date), installing (including removing an `/etc/portage/patches` copy), how it takes precedence over Gentoo's package, following Gentoo (with the command to run the bump by hand), tests, and changes. Check the slot: most packages have one slot, so the overlay's version replaces Gentoo's, but a kernel package such as the retired gentoo-sources has `SLOT="${PVR}"`, so the two sit side by side.

### 3. The bump script

Copy the closest model to `scripts/<package_with_underscores>_bump.py` and change the constants (`CP`, `PATCH_NAME`, the upstream link and the `# Overlay:` text). Keep one script per package: no shared module, so a change to one package's logic can't break another's.

What every bump script does, compared with Gentoo's chosen ebuild:

| Gentoo | Result |
|---|---|
| Same version, same ebuild and `files/` | Nothing |
| Same version, ebuild or `files/` changed | The overlay's ebuild and copies updated |
| New revision | New ebuild, same patch, nothing downloaded |
| New version, patch applies with no fuzz | New ebuild, patch written again against the new sources (`rediff`), docs updated |
| New version, patch fails | The new ebuild keeps the old patch; exit status 3 |
| New version already has the fix (patch applies in reverse) | Package, its cache entries and its README table row removed; exit status 3. A package keeping several versions instead doesn't add it, records it, and is removed only when Gentoo removes the last version it carries |
| Gentoo removed a version (packages keeping several versions) | That version retired with its patch and cache entry |

Exit status 3 means "needs attention". The workflow then opens a **draft** pull request, or turns its open one into a draft, and fails the run, so GitHub emails the owner. Apply patches the way Portage does: Gentoo's patches with `patch`'s default fuzz, as `eapply` does, then ours with `--fuzz=0`, always with `--force` and never `--batch` (see [Pitfalls](#pitfalls)). Unless `--dry-run` is given, the script updates the docs: the README table row, the "Current version" line and the Changes list. Removing an old version also removes its metadata cache entry, and only that entry.

### 4. Unit tests for the bump script

`scripts/tests/test_<package>_bump.py`, copied from the model and run offline:

- **The committed package:** the script turns Gentoo's ebuild into exactly the committed ebuild; the block is in the right place; the patch is named for the version, says so in its header and touches only the expected files; the docs carry the committed version. Where it matters, also check the patch's content against upstream's change and the docs' upstream links.
- **Scenarios:** each row of the table in step 3, plus up to date, a newer ebuild that shouldn't be followed, no usable ebuild, Gentoo older than the overlay, a missing docs line, and `--dry-run` changing nothing. They use a temporary overlay, a fake Gentoo repository, and stand-in patches and sources (a fake `fetch` or `prepare`), so no network or Portage is needed.

### 5. The build test

`scripts/tests/test_<package>.sh`, run as root in `docker.io/gentoo/stage3`, one phase per CI step:

| Phase | What it does |
|---|---|
| `setup` | repos.conf for the overlay, `~amd64` from it, no sandboxes, `getbinpkg`, `--quiet-build=n` (every compile line goes to the job log, so a long build shows progress; no `--jobs`, which would force quiet builds), `PORT_LOGDIR`, and whatever the build needs that Gentoo's ebuild forgets (xfce4-settings needs `dev-util/glib-utils`) |
| `drift` | Gentoo's ebuild minus `KEYWORDS`, against the overlay's minus `KEYWORDS` and the `# Overlay:` block; `files/` copies compared with `cmp`. Runs anywhere with Gentoo's repository (`GENTOO=…`) |
| `resolve` | `emerge --pretend` picks `<package>-<pvr>::irregularthanis` |
| `build` / `install` | `emerge --oneshot`; the build log shows `Applying <patch>` |
| `check-installed` | The package is installed from the overlay and owns its main files; the fix is in what was built (`FEATURES=keepwork` sources, files inside the binary, the installed tree) |
| Optional extra | Whatever proves the fix compiles and works without the hardware. The retired gentoo-sources compiled the amdgpu driver and failed on a warning in the patched file |

It must pass shellcheck. Exit non-zero on any failed check, with `::error::` lines for GitHub.

### 6. Workflows

Copy the model's two workflows and rename everything (`sed` on the package name works; then read them through).

**`<package>-ci.yml`:**
- Path filters: the package, its cache entries, `metadata/layout.conf`, `profiles/**`, its scripts, tests and workflows.
- Jobs:
  - Scripts and tool tests: unit tests and shellcheck, `timeout-minutes: 15`.
  - pkgcheck: `pkgcore/pkgcheck-action@v1` with `-k=-MasterPackageClobbered <category>/<package>`. That check flags every package with Gentoo's name, which is the point here; every other check stays on. `timeout-minutes: 30`.
  - A build job: in the stage3 container, pull requests and manual runs only, one step per phase, with `timeout-minutes`.
- Top level: `permissions: contents: read`, and `concurrency: {group: <package>-ci-${{ github.ref }}, cancel-in-progress: ${{ github.event_name != 'push' }}}`, so a newer push to a pull request cancels its older run, while every run on `main` completes.
- Every job sets `timeout-minutes`, the light ones too: a stalled download would otherwise hold a required check for GitHub's six hours. Downloads in scripts and tests use `curl --max-time`.

**`<package>-bump.yml`:**
- A daily cron at a time no other bump uses.
- Top level: `permissions: contents: read` and `concurrency: {group: <package>-bump, cancel-in-progress: false}`. The job: `contents`, `pull-requests` and `actions: write`, and `timeout-minutes: 45`.
- Steps, in order:
  1. Clone `gentoo-mirror/gentoo`.
  2. Run the script. Start that `run:` block with `set -o pipefail` (see [Pitfalls](#pitfalls)). Then `python3 … | tee bump.log || rc=$?`: exit 3 sets `problems=true`, any other failure stops the job.
  3. A `Run summary` step with `if: always()`, copying the script's `--summary` file to `$GITHUB_STEP_SUMMARY`, so a problem that changes no file is still visible on the run page.
  4. Manifest and metadata cache with `scripts/ci-manifest.sh <category>/<package>` in the container. It refuses to run with no package, because `egencache` would then regenerate every package's entries; skip the step when there is nothing to update.
  5. Unit tests, drift and pkgcheck, each with `continue-on-error` when there are problems, so the draft still opens. The pull request text then says they were allowed to fail, not that they passed.
  6. Open the pull request with `peter-evans/create-pull-request@v8`, with `draft: ${{ steps.bump.outputs.problems == 'true' && 'always-true' || 'false' }}`. Plain `true` applies only when the pull request is created, so an open bump pull request that a later run finds problems in would stay ready for review; `always-true` turns it into a draft. `false` leaves a draft as it is.
  7. Start CI on it with `gh workflow run <package>-ci.yml --ref bump/<package>`, and Repository CI with `gh workflow run repo-ci.yml --ref bump/<package>`. Pull requests opened with the workflow's token don't start workflows by themselves. Repository CI is started whenever the pull request is opened or updated, also when it retires the package, so that pull request still gets the required checks once its CI workflow is removed.
  8. Fail the run when there were problems.

Don't use YAML anchors. [Workflows CI](.github/workflows/workflows-ci.yml) checks the pipefail rule for every workflow.

### 7. Manifest and metadata cache

Copy Gentoo's `DIST` lines for the version, or run `ebuild <ebuild> manifest`. Then regenerate only this package's cache entry from the checkout:

```sh
RC="$(printf '[DEFAULT]\nmain-repo = gentoo\n[gentoo]\nlocation = /var/db/repos/gentoo\n[irregularthanis]\nlocation = %s\n' "$PWD")"
egencache --repositories-configuration "$RC" --update --repo irregularthanis \
  --cache-dir "$(mktemp -d)" <category>/<package>
git status --short metadata/   # only this package's entry
```

Pass `--repositories-configuration` explicitly. On a machine that has the overlay enabled, `irregularthanis` otherwise resolves to the synced copy in `/var/db/repos/irregularthanis`, not the checkout. Setting `PORTAGE_REPOSITORIES` in the environment did not override it.

### 8. Docs

All of these are in the same pull request:

- [README.md](README.md): a row in the package table (the bump script edits its version) and a row in the Maintenance table, linking the package README's Following Gentoo and Tests sections. The details go in the package README, not here.
- [scripts/tests/README.md](scripts/tests/README.md):
  - ToC entries.
  - Intro bullet.
  - A "What runs where" table.
  - "Running them locally" commands and requirements.
  - A `## <package>` section with one `###` per test file: for a Python test file, a short paragraph and one bullet per test class naming every test in backticks (`test_every_test_is_named_in_the_readme` checks it); for a shell test, its step table.
  - The package added to the pkgcheck exceptions.
- The package's README (step 2).
- Links: relative paths, and every `#anchor` must exist. Check them before pushing.

### 9. Checks before the pull request

```sh
python3 -m unittest discover -s scripts/tests -p 'test_*.py'   # what Repository CI runs
shellcheck app-admin/cachyos-eac-tools/files/cachyos-eac \
  scripts/*.sh scripts/tests/*.sh scripts/tests/fake-efibootmgr
shellcheck -S warning scripts/tests/xfce4-settings-ui/*.sh
scripts/tests/test_<package>.sh drift
pkgcheck scan -k=-MasterPackageClobbered <category>/<package>   # from the checkout
python3 scripts/<package>_bump.py --dry-run                      # "up to date"
xmllint --noout <category>/<package>/metadata.xml
```

Then push the branch, open the pull request and watch its CI. The build job is the first real build of the package. Report the result; don't merge.

## Retiring a package

When a release that Gentoo ships already has the fix, the bump script finds the patch applies in reverse. For a single-version package, it removes the package directory, its cache entries and its README table row, and its workflow opens a **draft** pull request and fails. A package keeping several versions (gentoo-sources) records the fixed version instead and keeps its older versions; the draft removing it comes when Gentoo removes the last one. Finish it on a branch of your own made from `main` (`git fetch origin && git switch -c retire/<package> origin/main`): the bump branch is reset by every run. Redo the bot's removals there (the package directory, its cache entries and its README table row), and also remove:

- `.github/workflows/<package>-ci.yml` and `<package>-bump.yml`
- `scripts/<package>_bump.py`, `scripts/tests/test_<package>_bump.py` and `scripts/tests/test_<package>.sh`
- For xfce4-settings, also its UI tests: `scripts/tests/xfce4-settings-ui/`, `scripts/tests/test_xfce4_settings_ui.py` and the UI shellcheck step in [repo-ci.yml](.github/workflows/repo-ci.yml)
- Anything else a workflow still names under `scripts/` for the package: `test_workflows.py` fails on a path that no longer exists
- The package's row in the Maintenance table in [README.md](README.md), and its sections, table, commands and pkgcheck exception in [scripts/tests/README.md](scripts/tests/README.md)
- Any link to the package's README elsewhere

The tests in `scripts/tests/test_workflows.py` expect each package group's workflows and CI script from the packages present (`GROUPS`), so they need no edit, but they fail while any of the files above is left. Run `python3 -m unittest discover -s scripts/tests -p 'test_*.py'` before pushing.

Don't push to `bump/<package>` itself: create-pull-request resets that branch to the run's own commit every day, so the removals would be gone the next morning. Open a pull request from your branch, merge it once its checks pass, then close the bump pull request and delete its branch (`git push origin --delete bump/<package>`). The same goes for a patch that needs porting: port it on a branch made from the bump branch, open your own pull request, and close the bump one once yours is merged; the next run then finds the package up to date.

The package's CI workflow is gone once those files are removed, so the pull request's required checks come from [Repository CI](.github/workflows/repo-ci.yml), which runs on every pull request with no path filter. A pull request from your own branch starts it by itself.

Tell users in the pull request to remove a `package.mask` for `<package>::gentoo` if they added one. When upstream has the fix but Gentoo hasn't shipped it, keep the package and update its README's upstream status.

## Pitfalls

- **`patch --batch` reverses a patch that looks applied.** Use `--force`, as `eapply` does.
- **Fuzz.** Gentoo's patches get `patch`'s default fuzz, as `eapply` gives them. Ours gets `--fuzz=0` and is written again after every port, so it never drifts.
- **Thin Manifests.** `${FILESDIR}` is the overlay's directory, so a Gentoo patch the ebuild applies must be copied into `files/`, and the bump script must keep those copies in sync.
- **Gentoo ebuilds can miss build dependencies.** xfce4-settings 4.20.5 lacks `dev-util/glib-utils`. Install the missing package in the build test's `setup` and mention it in the package README; file a Gentoo bug only with the owner's OK.
- **Slots.** Check `SLOT` in Gentoo's metadata cache. The retired gentoo-sources used `${PVR}`, so the overlay's version was installed next to Gentoo's rather than replacing it, and the revision appeared in the kernel's name (`-gentoo-r100`).
- **GitHub's default step shell is `bash -e` without pipefail.** `script | tee log || rc=$?` records `tee`'s status. Add `set -o pipefail` to any such step; [`test_workflows.py`](scripts/tests/test_workflows.py) enforces it.
- **Workflows started by the workflow token** don't trigger other workflows. Start CI with `gh workflow run`.
- **egencache and the system repos.conf:** see [step 7](#7-manifest-and-metadata-cache).
- **pkgcheck `MissingRemoteId`** info for a bundled tarball in Gentoo's `SRC_URI` is Gentoo's; leave it.
