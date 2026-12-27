# SPDX-License-Identifier: AGPL-3.0-or-later
import json
import subprocess

from shared_ci.tests.template_support import (
    ROOT,
    WORKFLOWS,
    ScriptTest,
    load,
    mapping,
    script,
)


class PRPolicyTest(ScriptTest):
    def test_pr_policy_never_cancels(self) -> None:
        for path in (
            WORKFLOWS / "pr-policy.yml",
            ROOT / ".github/workflows/pr-policy.yml",
        ):
            with self.subTest(path=path.name):
                workflow = load(path)
                self.assertNotIn("concurrency", workflow)
                for job in mapping(workflow["jobs"]).values():
                    self.assertNotIn("concurrency", mapping(job))

    def check_policy(
        self,
        title: str,
        messages: list[str],
        *,
        trusted: bool = False,
        authors: list[str] | None = None,
        stale: bool = False,
        count: int | None = None,
        fork: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        commit_authors = authors or ["human"] * len(messages)
        pr = {
            "title": title,
            "commits": len(messages) if count is None else count,
            "head": {
                "sha": "stale" if stale else str(len(messages)),
                "repo": {"full_name": "fork/repo" if fork else "owner/repo"},
            },
            "user": {"login": "dependabot[bot]" if trusted else "human"},
        }
        commits = [
            {
                "sha": str(i + 1),
                "parents": [{"sha": "parent"}],
                "author": {"login": author},
                "commit": {
                    "message": message,
                    "author": {"name": "Human", "email": "human@example.invalid"},
                },
            }
            for i, (message, author) in enumerate(
                zip(messages, commit_authors, strict=True)
            )
        ]
        _ = (self.root / "pr.json").write_text(json.dumps(pr))
        _ = (self.root / "commits.json").write_text(json.dumps([commits]))
        self.executable(
            "gh",
            '#!/bin/sh\ncase "$*" in *commits*) cat "$RUNNER_TEMP/commits.json" ;; *) cat "$RUNNER_TEMP/pr.json" ;; esac\n',
        )
        first = self.execute(script("pr-policy.yml", "pr-policy", 0))
        return (
            first
            if first.returncode
            else self.execute(script("pr-policy.yml", "pr-policy", 1))
        )

    def test_titles_and_dco(self) -> None:
        signed = "feat: x\n\nSigned-off-by: Human <human@example.invalid>"
        for title in (
            "feat: x",
            "Fix(scope)!: y",
            "chore(deps): z",
            "custom-type: x",
            "feat: $(touch injected)",
        ):
            result = self.check_policy(title, [signed])
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.root / "injected").exists())
        for title, message in (
            ("update stuff", signed),
            ("feat: x", "unsigned"),
            ("feat: x", signed.replace("Human <", "Other <")),
        ):
            self.assertNotEqual(self.check_policy(title, [message]).returncode, 0)

    def test_breaking_changes(self) -> None:
        for message in (
            "feat!: x",
            "feat: x\n\nBREAKING CHANGE: x",
            "feat: x\n\nBREAKING-CHANGE: x",
        ):
            signed = message + "\n\nSigned-off-by: Human <human@example.invalid>"
            self.assertNotEqual(self.check_policy("feat: x", [signed]).returncode, 0)
            self.assertEqual(self.check_policy("feat!: x", [signed]).returncode, 0)

    def test_bot_exemption_requires_author_and_same_repository(self) -> None:
        bots = ["dependabot[bot]", "github-actions[bot]"]
        result = self.check_policy(
            "chore(deps): x", ["update", "migration"], trusted=True, authors=bots
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        for trusted, authors, fork in (
            (False, bots, False),
            (True, bots, True),
            (True, ["dependabot[bot]", "human"], False),
        ):
            self.assertNotEqual(
                self.check_policy(
                    "chore(deps): x",
                    ["update", "unsigned"],
                    trusted=trusted,
                    authors=authors,
                    fork=fork,
                ).returncode,
                0,
            )

    def test_snapshot_and_pagination_must_match(self) -> None:
        signed = "feat: x\n\nSigned-off-by: Human <human@example.invalid>"
        self.assertNotEqual(
            self.check_policy("feat: x", [signed], stale=True).returncode, 0
        )
        for count in (0, 2, 251):
            self.assertNotEqual(
                self.check_policy("feat: x", [signed], count=count).returncode, 0
            )
