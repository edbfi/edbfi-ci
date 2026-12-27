# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bind an untrusted plan to trusted inputs and validate its patches in a private index."""

import re
from pathlib import Path
from typing import cast

from . import Entry, Error
from .commands import environment, git
from .json_values import as_dict, as_list, as_str, load

AUDIT_PATHS = {"bun.lock", "package.json"}
DEPENDENCY_KEYS = {
    "dependencies",
    "devDependencies",
    "optionalDependencies",
    "overrides",
    "catalog",
    "catalogs",
}
DEPENDENCY_VERSION = re.compile(r"[~^]?\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?")
SHA = re.compile(r"[0-9a-f]{40}")
ADVISORY = re.compile(r"[A-Za-z0-9._-]+ \((?:@[A-Za-z0-9._-]+/)?[A-Za-z0-9._-]+\)")
PLAN_KEYS = {"repo", "base_sha", "status", "audit_patch", "fixed", "left"}


def parse_plan(text: str) -> tuple[str, list[Entry]]:
    plan = as_dict(load(text))
    if set(plan) != {"target", "repos"}:
        raise Error("plan.json: unexpected keys")
    entries: list[Entry] = []
    for item in as_list(plan["repos"]):
        raw = as_dict(item)
        if set(raw) != PLAN_KEYS:
            raise Error("plan.json: unexpected repo keys")
        entry = Entry(
            repo=as_str(raw["repo"]),
            base_sha=as_str(raw["base_sha"]),
            status=as_str(raw["status"]),
            audit_patch=as_str(raw["audit_patch"]),
            fixed=tuple(map(as_str, as_list(raw["fixed"]))),
            left=tuple(map(as_str, as_list(raw["left"]))),
        )
        if not SHA.fullmatch(entry.base_sha) or entry.status not in {"ok", "error"}:
            raise Error(f"plan.json: bad entry for {entry.repo}")
        if entry.status == "error" and (entry.audit_patch or entry.fixed or entry.left):
            raise Error(f"plan.json: failed audit has results for {entry.repo}")
        if any(not ADVISORY.fullmatch(item) for item in (*entry.fixed, *entry.left)):
            raise Error(f"plan.json: malformed advisory for {entry.repo}")
        entries.append(entry)
    return as_str(plan["target"]), entries


def bind(text: str, target: str, repos: set[str]) -> dict[str, Entry]:
    """plan.json's entries, if it was made for this target and these repos."""
    planned, entries = parse_plan(text)
    if planned != target:
        raise Error(f"plan.json targets Bun {planned}, not {target}")
    bound: dict[str, Entry] = {}
    for entry in entries:
        if entry.repo not in repos:
            raise Error(f"plan.json names {entry.repo}, which is not a Bun repo")
        if entry.repo in bound:
            raise Error(f"plan.json names {entry.repo} twice")
        bound[entry.repo] = entry
    return bound


def read_artifact(directory: Path) -> str:
    """The one regular file the plan artifact may hold."""
    files = list(directory.iterdir())
    path = directory / "plan.json"
    if files != [path] or path.is_symlink() or not path.is_file():
        raise Error("the plan artifact must hold exactly one regular file, plan.json")
    return path.read_text()


def changed_leaves(
    old: object, new: object, path: tuple[str, ...] = ()
) -> list[tuple[tuple[str, ...], object, object]]:
    if isinstance(old, dict) and isinstance(new, dict):
        old_map, new_map = cast(dict[str, object], old), cast(dict[str, object], new)
        if old_map.keys() != new_map.keys():
            raise Error(f"package.json: keys changed under {'.'.join(path) or 'the root'}")
        return [
            leaf
            for key in old_map
            for leaf in changed_leaves(old_map[key], new_map[key], (*path, key))
        ]
    return [] if old == new else [(path, old, new)]


def check_audit_package_json(old_text: str, new_text: str) -> None:
    """Allow only version-string changes of existing dependency entries."""
    leaves = changed_leaves(load(old_text), load(new_text))
    for path, old, new in leaves:
        name = ".".join(path)
        if len(path) < 2 or path[0] not in DEPENDENCY_KEYS:
            raise Error(f"package.json: {name} is not a dependency entry")
        if not (isinstance(old, str) and isinstance(new, str)):
            raise Error(f"package.json: {name} is not a string change")
        if not DEPENDENCY_VERSION.fullmatch(new):
            raise Error(f"package.json: {name} = {new!r} is not a version")


def changes(work: Path, old: str, new: str) -> dict[str, str]:
    """Path -> new blob between two trees; only in-place edits of regular files."""
    found: dict[str, str] = {}
    fields = git(work, "diff-tree", "-r", "-z", "--no-renames", "--raw", old, new).split("\0")
    for meta, path in zip(fields[0::2], fields[1::2]):
        old_mode, new_mode, _, blob, status = meta.lstrip(":").split(" ")
        if status != "M" or old_mode != "100644" or new_mode != "100644":
            raise Error(f"{path}: not an in-place edit of a regular file")
        found[path] = blob
    return found


def patched_tree(work: Path, base: str, patch: str) -> str:
    """base's tree with plan.json's audit patch, checked the way biome-migrate does."""
    env = environment(GIT_INDEX_FILE=str(work / ".git" / "maintenance.index"))
    _ = git(work, "read-tree", base, env=env)
    if git(work, "apply", "--summary", env=env, data=patch):
        raise Error("audit patch creates, deletes, renames or changes modes")
    _ = git(work, "apply", "--cached", "--check", env=env, data=patch)
    _ = git(work, "apply", "--cached", env=env, data=patch)
    tree = git(work, "write-tree", env=env)
    paths = set(changes(work, base, tree))
    if not paths or not paths <= AUDIT_PATHS:
        raise Error(f"audit patch touches {', '.join(sorted(paths)) or 'nothing'}")
    if "package.json" in paths:
        check_audit_package_json(
            git(work, "show", f"{base}:package.json"), git(work, "show", f"{tree}:package.json")
        )
    return tree
