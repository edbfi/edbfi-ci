# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lint templates at their deployment paths using prek's installed executables."""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[1] / "shared_ci/templates"
ACTIONLINT_CONFIGS = {
    "ci-bun-pages.yml": "actionlint.pages.yaml",
    "ci-content-pages.yml": "actionlint.pages.yaml",
    "ci-homebrew.yml": "actionlint.homebrew.yaml",
}


def actionlint(source: Path, staging: Path) -> int:
    command = ["actionlint"]
    if config_name := ACTIONLINT_CONFIGS.get(source.name):
        config = staging / ".github/actionlint.yaml"
        _ = shutil.copyfile(TEMPLATES / "actionlint" / config_name, config)
        command += ["-config-file", str(config)]
    command.append(".github/workflows/ci.yml")
    return subprocess.run(command, cwd=staging, check=False).returncode


def main() -> int:
    tool, *filenames = sys.argv[1:]
    if tool not in ("actionlint", "zizmor"):
        raise ValueError(f"unsupported linter: {tool}")
    failed = False
    with tempfile.TemporaryDirectory(prefix="edbfi-template-") as directory:
        targets: list[str] = []
        for index, filename in enumerate(filenames):
            source = Path(filename).resolve()
            staging = Path(directory) / f"{index}-{source.name}"
            github = staging / ".github"
            dependabot = source.is_relative_to(TEMPLATES / "dependabot")
            target = github / ("dependabot.yml" if dependabot else "workflows/ci.yml")
            target.parent.mkdir(parents=True)
            _ = shutil.copyfile(source, target)
            print(f"{tool}: {filename}", flush=True)
            if tool == "actionlint":
                failed |= actionlint(source, staging) != 0
            else:
                targets.append(str(target))
        if targets:
            # Without strict collection a malformed input can hide in a valid batch.
            command = ["zizmor", "--offline", "--strict-collection", *targets]
            failed = subprocess.run(command, cwd=directory, check=False).returncode != 0
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
