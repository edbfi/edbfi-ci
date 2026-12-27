# SPDX-License-Identifier: AGPL-3.0-or-later
import base64
import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from collections.abc import Mapping
from pathlib import Path
from typing import cast
from unittest import mock

import yaml

from hotio import mirror
from hotio.mirror import base_image, sync
from hotio.mirror import git as mirror_git
from hotio.mirror.__main__ import main
from hotio.mirror.git import BOT_EMAIL, BOT_NAME
from hotio.mirror.summary import SUMMARY_BUDGET, Result, code_block, write_summary
from hotio.tests.fixtures import (
    BOT,
    INIT,
    TBODY,
    MirrorFixture,
    commit,
    exists,
    git,
    head,
    seed_github,
    show,
)


def setUpModule() -> None:
    # Git hooks can point subprocesses at the caller's repository and index.
    inherited = {key: value for key, value in os.environ.items() if key.startswith("GIT_")}
    unittest.addModuleCleanup(os.environ.update, inherited)
    for name in inherited:
        del os.environ[name]
    MirrorFixture.seed = Path(unittest.enterModuleContext(tempfile.TemporaryDirectory()))
    seed_github(MirrorFixture.seed)


class PinTests(MirrorFixture):
    def steps(self, job: str) -> list[dict[str, str]]:
        _, failed = self.sync("base-image:workflows")
        self.assertFalse(failed)
        data = show(self.dest, "workflows", f".github/workflows/{job}-on-call.yml")
        return cast(
            list[dict[str, str]],
            yaml.load(data, Loader=yaml.BaseLoader)["jobs"][job]["steps"],
        )

    def run_step(self, script: str, meta: Mapping[str, str | None], *, success: bool) -> bytes:
        path = self.root / "meta.json"
        original = json.dumps(meta)
        _ = path.write_text(original)
        result = subprocess.run(
            ["bash", "-eo", "pipefail", "-c", script],
            cwd=self.root,
            env={
                "PATH": os.environ["PATH"],
                "GITHUB_OUTPUT": str(self.root / "output"),
                "REPOSITORY": "edbfi/obzorarr-docker",
            },
            capture_output=True,
        )
        self.assertEqual(result.returncode == 0, success, result.stderr)
        if not success:
            self.assertEqual(path.read_text(), original)
        return result.stderr

    def test_docs_and_tag_writer_use_the_same_page(self) -> None:
        _ = self.run_step(self.steps("build")[0]["run"], {"version": "1.0"}, success=True)
        self.assertIn(
            "meta-docs-url=https://web.edb.fi/containers/obzorarr",
            (self.root / "output").read_text().splitlines(),
        )
        workflow = show(self.dest, "workflows", ".github/workflows/build-on-call.yml")
        command = cast(
            str, yaml.load(workflow, Loader=yaml.BaseLoader)["jobs"]["tags"]["steps"][0]["with"]["command"]
        )
        paths = self.run_step(command + 'echo "$WEB_FILE $JSON_FILE" >&2', {}, success=True)
        self.assertEqual(paths.strip(), b"docs/containers/obzorarr.md docs/containers/obzorarr-tags.json")

    def test_build_requires_a_version_only_when_declared(self) -> None:
        script = self.steps("build")[0]["run"]
        for value in (None, "", " \t", "null", "release-null", "--4.20.1"):
            with self.subTest(value=value):
                _ = self.run_step(script, {"version": value}, success=False)
        _ = self.run_step(script, {"version__command": "echo 1"}, success=False)
        _ = self.run_step(script, {"version_s6": "3.2.3.2"}, success=True)

    def test_failed_lookup_preserves_metadata(self) -> None:
        update = self.steps("update")[0]
        for key, command in (
            ("version", "false | echo 1"),
            ("version", "true"),
            ("version", "echo '  '"),
            ("version", "echo null--4.20.1"),
            ("version_lib1", "echo null"),
            ("version_lib2", "echo release-5.3.2_vnull/0"),
            ("version_lib2", "echo release-5.3.2_v/0"),
            ("version_lib2", "echo release-5.3.2_v1.2.20/"),
            ("version_lib2", "echo release-_v1.2.20/0"),
            ("upstream_tag_sha", "echo alpinevpn-"),
            ("upstream_tag_sha", "echo alpinevpn-null"),
        ):
            with self.subTest(key=key, command=command):
                error = self.run_step(
                    update["run"],
                    {
                        "first__command": "cat >/dev/null && echo changed",
                        key: "old",
                        key + "__command": command,
                    },
                    success=False,
                )
                self.assertIn(b"::warning file=meta.json::", error)

    def test_update_accepts_versionless_bases_and_first_stable_release(self) -> None:
        script = self.steps("update")[0]["run"]
        _ = self.run_step(script, {"version_s6__command": "echo 3.2.3.2"}, success=True)
        meta = {
            "upstream_tag_sha__command": "echo alpinevpn-1234567",
            "version": "null",
            "version__command": "false",
        }
        _ = self.run_step(script, meta, success=False)
        meta["version__command"] = "echo 1.0.0"
        _ = self.run_step(script, meta, success=True)
        self.assertEqual(
            json.loads((self.root / "meta.json").read_text()),
            {**meta, "version": "1.0.0", "upstream_tag_sha": "alpinevpn-1234567"},
        )


