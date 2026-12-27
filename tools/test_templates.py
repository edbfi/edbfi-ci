# SPDX-License-Identifier: AGPL-3.0-or-later
"""Exercise the shipped workflow scripts and their security boundaries locally."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import cast, override

import yaml

type Value = str | list[Value] | dict[str, Value]
ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "templates"
CI_WORKFLOWS = (ROOT / ".github/workflows/ci.yml", *sorted(TEMPLATES.glob("ci-*.yml")))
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
HOOK_TEMPLATES = sorted(TEMPLATES.glob("pre-commit/*/.pre-commit-config.yaml"))
GIT = shutil.which("git") or "git"
# Paths biome-migrate.yml's allowlist accepts, and paths it must not touch.
FORMATTED = (
    "biome.json",
    "biome.jsonc",
    "sub/biome.json",
    "src/a.ts",
    "src/b.js",
    "src/c.mjs",
    "src/d.cjs",
    "src/e.jsx",
    "src/f.mts",
    "src/g.cts",
    "src/h.tsx",
    "src/i.css",
    "src/j.svelte",
    "src/k.astro",
    "src/l.json",
    "src/m.jsonc",
    "src/o.html",
    "src/p.svg",
)
SKIPPED = (
    ".github/workflows/x.yml",
    ".github/workflows/x.json",
    ".github/scripts/x.ts",
    "package.json",
    "sub/package.json",
    ".agents/skills/x/y.ts",
    ".claude/x.js",
    ".opencode/x.json",
    ".codex/hooks.json",
    ".impeccable/config.json",
    "skills-lock.json",
    "sub/skills-lock.json",
    "README.md",
    "x.yml",
    "src/n.TS",
)


def setUpModule() -> None:
    # A pre-commit hook inherits GIT_DIR and GIT_INDEX_FILE; without this the fixture
    # repositories would write to the caller's repository.
    for key in [key for key in os.environ if key.startswith("GIT_")]:
        _ = os.environ.pop(key)


def mapping(value: Value) -> dict[str, Value]:
    assert isinstance(value, dict)
    return value


def items(value: Value) -> list[Value]:
    assert isinstance(value, list)
    return value


def load(path: Path) -> dict[str, Value]:
    return mapping(cast(Value, yaml.load(path.read_text(), Loader=yaml.BaseLoader)))


def steps(template: str, job: str) -> list[dict[str, Value]]:
    jobs = mapping(load(TEMPLATES / template)["jobs"])
    return [mapping(step) for step in items(mapping(jobs[job])["steps"])]


def script(template: str, job: str, index: int = 0) -> str:
    return str([step["run"] for step in steps(template, job) if "run" in step][index])


def run(
    code: str, env: dict[str, str], cwd: Path = ROOT
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", "-euo", "pipefail", "-c", code],
        cwd=cwd,
        env=os.environ | env,
        capture_output=True,
        text=True,
        check=False,
    )


class TemplateContractTest(unittest.TestCase):
    def test_python_selection(self) -> None:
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
                    self.assertEqual(inputs["version"], "latest-known")
                    self.assertEqual(inputs["require-checksums"], "true")
                    self.assertNotIn("python-version-file", inputs)
                    self.assertNotIn("python-version", inputs)
                    for step in actions:
                        self.assertNotIn("if", step)

                    if name == hooks:
                        self.assertEqual(uses.count("j178/prek-action"), 1)
                        prek = uses.index("j178/prek-action")
                        if path.name == "ci.yml":
                            self.assertLess(uses.index("oven-sh/setup-bun"), prek)
                        self.assertEqual(
                            mapping(actions[prek]["with"])["extra-args"],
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
                            'uvx --python "$(cat .python-version)" pip-audit '
                            + '--require-hashes --disable-pip -r "$requirements"',
                            runs[-1],
                        )
                    else:
                        self.assertIn("uv sync --locked", before_checks)
                        if path.name == "ci-python.yml" and name == hooks:
                            self.assertIn("uv python install 3.15", before_checks)
                    if project:
                        self.check_project_install(before_checks[0])
                    if name == "smoke":
                        self.assertIn("uv build" if project else "zig build", before_checks)
                        command = (
                            "uv run --locked python scripts/smoke.py"
                            if project
                            else "uv run --no-project --python 3.15 python scripts/smoke.py"
                        )
                        self.assertEqual(runs[-1], command)

    def check_project_install(self, command: str) -> None:
        # uv would silently select a default interpreter without a project pin.
        with tempfile.TemporaryDirectory() as tmp:
            cwd = Path(tmp)
            for content in (None, "", "\n", "3.14\n"):
                if content is not None:
                    _ = (cwd / ".python-version").write_text(content)
                result = run('uv() { echo "$@"; }\n' + command, {}, cwd)
                valid = content == "3.14\n"
                self.assertEqual(result.returncode == 0, valid, result.stderr)
                self.assertEqual(result.stdout, "python install\n" if valid else "")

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
                            job["permissions"], {} if gate_only else {"contents": "read"}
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

    def test_every_action_pin_is_a_sha_with_its_version(self) -> None:
        # Dependabot rewrites the `# vX.Y.Z` comment only on a pin that has one.
        uses = re.compile(r"^\s*(?:-\s+)?uses:\s*(\S+)(.*)$")
        pinned = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")
        version = re.compile(r"^\s+# v\d+\.\d+\.\d+$")
        paths = [*TEMPLATES.glob("*.yml"), *ROOT.glob(".github/workflows/*.yml")]
        checked = 0
        for path in paths:
            for number, line in enumerate(path.read_text().splitlines(), 1):
                match = uses.match(line)
                if match is None or match.group(1).startswith("./"):
                    continue
                checked += 1
                with self.subTest(path=path.name, line=number):
                    self.assertRegex(match.group(1), pinned)
                    self.assertRegex(match.group(2), version)
        self.assertGreater(checked, 0)

    def test_dependabot_updates_the_template_pins(self) -> None:
        updates = [
            mapping(item)
            for item in items(load(ROOT / ".github/dependabot.yml")["updates"])
        ]
        actions = [u for u in updates if u["package-ecosystem"] == "github-actions"]
        self.assertEqual(len(actions), 1)
        self.assertEqual(actions[0]["directories"], ["/", "/templates"])
        hooks = [u for u in updates if u["package-ecosystem"] == "pre-commit"]
        self.assertEqual(len(hooks), 1)
        self.assertEqual(hooks[0]["directories"], ["/", "/templates/pre-commit/*"])
        # The updater reads one config per directory, by its standard name.
        self.assertEqual(list(TEMPLATES.glob("pre-commit.*")), [])
        self.assertEqual(
            sorted(path.name for path in (TEMPLATES / "pre-commit").iterdir()),
            sorted(path.parent.name for path in HOOK_TEMPLATES),
        )
        # Without this, prek's workspace mode runs each template as a project.
        self.assertIn("/templates/pre-commit/", (ROOT / ".prekignore").read_text().split())

    def test_pr_policy_never_cancels(self) -> None:
        for path in (
            TEMPLATES / "pr-policy.yml",
            ROOT / ".github/workflows/pr-policy.yml",
        ):
            with self.subTest(path=path.name):
                workflow = load(path)
                self.assertNotIn("concurrency", workflow)
                for job in mapping(workflow["jobs"]).values():
                    self.assertNotIn("concurrency", mapping(job))

    def test_bun_templates_block_node_before_install(self) -> None:
        for path in TEMPLATES.glob("*.yml"):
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
        gates = [path for path in CI_WORKFLOWS if "checks" in CI_JOBS[path.name]]
        self.assertTrue(gates)
        for path in gates:
            gate = script(path.name, "ci-ok")
            required = CI_JOBS[path.name] - {"audit", "deploy"}
            for job in required:
                for result, allowed, passes in (
                    ("success", "", True),
                    ("failure", "", False),
                    ("failure", job, False),
                    ("cancelled", "", False),
                    ("cancelled", job, False),
                    ("skipped", "", False),
                    ("skipped", job, True),
                ):
                    with self.subTest(path=path.name, job=job, result=result, allowed=allowed):
                        needs = {
                            name: {"result": result if name == job else "success"}
                            for name in required
                        }
                        actual = run(
                            gate, {"NEEDS": json.dumps(needs), "ALLOWED_SKIPS": allowed}
                        )
                        self.assertEqual(actual.returncode == 0, passes, actual.stderr)
            self.assertNotEqual(
                run(gate, {"NEEDS": "{}", "ALLOWED_SKIPS": ""}).returncode, 0
            )

    def test_dependabot_and_hook_configs(self) -> None:
        for path in TEMPLATES.glob("dependabot.*.yml"):
            with self.subTest(path=path.name):
                updates = [mapping(item) for item in items(load(path)["updates"])]
                ecosystems = {str(item["package-ecosystem"]) for item in updates}
                self.assertIn("github-actions", ecosystems)
                self.assertIn("pre-commit", ecosystems)
                for update in updates:
                    self.assertNotIn("ignore", update)
                    self.assertEqual(update["cooldown"], {"exclude": ["*"]})
                    self.assertEqual(
                        update["commit-message"],
                        {"prefix": "chore", "include": "scope"},
                    )
                    if update["package-ecosystem"] == "bun":
                        self.assertEqual(
                            list(mapping(update["groups"])),
                            ["biome", "playwright", "vitest", "patch-minor"],
                        )
        self.assertEqual(len(HOOK_TEMPLATES), 8)
        # Dependabot moves a frozen SHA and its comment together.
        frozen = re.compile(r"^    rev: [0-9a-f]{40}  # frozen: v\d+\.\d+\.\d+$")
        for path in HOOK_TEMPLATES:
            config = load(path)
            self.assertEqual(config["default_stages"], ["pre-commit", "manual"])
            repos = [mapping(repo) for repo in items(config["repos"])]
            revs = [line for line in path.read_text().splitlines() if "rev:" in line]
            remote = [repo for repo in repos if str(repo["repo"]).startswith("https:")]
            self.assertEqual(len(revs), len(remote))
            for line in revs:
                with self.subTest(path=path.parent.name, line=line):
                    self.assertRegex(line, frozen)
            shared = [
                repo
                for repo in repos
                if repo["repo"] == "https://github.com/edbfi/edbfi-ci"
            ]
            self.assertEqual(len(shared), 1)

    def test_biome_hook_leaves_file_selection_to_biome_json(self) -> None:
        # One whole-repo run of the repo's lint script, the same command locally and in CI.
        path = TEMPLATES / "pre-commit/bun-web/.pre-commit-config.yaml"
        biome = [
            hook
            for repo in items(load(path)["repos"])
            for hook in map(mapping, items(mapping(repo)["hooks"]))
            if hook["id"] == "biome"
        ]
        self.assertEqual(
            biome,
            [
                {
                    "id": "biome",
                    "name": "Biome checks",
                    "entry": "bun run --bun lint",
                    "language": "system",
                    "pass_filenames": "false",
                    "always_run": "true",
                }
            ],
        )

    def test_vendored_skills_and_docs_set(self) -> None:
        # Skill-folder excludes and the docs-set hook, identical in both templates.
        hooks = {
            name: {
                str(hook["id"]): hook
                for repo in items(load(path)["repos"])
                for hook in map(mapping, items(mapping(repo)["hooks"]))
            }
            for path in HOOK_TEMPLATES
            if (name := path.parent.name) in {"content", "bun-web"}
        }
        fixers = ("trailing-whitespace", "end-of-file-fixer", "mixed-line-ending")
        content, bun = hooks["content"], hooks["bun-web"]
        vendored = str(content["trailing-whitespace"]["exclude"])
        for name in fixers:
            self.assertEqual(content[name]["exclude"], vendored)
            self.assertEqual(bun[name]["exclude"], vendored)
        self.assertNotIn("exclude", content["detect-private-key"])
        for path in (".agents/skills/a/x", ".claude/agents/a.md", ".opencode/a.md"):
            self.assertRegex(path, vendored)
        for path in (".agents/rules/a.md", "src/.claude/skills/a", ".codex/a.json"):
            self.assertNotRegex(path, vendored)
        large = str(content["check-added-large-files"]["exclude"])
        self.assertEqual(bun["check-added-large-files"]["exclude"], large)
        for tool in (".agents", ".claude", ".opencode"):
            self.assertRegex(f"{tool}/skills/impeccable/scripts/x.json", large)
            self.assertNotRegex(f"{tool}/skills/impeccable/x.json", large)
        docs = content["docs-set"]
        self.assertEqual(bun["docs-set"], docs)
        self.assertEqual((docs["language"], docs["files"]), ("fail", r"\.md$"))
        allowed = [f"{name}.md" for name in ("README", "AGENTS", "CLAUDE", "PRODUCT")]
        allowed += ["DESIGN.md", "docs/SPEC.md", "docs/SPEC-auth.md", "docs/decisions.md"]
        allowed += ["docs/product/legacy-spec.md", "docs/research/plex.md"]
        allowed += ["tasks/plan.md", "tasks/todo.md", ".impeccable/surfaces/home.md"]
        allowed += ["critique/ignore.md", ".agents/skills/a/SKILL.md", ".claude/a.md"]
        allowed += [".codex/a.md", ".opencode/commands/a.md"]
        stray = ["NOTES.md", "docs/notes/x.md", "docs/SPEC-.md", "docs/research/a/b.md"]
        stray += ["tasks/done.md", "src/README.md", "docs/design/a.md", "docs/README.md"]
        for path in allowed:
            self.assertRegex(path, str(docs["exclude"]))
        for path in stray:
            self.assertNotRegex(path, str(docs["exclude"]))


class ScriptTest(unittest.TestCase):
    root: Path = Path()

    @override
    def __init__(self, methodName: str = "runTest") -> None:
        super().__init__(methodName)
        self.env: dict[str, str] = {}

    @override
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "bin").mkdir()
        self.env = {
            "PATH": str(self.root / "bin") + os.pathsep + os.environ["PATH"],
            "RUNNER_TEMP": str(self.root),
            "GITHUB_OUTPUT": str(self.root / "output"),
            "GITHUB_REPOSITORY": "owner/repo",
            "PR_NUMBER": "2",
            "GH_TOKEN": "fixture",
        }

    def executable(self, name: str, source: str) -> None:
        path = self.root / "bin" / name
        _ = path.write_text(source)
        path.chmod(0o755)

    def execute(self, code: str) -> subprocess.CompletedProcess[str]:
        return run(code, self.env, self.root)


class PRPolicyTest(ScriptTest):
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


class AutoMergeTest(ScriptTest):
    def test_transient_merge_state_retry_is_bounded_and_head_safe(self) -> None:
        live = mapping(
            load(ROOT / ".github/workflows/dependabot-auto-merge.yml")["jobs"]
        )
        live_steps = items(mapping(live["enable"])["steps"])
        code = script("dependabot-auto-merge.yml", "enable")
        self.assertEqual(mapping(live_steps[0])["run"], code)
        # biome-migrate.yml's enable job runs the same script.
        self.assertEqual(script("biome-migrate.yml", "enable"), code)
        self.env.update(
            {"HEAD_SHA": "old", "PR_URL": "https://github.com/owner/repo/pull/2"}
        )
        self.executable(
            "sleep", '#!/bin/sh\nprintf "%s\\n" "$*" >> "$RUNNER_TEMP/sleeps"\n'
        )
        self.executable(
            "gh",
            """#!/bin/sh
