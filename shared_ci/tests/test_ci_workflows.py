# SPDX-License-Identifier: AGPL-3.0-or-later
import json
import os
import re
import tempfile
import unittest
from pathlib import Path

from shared_ci.tests.template_support import (
    ROOT,
    WORKFLOWS,
    ScriptTest,
    items,
    load,
    mapping,
    run,
    script,
    steps,
    yaml_files,
)

CI_WORKFLOWS = (
    ROOT / ".github/workflows/ci.yml",
    *(path for path in yaml_files(WORKFLOWS) if path.name.startswith("ci-")),
)
# Jobs in addition to ci-ok. Deriving these from the workflows would miss a dropped job.
CI_JOBS = {
    "ci.yml": {"audit"},
    "ci-bun-pages.yml": {"checks", "smoke", "audit", "deploy"},
    "ci-bun-web.yml": {"checks", "smoke", "audit"},
    "ci-content-pages.yml": {"checks", "smoke", "deploy"},
    "ci-content.yml": set[str](),
    "ci-homebrew.yml": {"checks", "casks", "formulae"},
    "ci-python.yml": {"checks", "smoke", "audit"},
    "ci-rust.yml": {"checks", "tests", "smoke", "deny", "audit"},
    "ci-shell.yml": {"checks", "smoke"},
    "ci-special.yml": set[str](),
    "ci-zig.yml": {"checks", "smoke"},
}


