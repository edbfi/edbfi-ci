# SPDX-License-Identifier: AGPL-3.0-or-later
"""Recompute runtime edits and publish validated changes without running Bun."""

import os
import tempfile
from collections.abc import Mapping
from pathlib import Path

from . import AUDIT, GITHUB, RUNTIME, Entry, Error, Repo
from .commands import environment, git, log, run
from .discovery import discover, latest_bun
from .pins import bump, current_pin, version
from .publish import Target
from .validate import bind, patched_tree, read_artifact


def edited_tree(work: Path, base: str, files: Mapping[str, str]) -> str:
    """base's tree with files replaced, built in a private index."""
    env = environment(GIT_INDEX_FILE=str(work / ".git" / "maintenance.index"))
    _ = git(work, "read-tree", base, env=env)
    for path, text in files.items():
        blob = git(work, "hash-object", "-w", "--stdin", data=text)
        _ = git(work, "update-index", "--cacheinfo", f"100644,{blob},{path}", env=env)
    return git(work, "write-tree", env=env)


def apply_repo(repo: Repo, entry: Entry | None, target: str, token: str, work: Path) -> None:
    _ = git(work, "init", "--quiet")
    _ = git(work, "remote", "add", "origin", f"{GITHUB}/{repo.name}.git")
    _ = git(work, "fetch", "--quiet", "--filter=blob:none", "--no-tags", "origin", f"refs/heads/{repo.branch}")
    main = git(work, "rev-parse", "FETCH_HEAD")
    if entry is not None and entry.base_sha != main:
        log(f"{repo.name}: {repo.branch} moved since plan; the next run re-plans it")
        return
    server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    run_url = f"{server}/{os.environ.get('GITHUB_REPOSITORY', '')}/actions/runs/{os.environ.get('GITHUB_RUN_ID', '')}"
    repo_target = Target(repo, work, main, token, run_url)
    # Read at the fetched head, not discovery's API snapshot.
    files = {path: run(["git", "show", f"{main}:{path}"], cwd=work).stdout for path, _ in repo.files}
    footer = f"Opened by [bun-maintenance]({run_url}) in edbfi-ci."
    try:
        new = bump(files, target)
        broken = None
    except (Error, ValueError) as error:
        new, broken = {}, error
    if broken is None:
        old = min((current_pin({path: files[path]}) or target for path in new), key=version, default=target)
        _ = repo_target.publish(
            RUNTIME,
            edited_tree(work, main, new) if new else None,
            "ok",
            f"chore(deps): bump Bun from {old} to {target}",
            f"Bumps the Bun pin to [{target}](https://github.com/oven-sh/bun/releases/tag/bun-v{target}).\n\n{footer}",
        )
    status = entry.status if entry is not None else "error"
    patch = entry.audit_patch if entry is not None else ""
    fixed = "".join(f"- {item}\n" for item in entry.fixed) if entry is not None else ""
    left = "".join(f"- {item}\n" for item in entry.left) if entry is not None else ""
    body = "`bun audit fix --audit-level=high --lockfile-only` resolves:\n\n" + fixed
    if left:
        body += "\nStill open, no in-range fix:\n\n" + left
    _ = repo_target.publish(
        AUDIT,
        patched_tree(work, main, patch) if patch else None,
        status,
        "fix(deps): refresh vulnerable lockfile entries",
        f"{body}\n{footer}",
    )
    if broken is not None:
        raise broken


def apply(only: str, plan_dir: Path) -> int:
    token = os.environ.get("BUN_MAINTENANCE_TOKEN", "")
    if not token:
        raise Error("BUN_MAINTENANCE_TOKEN is not set (see SETUP.md)")
    text = read_artifact(plan_dir)
    target = latest_bun(token)
    repos = discover(token, only, target)
    entries = bind(text, target, {repo.name for repo in repos})
    failed: list[str] = []
    for repo in repos:
        try:
            with tempfile.TemporaryDirectory() as work:
                apply_repo(repo, entries.get(repo.name), target, token, Path(work))
        except (Error, ValueError) as error:
            print(f"::error::{repo.name}: {error}", flush=True)
            failed.append(repo.name)
    if failed:
        log(f"failed: {', '.join(failed)}")
    return int(bool(failed))
