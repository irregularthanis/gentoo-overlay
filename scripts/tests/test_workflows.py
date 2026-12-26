#!/usr/bin/env python3
"""Offline checks of the GitHub workflows' shell steps.

GitHub runs a step without its own `shell:` as `bash -e {0}`, with no
pipefail, so `script | tee log || rc=$?` records tee's status and never the
script's. The bump workflows rely on their script's exit status 3 to open a
draft pull request and fail the run; without pipefail neither happens.
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))

# Package groups: each has <group>-ci.yml, <group>-bump.yml and one CI test
# script that sets up Portage. When a group is retired (AGENTS.md, "Retiring a
# package"), its packages go and the tests below expect its files to go too.
GROUPS = {
    "cachyos-eac": (("app-admin/cachyos-eac-tools", "app-crypt/cachyos-eac-signing-key",
                     "sys-boot/systemd-boot-cachyos-signed-bin", "sys-kernel/cachyos-eac-kernel-bin",
                     "x11-drivers/cachyos-eac-nvidia-bin"), "test_install.sh"),
    "gentoo-sources": (("sys-kernel/gentoo-sources",), "test_gentoo_sources.sh"),
    "openrgb-plugin-effects": (("app-misc/openrgb-plugin-effects",), "test_openrgb_plugin_effects.sh"),
    "xfce4-settings": (("xfce-base/xfce4-settings",), "test_xfce4_settings.sh"),
}


def present_groups():
    """The groups with at least one package still in the overlay."""
    return sorted(g for g, (pkgs, _) in GROUPS.items() if any((ROOT / cp).is_dir() for cp in pkgs))


def run_blocks(text):
    """The `run: |` blocks of a workflow, as (first line number, text)."""
    lines = text.splitlines()
    blocks = []
    i = 0
    while i < len(lines):
        m = re.match(r"^(\s*)(?:- )?run: \|\s*$", lines[i])
        if not m:
            i += 1
            continue
        indent = len(m.group(1))
        start = i + 1
        j = start
        while j < len(lines) and (not lines[j].strip() or len(lines[j]) - len(lines[j].lstrip()) > indent):
            j += 1
        blocks.append((start + 1, "\n".join(lines[start:j])))
        i = j
    return blocks


def uses_bash_pipefail(text):
    """Whether the workflow sets `shell: bash` (which adds pipefail) for all its steps."""
    return re.search(r"^\s*defaults:\n\s*run:\n\s*shell: bash\s*$", text, re.M) is not None


BASH_DEFAULT = r"defaults:\n\s*run:\n\s*shell: bash\s*$"


def jobs(text):
    """The workflow's jobs, as {name: (first line number, last line number, text)}."""
    lines = text.splitlines()
    start = next(i for i, l in enumerate(lines) if l == "jobs:") + 1
    found, name, first = {}, None, None
    for i in range(start, len(lines) + 1):
        m = re.match(r"^  ([A-Za-z0-9_-]+):\s*$", lines[i]) if i < len(lines) else None
        if (m or i == len(lines) or (lines[i] and not lines[i].startswith(" "))) and name:
            found[name] = (first + 1, i, "\n".join(lines[first:i]))
            name = None
        if m:
            name, first = m.group(1), i
        if i < len(lines) and lines[i] and not lines[i].startswith(" "):
            break
    return found


def bash_steps_exempt(text, line):
    """Whether the step at `line` runs with `shell: bash` (which adds pipefail):
    set for the whole workflow, or for the job the step belongs to."""
    top = text.split("\njobs:\n", 1)[0]
    if re.search(r"^" + BASH_DEFAULT, top, re.M):
        return True
    for first, last, body in jobs(text).values():
        if first <= line <= last:
            return re.search(r"^    " + BASH_DEFAULT, body, re.M) is not None
    return False


