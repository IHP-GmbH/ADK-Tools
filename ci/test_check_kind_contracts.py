#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 IHP GmbH
"""The exec and decks frames of check_kind_contracts.py, on the host.

packaging-flow's key module is stood in for by the few functions the frame
calls, so the frame's own reading of argv[0] is what is under test: a tool's
binary, the venv's python as the python row's tree names it with a script
row's binary after it, a sh wrapper that runs the venv's python, and a
console script that pip or uv starts through #!/bin/sh, a command that a
role a run may leave out puts behind /usr/bin/env, and the rule files a kind
names or fails to name. The tools are sh scripts that answer as the real ones do.

Usage: python3 -B ci/test_check_kind_contracts.py [-v]
"""
import contextlib
import inspect
import io
import sys
import tempfile
import types
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


def stub_packaging_flow():
    """packaging_flow.verification.{key, kinds, registry}, as far as the frame reads them."""
    key = types.ModuleType("packaging_flow.verification.key")

    def tool_paths(table, names):
        rows = {entry["name"]: entry for entry in table["tools"]}
        return {name: Path(rows[name]["binary"] or rows[name]["path"]) if name in rows else None
                for name in sorted(set(names))}

    def tool_places(table, names):
        rows = {entry["name"]: entry for entry in table["tools"]}
        return {name: {"path": Path(rows[name]["path"]) if rows[name]["path"] else None,
                       "binary": Path(rows[name]["binary"]) if rows[name]["binary"] else None}
                if name in rows else None for name in sorted(set(names))}

    def builder_keywords(builder, places):
        return ({"tool_places": places}
                if "tool_places" in inspect.signature(builder).parameters else {})

    key.tool_paths = tool_paths
    key.tool_places = tool_places
    key.builder_keywords = builder_keywords
    key.tool_resolved = lambda entry: True
    key.shipped = lambda ref: ref
    key.entry_variables = lambda entry, env: {}
    key.Unresolved = type("Unresolved", (), {"__init__": lambda self, why: setattr(
        self, "why", why)})
    kinds = types.ModuleType("packaging_flow.verification.kinds")
    registry = types.ModuleType("packaging_flow.verification.registry")
    registry.ORIGINS = ("run_here",)
    verification = types.ModuleType("packaging_flow.verification")
    verification.key, verification.kinds = key, kinds
    sys.modules.update({"packaging_flow": types.ModuleType("packaging_flow"),
                        "packaging_flow.verification": verification,
                        "packaging_flow.verification.key": key,
                        "packaging_flow.verification.kinds": kinds,
                        "packaging_flow.verification.registry": registry})


stub_packaging_flow()
sys.path.insert(0, str(HERE))
import check_kind_contracts as ckc  # noqa: E402

# The venv's python: -V, -c and a script's --help, each answered as python does.
PYTHON = """#!/bin/sh
case "$1" in
  -V) echo "Python 3.12.3" ;;
  -c) [ -n "$FAIL_IMPORT" ] && exit 1; exit 0 ;;
  *) [ "$2" = --help ] && echo "usage: $(basename "$1") [-h]" ;;
esac
"""


def executable(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)
    return path


def row(name, binary, path=None):
    return {"name": name, "binary": str(binary) if binary else None,
            "path": str(path) if path else None}


def role(name, optional=False):
    return types.SimpleNamespace(name=name, optional=optional)


def kind(tools, argv):
    entry = types.SimpleNamespace(tools=tuple(tools), options=(), roles=(),
                                  argv_builder=lambda *args, **kwargs: [str(a) for a in argv])
    return types.SimpleNamespace(ENTRY=entry)


