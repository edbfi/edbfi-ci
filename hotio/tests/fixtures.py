# SPDX-License-Identifier: AGPL-3.0-or-later
"""Build a set of local bare repositories once and isolate each test with a copy."""

import contextlib
import io
import os
import shutil
import subprocess
import tempfile
import unittest
from collections.abc import Mapping
from functools import cached_property
from pathlib import Path
from typing import ClassVar

from hotio.mirror.git import BOT_EMAIL, BOT_NAME
from hotio.mirror.summary import Result
from hotio.mirror.sync import parse_selection, run_sync
from hotio.mirror.watch import run_watch

HUMAN = ("Hotio", "hotio@example.com")
BOT = (BOT_NAME, BOT_EMAIL)

CALL_BUILD = b"""name: call-build
on:
  push:
jobs:
  call:
    uses: hotio/base/.github/workflows/build-on-call.yml@workflows
    secrets: inherit
"""
CALL_UPDATE = b"""name: call-update
on:
  schedule:
    - cron:  '0 * * * *'
jobs:
  call:
    uses: hotio/base/.github/workflows/update-on-call.yml@workflows
    secrets: inherit
"""
BUILD_ON_CALL = rb"""name: build-on-call
on:
  workflow_call:
jobs:
  build:
    steps:
      - run: |
          VERSION=$(jq -r '.version // empty' < meta.json)
          echo "meta-docs-url=https://hotio.dev/containers/${REPOSITORY/${REPOSITORY_OWNER}\//}" >> $GITHUB_OUTPUT
  tags:
    steps:
      - with:
          command: |
            IMAGE=$(basename "${REPOSITORY}")
            WEB_FILE="docs/containers/${IMAGE}.md"
            JSON_FILE="docs/containers/${IMAGE}-tags.json"
  notify:
    steps:
      - run: curl "${DISCORD_WEBHOOK}"
"""
UPDATE_ON_CALL = b"""name: update-on-call
on:
  workflow_call:
jobs:
  get-branches:
    runs-on: ubuntu-latest
    outputs:
      branches: ${{ steps.branches.outputs.branches }}
    steps:
      - name: Get all branches for the repository
        id: branches
        env:
          REPOSITORY: ${{ github.repository }}
          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}
        run: |
          branches=$(curl -fsSL --header "Authorization: Bearer ${GITHUB_TOKEN}" "https://api.github.com/repos/${REPOSITORY}/branches" | jq -re '.[] | select(.name!="workflows") | [.name] | @csv' | paste -sd, -)
          echo "branches=[${branches}]" >> "$GITHUB_OUTPUT"

  update:
    steps:
      - name: Update meta.json
        continue-on-error: true
        shell: bash -eo pipefail {0}
        run: |
          while read -r line; do
            key="${line%%=*}"
            key="${key%__command}"
            command="${line#*=}"
            value=$(eval "${command}")
            json=$(cat meta.json)
            jq --sort-keys --arg key "$key" --arg value "$value" '.[$key] = $value' <<< "${json}" > meta.json
            echo "Result: [${key}] [${value}]"
          done < <(jq -r 'to_entries[] | [(.key),.value] | join("=")' < meta.json | grep '__command')
"""
MAINTENANCE = b"""name: maintenance
jobs:
  do-work:
    steps:
      - run: |
          curl -fsSL https://raw.githubusercontent.com/hotio/base/refs/heads/alpinevpn/build.sh > build.sh
          #curl -fsSL https://raw.githubusercontent.com/hotio/base/refs/heads/workflows/x.yml > x.yml
"""
INIT = b"""#!/command/with-contenv bash
echo -ne "
$(figlet "hotio")
Donate:        https://hotio.dev/donate
Documentation: https://hotio.dev${app_uri}
Support:       https://hotio.dev/discord
Image:         ${image}
"
usermod -o -u "${PUID}" hotio > /dev/null
"""
TBODY = b'<tbody id="tags-table-body">\n<tr><td>%s</td></tr>\n</tbody>'


def git(cwd: Path, *args: str, env: dict[str, str] | None = None, data: bytes | None = None) -> str:
    return (
        subprocess.run(
            ["git", "-C", str(cwd), *args], check=True, capture_output=True, env=env, input=data
        )
        .stdout.decode()
        .strip()
    )


def commit(
    bare: Path,
    branch: str,
    files: Mapping[str, bytes | None],
    message: str = "change",
    who: tuple[str, str] = HUMAN,
) -> str:
    """Commit `files` (path -> bytes, None deletes) on `branch` of a bare repository."""
    with tempfile.TemporaryDirectory() as temp:
        env = dict(
            os.environ,
            GIT_INDEX_FILE=str(Path(temp) / "index"),
            GIT_AUTHOR_NAME=who[0],
            GIT_AUTHOR_EMAIL=who[1],
            GIT_COMMITTER_NAME=who[0],
            GIT_COMMITTER_EMAIL=who[1],
        )
        probe = subprocess.run(
            ["git", "-C", str(bare), "rev-parse", "-q", "--verify", f"refs/heads/{branch}"],
            capture_output=True,
            check=False,
        )
        parent = probe.stdout.decode().strip() or None
        if parent:
            _ = git(bare, "read-tree", parent, env=env)
        else:
            _ = git(bare, "read-tree", "--empty", env=env)
        for path, content in files.items():
            if content is None:
                _ = git(bare, "update-index", "--force-remove", path, env=env)
                continue
            sha = git(bare, "hash-object", "-w", "--stdin", data=content)
            mode = "100755" if path.endswith("/run") else "100644"
            _ = git(bare, "update-index", "--add", "--cacheinfo", f"{mode},{sha},{path}", env=env)
        tree = git(bare, "write-tree", env=env)
        args = ["commit-tree", tree, "-m", message] + (["-p", parent] if parent else [])
        sha = git(bare, *args, env=env)
        _ = git(bare, "update-ref", f"refs/heads/{branch}", sha)
        return sha


