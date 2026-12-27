# SPDX-License-Identifier: AGPL-3.0-or-later
"""Run external commands and write GitHub Actions outputs."""

import os
import subprocess
import sys
from pathlib import Path

from . import Error


def log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def environment(token: str = "", **extra: str) -> dict[str, str]:
    # No tokens, and no GIT_DIR or GIT_INDEX_FILE from a calling git hook.
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"GH_TOKEN", "GITHUB_TOKEN", "BUN_MAINTENANCE_TOKEN"}
        and not key.startswith("GIT_")
    }
    env.update(GIT_TERMINAL_PROMPT="0", **extra)
    if token:
        env["GH_TOKEN"] = token
    return env


def run(
    args: list[str],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    data: str | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        args,
        cwd=cwd,
        env=env if env is not None else environment(),
        input=data,
        capture_output=True,
        text=True,
        check=False,
    )
    if check and result.returncode:
        command = " ".join(arg for arg in args[:5] if not arg.startswith(("-", "core.")))
        raise Error(f"{command} failed: {result.stderr.strip()}")
    return result


def git(cwd: Path, *args: str, env: dict[str, str] | None = None, data: str | None = None) -> str:
    return run(
        ["git", "-c", "core.hooksPath=/dev/null", *args], cwd=cwd, env=env, data=data
    ).stdout.strip()


def write_output(**values: str) -> None:
    if path := os.environ.get("GITHUB_OUTPUT"):
        with open(path, "a") as output:
            for key, value in values.items():
                _ = output.write(f"{key}={value}\n")


def summarize(line: str) -> None:
    print(line, flush=True)
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a") as summary:
            _ = summary.write(line + "\n")
