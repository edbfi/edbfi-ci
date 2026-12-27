# SPDX-License-Identifier: AGPL-3.0-or-later
"""Load shipped templates and exercise their shell scripts in local fixtures."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import cast, override

import yaml

type Value = str | list[Value] | dict[str, Value]
ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / "shared_ci/templates"
WORKFLOWS = TEMPLATES / "workflows"


def yaml_files(directory: Path) -> list[Path]:
    paths = sorted(p for p in directory.rglob("*") if p.suffix in {".yml", ".yaml"})
    if not paths:
        raise AssertionError(f"No YAML files in {directory}")
    return paths


def mapping(value: Value) -> dict[str, Value]:
    assert isinstance(value, dict)
    return value


def items(value: Value) -> list[Value]:
    assert isinstance(value, list)
    return value


def load(path: Path) -> dict[str, Value]:
    return mapping(cast(Value, yaml.load(path.read_text(), Loader=yaml.BaseLoader)))


def steps(template: str, job: str) -> list[dict[str, Value]]:
    jobs = mapping(load(WORKFLOWS / template)["jobs"])
    return [mapping(step) for step in items(mapping(jobs[job])["steps"])]


def script(template: str, job: str, index: int = 0) -> str:
    return str([step["run"] for step in steps(template, job) if "run" in step][index])


def run(
    code: str, env: dict[str, str], cwd: Path = ROOT
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", "-euo", "pipefail", "-c", code],
        cwd=cwd,
        env=os.environ | env,
        capture_output=True,
        text=True,
        check=False,
    )


class ScriptTest(unittest.TestCase):
    root: Path = Path()

    @override
    def __init__(self, methodName: str = "runTest") -> None:
        super().__init__(methodName)
        self.env: dict[str, str] = {}

    @override
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "bin").mkdir()
        self.env = {
            "PATH": str(self.root / "bin") + os.pathsep + os.environ["PATH"],
            "RUNNER_TEMP": str(self.root),
            "GITHUB_OUTPUT": str(self.root / "output"),
            "GITHUB_REPOSITORY": "owner/repo",
            "PR_NUMBER": "2",
            "GH_TOKEN": "fixture",
        }

    def executable(self, name: str, source: str) -> None:
        path = self.root / "bin" / name
        _ = path.write_text(source)
        path.chmod(0o755)

    def execute(self, code: str) -> subprocess.CompletedProcess[str]:
        return run(code, self.env, self.root)