class TestWorkflows(unittest.TestCase):
    def test_found_workflows(self):
        self.assertTrue(WORKFLOWS)

    def test_piped_status_needs_pipefail(self):
        """A step that pipes a command into another and records `$?` must set pipefail."""
        for path in WORKFLOWS:
            text = path.read_text()
            for line, block in run_blocks(text):
                # Exempt per job: one job's `shell: bash` default doesn't
                # cover the workflow's other jobs
                if bash_steps_exempt(text, line):
                    continue
                piped = re.search(r"\|\s*tee\b[^\n]*\|\|\s*rc=\$\?", block, re.S)
                with self.subTest(workflow=path.name, line=line):
                    if piped:
                        self.assertIn("set -o pipefail", block,
                                      f"{path.name}:{line}: the step records a pipeline's status without pipefail")

    def test_bump_workflows_record_the_scripts_status(self):
        """Every bump workflow's script step has pipefail (the case that went wrong)."""
        bumps = [p for p in WORKFLOWS if p.name.endswith("-bump.yml")]
        self.assertTrue(bumps)
        for path in bumps:
            with self.subTest(workflow=path.name):
                blocks = [b for _, b in run_blocks(path.read_text()) if "rc=$?" in b and "| tee" in b]
                self.assertEqual(len(blocks), 1, "one script step that records its status")
                self.assertIn("set -o pipefail", blocks[0])

    def test_bump_workflows_open_a_draft_on_problems(self):
        """Exit status 3 opens a draft pull request: the pull request step sets
        draft on problems, and the unit test and pkgcheck steps are allowed to
        fail then, so the draft is still opened."""
        bumps = [p for p in WORKFLOWS if p.name.endswith("-bump.yml")]
        self.assertTrue(bumps)
        for path in bumps:
            steps = re.split(r"\n      - ", path.read_text())
            with self.subTest(workflow=path.name, step="pull request"):
                pr = [s for s in steps if "peter-evans/create-pull-request" in s]
                self.assertEqual(len(pr), 1)
                self.assertIn("draft: ${{ steps.bump.outputs.problems == 'true' && 'always-true' || 'false' }}", pr[0])
            checks = [s for s in steps if "pkgcore/pkgcheck-action" in s or "python3 -m unittest" in s]
            self.assertTrue(checks, path.name)
            for step in checks:
                with self.subTest(workflow=path.name, step=step.splitlines()[0]):
                    self.assertIn("continue-on-error: ${{ steps.bump.outputs.problems == 'true' }}", step)

    def test_bump_workflows_turn_an_updated_pull_request_into_a_draft(self):
        """create-pull-request v8 applies `draft: true` only when it creates the
        pull request; a later run that updates it with problems would leave it
        ready for review. `always-true` also turns an open pull request into a
        draft; `false` never turns a draft back (nothing in v8 does)."""
        bumps = [p for p in WORKFLOWS if p.name.endswith("-bump.yml")]
        self.assertTrue(bumps)
        for path in bumps:
            values = re.findall(r"(?m)^ +draft: (.*)$", path.read_text())
            with self.subTest(workflow=path.name):
                self.assertEqual(len(values), 1)
                m = re.fullmatch(r"\$\{\{ steps\.bump\.outputs\.problems == 'true' && '([\w-]+)' \|\| '([\w-]+)' \}\}",
                                 values[0])
                self.assertTrue(m, values[0])
                self.assertEqual(m.groups(), ("always-true", "false"))

    # The checks the rules for main require (repository ruleset "main")
    REQUIRED_CHECKS = ("Scripts and tool tests", "pkgcheck")

    def test_repo_ci_reports_the_required_checks_on_every_pull_request(self):
        """Repository CI has a job for each required check and no path filter,
        so a pull request touching only repository-wide files can be merged."""
        text = (ROOT / ".github" / "workflows" / "repo-ci.yml").read_text()
        names = re.findall(r"^    name: (.+)$", text, re.M)
        for check in self.REQUIRED_CHECKS:
            with self.subTest(check=check):
                self.assertIn(check, names)
        on = text.split("\non:\n", 1)[1].split("\npermissions:", 1)[0]
        self.assertRegex(on, r"(?m)^  pull_request:\s*$")
        self.assertNotIn("paths", on)
        self.assertNotIn("branches", on.split("pull_request:", 1)[1])

    def test_bump_workflows_start_repo_ci(self):
        """Every bump workflow starts Repository CI on its pull request, also
        when the package (and with it its own CI workflow) is being retired."""
        bumps = [p for p in WORKFLOWS if p.name.endswith("-bump.yml")]
        self.assertTrue(bumps)
        for path in bumps:
            with self.subTest(workflow=path.name):
                text = path.read_text()
                steps = re.split(r"\n      - ", text)
                step = [s for s in steps if "gh workflow run repo-ci.yml --ref bump/" in s]
                self.assertEqual(len(step), 1, "one step starts repo-ci.yml")
                cond = re.search(r"^        if: (.+)$", step[0], re.M)
                self.assertIsNotNone(cond)
                self.assertIn("pull-request-operation", cond.group(1))
                self.assertNotIn("outputs.package", cond.group(1))

    def test_ci_workflows_report_the_required_checks(self):
        """Each package group's CI also reports both required checks."""
        cis = [p for p in WORKFLOWS if p.name.endswith("-ci.yml") and p.name not in ("repo-ci.yml", "workflows-ci.yml")]
        self.assertTrue(cis)
        for path in cis:
            names = re.findall(r"^    name: (.+)$", path.read_text(), re.M)
            for check in self.REQUIRED_CHECKS:
                with self.subTest(workflow=path.name, check=check):
                    self.assertIn(check, names)

    def test_pipefail_exemption_is_per_job(self):
        """A job's `shell: bash` default exempts only that job's steps."""
        text = ("on: push\njobs:\n  a:\n    defaults:\n      run:\n        shell: bash\n    steps:\n"
                "      - run: |\n          x | tee l || rc=$?\n"
                "  b:\n    steps:\n      - run: |\n          y | tee l || rc=$?\n")
        exempt = {line: bash_steps_exempt(text, line) for line, _ in run_blocks(text)}
        self.assertEqual(exempt, {9: True, 13: False})
        self.assertTrue(bash_steps_exempt("defaults:\n  run:\n    shell: bash\n" + text, 16))

    def test_ci_workflows_cancel_superseded_runs(self):
        """Each CI workflow has a concurrency group per branch that cancels an
        older run of a pull request or manual run, so repeated pushes don't
        run full builds side by side. Runs on main (push) are never
        cancelled: two quick merges each get their run."""
        cis = [p for p in WORKFLOWS if p.name.endswith("-ci.yml")]
        self.assertEqual(sorted(p.name for p in cis),
                         sorted([f"{g}-ci.yml" for g in present_groups()] + ["repo-ci.yml", "workflows-ci.yml"]))
        for path in cis:
            with self.subTest(workflow=path.name):
                text = path.read_text()
                self.assertRegex(text, r"(?m)^concurrency:\n  group: [^\n]*\$\{\{ github\.ref \}\}\n"
                                       r"  cancel-in-progress: \$\{\{ github\.event_name != 'push' \}\}$")

    def test_heavy_ci_jobs_have_a_timeout(self):
        """Jobs that only run on pull requests and by hand (builds, installs,
        boot tests) set timeout-minutes instead of GitHub's six hours."""
        heavy = 0
        for path in WORKFLOWS:
            if not path.name.endswith("-ci.yml"):
                continue
            for name, (_, _, body) in jobs(path.read_text()).items():
                if "if: github.event_name != 'push'" in body:
                    heavy += 1
                    with self.subTest(workflow=path.name, job=name):
                        self.assertRegex(body, r"(?m)^    timeout-minutes: \d+$")
        self.assertGreater(heavy, 0, "no heavy job found")

    def test_ci_builds_print_their_output(self):
        """Every test script that sets up Portage for CI builds with
        --quiet-build=n, so a long compile shows its progress in the job log.
        emerge forces quiet builds with --jobs, so none sets it there."""
        scripts = [p for p in sorted((ROOT / "scripts" / "tests").glob("test_*.sh"))
                   if "EMERGE_DEFAULT_OPTS" in p.read_text()]
        self.assertEqual(sorted(p.name for p in scripts), sorted(GROUPS[g][1] for g in present_groups()))
        for path in scripts:
            opts = re.findall(r'^\s*EMERGE_DEFAULT_OPTS="(.*)"$', path.read_text(), re.M)
            with self.subTest(script=path.name):
                self.assertEqual(len(opts), 1)
                self.assertIn("--quiet-build=n", opts[0].split())
                self.assertNotIn("--quiet-build=y", opts[0].split())
                self.assertNotRegex(opts[0], r"--jobs|(^|\s)-j")

    def test_bump_workflows_write_a_run_summary(self):
        """Every bump workflow copies bump's summary to the run page in a
        step that always runs, also when no pull request is opened."""
        bumps = [p for p in WORKFLOWS if p.name.endswith("-bump.yml")]
        self.assertTrue(bumps)
        for path in bumps:
            steps = re.split(r"\n      - ", path.read_text())
            with self.subTest(workflow=path.name):
                summary = [s for s in steps if s.startswith("name: Run summary\n")]
                self.assertEqual(len(summary), 1)
                self.assertIn("        if: always()\n", summary[0])
                self.assertIn('>> "$GITHUB_STEP_SUMMARY"', summary[0])

    def cachyos_bump_lines(self, pattern):
        if "cachyos-eac" not in present_groups():
            self.skipTest("cachyos-eac retired")
        text = (ROOT / ".github" / "workflows" / "cachyos-eac-bump.yml").read_text()
        lines = [l.strip() for l in text.splitlines() if re.match(pattern, l.strip())]
        self.assertTrue(lines, pattern)
        return "\n".join(lines)

    def bash(self, script, **env):
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True,
                              env={"PATH": os.environ["PATH"], **env}).stdout

    def test_cachyos_bump_package_list_is_empty_without_packages(self):
        """With no package to update, the list is empty, so the steps that
        need one (`packages != ''`) are skipped and ci-manifest.sh, which
        would regenerate every package's cache entries, isn't run."""
        line = self.cachyos_bump_lines(r"pkgs=\$\(echo \$pkgs ")
        self.assertEqual(self.bash(f'pkgs=""; {line}; printf "[%s]" "$pkgs"'), "[]")
        self.assertEqual(self.bash(f'pkgs=" b/x a/y  b/x "; {line}; printf "[%s]" "$pkgs"'), "[a/y b/x]")

    def test_cachyos_bump_title_names_the_kernel(self):
        """The pull request is titled after the kernel's version, also when
        systemd-boot's (263_2-1) sorts above it."""
        lines = self.cachyos_bump_lines(r"(title=\$\(|\[ -n \"\$title\" \] \|\| title=)")
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "bump.log"
            log.write_text("sys-boot/systemd-boot-cachyos-signed-bin: new version 263_2-1 -> 263.2_p1 (from a)\n"
                           "sys-kernel/cachyos-eac-kernel-bin: new version 7.3.10-1 -> 7.3.10_p1 (from b)\n"
                           "x11-drivers/cachyos-eac-nvidia-bin: new version 7.3.10-1 -> 7.3.10_p1 (from c)\n")
            self.assertEqual(self.bash(lines + '\nprintf %s "$title"', RUNNER_TEMP=tmp), "7.3.10-1")
            log.write_text("sys-boot/systemd-boot-cachyos-signed-bin: new version 263_2-1 -> 263.2_p1 (from a)\n")
            self.assertEqual(self.bash(lines + '\nprintf %s "$title"', RUNNER_TEMP=tmp), "263_2-1")
            log.write_text("sys-kernel/cachyos-eac-kernel-bin: 7.3.9_p1 up to date\n")
            self.assertEqual(self.bash(lines + '\nprintf %s "$title"', RUNNER_TEMP=tmp), "")

    def test_gentoo_bump_titles_take_the_version_from_the_note(self):
        """xfce4-settings and openrgb-plugin-effects title their pull request
        after the "new version X" note, not after a problem that also says
        "new version" (a patch to port, a README without a Changes list),
        which the bump prints after it."""
        log = ("new version 4.20.3 (Gentoo's 4.20.3, was 4.20.2)\n"
               "problem: the patch doesn't apply to 4.20.3: port it to the new version "
               "(files/xfce4-settings-4.20.3-mirror-of.patch is still the 4.20.2 patch)\n"
               "problem: xfce-base/xfce4-settings/README.md: no '## Changes' list, the new version was not added\n")
        for group in ("xfce4-settings", "openrgb-plugin-effects"):
            name = f"{group}-bump.yml"
            if group not in present_groups():
                # Retired: its workflow went with it
                self.assertFalse((ROOT / ".github" / "workflows" / name).exists(), name)
                continue
            text = (ROOT / ".github" / "workflows" / name).read_text()
            lines = [l.strip() for l in text.splitlines() if l.strip().startswith("new=$(grep")]
            with self.subTest(workflow=name):
                self.assertEqual(len(lines), 1)
                with tempfile.TemporaryDirectory() as tmp:
                    (Path(tmp) / "bump.log").write_text(log)
                    self.assertEqual(self.bash(lines[0] + '\nprintf %s "$new"', RUNNER_TEMP=tmp), "4.20.3")
                    (Path(tmp) / "bump.log").write_text(log.split("\n", 1)[1])
                    self.assertEqual(self.bash(lines[0] + '\nprintf %s "$new"', RUNNER_TEMP=tmp), "")

    def test_ci_manifest_refuses_no_package(self):
        """ci-manifest.sh checks its arguments before it changes anything:
        with none, egencache would regenerate every package's entries."""
        lines = [l for l in (ROOT / "scripts" / "ci-manifest.sh").read_text().splitlines()
                 if l.strip() and not l.startswith("#")]
        self.assertEqual(lines[0], "set -euo pipefail")
        self.assertRegex(lines[1], r'^\[\[ \$# -gt 0 \]\] \|\| \{ .*exit 2; \}$')

    def test_scripts_the_docs_run_directly_are_executable(self):
        """Every `scripts/<name>.py` a README or AGENTS.md tells you to run as
        a command (not through python3) is executable in git."""
        docs = [ROOT / "README.md", ROOT / "AGENTS.md", *sorted(ROOT.glob("*/*/README.md"))]
        named = set()
        for doc in docs:
            for m in re.finditer(r"(?<![\w/.])(?<!python3 )`?scripts/([\w-]+\.py)\b", doc.read_text()):
                named.add(m.group(1))
        self.assertTrue(named)
        modes = {}
        for line in subprocess.run(["git", "ls-files", "-s", "scripts"], cwd=ROOT, capture_output=True,
                                   text=True, check=True).stdout.splitlines():
            mode, _, _, path = line.split(None, 3)
            modes[path] = mode
        for name in sorted(named):
            with self.subTest(script=name):
                self.assertEqual(modes.get(f"scripts/{name}"), "100755")

    def test_every_job_has_a_timeout(self):
        """Every job of every workflow sets timeout-minutes, the light ones
        (script tests, pkgcheck, bump jobs) too: a stalled download would
        otherwise hold a required check for GitHub's six hours."""
        for path in WORKFLOWS:
            found = jobs(path.read_text())
            self.assertTrue(found, f"no job found in {path.name}")
            for name, (_, _, body) in found.items():
                with self.subTest(workflow=path.name, job=name):
                    self.assertRegex(body, r"(?m)^    timeout-minutes: \d+$")

    def test_test_downloads_have_a_time_limit(self):
        """Every curl in the scripts and their tests sets --max-time."""
        calls = []
        for path in sorted((ROOT / "scripts").rglob("*.sh")):
            for n, line in enumerate(path.read_text().splitlines(), 1):
                if re.search(r"(^|[\s;|&(!])curl\s+-", line):
                    calls.append((path.name, n, line))
        self.assertTrue(calls)
        for name, n, line in calls:
            with self.subTest(script=name, line=n):
                self.assertIn("--max-time", line)

    def test_run_blocks_parser(self):
        text = "jobs:\n  a:\n    steps:\n      - run: |\n          echo 1\n\n          echo 2\n      - name: x\n        run: |\n          echo 3\n"
        self.assertEqual(run_blocks(text), [(5, "          echo 1\n\n          echo 2"), (10, "          echo 3")])


    def test_every_package_belongs_to_a_group(self):
        """GROUPS lists every package, so the tests above expect its
        workflows and CI script, and drop them when it is retired."""
        packages = {f"{p.parent.parent.name}/{p.parent.name}" for p in ROOT.glob("*/*/*.ebuild")}
        grouped = {cp for pkgs, _ in GROUPS.values() for cp in pkgs}
        self.assertTrue(packages)
        self.assertEqual(packages - grouped, set())

    def test_each_group_has_its_workflows_and_ci_script(self):
        """A group in the overlay has its CI and bump workflows and its CI
        test script; a retired one has none of them left."""
        for group, (_, script) in GROUPS.items():
            files = [ROOT / ".github" / "workflows" / f"{group}-ci.yml",
                     ROOT / ".github" / "workflows" / f"{group}-bump.yml",
                     ROOT / "scripts" / "tests" / script]
            with self.subTest(group=group):
                want = group in present_groups()
                self.assertEqual([f.exists() for f in files], [want] * len(files))

    def test_paths_the_workflows_use_exist(self):
        """Every scripts/ path a workflow names (a step it runs, a path filter)
        exists, so retiring a package can't leave a step behind that fails
        (Repository CI's shellcheck of a removed directory, for example).
        Output paths (results/) are made by the run."""
        for path in WORKFLOWS:
            for ref in sorted(set(re.findall(r"scripts/[A-Za-z0-9_./*-]+", path.read_text()))):
                if "/results" in ref:
                    continue
                with self.subTest(workflow=path.name, path=ref):
                    pattern = ref.rstrip("/")
                    if "*" in pattern:
                        self.assertTrue(list(ROOT.glob(pattern)), f"{ref} matches nothing")
                    else:
                        self.assertTrue((ROOT / pattern).exists(), f"{ref} is missing")

    def test_bump_workflows_leave_hand_commits_alone(self):
        """Before create-pull-request resets its branch, every bump workflow
        runs bump-branch-check.sh on the same branch, and only opens or
        updates the pull request when the check allows it."""
        mode = subprocess.run(["git", "ls-files", "-s", "scripts/bump-branch-check.sh"], cwd=ROOT,
                              capture_output=True, text=True, check=True).stdout.split(" ", 1)[0]
        self.assertEqual(mode, "100755", "the workflows run it as a command")
        bumps = [p for p in WORKFLOWS if p.name.endswith("-bump.yml")]
        self.assertTrue(bumps)
        for path in bumps:
            steps = re.split(r"\n      - ", path.read_text())
            with self.subTest(workflow=path.name):
                check = [i for i, s in enumerate(steps) if s.startswith("name: Hand-made commits on the pull request branch\n")]
                pr = [i for i, s in enumerate(steps) if s.startswith("name: Open or update the pull request\n")]
                self.assertEqual((len(check), len(pr)), (1, 1))
                self.assertLess(check[0], pr[0])
                branch = re.search(r"(?m)^          branch: (\S+)$", steps[pr[0]]).group(1)
                self.assertIn(f"scripts/bump-branch-check.sh {branch} ", steps[check[0]])
                self.assertIn("        id: branch\n", steps[check[0]])
                self.assertIn("&& steps.branch.outputs.update == 'true'\n", steps[pr[0]])
                self.assertIn('>> "$GITHUB_STEP_SUMMARY"', steps[check[0]])
                self.assertIn("::warning::", steps[check[0]])