case "$2" in
  merge)
    count=0
    if [ -f "$RUNNER_TEMP/count" ]; then count="$(cat "$RUNNER_TEMP/count")"; fi
    count=$((count + 1))
    echo "$count" > "$RUNNER_TEMP/count"
    printf '%s\\n' "$*" >> "$RUNNER_TEMP/calls"
    if [ "$count" -le "$MERGE_FAILURES" ]; then echo "$MERGE_ERROR" >&2; exit 1; fi
    exit 0 ;;
  view) echo "$CURRENT_SHA"; exit "$LOOKUP_EXIT" ;;
esac
""",
        )
        unstable = "GraphQL: Pull request Pull request is in unstable status (enablePullRequestAutoMerge)"
        for failures, error, current, lookup_exit, expected, attempts in (
            (0, unstable, "old", 1, 0, 1),
            (2, unstable, "old", 0, 0, 3),
            (5, unstable, "old", 0, 1, 5),
            (2, unstable, "new", 0, 0, 1),
            (2, unstable, "", 0, 1, 1),
            (2, unstable, "old", 1, 1, 1),
            (
                2,
                "GraphQL: Resource not accessible by personal access token",
                "old",
                0,
                1,
                1,
            ),
        ):
            with self.subTest(
                failures=failures, error=error, current=current, lookup=lookup_exit
            ):
                for filename in ("count", "calls", "sleeps"):
                    (self.root / filename).unlink(missing_ok=True)
                self.env.update(
                    {
                        "MERGE_FAILURES": str(failures),
                        "MERGE_ERROR": error,
                        "CURRENT_SHA": current,
                        "LOOKUP_EXIT": str(lookup_exit),
                    }
                )
                result = self.execute(code)
                self.assertEqual(result.returncode, expected, result.stderr)
                calls = (self.root / "calls").read_text().splitlines()
                self.assertEqual(len(calls), attempts)
                self.assertTrue(
                    all("--match-head-commit old" in call for call in calls)
                )
                sleeps = self.root / "sleeps"
                self.assertEqual(
                    sleeps.read_text().splitlines() if sleeps.exists() else [],
                    ["5"] * (attempts - 1),
                )

    def test_failed_enable_is_ignored_only_if_the_head_moved(self) -> None:
        self.env.update(
            {
                "HEAD_SHA": "old",
                "PR_URL": "https://github.com/owner/repo/pull/2",
            }
        )
        for merge_exit, lookup_exit, current, expected in (
            (0, 0, "old", 0),
            (1, 0, "new", 0),
            (1, 0, "old", 1),
            (1, 1, "", 1),
            (1, 0, "", 1),
        ):
            self.executable(
                "gh",
                f'#!/bin/sh\ncase "$2" in merge) exit {merge_exit} ;; view) echo "{current}"; exit {lookup_exit} ;; esac\n',
            )
            for template in ("dependabot-auto-merge.yml", "biome-migrate.yml"):
                result = self.execute(script(template, "enable"))
                self.assertEqual(result.returncode, expected, result.stderr)


class PagesAndBiomeDetectionTest(ScriptTest):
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

    def test_only_biome_manifest_changes_trigger_migration(self) -> None:
        self.executable("gh", '#!/bin/sh\ncat "$RUNNER_TEMP/changes.json"\n')
        for filename, patch, expected in (
            ("package.json", '+  "@biomejs/biome": "3.0.0"', True),
            ("frontend/package.json", '+"@biomejs/biome":"3.0.0"', True),
            ("package.json", '+  "other": "3.0.0"', False),
            ("bun.lock", '+  "@biomejs/biome": "3.0.0"', False),
            ("package.json", '   "@biomejs/biome": "3.0.0"', False),
        ):
            output = self.root / "output"
            output.unlink(missing_ok=True)
            _ = (self.root / "changes.json").write_text(
                json.dumps([[{"filename": filename, "patch": patch}]])
            )
            result = self.execute(script("biome-migrate.yml", "migrate"))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(output.exists(), expected)


class BiomePatchTest(ScriptTest):
    source: Path = Path()
    origin: Path = Path()
    head: str = ""

    def git(self, *args: str, cwd: Path | None = None) -> str:
        return subprocess.check_output(
            [GIT, *args], cwd=cwd or self.source, text=True, stderr=subprocess.PIPE
        ).strip()

    @override
    def setUp(self) -> None:
        super().setUp()
        self.source = self.root / "source"
        self.origin = self.root / "origin.git"
        self.source.mkdir()
        (self.root / "artifact").mkdir()
        _ = self.git("init", "-q")
        _ = self.git("config", "user.name", "Fixture")
        _ = self.git("config", "user.email", "fixture@example.invalid")
        # The caller's global or XDG ignore file (often listing .codex/) must not untrack fixtures.
        _ = self.git("config", "core.excludesFile", os.devnull)
        _ = (self.source / "biome.json").write_text('{"version": 1}\n')
        _ = (self.source / "other.txt").write_text("protected\n")
        _ = self.git("add", ".")
        _ = self.git(
            "-c",
            "core.hooksPath=/dev/null",
            "commit",
            "-qs",
            "-m",
            "test: initial fixture",
        )
        self.head = self.git("rev-parse", "HEAD")
        _ = self.git("init", "-q", "--bare", str(self.origin))
        _ = self.git("push", str(self.origin), "HEAD:refs/heads/dependabot/biome")
        self.env.update(
            {
                "HEAD_SHA": self.head,
                "HEAD_REF": "dependabot/biome",
                "CURRENT_SHA": self.head,
                "PUSH_TOKEN": "fixture",
                "GITHUB_RUN_ID": "123",
                "FIXTURE_ORIGIN": str(self.origin),
                "REAL_GIT": GIT,
                # Git redirects the workflow's remote to this fixture without a wrapper.
                "GIT_ALLOW_PROTOCOL": "file",
                "GIT_CONFIG_COUNT": "1",
                "GIT_CONFIG_KEY_0": f"url.{self.origin}.insteadOf",
                "GIT_CONFIG_VALUE_0": f"https://github.com/{self.env['GITHUB_REPOSITORY']}.git",
            }
        )
        self.executable(
            "gh",
            """#!/bin/sh
