# SPDX-License-Identifier: AGPL-3.0-or-later
"""Root Bun pin selection and edits."""

import unittest

from shared_ci.maintenance.bun import Error
from shared_ci.maintenance.bun.pins import bump, current_pin, root_pins

TABS = '{\n\t"name": "x",\n\t"packageManager": "bun@1.4.2",\n\t"scripts": { "test": "bun test" }\n}\n'
POYO = (
    '{\n  "name": "poyo",\n  "packageManager": "bun@1.4.2",\n'
    '  "engines": {\n    "bun": "1.4.2",\n    "node": "1.4.2"\n  }\n}\n'
)


class PinTest(unittest.TestCase):
    def test_only_regular_root_files_count(self) -> None:
        tree: list[object] = [
            {"path": "package.json", "type": "blob", "mode": "100644"},
            {"path": "web/package.json", "type": "blob", "mode": "100644"},
            {"path": ".bun-version", "type": "blob", "mode": "120000"},
            {"path": "bun.lock", "type": "blob", "mode": "100644"},
        ]
        self.assertEqual(root_pins(tree), (frozenset({"package.json"}), True))
        self.assertEqual(root_pins(tree[1:2]), (frozenset(), False))

    def test_tabs_are_preserved(self) -> None:
        self.assertEqual(bump({"package.json": TABS}, "1.4.4"), {"package.json": TABS.replace("1.4.2", "1.4.4")})

    def test_poyo_bumps_all_three_pins(self) -> None:
        new = bump({"package.json": POYO, ".bun-version": "1.4.2\n"}, "1.4.4")
        self.assertEqual(new[".bun-version"], "1.4.4\n")
        self.assertIn('"bun": "1.4.4"', new["package.json"])
        self.assertIn('"node": "1.4.2"', new["package.json"])
        self.assertIn('"packageManager": "bun@1.4.4"', new["package.json"])

    def test_engines_range_is_left_alone(self) -> None:
        text = POYO.replace('"bun": "1.4.2"', '"bun": ">=1.4.0"')
        self.assertIn('"bun": ">=1.4.0"', bump({"package.json": text}, "1.4.4")["package.json"])

    def test_bun_version_only(self) -> None:
        self.assertEqual(bump({".bun-version": "1.4.3\n"}, "1.4.4"), {".bun-version": "1.4.4\n"})
        self.assertEqual(current_pin({".bun-version": "1.4.3\n"}), "1.4.3")

    def test_current_and_newer_pins_are_kept(self) -> None:
        self.assertEqual(bump({"package.json": TABS, ".bun-version": "1.4.2\n"}, "1.4.2"), {})
        self.assertEqual(bump({"package.json": TABS, ".bun-version": "1.5.0\n"}, "1.4.1"), {})

    def test_hashed_pin_is_refused(self) -> None:
        with self.assertRaises(Error):
            _ = bump({"package.json": TABS.replace("bun@1.4.2", "bun@1.4.2+sha512.abc")}, "1.4.4")
