#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 IHP GmbH
"""The image has the simulator that chiplet-cosim's mixed runs were tested with.

chiplet-cosim starts a mixed run (Verilog together with SPICE) only when the
engine is one its capability table holds an entry for: ngspice and its code
models, Icarus and libvvp, stdbuf, the VPI modules a compiled file loads, the
interpreter, libpython and cocotb, and ngspice's init template. This check asks
the installed chiplet-cosim, in the image, whether that holds for every entry
of kind ``mixed``. The comparison is chiplet-cosim's own, the one that refuses
a run, so a build that passes here does not refuse a run for its engine.

The engine is the one the image names in COSIM_NGSPICE_PREFIX, COSIM_IVERILOG,
COSIM_LIBVVP, COSIM_STDBUF and COSIM_COCOTB_PYTHON. The models' roots come from
PDK_ROOT and COSIM_GF180_ROOT.

For each mixed entry:

  engine           a part that differs fails the check;
  compiled models  an OSDI file the entry was tested with that this image does
                   not have fails the check;
  model files      a file that is missing or differs from the tested ones is
                   printed as a note and does not fail: such a run still
                   starts, and its result says that these model files are new.

Usage:
    check_cosim_mixed_entries.py [--min-entries N]
    check_cosim_mixed_entries.py --self-test [--package]

The self-test runs on fake data. Where chiplet-cosim is installed it also holds
every name this check takes from it; --package fails where it is not installed.
Exit 0 when every entry holds, 1 when one does not, 2 on usage.
"""
import argparse
import importlib.util
import os
import pathlib
import sys
import tempfile
import types


def chiplet_cosim():
    """What this check takes from the installed package. Every name is imported
    here, so one that is gone there is an ImportError at once."""
    from chiplet_cosim.cosim_capability import (compiled_models_missing, engine_differences,
                                                load_table, model_files_changed)
    from chiplet_cosim.mixed_case import roots_from
    from chiplet_cosim.mixed_run import Refused, engine_context

    def entries():
        table, wrong = load_table()
        if wrong is not None:
            raise Unreadable("chiplet-cosim's list of tested engines cannot be read: %s"
                             % (wrong.detail,))
        return [e for e in table.entries if e["kind"] == "mixed"]

    def engine(environ, work):
        try:
            return engine_context(environ, work)
        except Refused as exc:
            raise Unreadable("the simulator of a mixed run cannot be read in this image: %s"
                             % (exc.detail,)) from None

    return types.SimpleNamespace(entries=entries, engine=engine, roots=roots_from,
                                 engine_differences=engine_differences,
                                 compiled_models_missing=compiled_models_missing,
                                 model_files_changed=model_files_changed)


class Unreadable(Exception):
    """The table or the engine cannot be read; the text says which and why."""


def check(cosim, environ, work, min_entries):
    """The lines to print and whether the image holds every mixed entry."""
    try:
        entries = cosim.entries()
        if len(entries) < min_entries:
            raise Unreadable("chiplet-cosim lists %d tested mixed engines, fewer than the %d this "
                             "image must have (--min-entries in the Dockerfile)"
                             % (len(entries), min_entries))
        engine, roots = cosim.engine(environ, work), cosim.roots(environ)
    except Unreadable as exc:
        return ["FAIL %s" % exc], False
    lines, held, notes = [], 0, 0
    for entry in entries:
        name = entry["id"]
        failures = ["FAIL %s: %s" % (name, line) for line in cosim.engine_differences(entry, engine)]
        failures += ["FAIL %s: compiled device model missing from this image: %s" % (name, line)
                     for line in cosim.compiled_models_missing(entry, roots)]
        changed = ["note %s: model file not the one of a tested run: %s; a run with it gets the mark, "
                   "not a refusal" % (name, line)
                   for line in cosim.model_files_changed(entry, roots)]
        if not failures:
            held += 1
            lines.append("ok   %s: this image has the simulator and the compiled device models "
                         "of the tested run" % name)
        notes += len(changed)
        lines += failures + changed
    lines.append("mixed simulation: %d of %d tested engines are in this image, %d model file note(s)"
                 % (held, len(entries), notes))
    return lines, held == len(entries)


