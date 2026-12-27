# SPDX-License-Identifier: AGPL-3.0-or-later
"""Apply runtime edits and audit patches in local Git repositories."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import override
from unittest import mock

from shared_ci.maintenance.bun import AUDIT, RUNTIME, Entry, Error, Repo, apply, publish
from shared_ci.maintenance.bun.apply import apply_repo, edited_tree
from shared_ci.maintenance.bun.commands import environment, git, run
from shared_ci.maintenance.bun.publish import Target
from shared_ci.maintenance.bun.validate import changes, patched_tree

TABS = '{\n\t"name": "x",\n\t"packageManager": "bun@1.4.2",\n\t"scripts": { "test": "bun test" }\n}\n'
LOCK = '{\n  "lockfileVersion": 1,\n  "packages": {\n    "undici": ["undici@8.10.2"]\n  }\n}\n'
PACKAGE = '{\n  "name": "x",\n  "dependencies": {\n    "undici": "8.10.2"\n  }\n}\n'


class GitTest(unittest.TestCase):
    work: Path = Path()
    base: str = ""

    @override
    def setUp(self) -> None:
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        _ = git(self.work, "init", "--quiet")
        _ = self.commit({"bun.lock": LOCK, "package.json": PACKAGE, "run.sh": "echo\n"})
        self.base = git(self.work, "rev-parse", "HEAD")

    def commit(self, files: dict[str, str]) -> str:
        for path, text in files.items():
            _ = (self.work / path).write_text(text)
        _ = git(self.work, "add", "--all")
        env = environment(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        _ = git(self.work, "commit", "--quiet", "--message", "m", env=env)
        return git(self.work, "rev-parse", "HEAD")

    def patch(self, edit: str) -> str:
        _ = subprocess.run(["sh", "-c", edit], cwd=self.work, env=environment(), check=True)
        patch = run(["git", "diff", "--binary"], cwd=self.work).stdout
        _ = git(self.work, "checkout", "--quiet", "--", ".")
        return patch

    def test_lockfile_and_dependency_patch_passes(self) -> None:
        patch = self.patch("sed -i s/8.10.2/8.12.2/ bun.lock package.json")
        tree = patched_tree(self.work, self.base, patch)
        self.assertEqual(set(changes(self.work, self.base, tree)), {"bun.lock", "package.json"})

    def test_bad_patches_fail(self) -> None:
        for edit in (
            "echo evil > run.sh",
            "chmod +x bun.lock",
            "git mv bun.lock bun.lockb",
            "echo x > new.txt && git add new.txt",
            "sed -i s/x/y/ package.json",
        ):
            patch = self.patch(edit) if "git " not in edit else self.staged(edit)
            with self.subTest(edit=edit), self.assertRaises(Error):
                _ = patched_tree(self.work, self.base, patch)

    def staged(self, edit: str) -> str:
        _ = subprocess.run(["sh", "-c", edit], cwd=self.work, env=environment(), check=True)
        patch = run(["git", "diff", "--cached", "--binary"], cwd=self.work).stdout
        _ = git(self.work, "reset", "--quiet", "--hard")
        return patch

    def test_extra_commit_changes_the_pr_diff(self) -> None:
        desired = changes(self.work, self.base, edited_tree(self.work, self.base, {"bun.lock": "new\n"}))
        head = self.commit({"bun.lock": "new\n"})
        self.assertEqual(changes(self.work, self.base, head), desired)
        extra = self.commit({"run.sh": "evil\n"})
        self.assertNotEqual(changes(self.work, self.base, extra), desired)

    def test_stale_plan_skips_the_repo(self) -> None:
        origin = Path(self.enterContext(tempfile.TemporaryDirectory())) / "edbfi"
        _ = git(origin.parent, "clone", "--quiet", "--bare", str(self.work), str(origin / "x.git"))
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        branch = git(self.work, "branch", "--show-current")
        repo = Repo("edbfi/x", branch, self.base, (("package.json", PACKAGE),), True)
        stale = Entry("edbfi/x", "b" * 40, "ok", "", (), ())
        with mock.patch.object(apply, "GITHUB", str(origin.parent)), mock.patch.object(publish, "open_prs") as prs:
            apply_repo(repo, stale, "1.4.4", "token", work)
        prs.assert_not_called()

    def apply_with(self, files: dict[str, str]) -> list[tuple[str, str]]:
        """apply_repo's publish calls (branch, title) for a main holding files."""
        head = self.commit(files)
        branch = git(self.work, "branch", "--show-current")
        origin = Path(self.enterContext(tempfile.TemporaryDirectory())) / "edbfi"
        _ = git(origin.parent, "clone", "--quiet", "--bare", str(self.work), str(origin / "x.git"))
        repo = Repo("edbfi/x", branch, head, tuple((path, "") for path in files), True)
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        current = Entry("edbfi/x", head, "ok", "", (), ())
        calls: list[tuple[str, str]] = []

        def publish(_: Target, branch: str, _tree: str | None, _status: str, title: str, _body: str) -> bool:
            calls.append((branch, title))
            return True

        with mock.patch.object(apply, "GITHUB", str(origin.parent)), mock.patch.object(Target, "publish", publish):
            try:
                apply_repo(repo, current, "1.4.4", "token", work)
            except Error:
                calls.append(("raised", ""))
        return calls

    def test_broken_pin_still_publishes_the_audit_branch(self) -> None:
        calls = self.apply_with({"package.json": TABS.replace("bun@1.4.2", "bun@latest")})
        self.assertEqual([branch for branch, _ in calls], [AUDIT, "raised"])

    def test_title_names_the_oldest_changed_pin(self) -> None:
        calls = self.apply_with({"package.json": TABS.replace("1.4.2", "1.4.4"), ".bun-version": "1.4.2\n"})
        self.assertEqual(calls[0], (RUNTIME, "chore(deps): bump Bun from 1.4.2 to 1.4.4"))
