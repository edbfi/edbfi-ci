# SPDX-License-Identifier: AGPL-3.0-or-later
"""Check website output and keep the overlay consistent with its container pages."""

import json
import re
import tempfile
import unittest
from collections.abc import Iterator
from pathlib import Path
from typing import cast, override

import yaml

from hotio.check_workflows import REPOS
from hotio.mirror.website import apply_overlay, container_names, container_page

HOTIO = Path(__file__).resolve().parents[1]
SOURCE = HOTIO / "website/overlay"
TABLE = b'<tbody id="tags-table-body">\n<tr><td>published</td></tr>\n</tbody>'
INHERITED = (
    "includes/wireguard.md",
    "includes/annotations.md",
    "docs/javascripts/tablesort.js",
    "docs/javascripts/tagcopy.js",
    "docs/stylesheets/extra-13.css",
)

type Value = str | list[Value] | dict[str, Value]


def nav_links(value: Value) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    else:
        for child in value.values() if isinstance(value, dict) else value:
            yield from nav_links(child)


class OverlayTests(unittest.TestCase):
    root: Path = Path()

    @override
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for path in (
            *INHERITED,
            "docs/containers/obsolete.md",
            "docs/containers/obsolete-tags.json",
            "docs/img/image-logos/obsolete.svg",
            "docs/scripts/old.md",
            "docs/guides/old.md",
        ):
            file = self.root / path
            file.parent.mkdir(parents=True, exist_ok=True)
            _ = file.write_bytes(b"inherited")
        containers = self.root / "docs/containers"
        _ = (containers / "caddy-tags.json").write_bytes(b'{"hotio": "digest"}\n')
        _ = (containers / "caddy.md").write_bytes(TABLE.replace(b"published", b"hotio"))

    def overlay(self, published: dict[str, bytes] | None = None) -> None:
        if published is None:
            published = {}
        apply_overlay(self.root, SOURCE, published.get)

    def test_registered_docker_images_have_pages(self) -> None:
        pages = container_names(SOURCE)
        for repo in REPOS:
            if repo.endswith("-docker"):
                self.assertIn(repo.removesuffix("-docker"), pages)

    def test_inventory_and_inherited_files(self) -> None:
        self.overlay()
        names = container_names(SOURCE)
        containers = self.root / "docs/containers"
        self.assertEqual(
            {file.name for file in containers.iterdir()},
            {name + suffix for name in names for suffix in (".md", "-tags.json")},
        )
        self.assertFalse(list((SOURCE / "docs/containers").glob("*-tags.json")))
        for path in INHERITED:
            self.assertEqual((self.root / path).read_bytes(), b"inherited")
        for path in (
            "docs/scripts",
            "docs/guides",
            "docs/img/image-logos/obsolete.svg",
        ):
            self.assertFalse((self.root / path).exists())
        self.assertEqual((self.root / "docs/CNAME").read_text().strip(), "web.edb.fi")
        self.assertTrue((self.root / "overrides/main.html").is_file())

    def test_navigation_and_index_match_pages(self) -> None:
        self.overlay()
        pages = [f"containers/{name}.md" for name in container_names(SOURCE)]
        # MkDocs uses custom tags for Python extensions. Only read their YAML structure.
        config = cast(
            Value,
            yaml.load((self.root / "mkdocs.yml").read_text(), Loader=yaml.BaseLoader),
        )
        assert isinstance(config, dict)
        docs = self.root / "docs"
        links = list(nav_links(config["nav"]))
        self.assertCountEqual(links, ["index.md", "faq.md", *pages])
        for link in links:
            self.assertTrue((docs / link).is_file(), link)
        theme = config["theme"]
        assert isinstance(theme, dict)
        for key in ("logo", "favicon"):
            image = theme[key]
            assert isinstance(image, str)
            self.assertTrue((docs / image).is_file(), image)
        index = (docs / "index.md").read_text()
        self.assertCountEqual(re.findall(r"\]\((containers/[^)]+)\)", index), pages)

    def test_logos_match_pages(self) -> None:
        self.overlay()
        docs = self.root / "docs"
        logos = docs / "img/image-logos"
        names = container_names(SOURCE)
        self.assertEqual(
            {file.stem for file in (SOURCE / "docs/img/image-logos").iterdir()},
            names | {"flood"},
        )
        for name in names:
            page = (docs / f"containers/{name}.md").read_text()
            self.assertIn(f'src="/img/image-logos/{name}.svg"', page)
            self.assertTrue((logos / f"{name}.svg").is_file())
        self.assertEqual(
            (logos / "base-image.svg").read_bytes(),
            (HOTIO / "assets/base-image.svg").read_bytes(),
        )
        self.assertTrue((logos / "flood.svg").is_file())
        self.assertTrue((logos / "base-image.png").is_file())

    def test_published_tag_bytes_replace_only_the_seed_table_and_json(self) -> None:
        tags = "docs/containers/caddy-tags.json"
        page = "docs/containers/caddy.md"
        data = b'{ "retained": "digest" }\n'
        self.overlay({tags: data, page: b"old page\n" + TABLE + b"\nold footer\n"})
        self.assertEqual((self.root / tags).read_bytes(), data)
        canonical = (SOURCE / page).read_bytes()
        start = canonical.index(b'<tbody id="tags-table-body">')
        end = canonical.index(b"</tbody>", start) + len(b"</tbody>")
        self.assertEqual(
            (self.root / page).read_bytes(), canonical[:start] + TABLE + canonical[end:]
        )

    def test_unpublished_containers_never_use_hotio_tags(self) -> None:
        self.overlay()
        for name in container_names(SOURCE):
            page = f"docs/containers/{name}.md"
            self.assertEqual(
                (self.root / page).read_bytes(), (SOURCE / page).read_bytes()
            )
            self.assertEqual(
                (self.root / f"docs/containers/{name}-tags.json").read_bytes(), b"{}\n"
            )

    def test_page_without_a_table_needs_none_published(self) -> None:
        self.assertEqual(container_page(b"no table", None), b"no table")
        self.assertEqual(container_page(b"no table", b"no table either"), b"no table")
        with self.assertRaisesRegex(ValueError, "no tags table"):
            _ = container_page(b"no table", TABLE)

    def test_missing_upstream_dependency_rejected(self) -> None:
        for required in INHERITED:
            with self.subTest(required=required):
                file = self.root / required
                file.unlink()
                with self.assertRaisesRegex(ValueError, required):
                    self.overlay()
                _ = file.write_bytes(b"inherited")

    def test_corrupt_tags_rejected(self) -> None:
        with self.assertRaises(json.JSONDecodeError):
            self.overlay({"docs/containers/caddy-tags.json": b"invalid"})
