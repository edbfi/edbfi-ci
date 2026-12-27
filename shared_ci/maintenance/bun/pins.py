# SPDX-License-Identifier: AGPL-3.0-or-later
"""Find and update root Bun pins while preserving file formatting."""

import re
from collections.abc import Mapping
from typing import cast

from . import Error
from .json_values import as_dict, as_str, load

PIN_FILES = ("package.json", ".bun-version")
VERSION = re.compile(r"\d+\.\d+\.\d+")
PACKAGE_MANAGER = re.compile(r'("packageManager"\s*:\s*")bun@([^"]*)(")')
ENGINES = re.compile(r'"engines"\s*:\s*\{[^{}]*\}')
ENGINES_BUN = re.compile(r'("bun"\s*:\s*")([^"]*)(")')


def version(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.split("."))


def older(pin: str, target: str) -> bool:
    return bool(VERSION.fullmatch(pin)) and version(pin) < version(target)


def root_pins(entries: list[object]) -> tuple[frozenset[str], bool]:
    """The regular pin files and whether a bun.lock sit at the root of a tree."""
    names = {
        as_str(entry.get("path"))
        for entry in map(as_dict, entries)
        if entry.get("type") == "blob" and entry.get("mode") == "100644"
    }
    return frozenset(name for name in PIN_FILES if name in names), "bun.lock" in names


def current_pin(files: Mapping[str, str]) -> str | None:
    """The root Bun pin: package.json's packageManager, else .bun-version."""
    text = files.get("package.json")
    if text is not None:
        manager = as_dict(load(text)).get("packageManager")
        if isinstance(manager, str) and manager.startswith("bun@"):
            return manager.removeprefix("bun@")
    text = files.get(".bun-version")
    return text.strip() if text is not None else None


def bump(files: Mapping[str, str], target: str) -> dict[str, str]:
    """New text for each root pin file whose pin is older than target."""
    new: dict[str, str] = {}
    text = files.get("package.json")
    manager = current_pin({"package.json": text}) if text is not None else None
    if text is not None and manager is not None:
        matches = PACKAGE_MANAGER.findall(text)
        if len(matches) != 1:
            raise Error("package.json: packageManager is not one plain string")
        if not VERSION.fullmatch(manager):
            raise Error(f"package.json: packageManager bun@{manager} is not X.Y.Z")
        if older(manager, target):
            edited = PACKAGE_MANAGER.sub(lambda m: f"{m[1]}bun@{target}{m[3]}", text)
            engines = ENGINES.search(edited)
            if engines:
                block = ENGINES_BUN.sub(
                    lambda m: f"{m[1]}{target}{m[3]}" if m[2] == manager else m[0],
                    engines[0],
                )
                edited = edited[: engines.start()] + block + edited[engines.end() :]
            check_bump(text, edited, target)
            new["package.json"] = edited
    text = files.get(".bun-version")
    if text is not None and older(text.strip(), target):
        new[".bun-version"] = target + "\n"
    return new


def without_pins(document: dict[str, object]) -> dict[str, object]:
    rest = {key: value for key, value in document.items() if key != "packageManager"}
    engines = rest.get("engines")
    if isinstance(engines, dict):
        rest["engines"] = {
            key: value
            for key, value in cast(dict[str, object], engines).items()
            if key != "bun"
        }
    return rest


def engines_bun(document: dict[str, object]) -> object:
    engines = document.get("engines")
    return cast(dict[str, object], engines).get("bun") if isinstance(engines, dict) else None


def check_bump(old_text: str, new_text: str, target: str) -> None:
    old, new = as_dict(load(old_text)), as_dict(load(new_text))
    if new.get("packageManager") != f"bun@{target}":
        raise Error("package.json: packageManager edit failed")
    if engines_bun(new) not in (engines_bun(old), target):
        raise Error("package.json: engines.bun edit failed")
    if without_pins(old) != without_pins(new):
        raise Error("package.json: the edit changed more than the Bun pins")