case "$1" in
  api) printf '%s\n' "$CURRENT_SHA" ;;
  run) for destination; do :; done; cp -R "$RUNNER_TEMP/artifact/." "$destination/" ;;
  *) exit 1 ;;
esac
""",
        )

    def patch(self) -> None:
        _ = self.git("add", "--all")
        patch = subprocess.check_output(
            [GIT, "diff", "--cached", "--binary"], cwd=self.source
        )
        _ = (self.root / "artifact/biome.patch").write_bytes(patch)

    def apply(self) -> subprocess.CompletedProcess[str]:
        return self.execute(script("biome-migrate.yml", "apply"))

    def published(self) -> str:
        return self.git(
            "--git-dir=" + str(self.origin), "rev-parse", "refs/heads/dependabot/biome"
        )

    def test_valid_patch_commits_one_parent_without_checkout_or_saved_credentials(
        self,
    ) -> None:
        log = self.root / "git-log"
        log.mkdir()
        self.executable(
            "git",
            r"""#!/bin/sh
set -e
printf '%s\0' "$@" > "$RUNNER_TEMP/git-log/$$"
exec "$REAL_GIT" "$@"
""",
        )
        _ = (self.source / "biome.json").write_text('{"version": 2}\n')
        self.patch()
        result = self.apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        published = self.published()
        self.assertNotEqual(published, self.head)
        self.assertEqual(
            self.git("--git-dir=" + str(self.origin), "rev-parse", published + "^"),
            self.head,
        )
        self.assertEqual(
            self.git(
                "--git-dir=" + str(self.origin), "show", published + ":biome.json"
            ),
            '{"version": 2}',
        )
        self.assertIn("sha=" + published, (self.root / "output").read_text())
        calls = list(log.iterdir())
        self.assertTrue(calls)
        for call in calls:
            args = call.read_text().removesuffix("\0").split("\0")
            self.assertEqual(args[:2], ["-c", "core.hooksPath=/dev/null"])
            self.assertNotIn("checkout", args)
            self.assertNotIn("config", args)

    def test_stale_head_skips_without_pushing(self) -> None:
        _ = (self.source / "biome.json").write_text('{"version": 2}\n')
        self.patch()
        self.env["CURRENT_SHA"] = "0" * 40
        result = self.apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.published(), self.head)
        self.assertFalse((self.root / "output").exists())

    def test_forbidden_paths_and_file_operations_are_rejected(self) -> None:
        for operation in ("other", "create", "delete", "rename", "mode", "symlink"):
            with self.subTest(operation=operation):
                _ = self.git("reset", "--hard", self.head)
                _ = self.git("clean", "-fd")
                config = self.source / "biome.json"
                if operation == "other":
                    _ = (self.source / "other.txt").write_text("changed\n")
                elif operation == "create":
                    _ = (self.source / "biome.jsonc").write_text("{}\n")
                elif operation == "delete":
                    config.unlink()
                elif operation == "rename":
                    _ = config.rename(self.source / "biome.jsonc")
                elif operation == "mode":
                    config.chmod(0o755)
                else:
                    config.unlink()
                    config.symlink_to("other.txt")
                self.patch()
                self.assertNotEqual(self.apply().returncode, 0)
                self.assertEqual(self.published(), self.head)

    def test_extra_or_symlink_artifact_is_rejected(self) -> None:
        _ = (self.source / "biome.json").write_text('{"version": 2}\n')
        self.patch()
        extra = self.root / "artifact/extra"
        _ = extra.write_text("unexpected")
        self.assertNotEqual(self.apply().returncode, 0)
        extra.unlink()
        patch = self.root / "artifact/biome.patch"
        _ = patch.rename(self.root / "outside.patch")
        patch.symlink_to(self.root / "outside.patch")
        self.assertNotEqual(self.apply().returncode, 0)
        self.assertEqual(self.published(), self.head)

    def test_concurrent_head_change_fails_the_lease(self) -> None:
        _ = self.git(
            "-c",
            "core.hooksPath=/dev/null",
            "commit",
            "--allow-empty",
            "-qs",
            "-m",
            "test: concurrent fixture",
        )
        newer = self.git("rev-parse", "HEAD")
        _ = self.git("push", str(self.origin), "HEAD:refs/heads/other")
        _ = (self.source / "biome.json").write_text('{"version": 2}\n')
        self.patch()
        self.env["RACE_SHA"] = newer
        self.executable(
            "git",
            """#!/bin/sh
