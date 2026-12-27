# SPDX-License-Identifier: AGPL-3.0-or-later
"""Git operations for the public Hotio and edbfi mirrors."""

import base64
import os
import subprocess
from pathlib import Path

from . import TARGETS, SyncError, log

BOT_NAME = "github-actions[bot]"
BOT_EMAIL = "41898282+github-actions[bot]@users.noreply.github.com"
BOT_ENV = {
    "GIT_AUTHOR_NAME": BOT_NAME,
    "GIT_AUTHOR_EMAIL": BOT_EMAIL,
    "GIT_COMMITTER_NAME": BOT_NAME,
    "GIT_COMMITTER_EMAIL": BOT_EMAIL,
}


def git(
    cwd: Path,
    *args: str,
    env: dict[str, str] | None = None,
    data: bytes | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[bytes]:
    # Only push supplies credentials. Don't inherit runner authentication or
    # run local hooks when checking out and publishing generated trees.
    clean = {
        key: value
        for key, value in os.environ.items()
        if key not in {"HOTIO_MIRROR_SYNC_TOKEN", "GIT_ASKPASS", "SSH_ASKPASS"}
        and not key.startswith("GIT_CONFIG_")
    }
    clean.update(GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    if env:
        clean.update(env)
    result = subprocess.run(
        ["git", "-C", str(cwd), "-c", "core.hooksPath=" + os.devnull, *args],
        input=data,
        env=clean,
        check=False,
        capture_output=True,
    )
    if check and result.returncode:
        raise SyncError(f"git {args[0]} failed: " + result.stderr.decode(errors="replace").strip())
    return result


def out(cwd: Path, *args: str, env: dict[str, str] | None = None, data: bytes | None = None) -> str:
    return git(cwd, *args, env=env, data=data).stdout.decode().strip()


def open_repo(path: Path, target: str, github: str = "https://github.com") -> Path:
    """A local repository with remotes hotio and dest for one destination."""
    path.mkdir(parents=True, exist_ok=True)
    if not (path / ".git").exists():
        _ = out(path, "init", "--quiet")
        _ = out(path, "config", "core.autocrlf", "false")
        _ = out(path, "config", "gc.auto", "0")
        _ = out(path, "remote", "add", "hotio", f"{github}/{TARGETS[target][0]}.git")
        _ = out(path, "remote", "add", "dest", f"{github}/edbfi/{target}.git")
    return path


def remote_head(repo: Path, remote: str, branch: str) -> str | None:
    result = git(repo, "ls-remote", "--exit-code", remote, f"refs/heads/{branch}", check=False)
    if result.returncode == 2:
        return None
    if result.returncode:
        raise SyncError(
            f"cannot read {remote} {branch}: " + result.stderr.decode(errors="replace").strip()
        )
    return result.stdout.decode().split()[0]


def fetch(repo: Path, remote: str, branch: str) -> str | None:
    """Fetch one branch and return its commit, or None for a missing branch."""
    if remote_head(repo, remote, branch) is None:
        return None
    ref = f"refs/remotes/{remote}/{branch}"
    _ = out(repo, "fetch", "--quiet", "--no-tags", "--force", remote, f"+refs/heads/{branch}:{ref}")
    return out(repo, "rev-parse", f"{ref}^{{commit}}")


def blob(repo: Path, commit: str | None, path: str) -> bytes | None:
    if commit is None:
        return None
    result = git(repo, "cat-file", "blob", f"{commit}:{path}", check=False)
    return result.stdout if result.returncode == 0 else None


def tree_of(repo: Path, commit: str) -> str:
    return out(repo, "rev-parse", f"{commit}^{{tree}}")


def push(repo: Path, branch: str, candidate: str, dest_sha: str | None, token: str | None) -> bool:
    """Lease the destination head used for this candidate, including an absent head."""
    env: dict[str, str] = {}
    if token:
        basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        if os.environ.get("GITHUB_ACTIONS") == "true":
            print(f"::add-mask::{basic}", flush=True)
        env.update(
            GIT_CONFIG_COUNT="1",
            GIT_CONFIG_KEY_0="http.https://github.com/.extraheader",
            GIT_CONFIG_VALUE_0=f"AUTHORIZATION: basic {basic}",
        )
    lease = f"--force-with-lease=refs/heads/{branch}:{dest_sha or ''}"
    result = git(
        repo,
        "push",
        "--quiet",
        lease,
        "dest",
        f"{candidate}:refs/heads/{branch}",
        env=env,
        check=False,
    )
    if result.returncode:
        log(result.stderr.decode(errors="replace").strip())
    return result.returncode == 0
