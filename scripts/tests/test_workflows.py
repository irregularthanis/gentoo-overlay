#!/usr/bin/env python3
"""Offline checks of the GitHub workflows' shell steps.

GitHub runs a step without its own `shell:` as `bash -e {0}`, with no
pipefail, so `script | tee log || rc=$?` records tee's status and never the
script's. The bump workflows rely on their script's exit status 3 to open a
draft pull request and fail the run; without pipefail neither happens.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))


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


class TestWorkflows(unittest.TestCase):
    def test_found_workflows(self):
        self.assertTrue(WORKFLOWS)

    def test_piped_status_needs_pipefail(self):
        """A step that pipes a command into another and records `$?` must set pipefail."""
        for path in WORKFLOWS:
            text = path.read_text()
            if uses_bash_pipefail(text):
                continue
            for line, block in run_blocks(text):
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
                self.assertIn("draft: ${{ steps.bump.outputs.problems == 'true' }}", pr[0])
            checks = [s for s in steps if "pkgcore/pkgcheck-action" in s or "python3 -m unittest" in s]
            self.assertTrue(checks, path.name)
            for step in checks:
                with self.subTest(workflow=path.name, step=step.splitlines()[0]):
                    self.assertIn("continue-on-error: ${{ steps.bump.outputs.problems == 'true' }}", step)

    def test_run_blocks_parser(self):
        text = "jobs:\n  a:\n    steps:\n      - run: |\n          echo 1\n\n          echo 2\n      - name: x\n        run: |\n          echo 3\n"
        self.assertEqual(run_blocks(text), [(5, "          echo 1\n\n          echo 2"), (10, "          echo 3")])


if __name__ == "__main__":
    unittest.main()