set -e
for arg; do
    if [ "$arg" = push ]; then
        "$REAL_GIT" --git-dir="$FIXTURE_ORIGIN" update-ref "refs/heads/$HEAD_REF" "$RACE_SHA"
    fi
done
exec "$REAL_GIT" "$@"
""",
        )
        result = self.apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("stale info", result.stderr)
        self.assertEqual(self.published(), newer)

    def seed(self, *paths: str) -> None:
        for path in paths:
            target = self.source / path
            target.parent.mkdir(parents=True, exist_ok=True)
            _ = target.write_text("seed\n")
        _ = self.git("add", "--all")
        self.assertLessEqual(set(paths), set(self.git("ls-files").splitlines()))
        _ = self.git(
            "-c",
            "core.hooksPath=/dev/null",
            "commit",
            "-qs",
            "-m",
            "test: seed fixture",
        )
        self.head = self.git("rev-parse", "HEAD")
        _ = self.git("push", "-f", str(self.origin), "HEAD:refs/heads/dependabot/biome")
        self.env.update({"HEAD_SHA": self.head, "CURRENT_SHA": self.head})

    def reformat(self, *paths: str) -> subprocess.CompletedProcess[str]:
        _ = self.git("reset", "--hard", self.head)
        _ = self.git("clean", "-fd")
        _ = self.git("push", "-f", str(self.origin), "HEAD:refs/heads/dependabot/biome")
        for path in paths:
            with (self.source / path).open("a") as stream:
                _ = stream.write("formatted\n")
        self.patch()
        return self.apply()

    def selected(self) -> list[str]:
        """Run the migrate job's formatter step and return the paths it hands to Biome."""
        log = self.root / "bunx.log"
        log.unlink(missing_ok=True)
        self.executable("bunx", '#!/bin/sh\nprintf "%s\\n" "$@" >> "$RUNNER_TEMP/bunx.log"\n')
        result = run(script("biome-migrate.yml", "migrate", 2), self.env, self.source)
        self.assertEqual(result.returncode, 0, result.stderr)
        if not log.exists():
            return []
        args = log.read_text().splitlines()
        self.assertEqual(
            args[:7],
            [
                "--bun",
                "--no-install",
                "biome",
                "format",
                "--write",
                "--no-errors-on-unmatched",
                "--files-ignore-unknown=true",
            ],
        )
        self.assertTrue(all(arg.startswith("./") for arg in args[7:]))
        return sorted(arg.removeprefix("./") for arg in args[7:])

    def test_new_source_file_is_rejected(self) -> None:
        _ = (self.source / "src").mkdir()
        _ = (self.source / "src/new.ts").write_text("export {};\n")
        self.patch()
        self.assertNotEqual(self.apply().returncode, 0)
        self.assertEqual(self.published(), self.head)

    def test_mixed_patch_with_one_forbidden_path_is_rejected(self) -> None:
        self.seed("src/a.ts", "package.json")
        for path in ("src/a.ts", "package.json"):
            with (self.source / path).open("a") as stream:
                _ = stream.write("formatted\n")
        self.patch()
        self.assertNotEqual(self.apply().returncode, 0)
        self.assertEqual(self.published(), self.head)

    def test_migrate_formats_exactly_what_apply_accepts(self) -> None:
        # Non-regular files are never formatted, because apply accepts 100644 only.
        _ = (self.source / "run.ts").write_text("seed\n")
        (self.source / "run.ts").chmod(0o755)
        (self.source / "link.ts").symlink_to("src/a.ts")
        self.seed(*FORMATTED, *SKIPPED)
        self.assertEqual(self.selected(), sorted(FORMATTED))
        # One patch over every selected path: any path apply rejects fails the whole patch.
        result = self.reformat(*FORMATTED)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotEqual(self.published(), self.head)
        for path in (*SKIPPED, "run.ts"):
            with self.subTest(path=path):
                self.assertNotEqual(self.reformat(path).returncode, 0)
                self.assertEqual(self.published(), self.head)

    def test_migrate_and_apply_share_one_allowlist(self) -> None:
        pattern = re.compile(r"^ +((?:package\.json|\*\.js)\|[^)\n]*)\)", re.MULTILINE)
        migrate = pattern.findall(script("biome-migrate.yml", "migrate", 2))
        apply = pattern.findall(script("biome-migrate.yml", "apply"))
        self.assertEqual(len(migrate), 2)
        self.assertEqual(migrate, apply)

    def test_nothing_is_formatted_without_source_files(self) -> None:
        self.assertEqual(self.selected(), ["biome.json"])
        _ = self.git("rm", "-q", "biome.json")
        self.assertEqual(self.selected(), [])


