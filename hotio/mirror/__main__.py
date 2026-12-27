# SPDX-License-Identifier: AGPL-3.0-or-later
"""Keep edbfi/base-image and edbfi/website as Hotio's latest commit plus one edbfi commit."""

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

from . import ALL, SyncError, log
from .summary import write_summary
from .sync import parse_selection, run_sync
from .watch import run_watch


class Options(argparse.Namespace):
    command: str = ""
    workdir: Path | None = None
    github: str = "https://github.com"
    github_output: Path | None = None
    branches: str = ""
    dry_run: bool = False
    evidence: Path | None = None
    summary: Path | None = None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    watch = sub.add_parser("watch", help="list the branches that need a sync")
    _ = watch.add_argument("--github-output", type=Path, help="append branches=<list> to this file")
    sync = sub.add_parser("sync", help="rebuild and push the selected branches")
    _ = sync.add_argument(
        "--branches", default="", help="required to publish, empty previews all: " + " ".join(ALL)
    )
    _ = sync.add_argument("--dry-run", action="store_true", help="build and compare, never push")
    _ = sync.add_argument(
        "--evidence", type=Path, help="write each candidate's diff, changed files and log here"
    )
    _ = sync.add_argument(
        "--summary", type=Path, help="append a Markdown report to this file (size-bounded)"
    )
    for command in (watch, sync):
        _ = command.add_argument(
            "--workdir", type=Path, help="reuse this folder for the local clones"
        )
        _ = command.add_argument("--github", default="https://github.com", help=argparse.SUPPRESS)
    opts = parser.parse_args(argv, namespace=Options())
    with tempfile.TemporaryDirectory(prefix="hotio-mirror-") as temp:
        workdir = opts.workdir or Path(temp)
        try:
            if opts.command == "watch":
                due, failed = run_watch(workdir, opts.github)
                print(" ".join(due))
                if opts.github_output:
                    with opts.github_output.open("a") as handle:
                        _ = handle.write(f"branches={' '.join(due)}\n")
                return int(failed)
            if not opts.dry_run and not opts.branches.strip():
                raise SyncError("Specify --branches to publish, or use --dry-run to preview all.")
            selection = parse_selection(opts.branches)
            token = None if opts.dry_run else os.environ.get("HOTIO_MIRROR_SYNC_TOKEN")
            if not opts.dry_run and not token:
                raise SyncError(
                    "HOTIO_MIRROR_SYNC_TOKEN is not set. Add a personal access token with Contents and "
                    + "Workflows read/write on edbfi/base-image and edbfi/website as the "
                    + "hotio-sync environment secret HOTIO_MIRROR_SYNC_TOKEN in edbfi/edbfi-ci."
                )
            evidence = opts.evidence or (Path(temp) / "evidence" if opts.summary else None)
            results, failed = run_sync(
                selection,
                workdir,
                push_changes=not opts.dry_run,
                token=token,
                github=opts.github,
                evidence=evidence,
            )
            print(json.dumps(results, indent=2), flush=True)
            if opts.summary and evidence:
                # The pushes are done: a report that cannot be written must not fail the run.
                try:
                    write_summary(opts.summary, results, evidence, dry_run=opts.dry_run)
                except (OSError, UnicodeError) as error:
                    log(f"::warning::cannot write the run summary: {error}")
        except SyncError as error:
            log(f"::error::{error}")
            return 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
