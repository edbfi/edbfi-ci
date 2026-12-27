# SPDX-License-Identifier: AGPL-3.0-or-later
"""Read JSON values from GitHub, Bun and plan artifacts."""

import json
from typing import cast

from . import Error


def load(text: str) -> object:
    return cast(object, json.loads(text))


def as_dict(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise Error("expected a JSON object")
    return cast(dict[str, object], value)


def as_list(value: object) -> list[object]:
    if not isinstance(value, list):
        raise Error("expected a JSON array")
    return cast(list[object], value)


def as_str(value: object) -> str:
    if not isinstance(value, str):
        raise Error("expected a JSON string")
    return value