class BumpBranchCheck(unittest.TestCase):
    """scripts/bump-branch-check.sh against a temporary origin and a shallow
    clone of it, as actions/checkout leaves the workflow's."""

    BOT = ("github-actions[bot]", "41898282+github-actions[bot]@users.noreply.github.com")
    OWNER = ("irregularthanis", "343663069+irregularthanis@users.noreply.github.com")
    WEB = ("GitHub", "noreply@github.com")

    def git(self, cwd, *args, committer=OWNER):
        env = {"PATH": os.environ["PATH"], "HOME": str(self.tmp), "GIT_CONFIG_NOSYSTEM": "1",
               "GIT_AUTHOR_NAME": self.OWNER[0], "GIT_AUTHOR_EMAIL": self.OWNER[1],
               "GIT_COMMITTER_NAME": committer[0], "GIT_COMMITTER_EMAIL": committer[1]}
        return subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True, check=True).stdout

    def commit(self, name, committer=OWNER):
        (self.work / name).write_text(name)
        self.git(self.work, "add", name)
        self.git(self.work, "commit", "-qm", f"add {name}", committer=committer)

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.origin = self.tmp / "origin.git"
        self.work = self.tmp / "work"
        self.git(self.tmp, "init", "-q", "--bare", "-b", "main", str(self.origin))
        self.git(self.tmp, "clone", "-q", str(self.origin), str(self.work))
        self.git(self.work, "checkout", "-qb", "main")
        for n in range(3):
            self.commit(f"main{n}")
        self.git(self.work, "push", "-q", "origin", "main")

    def bump_branch(self, *committers):
        """Push bump/pkg: commits on main by the given committers."""
        self.git(self.work, "checkout", "-qb", "bump/pkg", "main")
        for n, c in enumerate(committers):
            self.commit(f"bump{n}", committer=c)
        self.git(self.work, "push", "-q", "origin", "bump/pkg")
        self.git(self.work, "checkout", "-q", "main")

    def check(self, *args):
        """Run the check in a shallow clone, like the workflow's checkout."""
        run = self.tmp / "run"
        if not run.exists():
            self.git(self.tmp, "clone", "-q", "--depth", "1", "--branch", "main",
                     f"file://{self.origin}", str(run))
        env = {"PATH": os.environ["PATH"], "HOME": str(self.tmp), "GIT_CONFIG_NOSYSTEM": "1"}
        return subprocess.run(["bash", str(ROOT / "scripts" / "bump-branch-check.sh"), *args],
                              cwd=run, env=env, capture_output=True, text=True)

    def test_no_branch_may_be_created(self):
        r = self.check("bump/pkg")
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)

    def test_bot_commits_may_be_replaced(self):
        self.bump_branch(self.BOT, self.BOT)
        r = self.check("bump/pkg")
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)

    def test_a_hand_commit_keeps_the_branch(self):
        self.bump_branch(self.BOT, self.OWNER)
        r = self.check("bump/pkg")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertEqual(r.stdout.splitlines()[0].split(" ", 1)[1], "irregularthanis: add bump1")
        self.assertEqual(len(r.stdout.splitlines()), 1)

    def test_a_commit_made_on_github_keeps_the_branch(self):
        """An edit on github.com is committed by GitHub, with one parent."""
        self.bump_branch(self.BOT, self.WEB)
        self.assertEqual(self.check("bump/pkg").returncode, 1)

    def test_an_update_branch_merge_may_be_replaced(self):
        """GitHub's "Update branch" merges main in, committed by GitHub."""
        self.bump_branch(self.BOT)
        self.commit("main3")
        self.git(self.work, "push", "-q", "origin", "main")
        self.git(self.work, "checkout", "-q", "bump/pkg")
        self.git(self.work, "merge", "-q", "--no-ff", "-m", "Merge branch 'main' into bump/pkg", "main",
                 committer=self.WEB)
        self.git(self.work, "push", "-q", "origin", "bump/pkg")
        self.git(self.work, "checkout", "-q", "main")
        r = self.check("bump/pkg")
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)

    def test_a_branch_already_merged_may_be_replaced(self):
        """A branch with nothing main doesn't have (merged, left undeleted)."""
        self.bump_branch(self.OWNER)
        self.git(self.work, "merge", "-q", "bump/pkg")
        self.git(self.work, "push", "-q", "origin", "main")
        r = self.check("bump/pkg")
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)

    def test_usage(self):
        self.assertEqual(self.check().returncode, 2)
        self.assertEqual(self.check("a", "b", "c").returncode, 2)


if __name__ == "__main__":
    unittest.main()
