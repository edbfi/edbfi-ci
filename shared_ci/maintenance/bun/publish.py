# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reconcile maintenance PRs and branches using head checks and push leases."""

import base64
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from . import Error, Repo
from .commands import environment, git, log, run
from .discovery import open_prs
from .json_values import as_str
from .validate import changes

BOT = "github-actions[bot] <41898282+github-actions[bot]@users.noreply.github.com>"
BOT_NAME, BOT_EMAIL = BOT[:-1].split(" <")


@dataclass(frozen=True)
class PullRequest:
    url: str
    head: str
    qualifies: bool
    conflicting: bool
    auto_merge: bool


def decide(
    desired: bool, status: str, prs: list[PullRequest], branch_sha: str | None
) -> list[tuple[str, str]]:
    """Actions for one branch: keep, arm, close, delete, create."""
    if not desired:
        if status != "ok":
            return [("keep", "")]
        actions = [("close", pr.url) for pr in prs]
        return actions + ([("delete", branch_sha)] if branch_sha else [])
    for pr in prs:
        if pr.qualifies and not pr.conflicting and pr.head == branch_sha:
            return [("keep", "")] if pr.auto_merge else [("arm", pr.url)]
    actions = [("close", pr.url) for pr in prs]
    return actions + ([("delete", branch_sha)] if branch_sha else []) + [("create", "")]


def run_actions(
    actions: list[tuple[str, str]],
    *,
    close: Callable[[str], None],
    arm: Callable[[str], None],
    delete: Callable[[str], bool],
    create: Callable[[], None],
) -> bool:
    """Run decide()'s actions; False if a lease failed and the branch was skipped."""
    for action, value in actions:
        if action == "close":
            close(value)
        elif action == "arm":
            arm(value)
        elif action == "delete" and not delete(value):
            return False
        elif action == "create":
            create()
    return True


def push_env(token: str) -> dict[str, str]:
    """Credentials for one git push; never in argv, URLs or .git/config."""
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::add-mask::{basic}", flush=True)
    return environment(
        GIT_CONFIG_COUNT="1",
        GIT_CONFIG_KEY_0="http.https://github.com/.extraheader",
        GIT_CONFIG_VALUE_0=f"AUTHORIZATION: basic {basic}",
    )


@dataclass
class Target:
    repo: Repo
    work: Path
    main: str
    token: str
    run_url: str

    def branch_sha(self, branch: str) -> str | None:
        line = git(self.work, "ls-remote", "origin", f"refs/heads/{branch}")
        return line.split("\t")[0] if line else None

    def pull_requests(self, branch: str, desired: dict[str, str]) -> list[PullRequest]:
        found: list[PullRequest] = []
        for raw in open_prs(self.repo.name, branch, self.token):
            head = as_str(raw["headRefOid"])
            qualifies = False
            if raw.get("baseRefName") == self.repo.branch:
                _ = git(self.work, "fetch", "--quiet", "--filter=blob:none", "origin", head)
                base = git(self.work, "merge-base", self.main, head)
                try:
                    qualifies = changes(self.work, base, head) == desired
                except Error:
                    qualifies = False
            found.append(
                PullRequest(
                    url=as_str(raw["url"]),
                    head=head,
                    qualifies=qualifies,
                    conflicting=raw.get("mergeable") == "CONFLICTING",
                    auto_merge=raw.get("autoMergeRequest") is not None,
                )
            )
        return found

    def close(self, url: str) -> None:
        log(f"{self.repo.name}: closing {url}")
        comment = f"Superseded or no longer needed, per {self.run_url}."
        _ = run(["gh", "pr", "close", url, "--comment", comment], env=environment(self.token))

    def arm(self, url: str, sha: str) -> None:
        args = ["gh", "pr", "merge", "--auto", "--squash", "--match-head-commit", sha, url]
        for attempt in range(1, 6):
            result = run(args, env=environment(self.token), check=False)
            if not result.returncode:
                return
            if "unstable status" not in result.stderr or attempt == 5:
                raise Error(f"auto-merge failed for {url}: {result.stderr.strip()}")
            log("Merge state is still settling; retrying in 5 seconds")
            time.sleep(5)

    def delete(self, branch: str, sha: str) -> bool:
        lease = f"--force-with-lease=refs/heads/{branch}:{sha}"
        result = run(
            ["git", "-c", "core.hooksPath=/dev/null", "push", "--quiet", lease, "origin", f":refs/heads/{branch}"],
            cwd=self.work,
            env=push_env(self.token),
            check=False,
        )
        if result.returncode:
            print(f"::warning::{self.repo.name}: {branch} moved; skipped until the next run", flush=True)
        return result.returncode == 0

    def create(self, branch: str, tree: str, title: str, body: str) -> None:
        env = environment(
            GIT_AUTHOR_NAME=BOT_NAME,
            GIT_AUTHOR_EMAIL=BOT_EMAIL,
            GIT_COMMITTER_NAME=BOT_NAME,
            GIT_COMMITTER_EMAIL=BOT_EMAIL,
        )
        message = f"{title}\n\nSigned-off-by: {BOT}\n"
        commit = git(self.work, "commit-tree", tree, "-p", self.main, env=env, data=message)
        _ = run(
            [
                "git", "-c", "core.hooksPath=/dev/null", "push", "--quiet",
                f"--force-with-lease=refs/heads/{branch}:", "origin", f"{commit}:refs/heads/{branch}",
            ],
            cwd=self.work,
            env=push_env(self.token),
        )
        url = run(
            [
                "gh", "pr", "create", "--repo", self.repo.name, "--base", self.repo.branch,
                "--head", branch, "--title", title, "--body", body,
            ],
            env=environment(self.token),
        ).stdout.strip()
        log(f"{self.repo.name}: opened {url}")
        self.arm(url, commit)

    def publish(self, branch: str, tree: str | None, status: str, title: str, body: str) -> bool:
        desired = changes(self.work, self.main, tree) if tree else {}
        prs = self.pull_requests(branch, desired)
        heads = {pr.url: pr.head for pr in prs}
        actions = decide(bool(desired), status, prs, self.branch_sha(branch))
        return run_actions(
            actions,
            close=self.close,
            arm=lambda url: self.arm(url, heads[url]),
            delete=lambda sha: self.delete(branch, sha),
            create=lambda: self.create(branch, cast(str, tree), title, body),
        )
