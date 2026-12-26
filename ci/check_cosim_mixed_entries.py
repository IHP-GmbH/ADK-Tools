#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 IHP GmbH
"""The simulator a mixed run starts in this image is one chiplet-cosim was tested with.

chiplet-cosim starts a mixed run (Verilog together with SPICE) only on an engine
its capability table holds an entry of kind ``mixed`` for. This check asks the
installed chiplet-cosim whether the image's engine, named by the COSIM_* paths,
is one, by the comparison that refuses a run.

It fails when no entry's engine is the image's, and when a compiled device model
or a model file the matching entry was tested with is missing. A model file that
is there with other bytes is printed as a note: such a run starts, and its
result says that these model files are new.

Usage:
    check_cosim_mixed_entries.py
    check_cosim_mixed_entries.py --self-test    (fake data; needs no chiplet-cosim)
Exit 0 when the image's engine is a tested one, 1 when not, 2 on usage.
"""
import argparse
import os
import pathlib
import sys
import tempfile
import types
from unittest import mock


def read(environ, work):
    """What chiplet-cosim says of each mixed entry in this image: (id, the engine's
    differences, missing files, changed model files), each a list of lines."""
    from chiplet_cosim.cosim_capability import (compiled_models_missing, engine_differences,
                                                load_table, model_files_changed,
                                                model_files_missing)
    from chiplet_cosim.mixed_case import roots_from
    from chiplet_cosim.mixed_run import Refused, engine_context

    table, wrong = load_table()
    if wrong is not None:
        sys.exit("FAIL chiplet-cosim's list of tested engines cannot be read: %s" % (wrong.detail,))
    try:
        engine = engine_context(environ, work)
    except Refused as exc:
        sys.exit("FAIL the simulator of a mixed run cannot be read in this image: %s" % (exc.detail,))
    roots = roots_from(environ)
    return [(entry["id"], engine_differences(entry, engine),
             ["compiled device model missing from this image: " + line
              for line in compiled_models_missing(entry, roots)]
             + ["model file missing from this image: " + line
                for line in model_files_missing(entry, roots)],
             model_files_changed(entry, roots))
            for entry in table.entries if entry["kind"] == "mixed"]


def judge(entries):
    """The lines to print, and whether the image's engine is a tested one."""
    if not entries:
        return ["FAIL chiplet-cosim's list has no tested engine for mixed runs"], False
    for name, differences, missing, changed in entries:
        if differences:
            continue
        notes = ["note %s: model file not the one of a tested run: %s; a run with it gets the mark, "
                 "not a refusal" % (name, line) for line in changed]
        if missing:
            return ["FAIL %s: %s" % (name, line) for line in missing] + notes, False
        return notes + ["mixed simulation: the simulator of this image is the tested one '%s', "
                        "%d model file note(s)" % (name, len(notes))], True
    return ["FAIL %s: %s" % (name, line) for name, differences, _, _ in entries
            for line in differences] + [
        "FAIL no engine in chiplet-cosim's list of tested ones is the one of this image"], False


def self_test():
    problems = []

    def expect(name, ok):
        print("%s %s" % ("ok  " if ok else "FAIL", name))
        if not ok:
            problems.append(name)

    lines, good = judge([("one", [], [], [])])
    expect("the tested engine passes", good and lines == [
        "mixed simulation: the simulator of this image is the tested one 'one', 0 model file note(s)"])
    lines, good = judge([("one", ["ngspice: a, tested with b"], [], []), ("two", [], [], [])])
    expect("one matching entry is enough, and only it is named",
           good and len(lines) == 1 and "'two'" in lines[0])
    lines, good = judge([("one", ["ngspice: a", "stdbuf: c"], [], []), ("two", ["cocotb: d"], [], [])])
    expect("no matching entry fails and names every part that differs", not good and lines[:3] == [
        "FAIL one: ngspice: a", "FAIL one: stdbuf: c", "FAIL two: cocotb: d"] and len(lines) == 4)
    lines, good = judge([("one", [], ["psp103"], ["a.lib"])])
    expect("a missing file fails", not good and lines[0] == "FAIL one: psp103")
    lines, good = judge([("one", [], [], ["a.lib", "b.lib"])])
    expect("a changed model file is a note and passes",
           good and lines[0].startswith("note one: ") and lines[-1].endswith("2 model file note(s)"))
    lines, good = judge([])
    expect("a table without a mixed entry fails", not good and len(lines) == 1)

    class Refused(Exception):
        detail = "COSIM_IVERILOG not set"

    def refuse(environ, work):
        raise Refused()

    def reading(wrong=None, engine_context=lambda environ, work: ("engine", environ, work)):
        """read() on a stand-in package that answers with what it was asked."""
        table = types.SimpleNamespace(entries=[{"id": "g", "kind": "gate"}, {"id": "m", "kind": "mixed"}])
        say = lambda word: lambda entry, got: ["%s %s %s" % (word, entry["id"], got[0])]
        modules = {"chiplet_cosim": types.ModuleType("chiplet_cosim")}
        for name, names in (
                ("cosim_capability", {"load_table": lambda: (table, wrong),
                                      "engine_differences": say("differs"),
                                      "compiled_models_missing": say("compiled"),
                                      "model_files_missing": say("missing"),
                                      "model_files_changed": say("changed")}),
                ("mixed_case", {"roots_from": lambda environ: ("roots", environ)}),
                ("mixed_run", {"Refused": Refused, "engine_context": engine_context})):
            modules["chiplet_cosim." + name] = types.SimpleNamespace(**names)
        with mock.patch.dict(sys.modules, modules):
            try:
                return read({}, "work")
            except SystemExit as exc:
                return exc.code

    expect("only mixed entries are read, the engine against the engine and files against the roots",
           reading() == [("m", ["differs m engine"],
                          ["compiled device model missing from this image: compiled m roots",
                           "model file missing from this image: missing m roots"],
                          ["changed m roots"])])
    expect("a table that cannot be read stops with its reason",
           str(reading(wrong=types.SimpleNamespace(detail="not JSON"))).endswith("cannot be read: not JSON"))
    expect("an engine that cannot be read stops with its reason",
           str(reading(engine_context=refuse)).endswith("in this image: COSIM_IVERILOG not set"))

    print("%d problem(s)" % len(problems))
    return 1 if problems else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--self-test", action="store_true")
    if parser.parse_args(argv).self_test:
        return self_test()
    with tempfile.TemporaryDirectory() as work:
        lines, good = judge(read(os.environ, pathlib.Path(work)))
    print("\n".join(lines))
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
