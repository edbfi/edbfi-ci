# SPDX-License-Identifier: AGPL-3.0-or-later
"""Capture candidate evidence and append a size-bounded Actions summary."""

import re
from collections.abc import Sequence
from pathlib import Path
from typing import Literal, TypedDict

from .git import git

# Bytes of commit logs, file lists and diffs a run summary may hold in total;
# GitHub keeps at most 1 MiB of summary per step.
SUMMARY_BUDGET = 768 * 1024


class Candidate(TypedDict):
    target: str
    branch: str
    hotio: str
    destination: str | None
    candidate: str
    status: Literal["unchanged", "would push", "pushed"]


class Failure(TypedDict):
    target: str
    branch: str
    status: Literal["failed"]
    error: str


type Result = Candidate | Failure


def write_evidence(
    repo: Path, folder: Path, target: str, branch: str, hotio_sha: str, candidate: str
) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    stem = folder / f"{target}-{branch}"
    _ = stem.with_suffix(".diff").write_bytes(git(repo, "diff", hotio_sha, candidate).stdout)
    _ = stem.with_suffix(".stat").write_bytes(
        git(repo, "diff", "--stat=200", hotio_sha, candidate).stdout
    )
    _ = stem.with_suffix(".log").write_bytes(
        git(
            repo, "log", "--format=%H %P%n  %an <%ae> | %cn <%ce>%n  %s", "-n", "3", candidate
        ).stdout
    )


def code_block(text: str, language: str = "") -> str:
    """A Markdown fence longer than any backtick run in `text`."""
    fence = "`" * max(3, 1 + max((len(run.group()) for run in re.finditer(r"`+", text)), default=0))
    body = text.rstrip("\n")
    return f"{fence}{language}\n{body}\n{fence}\n"


def write_summary(
    path: Path,
    results: Sequence[Result],
    evidence: Path,
    *,
    dry_run: bool,
    budget: int = SUMMARY_BUDGET,
) -> None:
    """Append a Markdown report of `results` to `path` (the run summary).

    Each candidate's commits, changed files and diff against Hotio share
    `budget` bytes: small reports are shown whole, the largest is cut at a
    line boundary. Failed branches show their error instead.
    """
    reports: dict[int, bytes] = {}
    for number, result in enumerate(results):
        if result["status"] != "failed":
            stem = evidence / f"{result['target'].split('/')[1]}-{result['branch']}"
            raw = b"".join(
                stem.with_suffix(suffix).read_bytes() for suffix in (".log", ".stat", ".diff")
            )
            reports[number] = raw.decode(errors="replace").encode()
    share: dict[int, int] = {}
    left = budget
    for index, number in enumerate(sorted(reports, key=lambda number: len(reports[number]))):
        share[number] = min(len(reports[number]), left // (len(reports) - index))
        left -= share[number]
    parts = [f"## Hotio mirror sync{' (dry run)' if dry_run else ''}\n"]
    for number, result in enumerate(results):
        parts.append(f"### {result['target']} {result['branch']}: {result['status']}\n")
        if result["status"] == "failed":
            parts.append(code_block(result["error"][:4000], "text"))
            continue
        parts.append(
            f"Hotio `{result['hotio']}`, destination before `{result['destination'] or 'none'}`, "
            + f"candidate `{result['candidate']}`.\n"
        )
        report = reports[number]
        shown = report[: share[number]]
        if len(shown) < len(report):
            shown = shown[: shown.rfind(b"\n") + 1]
        parts.append(
            "<details><summary>Commits, changed files and diff against Hotio "
            + f"({len(report)} bytes)</summary>\n"
        )
        parts.append(code_block(shown.decode(), "diff"))
        if len(shown) < len(report):
            parts.append(
                f"Cut to {len(shown)} of {len(report)} bytes. For the whole diff, run "
                + f"`python -m hotio.mirror sync --dry-run --branches {result['target'].split('/')[1]}"
                + f":{result['branch']} --evidence <folder>`.\n"
            )
        parts.append("</details>\n")
    with path.open("a") as handle:
        _ = handle.write("\n".join(parts))
