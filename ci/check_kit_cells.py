#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 IHP GmbH
"""Draws the parametric cells and the seal ring of each PDK a die is built with.

A cell a PDK cannot draw is silent: KLayout ends with exit code 0 and the cell
is empty. It can also hit only the first cell a KLayout process draws, whichever
that is, so each cell here is drawn first in a process of its own, and so is the
ring. For every PDK below the roots ADK_DIE_PDK_ROOTS names this holds:

  - every cell of every library the PDK registers in KLayout has shapes at its
    default parameters, and no error text. The libraries and cells are the ones
    KLayout lists; a library it has without any PDK is not looked at. A PDK with
    a macro that runs when KLayout starts and no library fails: its library did
    not register.
  - LibreLane's seal ring step draws a ring that closes around the die, at the
    same distance from its four edges, and draws the same with the KLayout on
    PATH, whose Python is the user's, as with LibreLane's own. (A script that is
    no KLayout macro runs in LibreLane's Python both times.) A PDK whose settings
    name no seal ring script fails.

No PDK, library, cell or layer is named here. KLayout is told to look for a PDK's
files in libs.tech/klayout and its tech folder, where IHP's PDKs and gf180mcuD
have them.

Usage: check_kit_cells.py              (reads ADK_DIE_PDK_ROOTS, ADK_NIX_LIBRELANE
                                        and ADK_NIX_LIBRELANE_PYTHON, as the image sets them)
       check_kit_cells.py --self-test  (reads rings too where Python has klayout.db)
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

MACRO = Path(__file__).resolve().with_name("draw_library_cells.py")
AT_START = re.compile(r"<autorun(-early)?>true</autorun")
DIE, EDGE = (900, 700), 100  # um: wide enough for the corners of a ring, and from the die's edge to its core
STEP = "KLayout.SealRing"
SCRIPT = "KLAYOUT_SEALRING_SCRIPT"
LIMIT_S = 300  # one start of KLayout or LibreLane; the longest takes some seconds


class Fault(Exception):
    """What a check found, in one line."""


def run(what, command, home, **env):
    """The command's output. A variable given as None is taken out."""
    env = {**os.environ, "HOME": str(home), "KLAYOUT_HOME": str(Path(home, "klayout")),
           "PYTHONDONTWRITEBYTECODE": "1", **env}
    try:
        done = subprocess.run([str(word) for word in command], cwd=home, text=True, timeout=LIMIT_S,
                              env={key: value for key, value in env.items() if value is not None},
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except subprocess.TimeoutExpired as exc:
        raise Fault(f"{what} did not end within {LIMIT_S} s") from exc
    except OSError as exc:
        raise Fault(f"{what} did not start: {exc}") from exc
    if done.returncode:
        raise Fault(f"{what} ended with exit code {done.returncode}: {tail(done.stdout)}")
    return done.stdout


def tail(text):
    return " ".join(text.split())[-600:] or "it printed nothing"


# --------------------------------------------------------------- the cells


def macro(home, env, *given):
    """What draw_library_cells.py writes, and what KLayout printed beside it."""
    out = Path(home, "macro.json")
    out.unlink(missing_ok=True)
    given = [word for pair in (f"out={out}", *given) for word in ("-rd", pair)]
    said = run("KLayout", ["klayout", "-zz", "-nc", "-r", MACRO, *given], home, **env)
    if not out.is_file():
        raise Fault(f"KLayout wrote no result: {tail(said)}")
    return json.loads(out.read_text(encoding="utf-8")), said


def libraries_without_a_pdk(home):
    return {library for library, _cell in macro(home, {"KLAYOUT_PATH": None})[0]}


def cell_fault(library, name, home, env):
    """What is wrong with that cell as the first one a KLayout process draws, or None."""
    which = f"cell {name} of library {library}"
    try:
        (layers, error), said = macro(home, env, f"library={library}", f"cell={name}")
    except Fault as exc:
        return f"{which}: {exc}"
    if error:
        return f"{which} has an error: {tail(error)}"
    return None if layers else (f"{which} is empty. This copy of the PDK may lack a file the cell's code reads. "
                              f"KLayout's output: {tail(said)}")


def check_cells(root, pdk, own, home):
    """(the faults, what to say without one); own are the libraries KLayout has without a PDK."""
    tech = Path(root, pdk, "libs.tech/klayout")
    env = {"KLAYOUT_PATH": f"{tech}:{tech / 'tech'}", "PDK_ROOT": str(root), "PDK": pdk}
    listed, said = macro(home, env)
    cells = [(library, name) for library, name in listed if library not in own]
    if cells:
        return ([fault for cell in cells if (fault := cell_fault(*cell, home, env))],
                f"{len(cells)} library cells drawn, none empty")
    if any(AT_START.search(lym.read_text(encoding="utf-8")) for lym in tech.glob("**/*.lym")):
        return ["this PDK has a macro that KLayout runs at start, but KLayout then has no cell library from it. "
                f"KLayout's output: {tail(said)}"], ""
    return [], "registers no library of cells"


# ---------------------------------------------------------------- the ring


def ring_of(path):
    """{layer: [its merged polygons as text, whether one closes around the die]}"""
    import klayout.db as db

    def around(polygon):
        """Whether it is a ring between the die's edge and its core, at the same distance from all four edges."""
        hull, inner = db.Region(db.Polygon(list(polygon.each_point_hull()))), db.Region(die.enlarged(-edge, -edge))
        if inner.inside(hull).is_empty() or not (inner & db.Region(polygon)).is_empty():
            return False
        box = polygon.bbox()
        gaps = (box.left - die.left, box.bottom - die.bottom, die.right - box.right, die.top - box.top)
        return min(gaps) >= 0 and max(gaps) - min(gaps) <= 0.01 / layout.dbu

    layout, rings = db.Layout(), {}
    layout.read(str(path))
    die, edge = db.DBox(0, 0, *DIE).to_itype(layout.dbu), round(EDGE / layout.dbu)
    for index in layout.layer_indexes():
        region = db.Region()
        for top in layout.top_cells():
            region += db.Region(top.begin_shapes_rec(index))
        region.merge()
        if not region.is_empty():
            rings[layout.get_info(index).to_s()] = [sorted(p.to_s() for p in region.each()),
                                                    any(around(p) for p in region.each())]
    return rings


def ring(drawn_with, tag, command, root, pdk, home, **env):
    """The ring LibreLane's step draws when started with command, as ring_of gives it.
    The step sees the PDK variables of this environment, as in a die build."""
    what = f"LibreLane's step {STEP} with {drawn_with}"
    run(what, [*command, "--manual-pdk", "--pdk-root", root, "--pdk", pdk, "--run-tag", tag,
               "--with-initial-state", "state.json", "--only", STEP, "config.json"], home, **env)
    folder = Path(home, "runs", tag)
    if not json.loads(Path(folder, "resolved.json").read_text(encoding="utf-8")).get(SCRIPT):
        raise Fault(f"LibreLane's settings of this PDK give no {SCRIPT}, so a die gets no seal ring")
    log = "The step's log: " + tail("".join(p.read_text(errors="replace") for p in sorted(folder.glob("*/*.log"))))
    drawn = sorted(folder.glob("*/die.gds"))
    if len(drawn) != 1:
        raise Fault(f"{what} left {len(drawn)} layouts, not one. {log}")
    try:
        rings = ring_of(drawn[0])
    except RuntimeError as exc:
        raise Fault(f"the seal ring drawn with {drawn_with} is a layout that cannot be read: {exc}. {log}") from exc
    if not any(closed for _shapes, closed in rings.values()):
        raise Fault(f"the seal ring drawn with {drawn_with} does not close around the die, evenly on all sides, "
                    f"on any layer. Layers with a shape: {' '.join(sorted(rings)) or 'none'}. If none has one, "
                    f"this copy of the PDK may lack a file the ring's script reads. {log}")
    return rings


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
        "CORE_AREA": [EDGE, EDGE, DIE[0] - EDGE, DIE[1] - EDGE]}))


