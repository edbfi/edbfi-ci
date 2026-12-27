# SPDX-License-Identifier: AGPL-3.0-or-later
import io
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import override
from unittest.mock import patch

from hotio import check_workflows as checker

PIN = "a" * 40 + " # v1.2.3"
PULLFROG = f"""# SPDX-License-Identifier: AGPL-3.0-or-later
# Source: canonical
steps:
  - uses: pullfrog/pullfrog@{PIN}
"""
KEEPALIVE = """on:
  schedule:
    - cron: "0 2 1 * *"
  workflow_dispatch: {}
jobs:
  keepalive:
    if: github.ref == format('refs/heads/{0}', github.event.repository.default_branch)
    runs-on: ubuntu-latest
"""


class WorkflowTest(unittest.TestCase):
    root: Path = Path()

    @override
    def __init__(self, methodName: str = "runTest") -> None:
        super().__init__(methodName)
        self.nightly: dict[str, str] = {path: path for path in checker.CALLERS} | {
            "build.sh": "build"
        }
        self.release: dict[str, str] = self.nightly | {
            checker.PULLFROG: "frog",
            checker.IMMORTALITY: "alive",
        }
        self.blobs: dict[str, str] = {"frog": PULLFROG, "alive": KEEPALIVE}

    @override
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for path, text in (
            ("shared_ci/templates/workflows/pullfrog.yml", PULLFROG),
            ("hotio/base-image/immortality.yml", KEEPALIVE),
        ):
            target = self.root / path
            target.parent.mkdir(parents=True)
            _ = target.write_text(text)

    def api(self, path: str, *_args: str) -> str:
        repo, _, kind, name = path.split("/")
        if kind == "blobs":
            return self.blobs[name]
        files = {
            "workflows?recursive=1": {path: path for path in checker.CALLERS},
            "release?recursive=1": self.release,
            "nightly?recursive=1": self.nightly,
            "testing?recursive=1": self.nightly,
            "pr?recursive=1": self.nightly,
        }[name]
        if repo in ("caddy", "qbittorrent"):
            self.assertEqual(name, "release?recursive=1")
        self.assertEqual(repo == "base-image", name.startswith("workflows"))
        return "".join(f"{key}\t{sha}\n" for key, sha in files.items())

    def run_check(self, expected: int) -> str:
        output = io.StringIO()
        with patch.object(checker, "api", self.api), redirect_stdout(output):
            self.assertEqual(checker.main(self.root), expected, output.getvalue())
        return output.getvalue()

    def test_schedule_and_comments_can_differ(self) -> None:
        self.blobs["alive"] = "# local\n" + KEEPALIVE.replace("0 2", "15 9")
        self.assertEqual(self.run_check(0), "")

    def test_older_and_newer_pins_are_advisory(self) -> None:
        for version in ("v1.2.1", "v1.2.10"):
            self.blobs["frog"] = PULLFROG.replace(PIN, "b" * 40 + " # " + version)
            output = self.run_check(0)
            for repo in checker.REPOS:
                self.assertIn(f"{repo}@release", output)
            self.assertIn(
                f"pins differ: pullfrog/pullfrog {version} (template v1.2.3)", output
            )

    def test_headers_are_drift_even_with_newer_pin(self) -> None:
        self.blobs["frog"] = (
            PULLFROG.replace("or-later", "only")
            .replace("canonical", "old")
            .replace("v1.2.3", "v2")
        )
        output = self.run_check(1)
        self.assertIn("pins differ: pullfrog/pullfrog v2", output)
        self.assertIn("structure differs (SPDX-License-Identifier, Source)", output)

    def test_unpinned_action_is_drift(self) -> None:
        self.blobs["frog"] = PULLFROG.replace(PIN, "main")
        self.assertIn("pullfrog.yml structure differs", self.run_check(1))

    def test_keepalive_requires_guard_schedule_and_matching_job(self) -> None:
        for bad in (
            KEEPALIVE.replace(checker.GUARD, "true"),
            KEEPALIVE.replace("schedule:", "push:"),
            KEEPALIVE.replace("ubuntu-latest", "self-hosted"),
            "invalid: [",
        ):
            with self.subTest(bad=bad):
                self.blobs["alive"] = bad
                self.assertIn("immortality.yml", self.run_check(1))

    def test_release_only_workflows(self) -> None:
        for path in (checker.PULLFROG, checker.IMMORTALITY):
            self.nightly[path] = self.release.pop(path)
        output = self.run_check(1)
        for path in (checker.PULLFROG, checker.IMMORTALITY):
            self.assertIn(f"@release missing {path}", output)
            self.assertIn(f"@nightly unexpected {path}", output)
            self.assertIn(f"sabnzbd@testing unexpected {path}", output)
            self.assertIn(f"obzorarr-docker@pr unexpected {path}", output)

    def test_callers_and_build_script_must_match(self) -> None:
        self.nightly[checker.CALLERS[0]] = "other"
        del self.release[checker.CALLERS[1]]
        self.release["build.sh"] = "different"
        output = self.run_check(1)
        self.assertIn("call-build.yml differs", output)
        self.assertIn("call-update.yml differs", output)
        self.assertIn("build.sh differs", output)

    def test_failed_query_is_not_absence(self) -> None:
        with (
            patch.object(
                checker, "api", side_effect=subprocess.CalledProcessError(1, "gh")
            ),
            redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(checker.main(self.root), 2)
