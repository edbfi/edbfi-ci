# SPDX-License-Identifier: AGPL-3.0-or-later
"""Keep edbfi/base-image and edbfi/website one commit ahead of Hotio."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# After handover, replace this copy with shared_ci/templates/workflows/pullfrog.yml.
PULLFROG = ROOT / "pullfrog.yml"
OVERLAY = ROOT / "website/overlay"

# The image branches call the reusable workflows, so sync workflows first.
TARGETS: dict[str, tuple[str, tuple[str, ...]]] = {
    "base-image": ("hotio/base", ("workflows", "alpinevpn", "noblevpn")),
    "website": ("hotio/website", ("master",)),
}
ALL = tuple(
    f"{target}:{branch}" for target, (_, branches) in TARGETS.items() for branch in branches
)


class SyncError(RuntimeError):
    pass


def log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)