def check_ring(root, pdk, librelane, python, home):
    """(the faults, what to say without one)"""
    empty_die(home)
    # The user's klayout before the one beside LibreLane's Python; python3 is
    # LibreLane's, which runs the script of a PDK that is no KLayout macro.
    Path(home, "bin").mkdir()
    Path(home, "bin/klayout").symlink_to(shutil.which("klayout"))
    path = f"{Path(home, 'bin')}:{Path(python).parent}:{os.environ['PATH']}"
    user = ring("the KLayout on PATH", "user", [python, "-m", "librelane"], root, pdk, home, PATH=path)
    own = ring("LibreLane's own KLayout", "own", [Path(librelane, "bin/librelane")], root, pdk, home)
    differ = sorted(layer for layer in {*user, *own} if user.get(layer) != own.get(layer))
    if differ:
        raise Fault("the KLayout on PATH and LibreLane's own draw different seal rings, "
                    f"on layers {' '.join(differ)}")
    return [], f"its seal ring closes on {sum(closed for _shapes, closed in user.values())} layers"


# --------------------------------------------------------------- every PDK


def check(with_ring):
    """Every PDK below every root the image names; the number of faults."""
    red = 0

    def fault(where, text):
        nonlocal red
        red += 1
        print(f"kit cells: {where}: {text}", file=sys.stderr, flush=True)

    librelane, python = (os.environ.get(name, "") for name in ("ADK_NIX_LIBRELANE", "ADK_NIX_LIBRELANE_PYTHON"))
    roots = os.environ.get("ADK_DIE_PDK_ROOTS", "").split()
    if not (librelane and python and roots):
        fault("environment", "ADK_DIE_PDK_ROOTS, ADK_NIX_LIBRELANE and ADK_NIX_LIBRELANE_PYTHON have to be set")
        return red
    with tempfile.TemporaryDirectory() as home:
        try:
            own = libraries_without_a_pdk(home)
        except Fault as exc:
            fault("without a PDK", exc)
            return red
    for name in roots:
        root = os.environ.get(name, "")
        pdks = sorted(p.parent.parent.name for p in Path(root).glob("*/libs.tech/librelane")) if root else []
        if not pdks:
            fault(name, f"no PDK LibreLane builds with: no folder {root}/<pdk>/libs.tech/librelane" if root
                  else "is not set, and ADK_DIE_PDK_ROOTS lists it")
        for pdk in pdks:
            right = []
            parts = [lambda home: check_cells(root, pdk, own, home)]
            if with_ring:
                parts.append(lambda home: check_ring(root, pdk, librelane, python, home))
            for part in parts:
                with tempfile.TemporaryDirectory() as home:
                    try:
                        faults, said = part(home)
                    except Fault as exc:
                        faults, said = [exc], ""
                for text in faults:
                    fault(f"{name}, {pdk}", text)
                right += [] if faults else [said]
            if right:
                print(f"kit cells: {name}, {pdk}: {'; '.join(right)}", flush=True)
    return red


