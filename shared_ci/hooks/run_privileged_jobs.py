#!/usr/bin/env -S uv run --no-config --isolated --no-project --python 3.15 --managed-python --directory . python -I
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Run the locked hook from prek's checkout, keeping consumer paths relative."""

import os
import subprocess
import sys
from pathlib import Path

if __name__ == "__main__":
    project = Path(__file__).resolve().parents[2]
    # --isolated also protects an absolute UV_PROJECT_ENVIRONMENT in the consumer.
    command = [
        os.environ["UV"], "run", "--locked", "--no-dev", "--python", "3.15",
        "--managed-python",
        "--isolated", "--project", str(project), "--directory", ".",
        "python", "-I", "-m", "edbfi_hooks.privileged_jobs", *sys.argv[1:],
    ]
    sys.exit(subprocess.call(command))