class CIWorkflowTest(unittest.TestCase):
    def test_privileged_python_matches_the_project(self) -> None:
        workflow = (ROOT / ".github/workflows/bun-maintenance.yml").read_text()
        minor = (ROOT / ".python-version").read_text().strip()
        archive = re.search(r"archive=(\d{8})/cpython-(\d+\.\d+\.\d+)\+(\d{8})-", workflow)
        assert archive is not None
        release, version, build = archive.groups()
        self.assertEqual(version.rsplit(".", 1)[0], minor)
        self.assertEqual(release, build)
        self.assertIn(f'mkdir -p "$toolchain/{release}"', workflow)
        self.assertIn(f'--mirror "file://$toolchain" {version}\n', workflow)
        self.assertIn(f"--managed-python --python {version} ", workflow)

    def test_ci_job_bootstrap(self) -> None:
        installs: set[str] = set()
        for path in CI_WORKFLOWS:
            jobs = mapping(load(path)["jobs"])
            hooks = "checks" if "checks" in CI_JOBS[path.name] else "ci-ok"
            project = path.name in {"ci.yml", "ci-python.yml"}
            required = {hooks}
            if project:
                required.add("audit")
            if path.name in {"ci-python.yml", "ci-zig.yml"}:
                required.add("smoke")
            for name in required:
                with self.subTest(path=path.name, job=name):
                    job = mapping(jobs[name])
                    actions = list(map(mapping, items(job["steps"])))
                    uses = [str(step.get("uses", "")).split("@")[0] for step in actions]
                    runs = [str(step.get("run", "")) for step in actions]
                    self.assertEqual(uses.count("astral-sh/setup-uv"), 1)
                    setup = uses.index("astral-sh/setup-uv")
                    self.assertLess(uses.index("actions/checkout"), setup)
                    inputs = mapping(actions[setup]["with"])
                    for step in actions:
                        self.assertNotIn("if", step)

                    if name == hooks:
                        self.assertEqual(uses.count("j178/prek-action"), 1)
                        prek = uses.index("j178/prek-action")
                        if path.name == "ci.yml":
                            self.assertLess(uses.index("oven-sh/setup-bun"), prek)
                        options = mapping(actions[prek]["with"])
                        self.assertEqual(options["prek-version"], "latest-known")
                        self.assertEqual(
                            options["extra-args"],
                            "--all-files --hook-stage manual",
                        )
                    else:
                        prek = len(actions)
                    before_checks = runs[setup + 1 : prek]
                    if not project:
                        self.assertEqual(inputs["enable-cache"], "false")
                        self.assertIn("uv python install 3.15", before_checks)
                    elif name == "audit":
                        self.assertEqual(
                            mapping(mapping(job["defaults"])["run"])["working-directory"],
                            "${{ matrix.dir }}",
                        )
                        self.assertIn("uv export --locked --all-groups", runs[-1])
                        self.assertIn(
                            'uvx --managed-python --python "$(cat .python-version)" pip-audit '
                            + '--require-hashes --disable-pip -r "$requirements"',
                            runs[-1],
                        )
                    else:
                        self.assertIn("uv sync --locked", before_checks)
                        if path.name == "ci-python.yml" and name == hooks:
                            self.assertIn("uv python install 3.15", before_checks)
                    if project:
                        installs.add(before_checks[0])
                    if name == "smoke":
                        self.assertIn("uv build" if project else "zig build", before_checks)
                        command = (
                            "uv run --locked python scripts/smoke.py"
                            if project
                            else "uv run --managed-python --no-project --python 3.15 python scripts/smoke.py"
                        )
                        self.assertEqual(runs[-1], command)

        # Pass the same explicit pin to uv install and the audit. An implicit
        # install can silently select a default if the pin is blank or a comment.
        self.assertEqual(installs, {'uv python install -- "$(cat .python-version)"'})

    def test_all_uv_setups_require_verified_downloads(self) -> None:
        for path in yaml_files(WORKFLOWS) + yaml_files(ROOT / ".github/workflows"):
            for job in mapping(load(path).get("jobs", {})).values():
                for step in map(mapping, items(mapping(job).get("steps", []))):
                    if str(step.get("uses", "")).startswith("astral-sh/setup-uv@"):
                        with self.subTest(path=path):
                            inputs = mapping(step["with"])
                            self.assertEqual(inputs["version"], "latest-known")
                            self.assertEqual(inputs["require-checksums"], "true")
                            self.assertNotIn("python-version-file", inputs)
                            self.assertNotIn("python-version", inputs)

    def test_ci_contracts(self) -> None:
        self.assertEqual({path.name for path in CI_WORKFLOWS}, set(CI_JOBS))
        for path in CI_WORKFLOWS:
            with self.subTest(path=path.name):
                workflow = load(path)
                self.assertEqual(workflow["permissions"], {})
                events = mapping(workflow["on"])
                self.assertEqual(
                    set(events),
                    {"push", "pull_request", "schedule", "workflow_dispatch"},
                )
                self.assertEqual(events["pull_request"], "")
                self.assertEqual(events["push"], {"branches": ["main"]})
                self.assertEqual(
                    workflow["concurrency"],
                    {
                        "group": "${{ github.event_name == 'pull_request' && "
                        + "format('ci-pr-{0}-{1}', github.event.pull_request.number, "
                        + "github.event.pull_request.head.sha) || format('ci-{0}', github.sha) }}",
                        "cancel-in-progress": "${{ github.event_name == 'pull_request' }}",
                    },
                )
                jobs = mapping(workflow["jobs"])
                self.assertEqual(set(jobs), CI_JOBS[path.name] | {"ci-ok"})
                gate = mapping(jobs["ci-ok"])
                self.assertNotIn("name", gate)
                self.assertNotIn("strategy", gate)
                expected = set(jobs) - {"ci-ok", "audit", "deploy"}
                if expected:
                    self.assertEqual(gate["if"], "always()")
                    self.assertCountEqual(items(gate["needs"]), expected)
                    (check,) = items(gate["steps"])
                    self.assertNotIn("if", mapping(check))
                    self.assertEqual(
                        mapping(check)["env"],
                        {"NEEDS": "${{ toJSON(needs) }}", "ALLOWED_SKIPS": ""},
                    )
                else:
                    self.assertNotIn("if", gate)
                    self.assertNotIn("needs", gate)
                for name, value in jobs.items():
                    job = mapping(value)
                    self.assertIn("timeout-minutes", job)
                    self.assertNotIn("continue-on-error", job)
                    if name == "audit":
                        self.assertEqual(
                            job["if"], "github.event_name != 'pull_request'"
                        )
                        self.assertNotIn("needs", job)
                    elif name not in {"ci-ok", "deploy"}:
                        self.assertNotIn("if", job)
                    if name != "deploy":
                        gate_only = name == "ci-ok" and bool(expected)
                        self.assertEqual(
                            job["permissions"],
                            {} if gate_only else {"contents": "read"},
                        )
                    for step in items(job["steps"]):
                        action = mapping(step)
                        self.assertNotIn("continue-on-error", action)
                        self.assertNotRegex(
                            str(action.get("run", "")), r"(?m)^\s*python[\d.]*\s"
                        )
                        if "uses" in action:
                            self.assertRegex(str(action["uses"]), r"@[0-9a-f]{40}$")
                        if str(action.get("uses", "")).startswith("actions/checkout@"):
                            self.assertEqual(
                                mapping(action["with"])["persist-credentials"], "false"
                            )
                if "deploy" in jobs:
                    deploy = mapping(jobs["deploy"])
                    self.assertEqual(
                        deploy["permissions"],
                        {"contents": "read", "pages": "write", "id-token": "write"},
                    )
                    self.assertEqual(deploy["needs"], ["ci-ok"])
                    self.assertIn("needs.ci-ok.result == 'success'", str(deploy["if"]))
                    self.assertEqual(mapping(deploy["concurrency"])["queue"], "max")

    def test_bun_templates_block_node_before_install(self) -> None:
        for path in yaml_files(WORKFLOWS):
            with self.subTest(template=path.name):
                self.assertNotIn("setup-node", path.read_text())
        for name in ("ci-bun-web.yml", "ci-bun-pages.yml"):
            for job in ("checks", "smoke"):
                with self.subTest(template=name, job=job):
                    runs = [str(step.get("run", "")) for step in steps(name, job)]
                    guard = next(i for i, r in enumerate(runs) if "bun-only" in r)
                    self.assertLess(guard, runs.index("bun ci"))
                    with tempfile.TemporaryDirectory() as temp:
                        github_path = Path(temp) / "path"
                        env = {"RUNNER_TEMP": temp, "GITHUB_PATH": str(github_path)}
                        self.assertEqual(run(runs[guard], env).returncode, 0)
                        path = f"{github_path.read_text().strip()}:{os.environ['PATH']}"
                        for tool in ("node", "npm", "npx"):
                            called = run(f"{tool} --version", {"PATH": path})
                            self.assertEqual(called.returncode, 97)
                            self.assertIn(f"::error::{tool} called", called.stderr)

    def test_ci_gate_results(self) -> None:
        # Each template declares its own needs, but shares the same reducer.
        gates = {script(path.name, "ci-ok") for path in CI_WORKFLOWS if "checks" in CI_JOBS[path.name]}
        self.assertEqual(len(gates), 1)
        gate = gates.pop()
        for result, allowed, passes in (
            ("success", "", True),
            ("failure", "", False),
            ("failure", "smoke", False),
            ("cancelled", "", False),
            ("cancelled", "smoke", False),
            ("skipped", "", False),
            ("skipped", "checks", False),
            ("skipped", "smoke", True),
        ):
            with self.subTest(result=result, allowed=allowed):
                needs = {"checks": {"result": "success"}, "smoke": {"result": result}}
                actual = run(gate, {"NEEDS": json.dumps(needs), "ALLOWED_SKIPS": allowed})
                self.assertEqual(actual.returncode == 0, passes, actual.stderr)
        self.assertNotEqual(run(gate, {"NEEDS": "{}", "ALLOWED_SKIPS": ""}).returncode, 0)