# --------------------------------------------------------------- self-test

# One program stands in for klayout, LibreLane and its Python. What it does for
# the last PDK of the last root, by STAND_IN_MODE, and the words of the one fault
# to come. The other PDKs are sound.
CELLS = {
    "good": (),
    "empty": ("cell ring of library dev is empty", "TypeError: x"),
    "error": ("cell ring of library dev has an error", "no such width"),
    "stops": ("cell ring of library dev", "exit code 3"),
    "silent": ("cell ring of library dev", "wrote no result"),
    "unregistered": ("has no cell library from it", "ImportError: y"),
}
RINGS = {
    "good": (),
    "no script": (f"give no {SCRIPT}",),
    "turned": ("drawn with the KLayout on PATH does not close", "Layers with a shape: 39/0"),
    "plate": ("drawn with the KLayout on PATH does not close", "Layers with a shape: 39/0"),
    "in the core": ("drawn with the KLayout on PATH does not close", "Layers with a shape: 39/0"),
    "over the core": ("drawn with the KLayout on PATH does not close", "Layers with a shape: 39/0"),
    "outside": ("drawn with the KLayout on PATH does not close", "Layers with a shape: 39/0"),
    "uneven": ("drawn with the KLayout on PATH does not close", "Layers with a shape: 39/0"),
    "open": ("drawn with the KLayout on PATH does not close", "Layers with a shape: 39/0"),
    "blank": ("drawn with the KLayout on PATH does not close", "Layers with a shape: none"),
    "unreadable": ("drawn with the KLayout on PATH is a layout that cannot be read", "The step's log: TypeError: x"),
    "wider": ("draw different seal rings, on layers 39/0",),
    "no layout": ("with the KLayout on PATH left 0 layouts",),
}
STAND_IN = """#!{python}
import json, os, shutil, sys
from pathlib import Path
if "--run-tag" in sys.argv:
    tag, pdk = (sys.argv[sys.argv.index(word) + 1] for word in ("--run-tag", "--pdk"))
    mode = os.environ["STAND_IN_MODE"] if pdk == "tested" else "good"
    if tag == "own" and mode != "no script":
        mode = "good"
    users = Path(shutil.which("klayout")).resolve() == Path("{users}")
    if tag == "user" and not (users and Path(sys.argv[0]).name == "python3"):
        mode = "another klayout"
    folder = Path("runs", tag, "1-ring")
    folder.mkdir(parents=True)
    Path("runs", tag, "resolved.json").write_text(json.dumps(
        {{"{script}": None if mode == "no script" else "x"}}))
    Path(folder, "ring.log").write_text("TypeError: x")
    if mode == "unreadable":
        Path(folder, "die.gds").write_bytes(b"no layout")
    elif mode not in ("no layout", "another klayout"):
        import klayout.db as db
        layout = db.Layout()
        cell, layer = layout.create_cell("die"), layout.layer(39, 0)
        width = {{"wider": 30, "over the core": 200}}.get(mode, 20)
        wide, high = (700, 900) if mode == "turned" else (900, 700)
        out = {{"in the core": 200, "outside": -50, "uneven": 20}}.get(mode, 0)
        shape = db.DPolygon(db.DBox(out, out, wide - out, high - out))
        if mode != "plate":
            shape.insert_hole(db.DBox(out + width, out + width, wide - out - width, high - out - width))
        if mode == "open":
            shape = db.DPolygon([db.DPoint(x, y) for x, y in (
                (0, 0), (900, 0), (900, 300), (880, 300), (880, 20), (20, 20), (20, 680), (880, 680), (880, 400),
                (900, 400), (900, 700), (0, 700))])
        if mode == "uneven":
            shape = shape.moved(10, 0)
        if mode != "blank":
            cell.shapes(layer).insert(shape)
        layout.write(str(folder / "die.gds"))
    sys.exit()
given = dict(word.split("=", 1) for word in sys.argv if "=" in word)
with_pdk, ring = "/libs.tech/klayout" in os.environ.get("KLAYOUT_PATH", ""), given.get("cell") == "ring"
mode = os.environ["STAND_IN_MODE"] if with_pdk and os.environ["PDK"] == "tested" else "good"
if with_pdk and mode == "unregistered":
    print("ImportError: y")
if ring and mode == "empty":
    print("TypeError: x")
if ring and mode == "stops":
    sys.exit(3)
if not (ring and mode == "silent"):
    dev = [["dev", "nmos"], ["dev", "ring"]] if with_pdk and mode != "unregistered" else []
    row = [0 if ring and mode == "empty" else 2, "no such width" if ring and mode == "error" else ""]
    Path(given["out"]).write_text(json.dumps(row if "cell" in given else [["Basic", "PIE"], *dev]))
"""


