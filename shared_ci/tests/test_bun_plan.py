# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bun maintenance command outputs and the handoff from plan to apply."""

import io
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from shared_ci.maintenance.bun import Entry, Repo, apply, discovery, plan
from shared_ci.maintenance.bun.__main__ import main
from shared_ci.maintenance.bun.commands import environment
from shared_ci.maintenance.bun.validate import bind, read_artifact


class PlanTest(unittest.TestCase):
    def test_target_and_plan_outputs(self) -> None:
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        output, artifact = root / "outputs", root / "plan"
        repo = Repo("edbfi/x", "main", "a" * 40, ((".bun-version", "1.4.4\n"),), True)
        entry = Entry(repo.name, repo.sha, "ok", "diff", ("GHSA-xyz (undici)",), ("GHSA-abc (@scope/name)",))
        version = subprocess.CompletedProcess(["bun", "--version"], 0, "1.4.4\n")
        with (
            mock.patch.dict(os.environ, {"GITHUB_OUTPUT": str(output)}, clear=True),
            mock.patch.object(discovery, "api", return_value={"tag_name": "bun-v1.4.4"}),
            mock.patch.object(plan, "discover", return_value=[repo]) as discover,
            mock.patch.object(plan, "open_prs", return_value=[]),
            mock.patch.object(plan, "run", return_value=version),
            mock.patch.object(plan, "audit_repo", return_value=entry),
            redirect_stdout(io.StringIO()) as stdout,
        ):
            self.assertEqual(main(["target"]), 0)
            self.assertEqual(stdout.getvalue(), "1.4.4\n")
            self.assertEqual(main(["plan", "--repos", "x", "--out", str(artifact)]), 0)

        discover.assert_called_once_with("", "x", "1.4.4")
        self.assertEqual(output.read_text(), "target=1.4.4\nhas_work=true\n")
        self.assertEqual(bind(read_artifact(artifact), "1.4.4", {repo.name}), {repo.name: entry})

    def test_apply_rechecks_the_target_before_processing_repos(self) -> None:
        artifact = Path(self.enterContext(tempfile.TemporaryDirectory()))
        _ = (artifact / "plan.json").write_text('{"target":"1.4.3","repos":[]}')
        repo = Repo("edbfi/x", "main", "a" * 40, (), False)
        with (
            mock.patch.dict(os.environ, {"BUN_MAINTENANCE_TOKEN": "test"}, clear=True),
            mock.patch.object(apply, "latest_bun", return_value="1.4.4") as latest,
            mock.patch.object(apply, "discover", return_value=[repo]) as discover,
            mock.patch.object(apply, "apply_repo") as process,
            redirect_stdout(io.StringIO()) as stdout,
        ):
            self.assertEqual(main(["apply", "--repos", "x", "--plan-dir", str(artifact)]), 1)
        latest.assert_called_once_with("test")
        discover.assert_called_once_with("test", "x", "1.4.4")
        self.assertIn("plan.json targets Bun 1.4.3, not 1.4.4", stdout.getvalue())
        process.assert_not_called()

    def test_default_subprocess_environment_strips_tokens_and_git_settings(self) -> None:
        keys = {"GH_TOKEN", "GITHUB_TOKEN", "BUN_MAINTENANCE_TOKEN", "GIT_INDEX_FILE"}
        with mock.patch.dict(os.environ, dict.fromkeys(keys, "test")):
            self.assertFalse(keys.intersection(environment()))