def head(bare: Path, branch: str) -> str:
    return git(bare, "rev-parse", f"refs/heads/{branch}")


def show(bare: Path, rev: str, path: str) -> bytes:
    return subprocess.run(
        ["git", "-C", str(bare), "show", f"{rev}:{path}"], capture_output=True, check=True
    ).stdout


def exists(bare: Path, rev: str, path: str) -> bool:
    return (
        subprocess.run(
            ["git", "-C", str(bare), "cat-file", "-e", f"{rev}:{path}"],
            capture_output=True,
            check=False,
        ).returncode
        == 0
    )


def seed_github(github: Path) -> None:
    for name in ("hotio/base", "edbfi/base-image", "hotio/website", "edbfi/website"):
        path = github / f"{name}.git"
        path.mkdir(parents=True)
        _ = git(path, "init", "--bare", "--quiet")
    hotio, dest = github / "hotio/base.git", github / "edbfi/base-image.git"
    hweb, dweb = github / "hotio/website.git", github / "edbfi/website.git"
    _ = commit(
        hotio,
        "workflows",
        {
            ".github/workflows/call-build.yml": CALL_BUILD,
            ".github/workflows/call-update.yml": CALL_UPDATE,
            ".github/workflows/build-on-call.yml": BUILD_ON_CALL,
            ".github/workflows/update-on-call.yml": UPDATE_ON_CALL,
            ".github/workflows/maintenance.yml": MAINTENANCE,
            "renovate.json": b"{}\n",
            "LICENSE": b"GPL\n",
        },
        "workflows",
    )
    for branch in ("alpinevpn", "noblevpn"):
        _ = commit(
            hotio,
            branch,
            {
                ".github/workflows/call-build.yml": CALL_BUILD,
                ".github/workflows/call-update.yml": CALL_UPDATE,
                "root/etc/s6-overlay/s6-rc.d/init-setup/run": INIT,
                "meta.json": b'{"version": "1"}\n',
                "packages.txt": b"a=1\n",
            },
            branch,
        )
        _ = commit(hotio, branch, {"packages.txt": b"a=2\n"}, "Modified: packages.txt", BOT)
    _ = commit(
        hweb,
        "master",
        {
            ".github/workflows/deploy-pages.yml": b"name: Deploy Website\r\non:\r\n  push:\r\n",
            "renovate.json": b"{}\n",
            "mkdocs.yml": b"site_name: hotio.dev\n",
            "docs/CNAME": b"hotio.dev\n",
            "docs/index.md": b"hotio\n",
            "includes/wireguard.md": b"wg\n",
            "includes/annotations.md": b"notes\n",
            "docs/javascripts/tablesort.js": b"sort\n",
            "docs/javascripts/tagcopy.js": b"copy\n",
            "docs/stylesheets/extra-13.css": b"css\n",
            "docs/scripts/pullio.md": b"pullio\n",
            "docs/containers/caddy.md": b"hotio caddy\n" + TBODY % b"hotio" + b"\n",
            "docs/containers/caddy-tags.json": b'{"hotio": {}}\n',
            "docs/containers/radarr.md": b"radarr\n",
            "docs/containers/radarr-tags.json": b"{}\n",
        },
        "site",
    )
    # Start with diverged destination branches.
    for branch in ("workflows", "alpinevpn", "noblevpn"):
        _ = commit(dest, branch, {"README.md": b"old\n"}, "hand-made", ("edbfi", "e@example.com"))
    _ = commit(
        dweb,
        "master",
        {
            "README.md": b"old\n",
            "docs/containers/caddy.md": b"old caddy page\n" + TBODY % b"edbfi release" + b"\n",
            "docs/containers/caddy-tags.json": b'{"release": {"commit_sha": "abc"}}\n',
            "docs/containers/qflood-tags.json": b'{"release": {"commit_sha": "def"}}\n',
        },
        "hand-made",
        ("edbfi", "e@example.com"),
    )


class MirrorFixture(unittest.TestCase):
    seed: ClassVar[Path]

    @cached_property
    def root(self) -> Path:
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        _ = shutil.copytree(self.seed, root / "github")
        return root

    @property
    def github(self) -> Path:
        return self.root / "github"

    @property
    def work(self) -> Path:
        return self.root / "work"

    @property
    def hotio(self) -> Path:
        return self.github / "hotio/base.git"

    @property
    def dest(self) -> Path:
        return self.github / "edbfi/base-image.git"

    @property
    def hweb(self) -> Path:
        return self.github / "hotio/website.git"

    @property
    def dweb(self) -> Path:
        return self.github / "edbfi/website.git"

    def sync(
        self, selection: str = "", push: bool = True, evidence: Path | None = None
    ) -> tuple[list[Result], bool]:
        with contextlib.redirect_stderr(io.StringIO()):
            return run_sync(
                parse_selection(selection),
                self.work,
                push_changes=push,
                github=str(self.github),
                evidence=evidence,
            )

    def watch(self) -> list[str]:
        with contextlib.redirect_stderr(io.StringIO()):
            due, failed = run_watch(self.work, str(self.github))
            self.assertFalse(failed)
            return due
