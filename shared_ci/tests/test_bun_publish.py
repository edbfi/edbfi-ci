# SPDX-License-Identifier: AGPL-3.0-or-later
"""Maintenance PR and branch reconciliation."""

import unittest

from shared_ci.maintenance.bun.publish import PullRequest, decide, run_actions

SHA = "a" * 40


def pr(*, qualifies: bool = True, head: str = SHA, auto: bool = True, conflicting: bool = False) -> PullRequest:
    return PullRequest("https://github.com/edbfi/x/pull/1", head, qualifies, conflicting, auto)


class DecideTest(unittest.TestCase):
    def test_table(self) -> None:
        url = pr().url
        recreate = [("close", url), ("delete", SHA), ("create", "")]
        cases: dict[str, tuple[bool, str, list[PullRequest], str | None, list[tuple[str, str]]]] = {
            "qualifying PR": (True, "ok", [pr()], SHA, [("keep", "")]),
            "qualifying PR without auto-merge": (True, "ok", [pr(auto=False)], SHA, [("arm", url)]),
            "extra commit or other change": (True, "ok", [pr(qualifies=False)], SHA, recreate),
            "conflicting PR": (True, "ok", [pr(conflicting=True)], SHA, recreate),
            "branch moved past the PR head": (True, "ok", [pr(head="b" * 40)], SHA, recreate),
            "orphan branch": (True, "ok", [], SHA, [("delete", SHA), ("create", "")]),
            "new change": (True, "ok", [], None, [("create", "")]),
            "no change, ok": (False, "ok", [pr()], SHA, [("close", url), ("delete", SHA)]),
            "no change, error": (False, "error", [pr()], SHA, [("keep", "")]),
        }
        for name, (desired, status, prs, branch, expected) in cases.items():
            with self.subTest(name):
                self.assertEqual(decide(desired, status, prs, branch), expected)

    def test_failed_lease_skips_create(self) -> None:
        calls: list[str] = []
        done = run_actions(
            [("close", "u"), ("delete", SHA), ("create", "")],
            close=lambda _: calls.append("close"),
            arm=lambda _: calls.append("arm"),
            delete=lambda _: False,
            create=lambda: calls.append("create"),
        )
        self.assertEqual((done, calls), (False, ["close"]))
