# SPDX-License-Identifier: AGPL-3.0-or-later
import re
import unittest

from shared_ci.tests.template_support import (
    ROOT,
    TEMPLATES,
    WORKFLOWS,
    items,
    load,
    mapping,
    yaml_files,
)

HOOK_TEMPLATES = sorted(TEMPLATES.glob("pre-commit/*/.pre-commit-config.yaml"))


class TemplateCoverageTest(unittest.TestCase):
    def test_workflows_are_covered_by_all_three_checks(self) -> None:
        hooks = {
            str(hook.get("alias", hook["id"])): hook
            for repo in items(load(ROOT / ".pre-commit-config.yaml")["repos"])
            for hook in map(mapping, items(mapping(repo)["hooks"]))
        }
        for path in yaml_files(TEMPLATES):
            if "jobs" in load(path):
                self.assertEqual(path.parent, WORKFLOWS, path)

        # A new workflow must not need a filename added to any hook.
        workflows = yaml_files(WORKFLOWS) + [
            WORKFLOWS / "new.yml",
            WORKFLOWS / "dependabot.new.yaml",
        ]
        for name in ("actionlint-templates", "zizmor-templates", "privileged-jobs"):
            pattern = str(hooks[name]["files"])
            for path in workflows:
                with self.subTest(hook=name, template=path.name):
                    self.assertRegex(path.relative_to(ROOT).as_posix(), pattern)
            for path in yaml_files(TEMPLATES / "dependabot"):
                with self.subTest(hook=name, template=path.name):
                    matched = re.search(pattern, path.relative_to(ROOT).as_posix())
                    self.assertEqual(matched is not None, name == "zizmor-templates")

    def test_every_action_pin_is_a_sha_with_its_version(self) -> None:
        # Dependabot rewrites the `# vX.Y.Z` comment only on a pin that has one.
        uses = re.compile(r"^\s*(?:-\s+)?uses:\s*(\S+)(.*)$")
        pinned = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")
        version = re.compile(r"^\s+# v\d+\.\d+\.\d+$")
        paths = yaml_files(WORKFLOWS) + yaml_files(ROOT / ".github/workflows")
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
        self.assertEqual(
            actions[0]["directories"], ["/", "/shared_ci/templates/workflows"]
        )
        hooks = [u for u in updates if u["package-ecosystem"] == "pre-commit"]
        self.assertEqual(len(hooks), 1)
        self.assertEqual(
            hooks[0]["directories"], ["/", "/shared_ci/templates/pre-commit/*"]
        )
        # The updater reads one config per directory, by its standard name.
        self.assertEqual(list(TEMPLATES.glob("pre-commit.*")), [])
        self.assertEqual(
            sorted(path.name for path in (TEMPLATES / "pre-commit").iterdir()),
            sorted(path.parent.name for path in HOOK_TEMPLATES),
        )
        # Without this, prek's workspace mode runs each template as a project.
        self.assertIn(
            "/shared_ci/templates/pre-commit/",
            (ROOT / ".prekignore").read_text().split(),
        )

    def test_dependabot_and_hook_configs(self) -> None:
        for path in yaml_files(TEMPLATES / "dependabot"):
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
        allowed += [
            "DESIGN.md",
            "docs/SPEC.md",
            "docs/SPEC-auth.md",
            "docs/decisions.md",
            "docs/setup.md",
        ]
        allowed += ["docs/product/legacy-spec.md", "docs/research/plex.md"]
        allowed += ["tasks/plan.md", "tasks/todo.md", ".impeccable/surfaces/home.md"]
        allowed += ["critique/ignore.md", ".agents/skills/a/SKILL.md", ".claude/a.md"]
        allowed += [".codex/a.md", ".opencode/commands/a.md"]
        stray = ["NOTES.md", "docs/notes/x.md", "docs/SPEC-.md", "docs/research/a/b.md"]
        stray += [
            "tasks/done.md",
            "src/README.md",
            "docs/design/a.md",
            "docs/README.md",
        ]
        for path in allowed:
            self.assertRegex(path, str(docs["exclude"]))
        for path in stray:
            self.assertNotRegex(path, str(docs["exclude"]))
