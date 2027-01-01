# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 IHP GmbH
"""adk-verify-carrier-drc and chiplet-spec's reader judge a technology package alike.

The script reads the package itself. chiplet_format_io.technology_package is the
reader every other tool uses. The same packages go through both here, good ones
and bad ones. The Dockerfile's step 4c runs this file, where the reader is
installed; without the reader the cases skip.

Usage: PYTHONPATH=<chiplet-spec>/reference/python python3 -B -m unittest discover -s tests/carrier_drc
"""
import json
from pathlib import Path
import tempfile
import unittest
import warnings

from carrier_gate import load

try:
    from chiplet_format_io import technology_package as reader
except ImportError:
    reader = None

ABSENT = object()
OUTSIDE = "<outside>"


@unittest.skipIf(reader is None, "chiplet_format_io is not importable")
class SamePackageBothReaders(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.pdk = self.base / "pdk"
        self.drc = load()
        for folder in (self.base / "outside", self.pdk / "drc"):
            self.fill(folder)
        (self.pdk / "link").symlink_to(self.base / "outside")

    def fill(self, folder):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "check.py").write_text("")

    def package(self, version="1.5", folder="drc"):
        document = {"schema": "technology-package", "schema_version": version, "id": "kit",
                    "roles": ["carrier"], "revision": "1",
                    "drc": {"main_deck": "drc/check.py", "deck_folder": folder,
                            "runner": f"{folder}/check.py"}}
        if version is ABSENT:
            del document["schema_version"]
        path = self.pdk / self.drc.TECHNOLOGY_PACKAGE
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(document))

    def script_reads_it(self):
        verdicts = set()
        for ask in (self.drc.drc_runner, self.drc.rule_deck_folder):
            try:
                verdicts.add(ask(self.pdk).exists())
            except SystemExit:
                verdicts.add(False)
        self.assertEqual(len(verdicts), 1, "runner and folder judged differently")
        return verdicts.pop()

    def reader_reads_it(self):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # a newer minor is read with a warning
            try:
                report = reader.check_package(self.pdk)
            except reader.TechnologyPackageError:
                return False
        wrong = {finding.where for findings in report.findings.values() for finding in findings
                 if finding.where in ("drc.runner", "drc.deck_folder")}
        self.assertIn(len(wrong), (0, 2), "runner and folder judged differently")
        return not wrong

    def test_the_file_is_at_the_same_place(self):
        self.assertEqual(self.pdk / self.drc.TECHNOLOGY_PACKAGE, reader.manifest_path(self.pdk))

    def test_the_same_versions_are_read(self):
        cases = dict.fromkeys(("1.0", "1.5", "1.12", "1.5.2"), True)
        cases.update(dict.fromkeys(
            ("2.0", "0.9", "10.1", "1", "one", "1.5 ", "1.5.0.1", 1.5, None, ABSENT), False))
        for version, read in cases.items():
            with self.subTest(version="absent" if version is ABSENT else version):
                self.package(version=version)
                self.assertEqual((self.script_reads_it(), self.reader_reads_it()), (read, read))

    def test_the_same_places_are_inside_the_kit(self):
        cases = {"drc": True, "../outside": False, OUTSIDE: False, "link": False,
                 "drc/../drc": False}
        for folder, read in cases.items():
            with self.subTest(folder=folder):
                self.package(folder=str(self.base / "outside") if folder == OUTSIDE else folder)
                self.assertEqual((self.script_reads_it(), self.reader_reads_it()), (read, read))

    def test_the_known_difference_is_a_folder_literally_named_so(self):
        """The reader refuses these signs, since a shell or another system gives
        them a meaning. The script takes them as they stand: it still runs only
        a file inside the kit."""
        for folder in ("$HOME", "%x%", "a\\b", "~"):
            with self.subTest(folder=folder):
                self.package(folder=folder)
                self.assertEqual((self.script_reads_it(), self.reader_reads_it()), (False, False))
                self.fill(self.pdk / folder)
                self.assertEqual((self.script_reads_it(), self.reader_reads_it()), (True, False))


if __name__ == "__main__":
    unittest.main()
