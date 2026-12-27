# SPDX-License-Identifier: AGPL-3.0-or-later
"""Check the staged inputs while the linter can still read them."""

import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from checks import lint_templates

TEMPLATES = Path(__file__).resolve().parents[2] / "shared_ci/templates"


class LintTemplatesTest(unittest.TestCase):
    def test_zizmor_batches_all_inputs_and_reports_failure(self) -> None:
        inputs = {
            TEMPLATES / "workflows/ci-shell.yml": ".github/workflows/ci.yml",
            TEMPLATES / "workflows/dependabot-auto-merge.yml": ".github/workflows/ci.yml",
            TEMPLATES / "dependabot/dependabot.shell.yml": ".github/dependabot.yml",
            TEMPLATES / "dependabot/dependabot.python.yml": ".github/dependabot.yml",
        }

        def audit(
            command: list[str], *, cwd: str, check: bool
        ) -> subprocess.CompletedProcess[str]:
            self.assertFalse(check)
            self.assertEqual(
                command[:3], ["zizmor", "--offline", "--strict-collection"]
            )
            targets = [Path(cwd) / path for path in command[3:]]
            roots = set[str]()
            for source, target in zip(inputs, targets, strict=True):
                relative = target.relative_to(cwd)
                self.assertEqual(relative.parts[1:], Path(inputs[source]).parts)
                self.assertEqual(target.read_bytes(), source.read_bytes())
                roots.add(relative.parts[0])
            self.assertEqual(len(roots), len(inputs))
            return subprocess.CompletedProcess(command, 3)

        argv = ["lint_templates.py", "zizmor", *map(str, inputs)]
        with (
            redirect_stdout(None),
            patch.object(sys, "argv", argv),
            patch.object(subprocess, "run", side_effect=audit) as run,
        ):
            self.assertEqual(lint_templates.main(), 1)
        run.assert_called_once()

    def test_actionlint_isolates_configs_and_keeps_linting_after_failure(self) -> None:
        configs: list[bytes | None] = []

        def lint(
            command: list[str], *, cwd: Path, check: bool
        ) -> subprocess.CompletedProcess[str]:
            self.assertFalse(check)
            self.assertEqual(command[0], "actionlint")
            self.assertEqual(command[-1], ".github/workflows/ci.yml")
            self.assertTrue((cwd / command[-1]).is_file())
            config = cwd / ".github/actionlint.yaml"
            self.assertEqual(
                command[1:-1], ["-config-file", str(config)] if config.exists() else []
            )
            configs.append(config.read_bytes() if config.exists() else None)
            return subprocess.CompletedProcess(command, int(len(configs) == 1))

        names = ("ci-bun-pages.yml", "ci-shell.yml", "ci-homebrew.yml")
        argv = [
            "lint_templates.py",
            "actionlint",
            *(str(TEMPLATES / "workflows" / name) for name in names),
        ]
        with (
            redirect_stdout(None),
            patch.object(sys, "argv", argv),
            patch.object(subprocess, "run", lint),
        ):
            self.assertEqual(lint_templates.main(), 1)
        self.assertEqual(
            configs,
            [
                (TEMPLATES / "actionlint/actionlint.pages.yaml").read_bytes(),
                None,
                (TEMPLATES / "actionlint/actionlint.homebrew.yaml").read_bytes(),
            ],
        )
