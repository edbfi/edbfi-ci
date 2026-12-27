# SPDX-License-Identifier: AGPL-3.0-or-later
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from venv import EnvBuilder

from shared_ci.tests.template_support import ROOT


class HookConsumerTest(unittest.TestCase):
    def test_privileged_jobs_uses_its_own_project(self) -> None:
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        consumer = root / "consumer repo"
        filename = ".github/workflows/check jobs.yml"
        workflow = consumer / filename
        workflow.parent.mkdir(parents=True)
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
        env["PREK_HOME"] = str(root / "prek cache")
        _ = subprocess.run(["git", "init", "-q"], cwd=consumer, env=env, check=True)

        def check() -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                ["prek", "try-repo", str(ROOT), "privileged-jobs", "--files", filename],
                cwd=consumer,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                check=False,
            )

        valid = "on: push\njobs: {ok: {steps: [{run: echo ok}]}}"
        _ = workflow.write_text(valid)
        result = check()
        self.assertEqual(result.returncode, 0, result.stdout)
        venv = consumer / ".venv"
        self.assertFalse(venv.exists())

        # Neither the consumer's uv configuration nor its active environment applies.
        _ = (consumer / "pyproject.toml").write_text(
            '[tool.uv]\nrequired-version = "==0.0.1"\n'
        )
        EnvBuilder().create(venv)
        before = set(venv.rglob("*"))
        config = root / "uv.toml"
        _ = config.write_text('required-version = "==0.0.1"\n')
        env.update(
            UV_CONFIG_FILE=str(config),
            UV_NO_SOURCES="1",
            UV_LOCKED="1",
            UV_MANAGED_PYTHON="1",
            UV_NO_PROJECT="1",
            UV_NO_GROUP="hook",
            UV_ENV_FILE=str(consumer / "missing.env"),
            UV_NO_SYNC="1",
            UV_PYTHON_PREFERENCE="only-system",
            UV_NO_MANAGED_PYTHON="1",
            UV_PROJECT=str(consumer),
            UV_PROJECT_ENVIRONMENT=str(venv),
            UV_WORKING_DIR=str(root),
            VIRTUAL_ENV=str(venv),
        )
        _ = workflow.write_text(
            "on: pull_request\npermissions: write-all\n"
            + "jobs: {bad: {steps: [{uses: actions/checkout@sha}]}}"
        )
        result = check()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn(
            f"{filename}: bad: step 1 uses forbidden with PR-reachable write permission",
            result.stdout,
        )

        # With the managed installation hidden, neither active environment may
        # supply its interpreter, even for an otherwise valid workflow.
        _ = workflow.write_text(valid)
        env.update(
            CONDA_PREFIX=str(venv),
            UV_PYTHON_INSTALL_DIR=str(root / "empty"),
            UV_PYTHON_DOWNLOADS="never",
        )
        result = check()
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("No interpreter found", result.stdout)
        self.assertEqual(set(venv.rglob("*")), before)
