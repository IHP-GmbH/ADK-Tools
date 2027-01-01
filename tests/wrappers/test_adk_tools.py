# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 IHP GmbH
"""The kits bin/adk-tools lists: each link in the PDK root with a statement beside it, at its commit."""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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
        patch = mock.patch.multiple(listing, PDK_ROOT=str(self.root), MANIFEST=str(self.root / "none"))
        patch.start()
        self.addCleanup(patch.stop)

    def link(self, name, statement=None):
        (self.store / name / name).mkdir(parents=True)
        (self.root / name).symlink_to(self.store / name / name)
        if statement is not None:
            (self.store / name / "pdk-source.json").write_text(statement)

    def test_each_kit_at_its_own_commit(self):
        self.link("b", json.dumps({"parent": {"rev": "b" * 40}}))
        self.link("a", json.dumps({"parent": {"rev": "a" * 40}}))
        self.assertEqual(listing.linked_kits(), [("a", "a" * 10), ("b", "b" * 10)])

    def test_a_link_without_a_statement_is_no_kit(self):
        self.link("gf180mcuD")
        self.assertEqual(listing.linked_kits(), [])

    def test_a_statement_that_cannot_be_read(self):
        self.link("a", "[]")
        self.assertEqual(listing.linked_kits(), [("a", "-")])

    def test_no_root(self):
        with mock.patch.object(listing, "PDK_ROOT", str(self.root / "none")):
            self.assertEqual(listing.linked_kits(), [])

    def test_the_printed_row(self):
        self.link("kit", json.dumps({"parent": {"rev": "c" * 40}}))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(listing.main(), 0)
        rows = [line.split() for line in out.getvalue().splitlines()]
        self.assertIn(["kit", "c" * 10, "Design", "kit", "$PDK_ROOT/kit"], rows)


if __name__ == "__main__":
    unittest.main()
