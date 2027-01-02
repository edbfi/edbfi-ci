# SPDX-License-Identifier: AGPL-3.0-or-later
"""Check public Hotio docker branches with gh. Pullfrog pin differences are advisory."""

import subprocess
import sys
from pathlib import Path
from typing import cast

import yaml

from shared_ci.maintenance.pullfrog import merge, structure

ROOT = Path(__file__).resolve().parents[1]
CHANNELS = ("release", "nightly")
REPOS = {
    "caddy": ("release",),
    "qbittorrent": ("release",),
    "qflood": CHANNELS,
    "sabnzbd": (*CHANNELS, "testing"),
    "bazarr-scribe-adapter-docker": CHANNELS,
    "gossnab-docker": CHANNELS,
    "obzorarr-docker": (*CHANNELS, "pr"),
    "otpravkarr-docker": CHANNELS,
    "siluet-docker": (*CHANNELS, "pr"),
    "zondarr-docker": CHANNELS,
}
WORKFLOWS = ".github/workflows/"
PULLFROG = WORKFLOWS + "pullfrog.yml"
IMMORTALITY = WORKFLOWS + "immortality.yml"
CALLERS = (WORKFLOWS + "call-build.yml", WORKFLOWS + "call-update.yml")
GUARD = "github.ref == format('refs/heads/{0}', github.event.repository.default_branch)"
type Value = str | list[Value] | dict[str, Value]


def api(path: str, *args: str) -> str:
    return subprocess.check_output(["gh", "api", f"repos/edbfi/{path}", *args]).decode()


def tree(repo: str, branch: str) -> dict[str, str]:
    # Blob IDs compare bytes and let us read exactly the release files we inventoried.
    rows = api(
        f"{repo}/git/trees/{branch}?recursive=1",
        "--jq",
        'if .truncated then error("incomplete tree") else .tree[] | '
        + 'select(.type == "blob") | [.path, .sha] | @tsv end',
    )
    return dict(row.split("\t") for row in rows.splitlines())


def immortality(text: str) -> Value:
    workflow = cast(Value | None, yaml.load(text, Loader=yaml.BaseLoader))
    match workflow:
        case {
            "on": {"schedule": schedule} as events,
            "jobs": {"keepalive": {"if": guard}},
        }:
            if guard != GUARD:
                raise ValueError("expected default-branch guard")
            if not isinstance(schedule, list) or not schedule:
                raise ValueError("expected a schedule")
            for entry in schedule:
                if (
                    not isinstance(entry, dict)
                    or not isinstance(entry.get("cron"), str)
                    or not entry["cron"]
                ):
                    raise ValueError("expected a cron schedule")
            del events["schedule"]
            return workflow
        case _:
            raise ValueError(
                "expected scheduled keepalive job with default-branch guard"
            )


def check_immortality(text: str, template: Value) -> str:
    try:
        return "" if immortality(text) == template else "structure differs"
    except ValueError as error:
        return str(error)
    except yaml.YAMLError:
        return "invalid YAML"


def check_pullfrog(ref: str, text: str, template: str) -> str:
    wanted, pins = merge(template, text)
    if pins:
        print(f"{ref} {PULLFROG} pins differ: {'; '.join(pins)}")
    if structure(wanted) == structure(text):
        return ""
    missing = set(wanted.splitlines()) - set(text.splitlines())
    headers = [
        key
        for key in ("SPDX-License-Identifier", "Source")
        if any(line.startswith(f"# {key}:") for line in missing)
    ]
    return "structure differs" + (f" ({', '.join(headers)})" if headers else "")


def check(root: Path) -> list[str]:
    template = (root / "shared_ci/templates/workflows/pullfrog.yml").read_text()
    keepalive = immortality((root / "hotio/base-image/immortality.yml").read_text())
    base = tree("base-image", "workflows")
    errors: list[str] = []
    builds: dict[str, list[str]] = {}
    for repo, branches in REPOS.items():
        for branch in branches:
            ref = f"{repo}@{branch}"
            files = tree(repo, branch)
            for path in CALLERS:
                if path not in base or files.get(path) != base[path]:
                    errors.append(f"{ref} {path} differs from base-image@workflows")
            if "build.sh" in files:
                builds.setdefault(files["build.sh"], []).append(ref)
            else:
                errors.append(f"{ref} missing build.sh")
            if branch != "release":
                for path in (PULLFROG, IMMORTALITY):
                    for name in (path, path.replace(".yml", ".yaml")):
                        if name in files:
                            errors.append(f"{ref} unexpected {name}")
                continue
            for path in (PULLFROG, IMMORTALITY):
                if path not in files:
                    errors.append(f"{ref} missing {path}")
                    continue
                text = api(
                    f"{repo}/git/blobs/{files[path]}",
                    "-H",
                    "Accept: application/vnd.github.raw+json",
                )
                diff = (
                    check_pullfrog(ref, text, template)
                    if path == PULLFROG
                    else check_immortality(text, keepalive)
                )
                if diff:
                    errors.append(f"{ref} {path} {diff}")
    if len(builds) > 1:
        for sha, refs in builds.items():
            errors.append(f"build.sh differs: {sha} in {', '.join(refs)}")
    return errors


def main(root: Path = ROOT) -> int:
    try:
        errors = check(root)
    except (
        OSError,
        ValueError,
        subprocess.CalledProcessError,
        yaml.YAMLError,
    ) as error:
        print(f"Workflow check incomplete: {error}", file=sys.stderr)
        return 2
    for error in errors:
        print(error)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
