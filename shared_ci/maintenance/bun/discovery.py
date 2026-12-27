# SPDX-License-Identifier: AGPL-3.0-or-later
"""Read the stable Bun release, eligible repositories and open PRs from GitHub."""

import re

from . import Error, Repo
from .commands import environment, run
from .json_values import as_dict, as_list, as_str, load
from .pins import bump, current_pin, root_pins

OWNER = "edbfi"
RELEASE_TAG = re.compile(r"bun-v(\d+\.\d+\.\d+)")


def api(path: str, token: str) -> object:
    return load(run(["gh", "api", path], env=environment(token)).stdout)


def api_raw(path: str, token: str) -> str | None:
    result = run(
        ["gh", "api", "-H", "Accept: application/vnd.github.raw", path],
        env=environment(token),
        check=False,
    )
    if result.returncode and "HTTP 404" in result.stderr:
        return None
    if result.returncode:
        raise Error(f"gh api {path} failed: {result.stderr.strip()}")
    return result.stdout


def latest_bun(token: str) -> str:
    release = as_dict(api("repos/oven-sh/bun/releases/latest", token))
    match = RELEASE_TAG.fullmatch(as_str(release.get("tag_name")))
    if not match or release.get("prerelease") or release.get("draft"):
        raise Error("the latest oven-sh/bun release is not a stable bun-vX.Y.Z")
    return match[1]


def discover(token: str, only: str, target: str) -> list[Repo]:
    """Public, unarchived edbfi repos with pr-policy.yml and a root Bun pin."""
    pages = as_list(
        load(
            run(
                ["gh", "api", "--paginate", "--slurp", f"users/{OWNER}/repos?type=owner&per_page=100"],
                env=environment(token),
            ).stdout
        )
    )
    repos: list[Repo] = []
    for item in sorted(
        (as_dict(item) for page in pages for item in as_list(page)),
        key=lambda item: as_str(item["full_name"]),
    ):
        if item.get("private") or item.get("archived"):
            continue
        name, branch = as_str(item["full_name"]), as_str(item["default_branch"])
        sha = as_str(as_dict(as_dict(api(f"repos/{name}/git/ref/heads/{branch}", token))["object"])["sha"])
        if api_raw(f"repos/{name}/contents/.github/workflows/pr-policy.yml?ref={sha}", token) is None:
            continue
        pins, has_lock = root_pins(as_list(as_dict(api(f"repos/{name}/git/trees/{sha}", token))["tree"]))
        files = {path: api_raw(f"repos/{name}/contents/{path}?ref={sha}", token) or "" for path in pins}
        try:
            if current_pin(files) is None:
                continue
            _ = bump(files, target)
            broken = ""
        except (Error, ValueError) as error:
            broken = str(error)
        repos.append(Repo(name, branch, sha, tuple(sorted(files.items())), has_lock, broken))
    wanted = {f"{OWNER}/{part.strip()}" for part in only.split(",") if part.strip()}
    if unknown := wanted - {repo.name for repo in repos}:
        raise Error(f"not Bun repos: {', '.join(sorted(unknown))}")
    return [repo for repo in repos if not wanted or repo.name in wanted]


def open_prs(repo: str, branch: str, token: str) -> list[dict[str, object]]:
    fields = "url,headRefOid,headRepository,headRepositoryOwner,baseRefName,mergeable,autoMergeRequest"
    result = run(
        ["gh", "pr", "list", "--repo", repo, "--head", branch, "--state", "open", "--json", fields],
        env=environment(token),
    )
    owner, name = repo.split("/")
    return [
        pr
        for pr in map(as_dict, as_list(load(result.stdout)))
        if as_dict(pr.get("headRepositoryOwner") or {}).get("login") == owner
        and as_dict(pr.get("headRepository") or {}).get("name") == name
    ]
