#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 IHP GmbH
"""Draws the parametric cells and the seal ring of each PDK a die is built with.

A cell a PDK cannot draw is silent: KLayout ends with exit code 0 and the cell
is empty. It can also hit only the first cell a KLayout process draws, whichever
that is, so each cell here is drawn first in a process of its own, and so is the
ring. For each root (a folder with one PDK in it, as ADK_DIE_PDK_ROOTS lists
them) this holds:

  - every cell of every library the PDK registers in KLayout has shapes at its
    default parameters, and no error text. The libraries and cells are the ones
    KLayout lists; one it has without any PDK is not looked at. A PDK that
    brings start-up macros and registers no library fails.
  - LibreLane's seal ring step draws a ring that closes around the die, the same
    one with the KLayout on PATH, whose Python is the user's, as with
    LibreLane's own. A PDK whose settings name no seal ring script is said to
    have none.

No PDK, library, cell or layer is named here, so a new PDK needs no change.

Usage: check_kit_cells.py --librelane DIR --librelane-python FILE ROOT [ROOT ...]
       check_kit_cells.py --self-test
       (DIR as ADK_NIX_LIBRELANE and FILE as ADK_NIX_LIBRELANE_PYTHON name them)
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

MACRO = Path(__file__).resolve().with_name("draw_library_cells.py")
DIE = (900, 700)  # um, wide enough for the corners of a ring
STEP = "KLayout.SealRing"
LIMIT_S = 300  # one start of KLayout or LibreLane; the longest takes some seconds


class Fault(Exception):
    """What a check found, in one line."""


def run(command, env, cwd, what):
    try:
        done = subprocess.run(command, env=env, cwd=cwd, text=True, timeout=LIMIT_S,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except subprocess.TimeoutExpired as exc:
        raise Fault(f"{what} did not end within {LIMIT_S} s") from exc
    if done.returncode:
        raise Fault(f"{what} ended with exit code {done.returncode}: {tail(done.stdout)}")
    return done.stdout


def tail(text):
    return " ".join(text.split())[-600:]


def pdk_of(root):
    """The PDK LibreLane can build with below root; a root of ours holds one."""
    held = sorted(p.parent.parent.name for p in Path(root).glob("*/libs.tech/librelane"))
    if len(held) != 1:
        raise Fault(f"holds {len(held)} PDKs LibreLane builds with ({' '.join(held)}), not one")
    return held[0]


def environment(home, **more):
    env = {k: v for k, v in os.environ.items() if k not in ("KLAYOUT_PATH", "PDK_ROOT", "PDK")}
    return {**env, "HOME": str(home), "KLAYOUT_HOME": str(Path(home, "klayout")),
            "PYTHONDONTWRITEBYTECODE": "1", **more}


# --------------------------------------------------------------- the cells


def macro(home, env, *given):
    """What draw_library_cells.py writes, and what KLayout printed beside it."""
    out = Path(home, "macro.json")
    out.unlink(missing_ok=True)
    given = [word for pair in (f"out={out}", *given) for word in ("-rd", pair)]
    said = run(["klayout", "-zz", "-nc", "-r", str(MACRO), *given], environment(home, **env), home, "KLayout")
    if not out.is_file():
        raise Fault(f"KLayout wrote no result: {tail(said)}")
    return json.loads(out.read_text(encoding="utf-8")), said


def cell_fault(library, name, home, env):
    """What is wrong with that cell as the first one a KLayout process draws, or None."""
    which = f"cell {name} of library {library}"
    try:
        (layers, error), said = macro(home, env, f"library={library}", f"cell={name}")
    except Fault as exc:
        return f"{which}: {exc}"
    return verdict(which, layers, error, said)


def verdict(which, layers, error, said):
    if error:
        return f"{which} has an error: {tail(error)}"
    return None if layers else f"{which} is empty: {tail(said) or 'KLayout printed nothing'}"


def cell_faults(root, pdk, own, home):
    """(how many cells the PDK's libraries hold, the faults); own are the
    libraries KLayout has without a PDK."""
    tech = Path(root, pdk, "libs.tech/klayout")
    env = {"KLAYOUT_PATH": f"{tech}:{tech / 'tech'}", "PDK_ROOT": str(root), "PDK": pdk}
    listed, said = macro(home, env)
    cells = [(library, name) for library, name in listed if library not in own]
    faults = [fault for cell in cells if (fault := cell_fault(*cell, home, env))]
    if not cells and any(tech.glob("**/pymacros/*.lym")):
        faults.append(f"its start-up macros register no library with a cell: {tail(said)}")
    return len(cells), faults


# ---------------------------------------------------------------- the ring


def ring_of(path):
    """{layer: [its merged polygons as text, whether one closes around the die]}"""
    import klayout.db as db
    layout, rings = db.Layout(), {}
    try:
        layout.read(str(path))
    except RuntimeError as exc:
        raise Fault(f"{STEP} wrote a layout that cannot be read: {exc}") from exc
    middle = db.DBox(0, 0, *DIE).to_itype(layout.dbu).center()
    for index in layout.layer_indexes():
        region = db.Region()
        for top in layout.top_cells():
            region += db.Region(top.begin_shapes_rec(index))
        region.merge()
        if not region.is_empty():
            closed = any(not p.inside(middle) and db.Polygon(list(p.each_point_hull())).inside(middle)
                         for p in region.each())
            rings[layout.get_info(index).to_s()] = [sorted(p.to_s() for p in region.each()), closed]
    return rings


def ring_faults(user, own):
    """The two rings as ring_of gives them, by the KLayout on PATH and by LibreLane's."""
    faults = []
    for whose, ring in (("the KLayout on PATH", user), ("LibreLane's KLayout", own)):
        if not any(closed for _shapes, closed in ring.values()):
            faults.append(f"the seal ring {whose} draws closes around the die on no layer "
                          f"(layers with a shape: {' '.join(sorted(ring)) or 'none'})")
    differ = sorted(k for k in set(user) | set(own) if user.get(k) != own.get(k))
    if differ and not faults:
        faults.append(f"the KLayout on PATH and LibreLane's draw another seal ring on {' '.join(differ)}")
    return faults


def ring(command, tag, root, pdk, home, **env):
    """The ring LibreLane's step draws when started with command, or None."""
    run([*command, "--manual-pdk", "--pdk-root", str(root), "--pdk", pdk, "--run-tag", tag,
         "--with-initial-state", "state.json", "--only", STEP, "config.json"],
        environment(home, **env), home, f"LibreLane's step {STEP}")
    folder = Path(home, "runs", tag)
    settings = json.loads(Path(folder, "resolved.json").read_text(encoding="utf-8"))
    if not settings.get("KLAYOUT_SEALRING_SCRIPT"):
        return None
    drawn = sorted(folder.glob("*/die.gds"))
    if len(drawn) != 1:
        raise Fault(f"LibreLane's step {STEP} left {len(drawn)} layouts, not one")
    return ring_of(drawn[0])


def empty_die(home):
    """What the step reads: a layout with nothing in it, and a design of that size."""
    import klayout.db as db
    layout = db.Layout()
    layout.create_cell("die")
    layout.write(str(Path(home, "empty.gds")))
    Path(home, "die.v").write_text("module die(input a, output b); assign b = a; endmodule\n")
    Path(home, "state.json").write_text(json.dumps({"gds": str(Path(home, "empty.gds")), "metrics": {}}))
    Path(home, "config.json").write_text(json.dumps({
        "meta": {"version": 2, "flow": "Chip"}, "DESIGN_NAME": "die", "VERILOG_FILES": ["dir::die.v"],
        "FP_SIZING": "absolute", "DIE_AREA": [0, 0, *DIE],
        "CORE_AREA": [100, 100, DIE[0] - 100, DIE[1] - 100]}))


# ------------------------------------------------------------------ a root


def check(root, librelane, python, own):
    """(the faults, the line that says what is right when there is none)"""
    pdk = pdk_of(root)
    with tempfile.TemporaryDirectory() as home:
        cells, faults = cell_faults(root, pdk, own, home)
        empty_die(home)
        # The user's klayout before the one beside LibreLane's Python; python3 is
        # LibreLane's, which runs the script of a PDK that is no KLayout macro.
        users = shutil.which("klayout")
        if not users:
            raise Fault("no klayout on PATH")
        Path(home, "bin").mkdir()
        Path(home, "bin/klayout").symlink_to(users)
        path = f"{Path(home, 'bin')}:{Path(python).parent}:{os.environ['PATH']}"
        try:
            user = ring([str(python), "-m", "librelane"], "user", root, pdk, home, PATH=path)
            own_ring = ring([str(Path(librelane, "bin/librelane"))], "own", root, pdk, home)
        except Fault as exc:
            return [*faults, str(exc)], ""
        if user is not None:
            faults += ring_faults(user, own_ring)
    said_cells = f"{cells} library cells drawn, none empty" if cells else "registers no library of cells"
    said_ring = "names no seal ring script" if user is None else f"its seal ring closes, on {len(user)} layers"
    return faults, f"{pdk}: {said_cells}; {said_ring}"


def self_test():
    """The verdicts on their own, then main() with a stand-in for klayout and librelane."""
    cases = 0

    def one(got, *words):
        nonlocal cases
        assert len(got) == (1 if words else 0) and all(w in got[0] for w in words), got
        cases += 1

    whole = {"39/0": [["(a)"], True], "8/0": [["(b)"], False]}
    one(ring_faults(whole, dict(whole)))
    one(ring_faults({}, whole), "the KLayout on PATH draws closes", "none")
    one(ring_faults({"39/0": whole["39/0"]}, whole), "another seal ring on 8/0")
    one(ring_faults({"39/0": [["(c)"], True], "8/0": whole["8/0"]}, whole), "another seal ring on 39/0")
    assert len(ring_faults({}, {})) == 2, "no ring from either is not a ring that agrees"
    with tempfile.TemporaryDirectory() as tmp:
        for pdks in (0, 1, 2):
            if pdks:
                Path(tmp, f"root/pdk{pdks}/libs.tech/librelane").mkdir(parents=True)
            try:
                assert pdk_of(Path(tmp, "root")) == "pdk1" and pdks == 1, pdks
            except Fault as exc:
                assert pdks != 1 and f"holds {pdks} PDKs" in str(exc), exc
            cases += 1
        for name, *words in STAND_INS:
            one([line for line in with_stand_in(Path(tmp, name), name) if line], *words)
    print(f"check_kit_cells self-test: {cases + 1} cases OK")
    return 0


# What the stand-in does, and the words of the one finding it has to give.
STAND_INS = (
    ("good",),
    ("empty", "cell ring of library dev is empty", "TypeError: x"),
    ("error", "cell ring of library dev has an error", "no such width"),
    ("stops", "cell ring of library dev", "exit code 3"),
    ("silent", "cell ring of library dev", "wrote no result"),
    ("unregistered", "register no library", "ImportError: y"),
)
STAND_IN = """#!{python}
import json, os, sys
given = dict(w.split("=", 1) for w in sys.argv if "=" in w)
mode = "{mode}" if os.environ.get("PDK") else "good"
bad = given.get("cell") == "ring"
rows = [["Basic", "PIE"]] + ([["dev", "nmos"], ["dev", "ring"]] if os.environ.get("PDK") else [])
if mode == "unregistered":
    print("ImportError: y")
    rows = rows[:1]
if bad and mode == "empty":
    print("TypeError: x")
if bad and mode == "stops":
    sys.exit(3)
if not (bad and mode == "silent"):
    json.dump([0 if bad and mode == "empty" else 2, "no such width" if bad and mode == "error" else ""]
              if "cell" in given else rows, open(given["out"], "w"))
"""


def with_stand_in(home, mode):
    """check()'s cell findings, with a klayout that behaves as mode says."""
    home.mkdir()
    Path(home, "klayout").write_text(STAND_IN.format(python=sys.executable, mode=mode))
    Path(home, "klayout").chmod(0o755)
    macros = Path(home, "root/pdk/libs.tech/klayout/tech/pymacros")
    macros.mkdir(parents=True)
    Path(macros, "start.lym").touch()
    path = os.environ["PATH"]
    os.environ["PATH"] = f"{home}:{path}"
    try:
        return cell_faults(Path(home, "root"), "pdk", {"Basic"}, home)[1]
    finally:
        os.environ["PATH"] = path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--librelane")
    parser.add_argument("--librelane-python")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("roots", nargs="*")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if not (args.librelane and args.librelane_python and args.roots):
        parser.error("--librelane, --librelane-python and a root are required")
    with tempfile.TemporaryDirectory() as home:
        try:
            own = {library for library, _name in macro(home, {})[0]}
        except Fault as exc:
            print(f"kit cells: with no PDK: {exc}", file=sys.stderr)
            return 1
    red = 0
    for root in args.roots:
        try:
            faults, line = check(root, args.librelane, args.librelane_python, own)
        except Fault as exc:
            faults, line = [str(exc)], ""
        for fault in faults:
            print(f"kit cells: {root}: {fault}", file=sys.stderr)
        if not faults:
            print(f"kit cells: {root}: {line}", flush=True)
        red += bool(faults)
    return 1 if red else 0


if __name__ == "__main__":
    sys.exit(main())