def self_test(package=False):
    problems = []

    def expect(name, ok):
        print("%s %s" % ("ok  " if ok else "FAIL", name))
        if not ok:
            problems.append(name)

    def unreadable(text):
        def call(*_):
            raise Unreadable(text)
        return call

    def run(min_entries=1, ids=("one",), **got):
        """check() on a package whose functions give what ``got`` says per entry."""
        fake = types.SimpleNamespace(
            entries=lambda: [{"id": i, "kind": "mixed"} for i in ids],
            engine=lambda environ, work: "engine", roots=lambda environ: "roots",
            engine_differences=lambda e, engine: got.get("engine", {}).get(e["id"], []),
            compiled_models_missing=lambda e, roots: got.get("compiled", {}).get(e["id"], []),
            model_files_changed=lambda e, roots: got.get("models", {}).get(e["id"], []))
        for name in ("entries", "engine"):
            if name + "_raises" in got:
                setattr(fake, name, unreadable(got[name + "_raises"]))
        return check(fake, {}, None, min_entries)

    lines, good = run()
    expect("an engine that holds passes", good and lines[0].startswith("ok   one: ")
           and lines[-1] == "mixed simulation: 1 of 1 tested engines are in this image, "
                            "0 model file note(s)")
    lines, good = run(engine={"one": ["ngspice: a, not b", "stdbuf: c, not d"]})
    expect("every part of the engine that differs is named and fails",
           not good and lines[:2] == ["FAIL one: ngspice: a, not b", "FAIL one: stdbuf: c, not d"]
           and "0 of 1" in lines[-1])
    lines, good = run(compiled={"one": ["psp103"]})
    expect("a missing compiled model fails",
           not good and lines[0].endswith("missing from this image: psp103"))
    lines, good = run(models={"one": ["a.lib", "b.lib"]})
    expect("a changed model file is a note and passes",
           good and [line[:5] for line in lines[:3]] == ["ok   ", "note ", "note "]
           and lines[-1].endswith("2 model file note(s)"))
    lines, good = run(ids=("one", "two"), engine={"two": ["ngspice: a, not b"]})
    expect("one entry that does not hold fails the check, the other is still said",
           not good and lines[0].startswith("ok   one") and lines[1].startswith("FAIL two")
           and "1 of 2" in lines[-1])
    lines, good = run(min_entries=2)
    expect("too few entries fails", not good and lines == [
        "FAIL chiplet-cosim lists 1 tested mixed engines, fewer than the 2 this image must "
        "have (--min-entries in the Dockerfile)"])
    lines, good = run(ids=(), min_entries=1)
    expect("an empty table fails", not good and "lists 0 tested" in lines[0])
    lines, good = run(entries_raises="the table is bad")
    expect("a table that cannot be read fails", not good and lines == ["FAIL the table is bad"])
    lines, good = run(engine_raises="COSIM_IVERILOG not set")
    expect("an engine that cannot be read fails",
           not good and lines == ["FAIL COSIM_IVERILOG not set"])

    if package or importlib.util.find_spec("chiplet_cosim"):
        try:
            chiplet_cosim()
            gone = ""
        except ImportError as exc:
            gone = ": %s" % exc
        expect("chiplet-cosim has each name taken from it%s" % gone, not gone)
    else:
        print("--   chiplet-cosim is not installed here: the names taken from it are not checked")

    print("%d problem(s)" % len(problems))
    return 1 if problems else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--min-entries", type=int, default=1,
                        help="fail when the table has fewer mixed entries than this")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--package", action="store_true",
                        help="with --self-test: fail where chiplet-cosim is not installed")
    args = parser.parse_args(argv)
    if args.package and not args.self_test:
        parser.error("--package goes with --self-test")
    if args.self_test:
        return self_test(args.package)
    with tempfile.TemporaryDirectory() as tmp:
        lines, good = check(chiplet_cosim(), os.environ, pathlib.Path(tmp), args.min_entries)
    print("\n".join(lines))
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
