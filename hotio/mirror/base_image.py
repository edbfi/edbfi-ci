# SPDX-License-Identifier: AGPL-3.0-or-later
"""Adapt and check Hotio's workflows and VPN image trees."""

from pathlib import Path

from . import PULLFROG, ROOT, SyncError
from .git import git

README = ROOT / "base-image/README.md"
IMMORTALITY = ROOT / "base-image/immortality.yml"
LOGO = ROOT / "assets/base-image.svg"

INIT_SETUP = "root/etc/s6-overlay/s6-rc.d/init-setup/run"
BUILD = ".github/workflows/build-on-call.yml"
UPDATE = ".github/workflows/update-on-call.yml"

# Base images have neither version key. A declared lookup needs a usable pin.
CHECK_PIN = rb"""          jq -e '
            def check_pin($key):
              if has($key) or has($key + "__command") then
                (.[$key] | strings | gsub("^[[:space:]]+|[[:space:]]+$"; "")
                 | select(length > 0 and . != "null" and (endswith("-null") | not)))
                // error("Invalid \($key) in meta.json")
              else true end;
"""
VERSION = b"          VERSION=$(jq -r '.version // empty' < meta.json)\n"

# (path, Hotio's text, edbfi's text). Every occurrence is replaced and at least
# one must exist, so a changed Hotio layout stops the sync instead of
# publishing a half-adapted branch.
CALLER_EDITS = (
    (
        ".github/workflows/call-build.yml",
        b"uses: hotio/base/.github/workflows/build-on-call.yml@workflows",
        b"uses: edbfi/base-image/.github/workflows/build-on-call.yml@workflows",
    ),
    (
        ".github/workflows/call-update.yml",
        b"uses: hotio/base/.github/workflows/update-on-call.yml@workflows",
        b"uses: edbfi/base-image/.github/workflows/update-on-call.yml@workflows",
    ),
)
WORKFLOWS_EDITS = (
    (
        BUILD,
        # Only the page slug loses -docker. Keep repository and image identities.
        rb'''          echo "meta-docs-url=https://hotio.dev/containers/${REPOSITORY/${REPOSITORY_OWNER}\//}" >> $GITHUB_OUTPUT''',
        b'''          DOCS=${REPOSITORY##*/}
          echo "meta-docs-url=https://web.edb.fi/containers/${DOCS%-docker}" >> $GITHUB_OUTPUT''',
    ),
    (
        BUILD,
        b'''            WEB_FILE="docs/containers/${IMAGE}.md"
            JSON_FILE="docs/containers/${IMAGE}-tags.json"''',
        b'''            IMAGE=${IMAGE%-docker}
            WEB_FILE="docs/containers/${IMAGE}.md"
            JSON_FILE="docs/containers/${IMAGE}-tags.json"
            [[ -f "$WEB_FILE" ]] || exit 0''',
    ),
    (
        BUILD,
        VERSION,
        CHECK_PIN + b"""            check_pin("version")
          ' < meta.json > /dev/null
""" + VERSION,
    ),
    # Keep a failed lookup local to its branch. Only install a complete update,
    # and gate both later steps on the outcome before continue-on-error.
    (
        UPDATE,
        b"""      - name: Update meta.json
        continue-on-error: true
        shell: bash -eo pipefail {0}
""",
        b"""      - name: Update meta.json
        id: meta
        continue-on-error: true
        shell: bash -eo pipefail {0}
""",
    ),
    (
        UPDATE,
        b"""          while read -r line; do
            key="${line%%=*}"
            key="${key%__command}"
            command="${line#*=}"
            value=$(eval "${command}")
            json=$(cat meta.json)
            jq --sort-keys --arg key "$key" --arg value "$value" '.[$key] = $value' <<< "${json}" > meta.json
            echo "Result: [${key}] [${value}]"
          done < <(jq -r 'to_entries[] | [(.key),.value] | join("=")' < meta.json | grep '__command')
""",
        b"""          json=$(cat meta.json)
          commands=$(jq -r 'keys_unsorted[] | select(endswith("__command"))' <<< "$json")
          while read -r lookup; do
            [[ -n "$lookup" ]] || continue
            key="${lookup%__command}"
            command=$(jq -er --arg lookup "$lookup" '.[$lookup] | strings' <<< "$json")
            value=$(eval "${command}" < /dev/null)
            json=$(jq --sort-keys --arg key "$key" --arg value "$value" '.[$key] = $value' <<< "$json")
            echo "Result: [${key}] [${value}]"
          done <<< "$commands"
""" + CHECK_PIN + b"""            check_pin("version") and check_pin("upstream_tag_sha")
          ' <<< "$json" > /dev/null
          printf '%s\\n' "$json" > meta.json
""",
    ),
    (
        UPDATE,
        b"        if: (!endsWith(matrix.branches, 'pr'))\n",
        b"        if: steps.meta.outcome == 'success' && !endsWith(matrix.branches, 'pr')\n",
    ),
    (
        UPDATE,
        b"      - name: Commit changes\n        env:\n",
        b"      - name: Commit changes\n        if: steps.meta.outcome == 'success'\n        env:\n",
    ),
    (
        ".github/workflows/maintenance.yml",
        b"https://raw.githubusercontent.com/hotio/base/",
        b"https://raw.githubusercontent.com/edbfi/base-image/",
    ),
)
IMAGE_EDITS = (
    (INIT_SETUP, b'$(figlet "hotio")', b'$(figlet "edbfi")'),
    (
        INIT_SETUP,
        b"Donate:        https://hotio.dev/donate",
        b"Upstream:      https://hotio.dev/donate",
    ),
    (
        INIT_SETUP,
        b"Documentation: https://hotio.dev${app_uri}",
        b"Documentation: https://web.edb.fi${app_uri}",
    ),
    (
        INIT_SETUP,
        b"Support:       https://hotio.dev/discord",
        b"Support:       https://github.com/edbfi/$(jq -r '.app' <<< \"${IMAGE_STATS}\")/issues",
    ),
)
# Nothing in a generated base-image branch may still point builds, images,
# documentation or support at Hotio. The runtime user `hotio` stays.
BASE_IMAGE_FORBIDDEN = (
    b"hotio/base/.github/workflows/",
    b"raw.githubusercontent.com/hotio/",
    b"ghcr.io/hotio/",
    b"hotio.dev/containers",
    b"hotio.dev/discord",
    b'figlet "hotio"',
)


