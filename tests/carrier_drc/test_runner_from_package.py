# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 IHP GmbH
"""adk-verify-carrier-drc starts the DRC runner the PDK's technology package names.

The PDK here keeps its runner where IntM4TM2 does not. The first case also puts
a runner that finds nothing at IntM4TM2's path: a gate that still took the fixed
path would read clean on the planted marker.

Usage: python3 -B -m unittest discover -s tests/carrier_drc
"""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

from carrier_gate import load, put_klayout_on_path, runner

FIXED = "libs.tech/klayout/tech/drc/run_drc.py"
NAMED = "drc/check.py"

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

    def package(self, drc, **version):
        return self.put("libs.tech/adk/technology.json",
                        json.dumps({**(version or {"schema_version": "1.5"}), "drc": drc}))

    def gate(self, *more):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.drc.main([
                "--gds", str(self.gds), "--baseline", str(self.baseline), "--pdk-root",
                str(self.pdk), "--interconnect-root", str(self.base / "ixn"), "--run-dir",
                str(self.base / "run"), *more])
        return code, out.getvalue()

    def clear_run(self):
        """The gate refuses a run folder that holds a report."""
        for left in (self.base / "run").glob("*"):
            left.unlink()

    def refused(self, *more):
        with self.assertRaises(SystemExit) as stop:
            self.gate(*more)
        self.assertIsInstance(stop.exception.code, str)
        return stop.exception.code

    def test_the_named_runner_is_the_one_that_runs(self):
        self.put(FIXED, runner())
        named = self.put(NAMED, runner(["W.1"]))
        self.package({"runner": NAMED})
        code, text = self.gate()
        self.assertEqual(code, 1)
        self.assertIn(f"  deck    : {named}\n", text)
        self.assertIn("NEW       W.1: 1 marker(s), not in the baseline", text)

    def test_a_clean_carrier_of_that_pdk_passes(self):
        self.put(NAMED, runner())
        self.package({"runner": NAMED})
        code, text = self.gate()
        self.assertEqual(code, 0)
        self.assertIn("carrier DRC OK", text)

    def test_a_pdk_without_a_package_runs_the_fixed_path(self):
        fixed = self.put(FIXED, runner(["M1.a"]))
        code, text = self.gate()
        self.assertEqual(code, 1)
        self.assertIn(f"  deck    : {fixed}\n", text)

    def test_a_package_naming_no_runner_is_refused(self):
        self.put(FIXED, runner())
        for drc in (None, {}, {"runner": ""}, {"runner": None}, []):
            with self.subTest(drc=drc):
                package = self.package(drc)
                self.assertEqual(self.refused(), (
                    f"carrier DRC: the technology package {package} names no DRC runner "
                    f"(drc.runner), so there is no deck to run. "
                    f"Name the kit's runner there."))

    def test_an_unreadable_package_is_refused(self):
        self.put(FIXED, runner())
        package = self.put("libs.tech/adk/technology.json", "{")
        self.assertTrue(self.refused().startswith(
            f"carrier DRC: the technology package is missing or unreadable ({package}): "))
        for text in ("[]", "null", "5"):
            with self.subTest(text=text):
                package.write_text(text)
                self.assertIn("states no schema_version", self.refused())

    def test_a_package_of_another_version_is_refused_before_the_deck_runs(self):
        self.put(NAMED, runner())
        for version, why in (
                ({"schema_version": "2.0"},
                 "states schema_version 2.0, and this command reads version 1. Use a release of "
                 "ADK-Tools that reads version 2, or a release of the kit whose package states "
                 "version 1."),
                ({"schema_version": "0.9"},
                 "states schema_version 0.9, and this command reads version 1. Use a release of "
                 "ADK-Tools that reads version 0, or a release of the kit whose package states "
                 "version 1."),
                ({"schema_version": "10.1"},
                 "states schema_version 10.1, and this command reads version 1. Use a release of "
                 "ADK-Tools that reads version 10, or a release of the kit whose package states "
                 "version 1."),
                ({"schema": "technology-package"},
                 "states no schema_version, so its format is not known. This command reads "
                 "version 1. Add the version the package was written for, for example "
                 '"schema_version": "1.5".'),
                *(({"schema_version": value},
                   f"states schema_version {shown}. It has to be two or three whole numbers "
                   'with dots, in quotes, such as "1.5". This command reads version 1.')
                  for value, shown in ((1.5, "1.5"), (None, "null"), ("1", '"1"'), ("one", '"one"'),
                                       ("1.5 ", '"1.5 "'), ("1.5.0.1", '"1.5.0.1"'),
                                       ("1.\u0665", '"1.\\u0665"')))):
            with self.subTest(version=version):
                package = self.package({"runner": NAMED}, **version)
                self.assertEqual(self.refused(),
                                 f"carrier DRC: the technology package {package} {why}")
                self.assertFalse((self.base / "run").exists())

    def test_every_version_1_is_read(self):
        self.put(NAMED, runner())
        for version in ("1.0", "1.5", "1.6", "1.12", "1.5.2"):
            with self.subTest(version=version):
                self.package({"runner": NAMED}, schema_version=version)
                self.clear_run()
                self.assertEqual(self.gate()[0], 0)

    def test_a_package_that_is_a_broken_link_is_refused(self):
        self.put(FIXED, runner())
        package = self.package({})
        package.unlink()
        package.symlink_to(self.base / "gone.json")
        self.assertIn("the technology package is missing or unreadable", self.refused())

    def test_a_runner_outside_the_pdk_is_refused(self):
        outside = self.base / "outside.py"
        outside.write_text(runner())
        self.put("drc/link.py", "").unlink()
        (self.pdk / "drc" / "link.py").symlink_to(outside)
        inside = str(self.put(NAMED, runner()))
        for named in ("../outside.py", str(outside), "drc/link.py", inside,
                      "drc/../" + NAMED):
            with self.subTest(named=named):
                self.package({"runner": named})
                step = "" if named == "drc/link.py" else (
                    ". Give its path relative to the PDK, without '..'.")
                said = self.refused()
                self.assertIn(f"names the DRC runner {named}, which is not a path inside the PDK "
                              f"{self.pdk}", said)
                self.assertTrue(said.endswith(f"{self.pdk}{step}"), said)

    def test_a_rule_deck_folder_outside_the_pdk_is_refused(self):
        """Its values decide which markers are left out of the count, so the
        check stops before the deck runs."""
        values = json.dumps({"rules": {"Padc_b": 40, "Padc_e": 75}})
        outside = self.base / "outside"
        outside.mkdir()
        (outside / "interposer_tech_default.json").write_text(values)
        inside = self.put("drc/rules/interposer_tech_default.json", values).parent
        (self.pdk / "drc" / "link").symlink_to(outside)
        self.put(NAMED, runner(["Padc.b"]))
        for named in ("../outside", str(outside), "drc/link", str(inside), "drc/../drc/rules"):
            with self.subTest(named=named):
                package = self.package({"runner": NAMED, "deck_folder": named})
                step = "" if named == "drc/link" else (
                    ". Give its path relative to the PDK, without '..'.")
                self.assertEqual(self.refused(), (
                    f"carrier DRC: the technology package {package} names the rule deck folder "
                    f"{named}, which is not a path inside the PDK {self.pdk}{step}"))
                self.assertFalse((self.base / "run").exists())

    def test_a_missing_runner_is_refused_by_its_path(self):
        self.put(FIXED, runner())
        self.package({"runner": NAMED})
        self.assertEqual(self.refused(), f"carrier DRC: PDK DRC runner not found: "
                                         f"{self.pdk / NAMED}")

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
            self.gds, self.drc.rule_deck_folder(self.pdk), self.base / "ixn")[0]
        self.assertEqual(delegated(), {"Padc.b", "Padc.e"})
        for drc in ({"runner": NAMED, "deck_folder": "drc/rules"}, {"runner": NAMED}):
            with self.subTest(drc=drc):
                self.package(drc)
                self.assertEqual(delegated(), set())
        self.package({"runner": NAMED, "deck_folder": "drc/rules"})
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
        # Nor does an update of the baseline write a count for it.
        self.clear_run()
        self.assertEqual(self.gate("--update-baseline")[0], 0)
        self.assertEqual(json.loads(self.baseline.read_text()),
                         {"expected": {"Padc.e": {"count": 3}}})

    def test_a_rule_of_the_baseline_that_did_not_run_is_not_a_pass(self):
        """Its count would read as an improvement to 0, and an update of the
        baseline would drop it."""
        self.package({"runner": NAMED})
        self.put(NAMED, runner(["W.1"], ran=("W.1",)))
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
                    self.clear_run()
                    self.assertEqual(self.refused(*more), f"carrier DRC: {why}")
                    self.assertEqual(self.baseline.read_text(), text)

    def test_a_rule_that_ran_and_found_less_is_an_improvement(self):
        self.package({"runner": NAMED})
        self.put(NAMED, runner(["W.1"]))
        self.baseline.write_text(json.dumps({"expected": {"W.1": {"count": 1},
                                                          "M1.a": {"count": 2}}}))
        code, text = self.gate()
        self.assertEqual(code, 0)
        self.assertIn("IMPROVED  M1.a: 2 -> 0.", text)

    def test_a_rule_held_at_zero_stays_in_the_baseline(self):
        """It passes without a word while it finds nothing, a marker fails the
        gate, and an update keeps the rule and its note."""
        self.package({"runner": NAMED})
        held = {"expected": {"W.1": {"count": 0, "why": "none left"}}}
        self.baseline.write_text(json.dumps(held))
        self.put(NAMED, runner(ran=("W.1",)))
        code, text = self.gate()
        self.assertEqual(code, 0)
        self.assertNotIn("IMPROVED", text)
        self.clear_run()
        self.assertEqual(self.gate("--update-baseline")[0], 0)
        self.assertEqual(json.loads(self.baseline.read_text()), held)
        self.clear_run()
        self.put(NAMED, runner(["W.1"]))
        code, text = self.gate()
        self.assertEqual(code, 1)
        self.assertIn("WORSE     W.1: 0 -> 1", text)

    def test_a_run_that_proves_nothing_is_not_a_pass(self):
        self.package({"runner": NAMED})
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
                self.clear_run()
                self.put(NAMED, text)
                message = self.refused()
                self.assertIn(why, message)
                self.assertIn("undecidable, which is not a pass", message)


if __name__ == "__main__":
    unittest.main()