def self_test():
    """main() itself, over two roots with three PDKs and the stand-in."""
    import contextlib
    import io
    try:
        import klayout.db  # noqa: F401
        rings = RINGS
    except ImportError:
        rings = {}
    cases = 0
    before = dict(os.environ)
    with tempfile.TemporaryDirectory() as tmp:
        users = Path(tmp, "bin/klayout").resolve()
        program = STAND_IN.format(python=sys.executable, script=SCRIPT, users=users)
        for name in ("bin/klayout", "librelane/bin/librelane", "librelane/bin/klayout", "python/python3",
                     "python/klayout"):
            Path(tmp, name).parent.mkdir(parents=True, exist_ok=True)
            Path(tmp, name).write_text(program)
            Path(tmp, name).chmod(0o755)
        for pdk in ("a/sound", "b/other", "b/tested"):
            for folder in ("librelane", "klayout/tech/pymacros"):
                Path(tmp, pdk, "libs.tech", folder).mkdir(parents=True)
            Path(tmp, pdk, "libs.tech/klayout/tech/pymacros/start.lym").write_text("<autorun>true</autorun>")
        sound = {"PATH": f"{tmp}/bin:{before['PATH']}", "ADK_DIE_PDK_ROOTS": "A_ROOT B_ROOT",
                 "A_ROOT": f"{tmp}/a", "B_ROOT": f"{tmp}/b", "ADK_NIX_LIBRELANE": f"{tmp}/librelane",
                 "ADK_NIX_LIBRELANE_PYTHON": f"{tmp}/python/python3"}
        tries = [({"STAND_IN_MODE": mode}, words) for mode, words in {**CELLS, **rings}.items()]
        tries += [({"STAND_IN_MODE": "good", **env}, words) for env, words in (
            ({"A_ROOT": ""}, ("A_ROOT: is not set",)), ({"A_ROOT": tmp}, ("A_ROOT: no PDK", tmp)),
            ({"ADK_DIE_PDK_ROOTS": ""}, ("have to be set",)), ({"ADK_NIX_LIBRELANE": ""}, ("have to be set",)),
            ({"PATH": f"{tmp}/none"}, ("without a PDK", "KLayout did not start")))]
        for env, words in tries:
            said = io.StringIO()
            os.environ.update({**sound, **env})
            try:
                with contextlib.redirect_stderr(said), contextlib.redirect_stdout(io.StringIO()):
                    code = main([]) if rings else main([], with_ring=False)
            finally:
                os.environ.clear()
                os.environ.update(before)
            lines = said.getvalue().splitlines()
            assert (code, len(lines)) == ((1, 1) if words else (0, 0)), (env, lines)
            assert all(word in lines[0] for word in words), (env, words, lines)
            cases += 1
    print(f"check_kit_cells self-test: {cases} cases OK" + ("" if rings else ", the ring's left out: no klayout.db"))
    return 0


def main(argv=None, with_ring=True):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--self-test", action="store_true")
    return self_test() if parser.parse_args(argv).self_test else int(check(with_ring) > 0)


if __name__ == "__main__":
    sys.exit(main())