def edit(work: Path, path: str, old: bytes, new: bytes) -> None:
    file = work / path
    if not file.is_file():
        raise SyncError(f"Hotio layout changed: {path} is missing")
    data = file.read_bytes()
    if old not in data:
        raise SyncError(f"Hotio layout changed: {path} no longer contains {old.decode()!r}")
    _ = file.write_bytes(data.replace(old, new))


def adapt_base_image(work: Path, branch: str) -> None:
    edits = CALLER_EDITS + (WORKFLOWS_EDITS if branch == "workflows" else IMAGE_EDITS)
    for path, old, new in edits:
        edit(work, path, old, new)
    (work / "renovate.json").unlink(missing_ok=True)
    _ = (work / "README.md").write_bytes(README.read_bytes())
    (work / "assets").mkdir(parents=True, exist_ok=True)
    _ = (work / "assets/base-image.svg").write_bytes(LOGO.read_bytes())
    if branch == "workflows":
        _ = (work / ".github/workflows/pullfrog.yml").write_bytes(PULLFROG.read_bytes())
        _ = (work / ".github/workflows/immortality.yml").write_bytes(IMMORTALITY.read_bytes())


def verify_base_image(repo: Path, commit: str) -> None:
    args = ["grep", "-I", "-l", "-F"]
    for needle in BASE_IMAGE_FORBIDDEN:
        args += ["-e", needle.decode()]
    found = git(repo, *args, commit, check=False)
    if found.returncode > 1:
        raise SyncError(
            "cannot scan the candidate: " + found.stderr.decode(errors="replace").strip()
        )
    if found.returncode == 0:
        raise SyncError("candidate still points at Hotio: " + found.stdout.decode().strip())
