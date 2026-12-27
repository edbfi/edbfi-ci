# SPDX-License-Identifier: AGPL-3.0-or-later
"""Keep the read-only mirror paths separate from publication."""

import unittest
from pathlib import Path
from typing import cast

import yaml

from hotio.check_workflows import GUARD, immortality
from shared_ci.hooks.edbfi_hooks.privileged_jobs import Value, check, has_secret, mapping

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github/workflows"
MAIN = "github.ref == 'refs/heads/main'"
ENABLED = "vars.HOTIO_SYNC_ENABLED == 'true'"


def workflow(name: str) -> dict[str, Value]:
    return mapping(cast(Value, yaml.load((WORKFLOWS / name).read_text(), Loader=yaml.BaseLoader)))


class MirrorWorkflowsTest(unittest.TestCase):
    def test_only_live_sync_can_access_the_environment(self) -> None:
        sync = workflow("sync-hotio.yml")
        self.assertEqual(check(sync), [])
        self.assertEqual(sync["permissions"], {})
        self.assertEqual(set(mapping(sync["on"])), {"workflow_dispatch"})
        dispatch = mapping(mapping(sync["on"])["workflow_dispatch"])
        self.assertEqual(mapping(mapping(dispatch["inputs"])["dry_run"])["default"], "true")
        jobs = mapping(sync["jobs"])
        self.assertEqual(set(jobs), {"disabled", "preview", "sync"})
        disabled = mapping(jobs["disabled"])
        self.assertEqual(disabled["if"], MAIN + " && !inputs.dry_run && vars.HOTIO_SYNC_ENABLED != 'true'")
        self.assertNotIn("environment", disabled)
        self.assertFalse(has_secret(disabled))
        self.assertIn("exit 1", str(disabled["steps"]))
        preview = mapping(jobs["preview"])
        self.assertEqual(preview["if"], MAIN + " && inputs.dry_run")
        self.assertNotIn("environment", preview)
        self.assertFalse(has_secret(preview))
        self.assertIn("sync --dry-run", str(preview["steps"]))
        live = mapping(jobs["sync"])
        self.assertEqual(live["if"], MAIN + " && !inputs.dry_run && " + ENABLED)
        self.assertEqual(live["environment"], "hotio-sync")
        steps = live["steps"]
        assert isinstance(steps, list)
        self.assertIn("[^[:space:]]", str(mapping(steps[0])["run"]))
        self.assertFalse(has_secret(steps[:-1]))
        self.assertEqual(
            mapping(mapping(steps[-1])["env"])["HOTIO_MIRROR_SYNC_TOKEN"],
            "${{ secrets.HOTIO_MIRROR_SYNC_TOKEN }}",
        )
        self.assertIn('test "$(git rev-parse HEAD)" = "$GITHUB_SHA"', str(steps))
        self.assertIn("--no-python-downloads", str(mapping(steps[-1])["run"]))

    def test_empty_selection_never_dispatches_a_full_sync(self) -> None:
        watch = workflow("watch-hotio.yml")
        self.assertFalse(has_secret(watch))
        jobs = mapping(watch["jobs"])
        self.assertEqual(mapping(jobs["watch"])["permissions"], {"contents": "read"})
        dispatch = mapping(jobs["dispatch"])
        self.assertEqual(dispatch["needs"], "watch")
        self.assertEqual(
            dispatch["if"], MAIN + " && " + ENABLED + " && needs.watch.outputs.branches != ''"
        )
        self.assertIn('--ref main -f branches="$BRANCHES" -f dry_run=false', str(dispatch["steps"]))

    def test_privileged_bootstrap_matches_bun(self) -> None:
        def bootstrap(name: str, job: str) -> list[Value]:
            steps = mapping(mapping(workflow(name)["jobs"])[job])["steps"]
            assert isinstance(steps, list)
            return steps[1:3] if job == "sync" else steps[:2]

        self.assertEqual(bootstrap("sync-hotio.yml", "sync"), bootstrap("bun-maintenance.yml", "apply"))

    def test_keepalive_matches_template_with_default_branch_guard(self) -> None:
        reference = (ROOT / "shared_ci/templates/workflows/immortality.yml").read_text()
        variant = (ROOT / "hotio/base-image/immortality.yml").read_text()
        self.assertEqual(immortality(variant), immortality(reference.replace(MAIN, GUARD)))