class BaseImageTests(MirrorFixture):
    def test_update_branch_selection(self) -> None:
        _, failed = self.sync("base-image:workflows")
        self.assertFalse(failed)
        data = show(self.dest, "workflows", base_image.UPDATE)
        step = cast(
            dict[str, str | dict[str, str]],
            yaml.load(data, Loader=yaml.BaseLoader)["jobs"]["get-branches"]["steps"][0],
        )
        env, script = step["env"], step["run"]
        assert isinstance(env, dict) and isinstance(script, str)
        self.assertEqual(env["HOTIO_RELEASE_ONLY"], "${{ vars.HOTIO_RELEASE_ONLY }}")
        channels = ["nightly", "release", "pr", "release-old"]
        branches = [*channels, "workflows"]
        output = self.root / "output"
        for mode, names, expected, error in (
            (None, branches, channels, ""),
            ("", branches, channels, ""),
            ("false", branches, channels, ""),
            ("true", branches, ["release"], ""),
            ("TRUE", branches, [], "HOTIO_RELEASE_ONLY"),
            ("true", ["nightly", "release-old"], [], "No branches selected"),
            ("", ["workflows"], [], "No branches selected"),
        ):
            with self.subTest(mode=mode, names=names):
                output.unlink(missing_ok=True)
                variables = {"PATH": os.environ["PATH"], "GITHUB_OUTPUT": str(output)}
                if mode is not None:
                    variables["HOTIO_RELEASE_ONLY"] = mode
                result = subprocess.run(
                    ["bash", "-e", "-c", "curl() { cat; }\n" + script],
                    env=variables,
                    input=json.dumps([{"name": name} for name in names]),
                    text=True,
                    capture_output=True,
                )
                if error:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(error, result.stderr)
                    self.assertFalse(output.exists())
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    matrix = json.dumps(expected, separators=(",", ":"))
                    self.assertEqual(output.read_text(), f"branches={matrix}\n")

    def test_each_branch_is_hotio_head_plus_one_bot_commit(self) -> None:
        with mock.patch.dict(os.environ, GITHUB_SHA="a" * 40):
            results, failed = self.sync(
                "base-image:workflows base-image:alpinevpn base-image:noblevpn"
            )
        self.assertFalse(failed)
        self.assertEqual([r["status"] for r in results], ["pushed"] * 3)
        for branch in ("workflows", "alpinevpn", "noblevpn"):
            top = head(self.dest, branch)
            self.assertEqual(git(self.dest, "rev-parse", f"{top}^"), head(self.hotio, branch))
            self.assertEqual(
                git(self.dest, "rev-list", "--count", f"{head(self.hotio, branch)}..{top}"), "1"
            )
            self.assertEqual(
                git(self.dest, "show", "-s", "--format=%an <%ae>|%cn <%ce>", top),
                f"{BOT_NAME} <{BOT_EMAIL}>|{BOT_NAME} <{BOT_EMAIL}>",
            )
            self.assertIn(
                "Generator: edbfi/edbfi-ci@" + "a" * 40,
                git(self.dest, "show", "-s", "--format=%B", top),
            )
            self.assertIn(
                f"Upstream: hotio/base@{head(self.hotio, branch)}",
                git(self.dest, "show", "-s", "--format=%B", top),
            )
            self.assertIn(
                b"uses: edbfi/base-image/.github/workflows/build-on-call.yml@workflows",
                show(self.dest, top, ".github/workflows/call-build.yml"),
            )
            self.assertIn(
                b"uses: edbfi/base-image/.github/workflows/update-on-call.yml@workflows",
                show(self.dest, top, ".github/workflows/call-update.yml"),
            )
            self.assertEqual(
                show(self.dest, top, "README.md"),
                (mirror.ROOT / "base-image/README.md").read_bytes(),
            )
            self.assertIn(b'src="assets/base-image.svg"', show(self.dest, top, "README.md"))
            self.assertEqual(
                show(self.dest, top, "assets/base-image.svg"),
                (mirror.ROOT / "assets/base-image.svg").read_bytes(),
            )
            if branch != "workflows":
                changed = git(
                    self.dest, "diff", "--name-only", head(self.hotio, branch), top
                ).splitlines()
                self.assertEqual(
                    sorted(changed),
                    [
                        ".github/workflows/call-build.yml",
                        ".github/workflows/call-update.yml",
                        "README.md",
                        "assets/base-image.svg",
                        "root/etc/s6-overlay/s6-rc.d/init-setup/run",
                    ],
                )

    def test_workflows_adaptations_keep_notify_and_maintenance(self) -> None:
        _ = self.sync("base-image:workflows")
        top = head(self.dest, "workflows")
        build = show(self.dest, top, ".github/workflows/build-on-call.yml")
        self.assertIn(b"  notify:", build)
        self.assertNotIn(b"permissions", build)
        maintenance = show(self.dest, top, ".github/workflows/maintenance.yml")
        self.assertEqual(
            maintenance.count(b"raw.githubusercontent.com/edbfi/base-image/refs/heads/"), 2
        )
        self.assertNotIn(b"edbfi/base/", maintenance)
        self.assertFalse(exists(self.dest, top, "renovate.json"))
        self.assertEqual(
            show(self.dest, top, ".github/workflows/pullfrog.yml"), mirror.PULLFROG.read_bytes()
        )
        # The default branch carries the base-image immortality job, byte for byte,
        # guarded by the default branch (`workflows`), never by main.
        immortality = show(self.dest, top, ".github/workflows/immortality.yml")
        self.assertEqual(immortality, (mirror.ROOT / "base-image/immortality.yml").read_bytes())
        self.assertIn(
            b"if: github.ref == format('refs/heads/{0}', github.event.repository.default_branch)\n",
            immortality,
        )
        self.assertNotIn(b"refs/heads/main", immortality)
        changed = git(
            self.dest, "diff", "--name-status", head(self.hotio, "workflows"), top
        ).splitlines()
        self.assertEqual(
            sorted(changed),
            sorted(
                [
                    "M\t.github/workflows/build-on-call.yml",
                    "M\t.github/workflows/call-build.yml",
                    "M\t.github/workflows/call-update.yml",
                    "M\t.github/workflows/maintenance.yml",
                    "M\t.github/workflows/update-on-call.yml",
                    "A\t.github/workflows/immortality.yml",
                    "A\t.github/workflows/pullfrog.yml",
                    "A\tREADME.md",
                    "A\tassets/base-image.svg",
                    "D\trenovate.json",
                ]
            ),
        )

    def test_image_banner_matches_edbfi(self) -> None:
        _ = self.sync("base-image:alpinevpn")
        top = head(self.dest, "alpinevpn")
        init = show(self.dest, top, "root/etc/s6-overlay/s6-rc.d/init-setup/run")
        self.assertIn(
            b'$(figlet "edbfi")\n'
            + b"Upstream:      https://hotio.dev/donate\n"
            + b"Documentation: https://web.edb.fi${app_uri%-docker}\n"
            + b"Support:       https://github.com/edbfi/$(jq -r '.app' <<< \"${IMAGE_STATS}\")/issues\n"
            + b"Image:         ${image}\n",
            init,
        )
        self.assertIn(b'usermod -o -u "${PUID}" hotio', init)
        self.assertEqual(
            git(self.dest, "ls-tree", top, "root/etc/s6-overlay/s6-rc.d/init-setup/run").split()[0],
            "100755",
        )
        self.assertFalse(exists(self.dest, top, ".github/workflows/pullfrog.yml"))
        self.assertFalse(exists(self.dest, top, ".github/workflows/immortality.yml"))

    def test_non_regular_upstream_entries_stop_before_checkout(self) -> None:
        for mode in ("120000", "160000"):
            with self.subTest(mode=mode), mock.patch.object(
                sync, "git", return_value=subprocess.CompletedProcess([], 0, f"{mode} entry".encode())
            ), mock.patch.object(sync, "out") as checkout:
                with self.assertRaisesRegex(mirror.SyncError, "regular files"):
                    _ = sync.build_candidate(self.hotio, "base-image", "workflows", "HEAD", None)
                checkout.assert_not_called()

    def test_second_run_is_a_no_op(self) -> None:
        _ = self.sync()
        before = {
            branch: head(self.dest, branch) for branch in ("workflows", "alpinevpn", "noblevpn")
        }
        results, failed = self.sync()
        self.assertFalse(failed)
        self.assertEqual({r["status"] for r in results}, {"unchanged"})
        self.assertEqual(before, {branch: head(self.dest, branch) for branch in before})

    def test_dry_run_never_pushes_and_writes_evidence(self) -> None:
        before = head(self.dest, "alpinevpn")
        evidence = self.root / "evidence"
        results, failed = self.sync("base-image:alpinevpn", push=False, evidence=evidence)
        self.assertFalse(failed)
        self.assertEqual(results[0]["status"], "would push")
        self.assertEqual(head(self.dest, "alpinevpn"), before)
        self.assertIn(b'+$(figlet "edbfi")', (evidence / "base-image-alpinevpn.diff").read_bytes())
        self.assertTrue((evidence / "base-image-alpinevpn.log").is_file())

    def test_changed_hotio_layout_stops_without_pushing(self) -> None:
        _ = commit(
            self.hotio,
            "alpinevpn",
            {
                "root/etc/s6-overlay/s6-rc.d/init-setup/run": INIT.replace(
                    b"Support:       https://hotio.dev/discord\n", b""
                )
            },
        )
        before = head(self.dest, "alpinevpn")
        results, failed = self.sync("base-image:alpinevpn base-image:noblevpn")
        self.assertTrue(failed)
        assert results[0]["status"] == "failed"
        self.assertIn("Hotio layout changed", results[0]["error"])
        self.assertEqual((results[1]["branch"], results[1]["status"]), ("noblevpn", "pushed"))
        self.assertEqual(head(self.dest, "alpinevpn"), before)

    def test_new_hotio_reference_is_refused(self) -> None:
        _ = commit(
            self.hotio, "noblevpn", {"build.sh": b"docker pull ghcr.io/hotio/base:noblevpn\n"}
        )
        results, failed = self.sync("base-image:noblevpn")
        self.assertTrue(failed)
        assert results[0]["status"] == "failed"
        self.assertIn("still points at Hotio", results[0]["error"])

    def test_failed_workflows_branch_stops_image_branches_not_website(self) -> None:
        _ = commit(self.hotio, "workflows", {".github/workflows/call-build.yml": b"jobs: {}\n"})
        results, failed = self.sync()
        self.assertTrue(failed)
        self.assertEqual(
            [(r["branch"], r["status"]) for r in results],
            [("workflows", "failed"), ("master", "pushed")],
        )

    def test_bot_commit_landing_mid_sync_is_refetched(self) -> None:
        original = mirror_git.push
        calls: list[str | None] = []

        def racing_push(
            repo: Path, branch: str, candidate: str, dest_sha: str | None, token: str | None
        ) -> bool:
            calls.append(dest_sha)
            if len(calls) == 1:
                _ = commit(
                    self.dest, branch, {"packages.txt": b"a=3\n"}, "Modified: packages.txt", BOT
                )
            return original(repo, branch, candidate, dest_sha, token)

        with mock.patch.object(sync, "push", racing_push):
            results, failed = self.sync("base-image:alpinevpn")
        self.assertFalse(failed)
        self.assertEqual(len(calls), 2)
        self.assertNotEqual(calls[0], calls[1])
        self.assertEqual(results[0]["status"], "pushed")
        self.assertEqual(git(self.dest, "rev-parse", "alpinevpn^"), head(self.hotio, "alpinevpn"))

    def test_bot_commit_right_after_the_push_is_not_a_failure(self) -> None:
        original = mirror_git.push

        def push_then_bot(
            repo: Path, branch: str, candidate: str, dest_sha: str | None, token: str | None
        ) -> bool:
            pushed = original(repo, branch, candidate, dest_sha, token)
            _ = commit(
                self.dest,
                branch,
                {"packages.txt": b"a=4\n"},
                "Modified: packages.txt [skip ci]",
                BOT,
            )
            return pushed

        with mock.patch.object(sync, "push", push_then_bot):
            results, failed = self.sync("base-image:alpinevpn base-image:noblevpn")
        self.assertFalse(failed)
        self.assertEqual([r["status"] for r in results], ["pushed", "pushed"])
        for branch in ("alpinevpn", "noblevpn"):
            self.assertEqual(git(self.dest, "rev-parse", f"{branch}^^"), head(self.hotio, branch))

    def test_destination_that_keeps_moving_gives_up(self) -> None:
        original = mirror_git.push

        def always_racing(
            repo: Path, branch: str, candidate: str, dest_sha: str | None, token: str | None
        ) -> bool:
            _ = commit(
                self.dest, branch, {"packages.txt": os.urandom(8).hex().encode()}, "Modified", BOT
            )
            return original(repo, branch, candidate, dest_sha, token)

        with mock.patch.object(sync, "push", always_racing):
            results, failed = self.sync("base-image:alpinevpn")
        self.assertTrue(failed)
        assert results[0]["status"] == "failed"
        self.assertIn("kept moving", results[0]["error"])

    def test_rejected_push_is_not_retried(self) -> None:
        hook = self.dest / "hooks/pre-receive"
        _ = hook.write_text("#!/bin/sh\necho rejected by test >&2\nexit 1\n")
        hook.chmod(0o755)
        before = head(self.dest, "alpinevpn")
        results, failed = self.sync("base-image:alpinevpn")
        self.assertTrue(failed)
        assert results[0]["status"] == "failed"
        self.assertIn("was rejected", results[0]["error"])
        self.assertEqual(head(self.dest, "alpinevpn"), before)


