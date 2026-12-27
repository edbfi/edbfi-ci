# SPDX-License-Identifier: AGPL-3.0-or-later
"""Validation of plan artifacts and package.json changes."""

import json
import tempfile
import unittest
from pathlib import Path

from shared_ci.maintenance.bun import Error
from shared_ci.maintenance.bun.validate import (
    bind,
    check_audit_package_json,
    read_artifact,
)

SHA = "a" * 40
PACKAGE = '{\n  "name": "x",\n  "dependencies": {\n    "undici": "8.10.2"\n  }\n}\n'


def entry(repo: str = "edbfi/x", base_sha: str = SHA) -> dict[str, object]:
    return {"repo": repo, "base_sha": base_sha, "status": "ok", "audit_patch": "", "fixed": [], "left": []}


def plan(*entries: dict[str, object], target: str = "1.4.4") -> str:
    return json.dumps({"target": target, "repos": list(entries)})


class AuditPackageJsonTest(unittest.TestCase):
    def test_dependency_version_change_passes(self) -> None:
        check_audit_package_json(PACKAGE, PACKAGE.replace("8.10.2", "8.12.2"))

    def test_other_changes_fail(self) -> None:
        for new in (
            PACKAGE.replace('"name": "x"', '"name": "y"'),
            PACKAGE.replace('"undici": "8.10.2"', '"undici": "8.10.2",\n    "evil": "1.0.0"'),
            PACKAGE.replace("8.10.2", "github:evil/undici"),
            PACKAGE.replace('"8.10.2"', '["8.12.2"]'),
        ):
            with self.subTest(new=new), self.assertRaises(Error):
                check_audit_package_json(PACKAGE, new)


class TrustTest(unittest.TestCase):
    def test_matching_plan_binds(self) -> None:
        self.assertEqual(set(bind(plan(entry()), "1.4.4", {"edbfi/x"})), {"edbfi/x"})

    def test_mismatches_fail(self) -> None:
        for text in (
            plan(entry(), target="1.4.3"),
            plan(entry("edbfi/other")),
            plan(entry(), entry()),
            plan(entry(base_sha="main")),
            plan({**entry(), "extra": 1}),
            plan({**entry(), "status": "error", "audit_patch": "diff"}),
            plan({**entry(), "status": "error", "left": ["GHSA-xyz (undici)"]}),
            plan({**entry(), "fixed": ["GHSA-xyz (undici)\n@bot"]}),
            plan({**entry(), "left": ["[link](https://example.org)"]}),
        ):
            with self.subTest(text=text), self.assertRaises(Error):
                _ = bind(text, "1.4.4", {"edbfi/x"})

    def test_artifact_holds_one_regular_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            _ = (path / "plan.json").write_text("{}")
            self.assertEqual(read_artifact(path), "{}")
            _ = (path / "other").write_text("")
            with self.assertRaises(Error):
                _ = read_artifact(path)
            (path / "other").unlink()
            real = path / "plan.json"
            artifact = path / "artifact"
            artifact.mkdir()
            (artifact / "plan.json").symlink_to(real)
            with self.assertRaises(Error):
                _ = read_artifact(artifact)