class PagesTest(ScriptTest):
    def test_deploy_uses_the_smoke_attempt(self) -> None:
        for name in ("ci-bun-pages.yml", "ci-content-pages.yml"):
            with self.subTest(template=name):
                jobs = mapping(load(WORKFLOWS / name)["jobs"])
                smoke = mapping(jobs["smoke"])
                gate = mapping(jobs["ci-ok"])
                (upload,) = (
                    mapping(step["with"]) for step in steps(name, "smoke")
                    if str(step.get("uses", "")).startswith("actions/upload-pages-artifact@")
                )
                (deploy,) = (
                    mapping(step["with"]) for step in steps(name, "deploy")
                    if str(step.get("uses", "")).startswith("actions/deploy-pages@")
                )
                self.assertEqual(upload["name"], "github-pages-${{ github.run_attempt }}")
                self.assertEqual(mapping(smoke["outputs"])["pages_artifact"], upload["name"])
                self.assertEqual(
                    mapping(gate["outputs"])["pages_artifact"],
                    "${{ needs.smoke.outputs.pages_artifact }}",
                )
                self.assertEqual(
                    deploy["artifact_name"], "${{ needs.ci-ok.outputs.pages_artifact }}"
                )

    def test_pages_tip_check(self) -> None:
        self.env["GITHUB_SHA"] = "current"
        for tip, status, expected in (
            ("current", 0, "true"),
            ("newer", 0, "false"),
            ("", 1, ""),
        ):
            self.executable("gh", f'#!/bin/sh\nprintf "%s\\n" "{tip}"\nexit {status}\n')
            for name in ("ci-bun-pages.yml", "ci-content-pages.yml"):
                output = self.root / "output"
                output.unlink(missing_ok=True)
                result = self.execute(script(name, "deploy"))
                self.assertEqual(result.returncode, status)
                if status == 0:
                    self.assertEqual(output.read_text().strip(), "current=" + expected)
                else:
                    self.assertFalse(output.exists())