class WebsiteTests(MirrorFixture):
    def test_site_is_hotio_plus_overlay_with_destination_tag_data(self) -> None:
        _, failed = self.sync("website:master")
        self.assertFalse(failed)
        top = head(self.dweb, "master")
        self.assertEqual(git(self.dweb, "rev-parse", f"{top}^"), head(self.hweb, "master"))
        self.assertEqual(
            show(self.dweb, top, "docs/containers/caddy-tags.json"),
            b'{"release": {"commit_sha": "abc"}}\n',
        )
        self.assertEqual(
            show(self.dweb, top, "docs/containers/qflood-tags.json"),
            b'{"release": {"commit_sha": "def"}}\n',
        )
        self.assertEqual(show(self.dweb, top, "docs/containers/zondarr-tags.json"), b"{}\n")
        caddy = show(self.dweb, top, "docs/containers/caddy.md")
        self.assertIn(TBODY % b"edbfi release", caddy)
        overlay = (mirror.OVERLAY / "docs/containers/caddy.md").read_bytes()
        self.assertEqual(
            caddy[: overlay.index(b'<tbody id="tags-table-body">')],
            overlay[: overlay.index(b'<tbody id="tags-table-body">')],
        )
        self.assertEqual(
            show(self.dweb, top, "docs/containers/zondarr.md"),
            (mirror.OVERLAY / "docs/containers/zondarr.md").read_bytes(),
        )
        for gone in (
            "docs/containers/radarr.md",
            "docs/containers/radarr-tags.json",
            "docs/scripts/pullio.md",
            "renovate.json",
        ):
            self.assertFalse(exists(self.dweb, top, gone), gone)
        self.assertEqual(
            show(self.dweb, top, ".github/workflows/deploy-pages.yml"),
            b"name: Deploy Website\r\non:\r\n  push:\r\n",
        )
        self.assertEqual(show(self.dweb, top, "docs/CNAME").strip(), b"web.edb.fi")
        self.assertEqual(
            show(self.dweb, top, "README.md"), (mirror.ROOT / "website/README.md").read_bytes()
        )
        self.assertEqual(
            show(self.dweb, top, ".github/workflows/pullfrog.yml"), mirror.PULLFROG.read_bytes()
        )
        self.assertFalse(
            exists(self.dweb, top, ".github/workflows/immortality.yml")
        )  # no schedule there

    def test_tag_update_during_sync_is_kept(self) -> None:
        original = mirror_git.push
        newer = b'{"release": {"commit_sha": "newer"}}\n'

        def racing_push(
            repo: Path, branch: str, candidate: str, dest_sha: str | None, token: str | None
        ) -> bool:
            nonlocal first
            if first:
                first = False
                _ = commit(
                    self.dweb,
                    "master",
                    {
                        "docs/containers/caddy-tags.json": newer,
                        "docs/containers/caddy.md": b"x\n" + TBODY % b"newer",
                    },
                    "Update Tags for [edbfi/caddy]",
                    BOT,
                )
            return original(repo, branch, candidate, dest_sha, token)

        first = True
        with mock.patch.object(sync, "push", racing_push):
            _, failed = self.sync("website:master")
        self.assertFalse(failed)
        top = head(self.dweb, "master")
        self.assertEqual(show(self.dweb, top, "docs/containers/caddy-tags.json"), newer)
        self.assertIn(TBODY % b"newer", show(self.dweb, top, "docs/containers/caddy.md"))
        self.assertEqual(git(self.dweb, "rev-parse", f"{top}^"), head(self.hweb, "master"))

    def test_second_run_after_tag_commits_keeps_them(self) -> None:
        _ = self.sync("website:master")
        _ = commit(
            self.dweb,
            "master",
            {"docs/containers/caddy-tags.json": b'{"x": 1}\n'},
            "Update Tags",
            BOT,
        )
        before = head(self.dweb, "master")
        results, _ = self.sync("website:master")
        self.assertEqual(results[0]["status"], "unchanged")
        self.assertEqual(head(self.dweb, "master"), before)


