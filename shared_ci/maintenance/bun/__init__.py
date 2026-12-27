# SPDX-License-Identifier: AGPL-3.0-or-later
"""Repository snapshots and plan entries shared by Bun maintenance commands."""

from dataclasses import dataclass

GITHUB = "https://github.com"
RUNTIME = "chore/bun-runtime"
AUDIT = "fix/bun-audit"


class Error(RuntimeError):
    pass


@dataclass(frozen=True)
class Repo:
    name: str
    branch: str
    sha: str
    files: tuple[tuple[str, str], ...]
    has_lock: bool
    broken: str = ""  # why its pin can't be bumped; it still gets audit PRs


@dataclass(frozen=True)
class Entry:
    repo: str
    base_sha: str
    status: str
    audit_patch: str
    fixed: tuple[str, ...]
    left: tuple[str, ...]
