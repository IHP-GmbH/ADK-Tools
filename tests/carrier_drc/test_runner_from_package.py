# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 IHP GmbH
"""adk-verify-carrier-drc starts the DRC runner the PDK's technology package names.

The PDK here keeps its runner where IntM4TM2 does not. The first case also puts
a runner that finds nothing at IntM4TM2's path: a gate that still took the fixed
path would read clean on the planted marker.

Usage: python3 -B -m unittest discover -s tests/carrier_drc
"""
import contextlib
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[2] / "bin" / "adk-verify-carrier-drc"
FIXED = "libs.tech/klayout/tech/drc/run_drc.py"
NAMED = "drc/check.py"
COMPLETE = "DRC check complete for interposer backend layers"


def runner(rules=(), code=None, complete=True, reports=("carrier_INTERPOSER_all.lyrdb",),
           ran=("W.1", "M1.a")):
    """A deck runner that leaves ``reports`` listing the rules ``ran``, with
    one marker for each of ``rules``."""
    listed = "".join(f"<category><name>{rule}</name></category>" for rule in ran)
    items = "".join(f"<item><category>'{rule}'</category></item>" for rule in rules)
    lines = [
        "import sys", "from pathlib import Path", "args = sys.argv[1:]",
        "out = Path(args[args.index('--run_dir') + 1])",
        f"for name in {list(reports)!r}:",
        f"    (out / name).write_text({'<report-database><categories>' + listed + '</categories><items>' + items + '</items></report-database>'!r})"]
    if complete:
        lines.append(f"print({COMPLETE!r})")
    if rules:
        lines.append(f"print({'Violated rules: ' + repr(sorted(rules))!r})")
    lines.append(f"sys.exit({(1 if rules else 0) if code is None else code})")
    return "\n".join(lines) + "\n"


def load():
    loader = SourceFileLoader("adk_verify_carrier_drc_package", str(SCRIPT))
    module = module_from_spec(spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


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
        bindir = self.base / "bin"
        bindir.mkdir()
        (bindir / "klayout").write_text("#!/bin/sh\n")
        (bindir / "klayout").chmod(0o755)
        path = mock.patch.dict(os.environ, {"PATH": f"{bindir}:{os.environ.get('PATH', '')}"})
        path.start()
        self.addCleanup(path.stop)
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

    def gate(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.drc.main([
                "--gds", str(self.gds), "--baseline", str(self.baseline), "--pdk-root",
                str(self.pdk), "--interconnect-root", str(self.base / "ixn"), "--run-dir",
                str(self.base / "run")])
        return code, out.getvalue()

    def refused(self):
        with self.assertRaises(SystemExit) as stop:
            self.gate()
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
                for left in (self.base / "run").glob("*"):
                    left.unlink()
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
        self.put(NAMED, runner(["Padc.b"]))
        code, text = self.gate()
        self.assertEqual(code, 0)
        self.assertIn("  DELEGATED Padc.b, Padc.e: 1 marker(s) not counted here.", text)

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
                for left in (self.base / "run").glob("*"):
                    left.unlink()
                self.put(NAMED, text)
                message = self.refused()
                self.assertIn(why, message)
                self.assertIn("undecidable, which is not a pass", message)


if __name__ == "__main__":
    unittest.main()
