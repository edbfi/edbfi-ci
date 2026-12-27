# SPDX-License-Identifier: AGPL-3.0-or-later
"""Run Bun without write credentials and produce the untrusted plan artifact."""

import json
import os
import tempfile
from pathlib import Path

from . import AUDIT, GITHUB, RUNTIME, Entry, Error, Repo
from .commands import git, log, run, summarize, write_output
from .discovery import discover, latest_bun, open_prs
from .json_values import as_dict, as_list, as_str, load
from .pins import bump, current_pin


def advisories(text: str) -> set[str]:
    """The high and critical advisories in `bun audit --json` output."""
    found: set[str] = set()
    for package, items in as_dict(load(text)).items():
        for advisory in map(as_dict, as_list(items)):
            if advisory.get("severity") in {"high", "critical"}:
                found.add(f"{as_str(advisory.get('url')).rsplit('/', 1)[-1]} ({package})")
    return found


def audit_repo(repo: Repo, work: Path) -> Entry:
    """Run `bun audit fix` on a fresh copy of the repo's default branch."""
    entry = Entry(repo.name, repo.sha, "ok", "", (), ())
    if not repo.has_lock:
        return entry
    _ = git(work, "init", "--quiet")
    _ = git(work, "fetch", "--quiet", "--depth=1", "--no-tags", f"{GITHUB}/{repo.name}.git", repo.sha)
    _ = git(work, "checkout", "--quiet", "--detach", "FETCH_HEAD")
    try:
        before = advisories(run(["bun", "audit", "--json"], cwd=work, check=False).stdout)
        if not before:
            return entry
        fix = run(
            ["bun", "audit", "fix", "--audit-level=high", "--lockfile-only", "--ignore-scripts", "--json"],
            cwd=work,
            check=False,
        )
        report = as_dict(load(fix.stdout))
        if report.get("manifestUnavailable") or report.get("unaudited"):
            raise Error("bun audit fix could not read every package")
        after = advisories(run(["bun", "audit", "--json"], cwd=work, check=False).stdout)
    except (ValueError, Error) as error:
        log(f"{repo.name}: bun audit failed: {error}")
        return Entry(repo.name, repo.sha, "error", "", (), ())
    patch = run(["git", "diff", "--binary"], cwd=work).stdout
    return Entry(repo.name, repo.sha, "ok", patch, tuple(sorted(before - after)), tuple(sorted(after)))


def plan(only: str, out: Path) -> int:
    token = os.environ.get("GH_TOKEN", "")
    target = latest_bun(token)
    repos = discover(token, only, target)
    if run(["bun", "--version"]).stdout.strip() != target:
        raise Error(f"plan must run on Bun {target}")
    entries: list[Entry] = []
    has_work = False
    summarize(f"Target: Bun {target}\n\n| Repo | Pin | Audit | Left |\n|---|---|---|---|")
    for repo in repos:
        files = dict(repo.files)
        with tempfile.TemporaryDirectory() as work:
            entry = audit_repo(repo, Path(work))
        entries.append(entry)
        pending = any(open_prs(repo.name, branch, token) for branch in (RUNTIME, AUDIT))
        # A broken pin still sends the run to apply, which reports it and fails.
        runtime = bool(repo.broken) or bool(bump(files, target))
        has_work |= runtime or bool(entry.audit_patch) or pending
        audit = "error" if entry.status == "error" else "fix" if entry.audit_patch else "clean"
        pin = "broken" if repo.broken else current_pin(files)
        summarize(f"| {repo.name} | {pin} | {audit} | {', '.join(entry.left)} |")
        if repo.broken:
            print(f"::error::{repo.name}: {repo.broken}", flush=True)
        if entry.status == "error":
            print(f"::warning::{repo.name}: bun audit failed, no audit change this run", flush=True)
        if entry.left:
            print(f"::warning::{repo.name}: no in-range fix for {', '.join(entry.left)}", flush=True)
    out.mkdir(parents=True, exist_ok=True)
    _ = (out / "plan.json").write_text(
        json.dumps(
            {
                "target": target,
                "repos": [
                    {
                        "repo": entry.repo,
                        "base_sha": entry.base_sha,
                        "status": entry.status,
                        "audit_patch": entry.audit_patch,
                        "fixed": list(entry.fixed),
                        "left": list(entry.left),
                    }
                    for entry in entries
                ],
            },
            indent=2,
        )
    )
    write_output(has_work=str(has_work).lower())
    return 0
