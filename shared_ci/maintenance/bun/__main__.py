# SPDX-License-Identifier: AGPL-3.0-or-later
"""Open Bun runtime-bump and audit-fix PRs in the edbfi Bun repos.

Dependabot can't bump `packageManager` (dependabot/dependabot-core#4830) and has no
Bun security updates, so bun-maintenance.yml runs this daily:

- `target` and `plan` (unprivileged) find the latest Bun release and the Bun repos,
  run `bun audit fix` on each repo's default branch and write plan.json.
- `apply` (privileged, BUN_MAINTENANCE_TOKEN) re-derives the target and the repo set,
  computes the runtime bump itself, validates plan.json's audit patches and keeps one
  PR per repo and branch. It never moves an existing branch: a stale one is deleted
  under a lease and recreated, so the token needs no Workflows permission.
"""

import argparse
import os
import sys
from pathlib import Path
from typing import cast

from . import Error
from .apply import apply
from .commands import write_output
from .discovery import latest_bun
from .plan import plan


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    _ = commands.add_parser("target")
    plan_parser = commands.add_parser("plan")
    _ = plan_parser.add_argument("--repos", default="")
    _ = plan_parser.add_argument("--out", type=Path, required=True)
    apply_parser = commands.add_parser("apply")
    _ = apply_parser.add_argument("--repos", default="")
    _ = apply_parser.add_argument("--plan-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    command = cast(str, args.command)
    try:
        if command == "target":
            target = latest_bun(os.environ.get("GH_TOKEN", ""))
            write_output(target=target)
            print(target)
            return 0
        if command == "plan":
            return plan(cast(str, args.repos), cast(Path, args.out))
        return apply(cast(str, args.repos), cast(Path, args.plan_dir))
    except (Error, ValueError) as error:
        print(f"::error::{error}", flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