class Answer(unittest.TestCase):
    def test_a_tool_gets_tool_env_as_its_whole_environment(self):
        self.assertEqual(ckc.TOOL_ENV, {"PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(ckc.answer(["/usr/bin/env"]), (0, "PYTHONDONTWRITEBYTECODE=1"))


class Shebang(unittest.TestCase):
    """A console script whose #! line would be over 127 bytes, or whose
    interpreter path holds a space, starts as pip and uv write it: #!/bin/sh,
    then a line that execs the interpreter."""
    EXEC_LINE = "'''exec' {} \"$0\" \"$@\""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def script(self, second_line, first_line="#!/bin/sh"):
        path = self.folder / "assembly-lvs"
        path.write_text(f"{first_line}\n{second_line}\n' '''\nimport sys\n")
        return path

    def test_a_long_path_is_read_bare(self):
        python = "/x/" + "long/" * 30 + "venv/bin/python"
        self.assertGreater(len(python), 127)
        self.assertEqual(ckc.shebang(self.script(self.EXEC_LINE.format(python))),
                         ([python], None))

    def test_a_path_with_a_space_is_read_unquoted(self):
        for quoted in ('"/a b/python"', "'/a b/python'"):
            with self.subTest(quoted=quoted):
                self.assertEqual(ckc.shebang(self.script(self.EXEC_LINE.format(quoted))),
                                 (["/a b/python"], None))

    def test_anything_else_keeps_the_hash_bang_line(self):
        cases = {"a plain sh script": ("echo hi", "#!/bin/sh"),
                 "another interpreter": (self.EXEC_LINE.format("/py"), "#!/bin/bash"),
                 "sh with an argument": (self.EXEC_LINE.format("/py"), "#!/bin/sh -e"),
                 "a relative interpreter": (self.EXEC_LINE.format("python3"), "#!/bin/sh"),
                 "interpreter options": ("'''exec' /py -s \"$0\" \"$@\"", "#!/bin/sh")}
        for what, (second, first) in cases.items():
            with self.subTest(what=what):
                words = first[2:].split(" ", 1)
                self.assertEqual(ckc.shebang(self.script(second, first)), (words, None))


class ExecFrame(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.venv = base / "venv"
        self.python = executable(self.venv / "bin" / "python3", PYTHON)
        # The row's binary is the system interpreter by realpath, not the venv's.
        self.system_python = executable(base / "usr" / "bin" / "python3.12", PYTHON)
        self.drc = base / "pdk" / "drc"
        self.script = self.drc / "run_drc.py"
        self.drc.mkdir(parents=True)
        self.script.write_text("# no #! line, no exec bit\n")
        self.wrapper = executable(base / "bin" / "adk-drc",
                                  f'#!/bin/sh\nexec "{self.python}" run_drc.py "$@"\n')
        # The carrier DRC gate: a script the venv's python runs, which starts
        # the PDK's KLayout runners under the interpreter it runs in.
        self.carrier = base / "store" / "adk-verify-carrier-drc"
        self.carrier.parent.mkdir(parents=True)
        self.carrier.write_text("# run under python\n")
        self.table = {"tools": [
            row("adk-drc", self.wrapper, base / "adk"),
            row("adk-verify-carrier-drc", self.carrier),
            row("intm4tm2-run-drc", self.script, self.drc),
            row("klayout", executable(base / "kl" / "klayout", "#!/bin/sh\necho KLayout 0.30.6\n")),
            row("klayout-python", base / "dbcore.so", base / "klayout"),
            row("python", self.system_python, self.venv),
        ]}

    def frame(self, shipped, table=None):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            red = ckc.exec_frame(shipped, table or self.table)
        return red, out.getvalue()

    def test_a_script_under_the_venvs_python_answers_both_flags(self):
        red, out = self.frame({("system.drc", "run_here"): kind(
            ("python", "intm4tm2-run-drc"), [self.python, self.script, "--path", "x"])})
        self.assertEqual(red, 0, out)
        self.assertIn(f"python {self.python} -V: rc 0: Python 3.12.3", out)
        self.assertIn(f"intm4tm2-run-drc {self.python} {self.script} --help: rc 0: usage:", out)

    def test_an_unkeyed_script_under_the_venvs_python_answers_the_interpreters_flag(self):
        red, out = self.frame({("system.terminal_map", "run_here"): kind(
            ("python", "klayout-python"), [self.python, "/x/observe_terminals.py"])})
        self.assertEqual(red, 0, out)
        self.assertIn(f"klayout-python {self.python} -c \"import klayout.db\": rc 0", out)

    def test_the_wrapper_answers_and_its_venv_imports_klayout(self):
        red, out = self.frame({("assembly.drc", "run_here"): kind(
            ("adk-drc", "klayout-python"), [self.wrapper, "--path", "x"])})
        self.assertEqual(red, 0, out)
        self.assertIn(f"adk-drc {self.wrapper} --help: rc 0: usage: run_drc.py", out)
        self.assertIn(f"klayout-python {self.python} -c", out)

    def test_the_venvs_python_is_no_tool_of_a_kind_that_does_not_key_python(self):
        red, out = self.frame({("system.drc", "run_here"): kind(
            ("intm4tm2-run-drc",), [self.python, self.script])})
        self.assertEqual(red, 1, out)
        self.assertIn("is no one tool it keys", out)

    def test_a_script_under_the_rows_binary_answers_both_flags(self):
        """argv[0] as the row's binary is the system interpreter; a keyed
        script after it is still asked its flag, under that interpreter."""
        red, out = self.frame({("interposer.drc", "run_here"): kind(
            ("python", "intm4tm2-run-drc"), [self.system_python, self.script, "--gds", "x"])})
        self.assertEqual(red, 0, out)
        self.assertIn(f"python {self.system_python} -V: rc 0: Python 3.12.3", out)
        self.assertIn(f"intm4tm2-run-drc {self.system_python} {self.script} --help: rc 0", out)

    def test_a_builder_that_declares_tool_places_is_handed_them(self):
        """system.drc names the venv's python from the python row's place."""
        def argv(inputs, outputs, options, tools, *, variables, tool_places):
            return [str(tool_places["python"]["path"] / "bin" / "python3"),
                    str(tools["intm4tm2-run-drc"]), "--path", "x"]
        entry = types.SimpleNamespace(tools=("python", "intm4tm2-run-drc"), options=(), roles=(),
                                      argv_builder=argv)
        red, out = self.frame({("system.drc", "run_here"): types.SimpleNamespace(ENTRY=entry)})
        self.assertEqual(red, 0, out)
        self.assertIn(f"intm4tm2-run-drc {self.python} {self.script} --help: rc 0", out)

    def test_a_builder_is_handed_a_value_for_each_option_its_kind_names(self):
        """assembly.drc puts the adapters it reads from its options on the command."""
        def argv(inputs, outputs, options, tools, *, variables):
            return [str(tools["adk-drc"]), "--interposer-adapter", options["interposer_adapter"]]
        for named, reds in ((("interposer_adapter",), 0), ((), 1)):
            with self.subTest(named=named):
                entry = types.SimpleNamespace(tools=("adk-drc", "klayout-python"), options=named,
                                              roles=(), argv_builder=argv)
                red, out = self.frame({("assembly.drc", "run_here"):
                                       types.SimpleNamespace(ENTRY=entry)})
                self.assertEqual(red, reds, out)
                self.assertEqual("its argv builder raised KeyError" in out, bool(reds), out)

    def registry_kind(self, argv=None):
        """assembly.drc: a run on a carrier with its own adapters gives a role
        more, and the builder then sets one variable for the runner."""
        def built(inputs, outputs, options, tools, *, variables):
            command = [str(tools["adk-drc"]), "--path", str(inputs["complete_gds"])]
            placed = inputs.get("adapter_registry")
            return command if placed is None else [
                "/usr/bin/env", f"ADK_REGISTRY_DIR={placed}", *command]
        entry = types.SimpleNamespace(
            tools=("adk-drc", "klayout-python"), options=(), argv_builder=argv or built,
            roles=(role("complete_gds"), role("adapter_registry", optional=True)))
        return {("assembly.drc", "run_here"): types.SimpleNamespace(ENTRY=entry)}

    def test_a_role_a_run_may_leave_out_is_tried_with_and_without(self):
        red, out = self.frame(self.registry_kind())
        self.assertEqual(red, 0, out)
        self.assertIn(f"exec: assembly.drc adk-drc {self.wrapper} --help: rc 0: usage:", out)
        self.assertIn("exec: assembly.drc with adapter_registry adk-drc /usr/bin/env "
                      f"ADK_REGISTRY_DIR=/nonexistent/inputs/adapter_registry {self.wrapper} "
                      "--help: rc 0: usage:", out)

    def test_each_of_the_two_commands_can_be_red_alone(self):
        def without(inputs, outputs, options, tools, *, variables):
            return [str(tools["adk-drc"]) if "adapter_registry" in inputs else "/x/other"]

        def given(inputs, outputs, options, tools, *, variables):
            return ["/usr/bin/env", "A=b", "/x/other"] if "adapter_registry" in inputs else [
                str(tools["adk-drc"])]
        for argv, line in ((without, "exec: assembly.drc: argv[0] '/x/other' is no one tool"),
                           (given, "exec: assembly.drc with adapter_registry: argv[0] '/x/other' "
                                   "is no one tool")):
            with self.subTest(line=line):
                red, out = self.frame(self.registry_kind(argv))
                self.assertEqual(red, 1, out)
                self.assertIn(line, out)

    def test_a_role_that_changes_nothing_is_not_asked_twice(self):
        red, out = self.frame(self.registry_kind(
            lambda inputs, *args, **kwargs: [str(self.wrapper)]))
        self.assertEqual(red, 0, out)
        self.assertEqual(out.count("--help"), 1, out)

    def test_a_setter_with_no_program_after_it_is_red(self):
        red, out = self.frame(self.registry_kind(
            lambda inputs, *args, **kwargs: ["/usr/bin/env", "A=b"]))
        self.assertEqual(red, 2, out)
        self.assertIn("argv[0] None is no one tool it keys", out)

    def test_a_wrapper_with_no_python_row_is_red(self):
        table = {"tools": [r for r in self.table["tools"] if r["name"] != "python"]}
        red, out = self.frame({("assembly.drc", "run_here"): kind(
            ("adk-drc", "klayout-python"), [self.wrapper])}, table)
        self.assertEqual(red, 1, out)
        self.assertIn("no python row to name the venv by -> red", out)

    def test_a_script_flag_that_fails_is_red(self):
        executable(self.python, PYTHON.replace(
            '*) [ "$2" = --help ] && echo "usage: $(basename "$1") [-h]" ;;', '*) exit 3 ;;'))
        red, out = self.frame({("system.drc", "run_here"): kind(
            ("python", "intm4tm2-run-drc"), [self.python, self.script])})
        self.assertEqual(red, 1, out)
        self.assertIn(f"intm4tm2-run-drc {self.python} {self.script} --help: rc 3", out)


    def carrier_kind(self):
        """interposer.drc keys no klayout-python; its script's runners need klayout.db."""
        return {("interposer.drc", "run_here"): kind(
            ("adk-verify-carrier-drc", "klayout", "python"),
            [self.python, self.carrier, "--gds", "x"])}

    def test_a_carrier_script_starts_its_runners_under_an_interpreter_that_imports_klayout(self):
        red, out = self.frame(self.carrier_kind())
        self.assertEqual(red, 0, out)
        self.assertIn(f"exec: interposer.drc adk-verify-carrier-drc starts its KLayout runners "
                      f"under {self.python}: {self.python} -c \"import klayout.db\": rc 0", out)

    def test_a_carrier_script_under_an_interpreter_without_klayout_is_red(self):
        executable(self.python, PYTHON.replace(
            '-c) [ -n "$FAIL_IMPORT" ] && exit 1; exit 0 ;;',
            "-c) echo \"ModuleNotFoundError: No module named 'klayout'\"; exit 1 ;;"))
        red, out = self.frame(self.carrier_kind())
        self.assertEqual(red, 1, out)
        self.assertIn("-c \"import klayout.db\": rc 1: ModuleNotFoundError: "
                      "No module named 'klayout' -> red", out)


class Decks(unittest.TestCase):
    """Every kind that runs here answers for its rule files in one line or more."""

    def setUp(self):
        held = ckc.os.environ.get("X_PDK_ROOT")
        self.assertIsNone(held)
        ckc.os.environ["X_PDK_ROOT"] = "/pdks"
        self.addCleanup(ckc.os.environ.pop, "X_PDK_ROOT", None)

    def frame(self, variables=("X_PDK_ROOT",), origin="run_here", **module):
        entry = types.SimpleNamespace(variables=variables)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            red = ckc.decks({("a.drc", origin): types.SimpleNamespace(ENTRY=entry, **module)})
        return red, out.getvalue()

    def test_each_rule_file_has_its_line(self):
        for module in ({"file_sets": lambda root: [("p/one", ["a", "b"]), ("p/two", ["a"])]},
                       {"deck_files": lambda folder: ["a", "b"], "DECK_FOLDER": ("p",),
                        "DECK": "p/one"}):
            with self.subTest(module=sorted(module)):
                red, out = self.frame(**module)
                self.assertEqual(red, 0, out)
                self.assertIn("decks: a.drc p/one below $X_PDK_ROOT: 2 files", out)

    def test_one_that_does_not_resolve_is_red(self):
        red, out = self.frame(file_sets=lambda root: [
            ("p/one", ["a"]), ("p/two", ckc.key.Unresolved("no such file"))])
        self.assertEqual(red, 1, out)
        self.assertIn("decks: a.drc p/two below $X_PDK_ROOT: no such file -> red", out)

    def test_a_kind_this_check_cannot_read_is_red(self):
        """Its entry names a PDK root, and nothing the check knows names its files."""
        def raises(root):
            raise AttributeError("moved")
        cases = {"a.drc: reads $X_PDK_ROOT, and has neither file_sets nor deck_files": {},
                 "a.drc: deck_files with no DECK_FOLDER": {"deck_files": lambda folder: ["a"]},
                 "a.drc: names no rule file": {"file_sets": lambda root: []},
                 "a.drc p/one below $X_PDK_ROOT: 0 files":
                 {"file_sets": lambda root: [("p/one", [])]},
                 "a.drc: its rule files cannot be asked for, AttributeError: moved":
                 {"file_sets": raises}}
        for line, module in cases.items():
            with self.subTest(line=line):
                red, out = self.frame(**module)
                self.assertEqual(red, 1, out)
                self.assertIn(f"decks: {line} -> red", out)

    def test_rule_files_without_one_pdk_root_in_the_entry_are_red(self):
        for variables in ((), ("X_PDK_ROOT", "Y_PDK_ROOT")):
            with self.subTest(variables=variables):
                red, out = self.frame(variables, file_sets=lambda root: [("p/one", ["a"])])
                self.assertEqual(red, 1, out)
                self.assertIn("its entry names", out)

    def test_an_unset_root_is_red(self):
        del ckc.os.environ["X_PDK_ROOT"]
        red, out = self.frame(file_sets=lambda root: [("p/one", ["a"])])
        self.assertEqual(red, 1, out)
        self.assertIn("decks: a.drc: $X_PDK_ROOT is unset -> red", out)

    def test_a_kind_with_no_pdk_root_says_so(self):
        red, out = self.frame(("DEVSHELL",))
        self.assertEqual((red, out), (0, "decks: a.drc: reads no PDK root\n"))

    def test_a_declared_kind_runs_no_rules(self):
        self.assertEqual(self.frame((), origin="declared"), (0, ""))


class OlderPackagingFlow(unittest.TestCase):
    def test_a_key_without_builder_keywords_is_refused_by_name(self):
        """An older packaging-flow has no builder_keywords: one FAIL line
        names the missing key, instead of a red per kind."""
        held = ckc.key.builder_keywords
        del ckc.key.builder_keywords
        self.addCleanup(setattr, ckc.key, "builder_keywords", held)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = ckc.main(["--table", "/nonexistent"])
        self.assertEqual(rc, 1)
        self.assertEqual(out.getvalue().splitlines(), [
            "kind contracts: FAIL, packaging-flow has no key.builder_keywords, which the "
            "exec frame hands argv builders by; pin a packaging-flow ref that carries it"])


class Wrapper(unittest.TestCase):
    def test_every_drc_row_has_a_version_flag(self):
        for tool in ("adk-drc", "adk-verify-carrier-drc", "intm4tm2-run-drc", "python"):
            with self.subTest(tool=tool):
                self.assertIn(tool, ckc.VERSION_FLAGS)

    def test_adk_drc_execs_the_venvs_python(self):
        """VENV_WRAPPERS names adk-drc because bin/adk-drc runs the venv's python."""
        text = (HERE.parent / "bin" / "adk-drc").read_text()
        self.assertTrue(text.startswith("#!/bin/sh\n"))
        self.assertIn('exec "${ADK_TOOLS:-/opt/adk-tools}/venv/bin/python3"', text)
        self.assertEqual(ckc.VENV_PYTHON, Path("bin", "python3"))


if __name__ == "__main__":
    unittest.main()