class WatchTests(MirrorFixture):
    def test_watch_lifecycle(self) -> None:
        self.assertEqual(self.watch(), list(mirror.ALL))  # diverged branches
        _ = self.sync()
        self.assertEqual(self.watch(), [])
        # Bot commits on either side need no sync.
        _ = commit(
            self.hotio, "alpinevpn", {"packages.txt": b"a=9\n"}, "Modified: packages.txt", BOT
        )
        _ = commit(
            self.dest, "alpinevpn", {"packages.txt": b"a=8\n"}, "Modified: packages.txt", BOT
        )
        _ = commit(
            self.dweb,
            "master",
            {"docs/containers/caddy-tags.json": b'{"y": 1}\n'},
            "Update Tags",
            BOT,
        )
        _ = commit(
            self.hweb,
            "master",
            {"docs/containers/radarr-tags.json": b'{"z": 1}\n'},
            "Update Tags",
            BOT,
        )
        self.assertEqual(self.watch(), [])
        # A human Hotio commit does.
        _ = commit(
            self.hotio,
            "noblevpn",
            {"meta.json": b'{"version": "2"}\n'},
            "use MTU from wg conf file",
        )
        self.assertEqual(self.watch(), ["base-image:noblevpn"])
        _ = self.sync("base-image:noblevpn")
        self.assertEqual(self.watch(), [])
        # So does a hand edit of the mirror.
        _ = commit(
            self.dest,
            "workflows",
            {"README.md": b"edited\n"},
            "docs: edit",
            ("edbfi", "e@example.com"),
        )
        self.assertEqual(self.watch(), ["base-image:workflows"])

    def test_changed_adaptations_trigger_a_sync(self) -> None:
        _ = self.sync()
        changed = self.root / "README.md"
        _ = changed.write_text("new readme\n")
        with mock.patch.object(base_image, "README", changed):
            self.assertEqual(
                self.watch(),
                ["base-image:workflows", "base-image:alpinevpn", "base-image:noblevpn"],
            )

    def test_changed_immortality_job_triggers_the_workflows_branch(self) -> None:
        _ = self.sync()
        changed = self.root / "immortality.yml"
        _ = changed.write_bytes(base_image.IMMORTALITY.read_bytes() + b"# changed\n")
        with mock.patch.object(base_image, "IMMORTALITY", changed):
            self.assertEqual(self.watch(), ["base-image:workflows"])

    def test_missing_branch_is_recreated(self) -> None:
        _ = self.sync()
        _ = git(self.dest, "update-ref", "-d", "refs/heads/alpinevpn")
        self.assertEqual(self.watch(), ["base-image:alpinevpn"])
        results, failed = self.sync("base-image:alpinevpn")
        self.assertFalse(failed)
        self.assertEqual(results[0]["status"], "pushed")
        self.assertEqual(git(self.dest, "rev-parse", "alpinevpn^"), head(self.hotio, "alpinevpn"))

    def test_hotio_rewind_triggers_a_sync(self) -> None:
        _ = self.sync()
        older = git(self.hotio, "rev-parse", "alpinevpn^")
        _ = git(self.hotio, "update-ref", "refs/heads/alpinevpn", older)
        self.assertEqual(self.watch(), ["base-image:alpinevpn"])

    def test_human_commit_with_current_tree_is_not_dispatched(self) -> None:
        _ = self.sync("base-image:alpinevpn")
        _ = commit(self.hotio, "alpinevpn", {"meta.json": b'{"version": "1"}\n'}, "touch")
        self.assertEqual(self.watch().count("base-image:alpinevpn"), 0)