VT = TEMPLATES / "release-virustotal.sh"
VT_START = "<!-- virustotal-results:start -->"
VT_END = "<!-- virustotal-results:end -->"
VT_KEY = "fixture-vt-key"
# Replays queued responses, logs each argv and records a VT_API_KEY that reached its environment.
VT_CURL = r"""#!/usr/bin/env bash
set -euo pipefail
if [[ -n "${VT_API_KEY+x}" ]]; then : > "$RUNNER_TEMP/leaked"; fi
printf '%s\n' "$*" >> "$RUNNER_TEMP/curl.log"
n=$(($(wc -l < "$RUNNER_TEMP/curl.log")))
out=
while (($#)); do case "$1" in -o) out="$2"; shift 2 ;; *) shift ;; esac; done
[[ -f "$RUNNER_TEMP/queue/$n.status" ]] || exit 7
cp "$RUNNER_TEMP/queue/$n.json" "$out"
cat "$RUNNER_TEMP/queue/$n.status"
"""


class VirusTotalTest(ScriptTest):
    queued: int = 0

    @override
    def setUp(self) -> None:
        super().setUp()
        self.executable("curl", VT_CURL)
        (self.root / "queue").mkdir()
        self.queued = 0
        # Every setting is pinned, so the caller's environment can't leak in.
        self.env.update(
            {
                "VT_API_KEY": VT_KEY,
                "VT_API_URL": "https://vt.invalid/api/v3",
                "VT_GUI_URL": "https://vt.invalid/gui",
                "VT_SPACING_SECONDS": "0",
                "VT_BACKOFF_SECONDS": "0",
                "VT_RETRIES": "3",
                "VT_POLLS": "3",
                "VT_POLL_SECONDS": "0",
            }
        )

    def answer(self, status: int, body: object) -> None:
        self.queued += 1
        _ = (self.root / "queue" / f"{self.queued}.status").write_text(str(status))
        _ = (self.root / "queue" / f"{self.queued}.json").write_text(json.dumps(body))

    def requests(self) -> list[str]:
        log = self.root / "curl.log"
        return log.read_text().splitlines() if log.exists() else []

    def scan(self, size: int = 5) -> tuple[subprocess.CompletedProcess[str], Path]:
        asset = self.root / "asset.zip"
        if size > 1024:
            asset.touch()
            os.truncate(asset, size)
        else:
            _ = asset.write_bytes(b"x" * size)
        block = self.root / "block.md"
        result = self.execute(f'bash "{VT}" scan "{asset}" "{block}"')
        self.assertFalse((self.root / "leaked").exists(), "curl saw VT_API_KEY")
        self.assertTrue(all(VT_KEY not in line for line in self.requests()))
        return result, block

    def completed(self, sha: str) -> dict[str, object]:
        stats = {"malicious": 0, "suspicious": 1, "undetected": 60}
        return {
            "data": {"attributes": {"status": "completed", "stats": stats}},
            "meta": {"file_info": {"sha256": sha}},
        }

    def test_mode_is_executable(self) -> None:
        self.assertTrue(os.access(VT, os.X_OK))

    def test_scan_writes_stats_and_links(self) -> None:
        sha = hashlib.sha256(b"x" * 5).hexdigest()
        self.answer(200, {"data": {"type": "analysis", "id": "a/b="}})
        self.answer(200, {"data": {"attributes": {"status": "queued"}}})
        self.answer(200, self.completed(sha))
        result, block = self.scan()
        self.assertEqual(result.returncode, 0, result.stderr)
        text = block.read_text()
        self.assertTrue(text.startswith(VT_START) and text.rstrip().endswith(VT_END))
        self.assertIn(f"`{sha}`", text)
        self.assertIn("0 malicious, 1 suspicious, 60 undetected", text)
        self.assertIn("https://vt.invalid/gui/file-analysis/a%2Fb%3D/detection", text)
        self.assertIn(f"https://vt.invalid/gui/file/{sha}/detection", text)
        requests = self.requests()
        self.assertEqual(len(requests), 3)
        self.assertTrue(requests[0].endswith(" https://vt.invalid/api/v3/files"))
        self.assertTrue(requests[2].endswith(" https://vt.invalid/api/v3/analyses/a%2Fb%3D"))

    def test_analysis_of_another_file_fails(self) -> None:
        self.answer(200, {"data": {"type": "analysis", "id": "a"}})
        self.answer(200, self.completed("0" * 64))
        result, _ = self.scan()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("analysed a different file", result.stderr)

    def test_rate_limit_is_retried(self) -> None:
        self.answer(429, {"error": {"code": "QuotaExceededError"}})
        self.answer(200, {"data": {"type": "analysis", "id": "a"}})
        self.answer(200, self.completed(hashlib.sha256(b"x" * 5).hexdigest()))
        result, _ = self.scan()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("HTTP 429 QuotaExceededError", result.stderr)
        self.assertEqual(len(self.requests()), 3)

    def test_large_upload_url_must_stay_on_virustotal(self) -> None:
        self.answer(200, {"data": "https://evil.invalid/api/v3/upload"})
        result, _ = self.scan(32 * 1024 * 1024 + 1)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("upload URL outside VirusTotal", result.stderr)
        requests = self.requests()
        self.assertEqual(len(requests), 1)
        self.assertTrue(requests[0].endswith(" https://vt.invalid/api/v3/files/upload_url"))

    def notes(self, body: str) -> subprocess.CompletedProcess[str]:
        _ = (self.root / "release.json").write_text(json.dumps({"body": body}))
        _ = (self.root / "block.md").write_text(f"{VT_START}\nnew\n{VT_END}\n")
        return self.execute(f'bash "{VT}" notes release.json block.md out.md')

    def test_notes_place_the_block(self) -> None:
        block = f"{VT_START}\nnew\n{VT_END}"
        cases = {
            "": f"{block}\n",
            " \n": f"{block}\n",
            "Notes\n": f"Notes\n\n{block}\n",
            f"Intro\n{VT_START}\nold\n{VT_END}\nOutro": f"Intro\n{block}\nOutro",
        }
        for body, expected in cases.items():
            with self.subTest(body=body):
                result = self.notes(body)
                self.assertEqual(result.returncode, 0, result.stderr)
                out = (self.root / "out.md").read_text()
                self.assertEqual(out, expected)
                # A second run over its own output changes nothing.
                self.assertEqual(self.notes(out).returncode, 0)
                self.assertEqual((self.root / "out.md").read_text(), out)

    def test_notes_refuse_unmatched_markers(self) -> None:
        pair = f"{VT_START}\nold\n{VT_END}"
        for body in (f"a\n{VT_START}\nb", f"a\n{VT_END}\nb", f"{VT_END}\n{VT_START}", f"{pair}\n{pair}", f"{VT_END}\n{pair}"):
            with self.subTest(body=body):
                result = self.notes(body)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("unmatched VirusTotal markers", result.stderr)


if __name__ == "__main__":
    _ = unittest.main()
