# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 IHP GmbH
"""adk-verify-carrier-drc starts the DRC runner the PDK's technology package names.

The PDK here keeps its runner where IntM4TM2 does not. The first case also puts
a runner that finds nothing at IntM4TM2's path: a gate that still took the fixed
path would read clean on the planted marker.

chiplet_format_io reads the package. Its own tests hold what it refuses; the cases
here hold that the refusal reaches the user in the library's words and that no deck
runs after it.

Usage: PYTHONPATH=<chiplet-spec>/reference/python python3 -B -m unittest discover -s tests/carrier_drc
"""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

from carrier_gate import load, needs_the_reader, put_klayout_on_path, runner, write_package

FIXED = "libs.tech/klayout/tech/drc/run_drc.py"
NAMED = "drc/check.py"
DECKS = "drc/rules"


class RunnerFromPackage(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.pdk = self.base / "pdk"
        self.gds = self.base / "carrier.gds"
        self.gds.write_text("")
        self.baseline = self.base / "baseline.json"
        self.baseline.write_text(json.dumps({"expected": {}}))
        put_klayout_on_path(self, self.base)
        self.drc = load()
        self.drc.PY = sys.executable

    def put(self, rel, text):
        path = self.pdk / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def package(self, version="1.5", **drc):
        """A package whose runner is NAMED and whose decks are in DECKS, but for
        what ``drc`` says."""
        (self.pdk / DECKS).mkdir(parents=True, exist_ok=True)
        self.put("drc/main.drc", "")
        return write_package(self.pdk, version, drc={
            "main_deck": "drc/main.drc", "runner": NAMED, "deck_folder": DECKS, **drc})

    def gate(self, *more):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.drc.main([
                "--gds", str(self.gds), "--baseline", str(self.baseline), "--pdk-root",
                str(self.pdk), "--interconnect-root", str(self.base / "ixn"), "--run-dir",
                str(self.base / "run"), *more])
        return code, out.getvalue()

    def refused(self, *more):
        with self.assertRaises(SystemExit) as stop:
            self.gate(*more)
        self.assertIsInstance(stop.exception.code, str)
        return stop.exception.code

    def refused_before_the_deck(self):
        said = self.refused()
        self.assertFalse((self.base / "run").exists())
        return said

    @needs_the_reader
    def test_the_named_runner_is_the_one_that_runs(self):
        self.put(FIXED, runner())
        named = self.put(NAMED, runner(["W.1"]))
        self.package()
        code, text = self.gate()
        self.assertEqual(code, 1)
        self.assertIn(f"  deck    : {named}\n", text)
        self.assertIn("NEW       W.1: 1 marker(s), not in the baseline", text)

    @needs_the_reader
    def test_a_clean_carrier_of_that_pdk_passes(self):
        self.put(NAMED, runner())
        self.package()
        code, text = self.gate()
        self.assertEqual(code, 0)
        self.assertIn("carrier DRC OK", text)

    def test_a_pdk_without_a_package_runs_the_fixed_path(self):
        fixed = self.put(FIXED, runner(["M1.a"]))
        code, text = self.gate()
        self.assertEqual(code, 1)
        self.assertIn(f"  deck    : {fixed}\n", text)

    def test_a_library_from_before_the_keys_is_said(self):
        """The pinned one until the pins move, or a developer's own venv."""
        old = types.ModuleType("chiplet_format_io.technology_package")
        old.__file__ = "/venv/chiplet_format_io/technology_package.py"
        old.load_manifest = lambda root, *, on_warn=None: self.fail("it was used")
        parent = types.ModuleType("chiplet_format_io")
        parent.technology_package = old
        self.package()
        with mock.patch.dict(sys.modules, {parent.__name__: parent, old.__name__: old}):
            said = self.refused_before_the_deck()
        self.assertEqual(said, (
            f"carrier DRC: the chiplet_format_io of the Python that runs this command "
            f"({sys.executable}) is too old to say which keys of a technology package this command "
            "does not use. It is in /venv/chiplet_format_io. Set ADK_PYTHON to a Python with a "
            "newer one. In the ADK-Tools image that is /opt/adk-tools/venv/bin/python3."))

    @needs_the_reader
    def test_a_package_with_no_deck_is_refused(self):
        self.put(FIXED, runner())
        package = write_package(self.pdk)
        self.assertEqual(self.refused_before_the_deck(), (
            f"carrier DRC: PACKAGE_VALUE_MISSING: where=drc.runner: the package kit at {self.pdk} "
            f"names no drc.runner in {package}. There is no deck to run. "
            f"Name the kit's runner there."))

    @needs_the_reader
    def test_what_the_library_refuses_is_refused_in_its_words(self):
        """Nothing of the package is judged here a second time."""
        from chiplet_format_io import technology_package as reader
        self.put(FIXED, runner())
        self.put(NAMED, runner())
        outside = self.base / "outside"
        outside.mkdir()
        (outside / "check.py").write_text(runner())
        (self.pdk / "link").symlink_to(outside)
        cases = [({"version": version}, "PACKAGE_SCHEMA_VERSION")
                 for version in ("3.0", "0.9", "10.1", "1", 1.5, None)]
        cases += [({"runner": ""}, "PACKAGE_SCHEMA_INVALID"),
                  ({"runner": "drc/gone.py"}, "PACKAGE_MEMBER_MISSING"),
                  ({"deck_folder": "drc/gone"}, "PACKAGE_MEMBER_MISSING")]
        cases += [({key: named + tail}, "PACKAGE_MEMBER_PATH")
                  for key, tail in (("runner", "/check.py"), ("deck_folder", ""))
                  for named in ("../outside", str(outside), "link", "drc/../link", "$HOME")]
        for stated, message_id in cases:
            with self.subTest(**stated):
                self.package(**stated)
                with self.assertRaises(reader.TechnologyPackageError) as caught:
                    manifest = reader.load_manifest(self.pdk, obeys=self.drc.OBEYED_KEYS)
                    for key in ("drc.runner", "drc.deck_folder"):
                        reader.package_member(self.pdk, manifest, key)
                self.assertEqual(caught.exception.message_id, message_id)
                self.assertEqual(self.refused_before_the_deck(), f"carrier DRC: {caught.exception}")

    @needs_the_reader
    def test_an_unreadable_package_is_refused_and_not_taken_for_none(self):
        self.put(FIXED, runner())
        package = self.package()
        for text in ("{", "[]", "null"):
            with self.subTest(text=text):
                package.write_text(text)
                self.assertTrue(self.refused_before_the_deck().startswith(
                    f"carrier DRC: PACKAGE_MANIFEST_UNREADABLE: {package}: "))
        package.unlink()
        package.symlink_to(self.base / "gone.json")
        self.assertTrue(self.refused_before_the_deck().startswith(
            f"carrier DRC: PACKAGE_MANIFEST_MISSING: {package} "))

    @needs_the_reader
    def test_every_version_the_library_takes_is_read(self):
        """Red when the format gains a key a tool must obey: look at what it means
        for this command, then name it in OBEYED_KEYS."""
        from chiplet_format_io import technology_package_version as versions
        self.assertEqual(set(self.drc.OBEYED_KEYS), set(versions.OBEYED_KEYS))
        self.put(NAMED, runner())
        for version, newer in (("1.0", False), ("1.5", False), ("1.12", True)):
            with self.subTest(version=version), contextlib.redirect_stderr(io.StringIO()) as err:
                self.package(version)
                self.assertEqual(self.drc.carrier_deck(self.pdk),
                                 (self.pdk / NAMED, self.pdk / DECKS))
                self.assertEqual("carrier DRC: note: " in err.getvalue(), newer)

    @needs_the_reader
    def test_a_package_with_assembly_rules_of_its_own_is_read(self):
        self.put(NAMED, runner())
        package = self.package("2.0")
        document = json.loads(package.read_text())
        document.update(assembly_rules={"path": "drc/main.drc"},
                        adapters={"interposer": "kit", "interconnect": "kit"},
                        outline_layer="Outline")
        package.write_text(json.dumps(document))
        self.assertEqual(self.gate()[0], 0)

    def test_a_python_without_the_library_is_refused_by_its_name(self):
        self.put(FIXED, runner())
        write_package(self.pdk)
        with mock.patch.dict(sys.modules, {"chiplet_format_io": None}):
            self.assertEqual(self.refused_before_the_deck(), (
                f"carrier DRC: the Python that runs this command ({sys.executable}) has no "
                f"chiplet_format_io, the library that reads a technology package. Set ADK_PYTHON "
                f"to a Python that has it. In the ADK-Tools image that is "
                f"/opt/adk-tools/venv/bin/python3."))

    @needs_the_reader
    def test_the_rule_values_come_from_the_named_deck_folder(self):
        """Values in a folder the running deck does not read delegate nothing."""
        self.gds.with_suffix(".pillars.json").write_text(json.dumps(
            {"pillars": [{"method": "fine"}]}))
        registry = self.base / "ixn" / "manifest" / "interconnect_methods.json"
        registry.parent.mkdir(parents=True)
        registry.write_text(json.dumps({"methods": {"fine": {
            "pitch_rules": {"IXN_spacing": 15, "IXN_pitch": 50}}}}))
        values = json.dumps({"rules": {"Padc_b": 40, "Padc_e": 75}})
        self.put(self.drc.DEFAULT_DRC["deck_folder"] + "/interposer_tech_default.json", values)
        delegated = lambda: self.drc.delegated_bump_rules(
            self.gds, self.drc.carrier_deck(self.pdk).folder, self.base / "ixn")[0]
        self.assertEqual(delegated(), {"Padc.b", "Padc.e"})
        self.put(NAMED, runner())
        self.package()
        self.assertEqual(delegated(), set())
        self.put("drc/rules/interposer_tech_default.json", values)
        self.assertEqual(delegated(), {"Padc.b", "Padc.e"})
        # The whole command reads that folder too: IntM4TM2's values are removed.
        (self.pdk / self.drc.DEFAULT_DRC["deck_folder"] / "interposer_tech_default.json").unlink()
        # A delegated rule is not compared, so the report need not list it.
        self.baseline.write_text(json.dumps({"expected": {"Padc.e": {"count": 3}}}))
        self.put(NAMED, runner(["Padc.b"]))
        code, text = self.gate()
        self.assertEqual(code, 0)
        self.assertIn("  DELEGATED Padc.b, Padc.e: 1 marker(s) not counted here.", text)

    def test_a_rule_of_the_baseline_that_did_not_run_is_not_a_pass(self):
        """Its count would read as an improvement to 0, and an update of the
        baseline would drop it."""
        self.put(FIXED, runner(["W.1"], ran=("W.1",)))
        for counted, why in (
                ({"W.1": 1, "M1.a": 2},
                 "the baseline counts M1.a, and the report carrier_INTERPOSER_all.lyrdb does not "
                 "list that rule, so nothing shows that it ran. The run is undecidable, which is "
                 "not a pass. The runner has to list every rule it ran. If the deck no longer has "
                 "this rule, take it out of the baseline."),
                ({"V1.b": 1, "M1.a": 0},
                 "the baseline counts M1.a, V1.b, and the report carrier_INTERPOSER_all.lyrdb does "
                 "not list those rules, so nothing shows that they ran. The run is undecidable, "
                 "which is not a pass. The runner has to list every rule it ran. If the deck no "
                 "longer has these rules, take them out of the baseline.")):
            text = json.dumps({"expected": {rule: {"count": n} for rule, n in counted.items()}})
            self.baseline.write_text(text)
            for more in ((), ("--update-baseline",)):
                with self.subTest(counted=counted, more=more):
                    for left in (self.base / "run").glob("*"):
                        left.unlink()
                    self.assertEqual(self.refused(*more), f"carrier DRC: {why}")
                    self.assertEqual(self.baseline.read_text(), text)

    def test_a_rule_that_ran_and_found_less_is_an_improvement(self):
        self.put(FIXED, runner(["W.1"]))
        self.baseline.write_text(json.dumps({"expected": {"W.1": {"count": 1},
                                                          "M1.a": {"count": 2}}}))
        code, text = self.gate()
        self.assertEqual(code, 0)
        self.assertIn("IMPROVED  M1.a: 2 -> 0.", text)

    def test_a_run_that_proves_nothing_is_not_a_pass(self):
        for text, why in (
                (runner(complete=False), "the deck never reached its completion line"),
                (runner(code=2), "the deck runner exited 2"),
                (runner(code=1), "the deck runner exited 1 without naming any violated rule"),
                (runner(reports=()), "the deck produced no report database"),
                (runner(ran=()),
                 "lists no rule, so nothing shows that one ran. The run is undecidable, which is "
                 "not a pass. The runner has to list in the report every rule it ran, also those "
                 "without a marker."),
                (runner(reports=("a.lyrdb", "b.lyrdb")),
                 "the deck left 2 report databases (a.lyrdb, b.lyrdb) where one is expected")):
            with self.subTest(why=why):
                for left in (self.base / "run").glob("*"):
                    left.unlink()
                self.put(FIXED, text)
                message = self.refused()
                self.assertIn(why, message)
                self.assertIn("undecidable, which is not a pass", message)


if __name__ == "__main__":
    unittest.main()