class SummaryTests(MirrorFixture):
    def summary(self, results: list[Result], evidence: Path, budget: int = SUMMARY_BUDGET) -> str:
        path = self.root / "summary.md"
        write_summary(path, results, evidence, dry_run=True, budget=budget)
        return path.read_text()

    def test_summary_shows_every_branch_within_the_budget(self) -> None:
        evidence = self.root / "evidence"
        results, failed = self.sync(push=False, evidence=evidence)
        self.assertFalse(failed)
        sizes = {
            f"{r['target'].split('/')[1]}-{r['branch']}": sum(
                len((evidence / f"{r['target'].split('/')[1]}-{r['branch']}{suffix}").read_bytes())
                for suffix in (".log", ".stat", ".diff")
            )
            for r in results
        }
        largest = max(sizes, key=sizes.__getitem__)
        budget = sum(sizes.values()) - sizes[largest] + sizes[largest] // 2
        text = self.summary(results, evidence, budget)
        self.assertTrue(text.startswith("## Hotio mirror sync (dry run)\n"))
        for item in mirror.ALL:
            self.assertIn(f"### edbfi/{item.replace(':', ' ')}: would push\n", text)
        self.assertIn('+$(figlet "edbfi")', text)  # small reports are shown whole
        self.assertEqual(text.count("Cut to "), 1)
        self.assertIn("python -m hotio.mirror sync --dry-run --branches", text)
        self.assertIn(f"of {sizes[largest]} bytes. For the whole diff, run", text)
        self.assertLessEqual(len(text.encode()), budget + 4096)

    def test_summary_shows_the_error_of_a_failed_branch(self) -> None:
        _ = commit(
            self.hotio, "alpinevpn", {"root/etc/s6-overlay/s6-rc.d/init-setup/run": b"#!/bin/sh\n"}
        )
        evidence = self.root / "evidence"
        results, failed = self.sync("base-image:alpinevpn", push=False, evidence=evidence)
        self.assertTrue(failed)
        text = self.summary(results, evidence)
        self.assertIn("### edbfi/base-image alpinevpn: failed\n", text)
        self.assertIn("Hotio layout changed", text)

    def test_code_block_fence_outlasts_backticks_in_the_text(self) -> None:
        self.assertEqual(
            code_block("+```yaml\n+````\n", "diff"), "`````diff\n+```yaml\n+````\n`````\n"
        )
        self.assertEqual(code_block("plain"), "```\nplain\n```\n")


