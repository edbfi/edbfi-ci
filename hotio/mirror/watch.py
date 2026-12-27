# SPDX-License-Identifier: AGPL-3.0-or-later
"""Select stale branches, skipping bot-only updates and unchanged trees."""

from pathlib import Path

from . import TARGETS, SyncError, log
from .git import BOT_EMAIL, fetch, git, open_repo, out, tree_of
from .sync import build_candidate


def needs_sync(repo: Path, target: str, branch: str) -> str | None:
    """Why the branch needs a sync, or None when it is a current mirror."""
    upstream = TARGETS[target][0]
    hotio_sha = fetch(repo, "hotio", branch)
    dest_sha = fetch(repo, "dest", branch)
    if hotio_sha is None:
        raise SyncError(f"{upstream} has no branch {branch}")
    if dest_sha is None:
        return "the destination branch does not exist"
    reason = stale_reason(repo, target, branch, hotio_sha, dest_sha)
    if reason is None:
        return None
    try:
        candidate = build_candidate(repo, target, branch, hotio_sha, dest_sha)
    except (OSError, SyncError, ValueError) as error:
        return f"{reason}; the adaptations no longer apply: {error}"
    if tree_of(repo, candidate) == tree_of(repo, dest_sha):
        # A sync would skip the push; dispatching it would repeat on every watch.
        log(f"edbfi/{target} {branch}: {reason}, but the destination tree is already current")
        return None
    return reason


def stale_reason(repo: Path, target: str, branch: str, hotio_sha: str, dest_sha: str) -> str | None:
    upstream = TARGETS[target][0]
    base = git(repo, "merge-base", dest_sha, hotio_sha, check=False).stdout.decode().strip()
    if not base:
        return "the destination shares no history with Hotio"
    authors = out(repo, "log", "--format=%ae", f"{base}..{hotio_sha}").split()
    human = [email for email in authors if email != BOT_EMAIL]
    if human:
        return f"{len(human)} new non-bot commit(s) on {upstream} {branch}"
    # A generated branch is Hotio's commit `base`, then our sync commit, then
    # only bot commits (packages.txt, meta.json, tags) on a straight line.
    lines = out(repo, "log", "--reverse", "--format=%H %P|%ae", f"{base}..{dest_sha}").splitlines()
    if not lines:
        return f"the destination has no sync commit on {upstream}@{base[:7]}"
    first, sync_author = lines[0].split("|")
    sync_sha, *sync_parents = first.split()
    if (
        sync_parents != [base]
        or sync_author != BOT_EMAIL
        or f"Upstream: {upstream}@{base}" not in out(repo, "show", "-s", "--format=%B", sync_sha)
    ):
        return f"the destination has no sync commit on {upstream}@{base[:7]}"
    for line in lines[1:]:
        commit, author = line.split("|")
        if len(commit.split()) != 2 or author != BOT_EMAIL:
            return f"the destination has a commit not made by the bot ({commit.split()[0][:7]})"
    try:
        rebuilt = build_candidate(repo, target, branch, base, sync_sha)
    except (OSError, SyncError, ValueError) as error:
        return f"the adaptations no longer apply: {error}"
    if tree_of(repo, rebuilt) != tree_of(repo, sync_sha):
        return "the adaptations in edbfi/edbfi-ci changed since the last sync"
    return None


def run_watch(workdir: Path, github: str = "https://github.com") -> tuple[list[str], bool]:
    due: list[str] = []
    failed = False
    for target, (_, branches) in TARGETS.items():
        repo = None
        for branch in branches:
            try:
                repo = repo or open_repo(workdir / target, target, github)
                reason = needs_sync(repo, target, branch)
            except (OSError, SyncError, ValueError) as error:
                failed = True
                log(f"::error::edbfi/{target} {branch}: {error}")
                if branch == "workflows":
                    break
                continue
            log(f"edbfi/{target} {branch}: {reason or 'current'}")
            if reason:
                due.append(f"{target}:{branch}")
    return due, failed
