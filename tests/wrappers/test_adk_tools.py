# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 IHP GmbH
"""The kits bin/adk-tools lists: each link in the PDK root, at the kit's own commit."""
import importlib.machinery
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[2] / "bin" / "adk-tools"
LOADER = importlib.machinery.SourceFileLoader("adk_tools_listing", str(TOOL))
listing = importlib.util.module_from_spec(importlib.util.spec_from_loader(LOADER.name, LOADER))
LOADER.exec_module(listing)


class LinkedKits(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root, self.store = Path(tmp.name, "pdk"), Path(tmp.name, "store")
        (self.root / "slice").mkdir(parents=True)

    def kit(self, name, statement=None):
        (self.store / name / name).mkdir(parents=True)
        (self.root / name).symlink_to(self.store / name / name)
        if statement is not None:
            (self.store / name / "pdk-source.json").write_text(statement)

    def test_each_link_at_its_own_commit(self):
        self.kit("b", json.dumps({"parent": {"rev": "b" * 40}}))
        self.kit("a", json.dumps({"parent": {"rev": "a" * 40}}))
        self.assertEqual(listing.linked_kits(str(self.root)), [("a", "a" * 10), ("b", "b" * 10)])

    def test_a_kit_without_a_readable_statement(self):
        self.kit("a")
        self.kit("b", "[]")
        self.assertEqual(listing.linked_kits(str(self.root)), [("a", "-"), ("b", "-")])

    def test_no_link_and_no_root(self):
        self.assertEqual(listing.linked_kits(str(self.root)), [])
        self.assertEqual(listing.linked_kits(str(self.root / "none")), [])


if __name__ == "__main__":
    unittest.main()