class CommandTests(MirrorFixture):
    def run_main(self, *args: str) -> tuple[int, str]:
        with contextlib.redirect_stdout(io.StringIO()):
            return self.run_main_keep_stdout(*args)

    def run_main_keep_stdout(self, *args: str) -> tuple[int, str]:
        stderr = io.StringIO()
        with mock.patch.dict(os.environ), contextlib.redirect_stderr(stderr):
            _ = os.environ.pop("HOTIO_MIRROR_SYNC_TOKEN", None)
            code = main([*args, "--workdir", str(self.work), "--github", str(self.github)])
        return code, stderr.getvalue()

    def test_sync_without_token_fails_clearly(self) -> None:
        before = head(self.dest, "workflows")
        code, err = self.run_main("sync", "--branches", "base-image:workflows")
        self.assertEqual(code, 1)
        self.assertIn("::error::HOTIO_MIRROR_SYNC_TOKEN is not set", err)
        self.assertEqual(head(self.dest, "workflows"), before)

    def test_live_sync_requires_explicit_targets(self) -> None:
        for value in ("", " \t", "\u00a0", "\u202f"):
            with self.subTest(value=value):
                code, err = self.run_main("sync", "--branches", value)
                self.assertEqual(code, 1)
                self.assertIn("Specify --branches", err)

    def test_summary_needs_no_evidence_folder(self) -> None:
        summary = self.root / "summary.md"
        _ = summary.write_text("earlier step\n")
        code, _ = self.run_main(
            "sync", "--dry-run", "--branches", "base-image:noblevpn", "--summary", str(summary)
        )
        self.assertEqual(code, 0)
        text = summary.read_text()
        self.assertTrue(text.startswith("earlier step\n## Hotio mirror sync (dry run)\n"))
        self.assertIn("### edbfi/base-image noblevpn: would push\n", text)

    def test_unwritable_summary_does_not_fail_the_sync(self) -> None:
        summary = self.root / "summary-is-a-folder"
        summary.mkdir()
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code, err = self.run_main_keep_stdout(
                "sync", "--dry-run", "--branches", "base-image:noblevpn", "--summary", str(summary)
            )
        self.assertEqual(code, 0)
        self.assertIn("::warning::cannot write the run summary", err)
        self.assertIn('"status": "would push"', stdout.getvalue())

    def test_unknown_selection_rejected(self) -> None:
        code, err = self.run_main(
            "sync", "--dry-run", "--branches", "base-image:workflows; rm -rf /"
        )
        self.assertEqual(code, 1)
        self.assertIn("unknown branch selection", err)

    def test_selection_runs_in_canonical_order(self) -> None:
        self.assertEqual(
            sync.parse_selection("website:master base-image:noblevpn base-image:workflows"),
            ["base-image:workflows", "base-image:noblevpn", "website:master"],
        )

    def test_watch_writes_github_output(self) -> None:
        output = self.root / "output"
        code, _ = self.run_main("watch", "--github-output", str(output))
        self.assertEqual(code, 0)
        self.assertEqual(output.read_text(), "branches=" + " ".join(mirror.ALL) + "\n")

    def test_missing_workflows_still_reports_independent_website(self) -> None:
        _ = git(self.hotio, "update-ref", "-d", "refs/heads/workflows")
        output = self.root / "output"
        code, err = self.run_main("watch", "--github-output", str(output))
        self.assertEqual(code, 1)
        self.assertIn("has no branch workflows", err)
        self.assertEqual(output.read_text(), "branches=website:master\n")

    def test_missing_image_branch_keeps_other_images_eligible(self) -> None:
        _ = git(self.hotio, "update-ref", "-d", "refs/heads/alpinevpn")
        output = self.root / "output"
        code, err = self.run_main("watch", "--github-output", str(output))
        self.assertEqual(code, 1)
        self.assertIn("has no branch alpinevpn", err)
        self.assertEqual(
            output.read_text(), "branches=base-image:workflows base-image:noblevpn website:master\n"
        )

    def test_token_only_reaches_push_through_the_environment(self) -> None:
        token = "test-token"
        basic = base64.b64encode(b"x-access-token:" + token.encode()).decode()
        commands: list[str] = []
        real_run = subprocess.run

        def recording_run(
            args: list[str],
            *,
            env: dict[str, str],
            input: bytes | None,
            capture_output: bool,
            check: bool,
        ) -> subprocess.CompletedProcess[bytes]:
            self.assertNotIn("HOTIO_MIRROR_SYNC_TOKEN", env)
            self.assertFalse(any(token in arg or basic in arg for arg in args))
            self.assertIn("core.hooksPath=" + os.devnull, args)
            if "push" in args:
                self.assertEqual(env["GIT_CONFIG_KEY_0"], "http.https://github.com/.extraheader")
                self.assertEqual(env["GIT_CONFIG_VALUE_0"], "AUTHORIZATION: basic " + basic)
            else:
                self.assertFalse(any(token in value or basic in value for value in env.values()))
            commands.extend(args)
            return real_run(args, env=env, input=input, capture_output=capture_output, check=check)

        with (
            mock.patch.dict(
                os.environ,
                HOTIO_MIRROR_SYNC_TOKEN=token,
                GIT_DIR="unrelated",
                GIT_INDEX_FILE="unrelated",
                GIT_CONFIG_COUNT="1",
                GIT_CONFIG_KEY_0="http.extraheader",
                GIT_CONFIG_VALUE_0="AUTHORIZATION: basic " + basic,
            ),
            mock.patch.object(subprocess, "run", recording_run),
            contextlib.redirect_stderr(io.StringIO()),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            publish = ["sync", "--branches", "base-image:workflows"]
            for args in (["watch"], ["sync", "--dry-run"], publish):
                commands.clear()
                code = main([*args, "--workdir", str(self.work), "--github", str(self.github)])
                self.assertEqual(code, 0)
                self.assertIn("ls-remote", commands)
                self.assertIn("fetch", commands)
                self.assertEqual("push" in commands, args == publish)

    def test_local_checkout_and_push_hooks_are_disabled(self) -> None:
        repo = self.work / "base-image"
        _ = mirror_git.open_repo(repo, "base-image", str(self.github))
        for name in ("post-checkout", "pre-push"):
            hook = repo / ".git/hooks" / name
            _ = hook.write_text("#!/bin/sh\nexit 1\n")
            hook.chmod(0o755)
        results, failed = self.sync("base-image:workflows")
        self.assertFalse(failed)
        self.assertEqual(results[0]["status"], "pushed")

    def test_failed_scan_stops_the_sync(self) -> None:
        real_git = mirror_git.git

        def failing_grep(
            cwd: Path, *args: str, check: bool = True
        ) -> subprocess.CompletedProcess[bytes]:
            if args[0] == "grep":
                return subprocess.CompletedProcess(args, 128, b"", b"fatal: bad object")
            return real_git(cwd, *args, check=check)

        before = head(self.dest, "alpinevpn")
        with mock.patch.object(base_image, "git", failing_grep):
            results, failed = self.sync("base-image:alpinevpn")
        self.assertTrue(failed)
        assert results[0]["status"] == "failed"
        self.assertIn("cannot scan the candidate", results[0]["error"])
        self.assertEqual(head(self.dest, "alpinevpn"), before)


if __name__ == "__main__":
    _ = unittest.main()
