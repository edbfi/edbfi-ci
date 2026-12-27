# SPDX-License-Identifier: AGPL-3.0-or-later
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import override

from shared_ci.tests.template_support import ScriptTest, run, script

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


class BiomeDetectionTest(ScriptTest):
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
        self.executable(
            "bunx", '#!/bin/sh\nprintf "%s\\n" "$@" >> "$RUNNER_TEMP/bunx.log"\n'
        )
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
