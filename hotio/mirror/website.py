# SPDX-License-Identifier: AGPL-3.0-or-later
"""Apply the canonical documentation overlay to a Hotio website tree."""

import json
import re
import shutil
from collections.abc import Callable
from pathlib import Path

BASE_IMAGE_LOGO = Path(__file__).resolve().parents[1] / "assets/base-image.svg"
INHERITED = (
    "includes/wireguard.md",
    "includes/annotations.md",
    "docs/javascripts/tablesort.js",
    "docs/javascripts/tagcopy.js",
    "docs/stylesheets/extra-13.css",
)

# Match Hotio's tags job (sed -z), from the first opening tag to the last close.
TAGS_TABLE = re.compile(rb'<tbody id="tags-table-body">.*</tbody>', re.DOTALL)


def container_names(source: Path) -> set[str]:
    names = {
        path.stem
        for path in (source / "docs/containers").glob("*.md")
        if path.is_file()
    }
    if "base-image" not in names:
        raise ValueError("Missing canonical container documentation")
    return names


def container_page(page: bytes, published: bytes | None) -> bytes:
    """Keep only the rendered tags table from the last published page."""
    if published is None or (table := TAGS_TABLE.search(published)) is None:
        return page
    ours = TAGS_TABLE.search(page)
    if ours is None:
        raise ValueError("Canonical container page has no tags table")
    return page[: ours.start()] + table.group() + page[ours.end() :]


def apply_overlay(
    root: Path, source: Path, published: Callable[[str], bytes | None]
) -> None:
    """Overlay source paths verbatim, taking tag data only from the destination."""
    names = container_names(source)
    for required in INHERITED:
        if not (root / required).is_file():
            raise ValueError(f"Missing inherited site dependency: {required}")
    if (source / "docs/CNAME").read_text().strip() != "web.edb.fi":
        raise ValueError("Unexpected documentation domain")

    for folder in (root / "docs/scripts", root / "docs/guides"):
        if folder.exists():
            shutil.rmtree(folder)

    _ = shutil.copytree(source, root, dirs_exist_ok=True)
    logos = root / "docs/img/image-logos"
    _ = shutil.copy2(BASE_IMAGE_LOGO, logos / "base-image.svg")
    for logo in logos.iterdir():
        if logo.is_file() and logo.stem not in names and logo.stem != "flood":
            logo.unlink()

    containers = root / "docs/containers"
    for file in containers.iterdir():
        stem = (
            file.name.removesuffix("-tags.json")
            if file.name.endswith("-tags.json")
            else file.stem
        )
        if file.is_file() and stem not in names:
            file.unlink()

    for name in sorted(names):
        page = f"docs/containers/{name}.md"
        previous = published(page)
        if previous is not None:
            _ = (root / page).write_bytes(
                container_page((source / page).read_bytes(), previous)
            )
        path = f"docs/containers/{name}-tags.json"
        tags = published(path)
        if tags is None:
            tags = b"{}\n"
        json.loads(tags)
        _ = (root / path).write_bytes(tags)
