# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 IHP GmbH
"""Compare every pad opening of the dies with the opening of the interposer under it.

Read from the layouts alone, without the system file: number, layer, size and centre.

    openings_by_hand.py <interposer> <opening in um> <datatype on layer 9> <name>=<die.gds>@<x>,<y> [...]

Datatype 35 is the copper pillar's, 36 the solder bump's. A die lies face down, mirrored
left to right about its middle, which stands at x, y. The interposer may be the layout of the
whole system: the cells the flow named <name>_layout_flipped, the dies, are left out. Exit 1 names each pad that does not fit.
Needs the Python package klayout.
"""
import math
import sys

import klayout.db as kdb

LAYER = 9
METHODS = (35, 36)
CENTRE_TOLERANCE = 0.01  # um
SIZE_TOLERANCE = 0.011  # um, an octagon's corners lie on the 5 nm grid


def openings(path, leave_out=()):
    """The openings of a layout, per datatype, and the box of its top cell."""
    layout = kdb.Layout()
    layout.read(path)
    top = layout.top_cell()
    skipped = [cell.cell_index() for cell in layout.each_cell() if cell.name in leave_out]
    found = {}
    for datatype in METHODS:
        cells = top.begin_shapes_rec(layout.layer(LAYER, datatype))
        cells.unselect_cells(skipped)
        shapes = kdb.Region(cells)
        found[datatype] = [p.bbox().to_dtype(layout.dbu) for p in shapes.merged().each()]
    return found, top.dbbox()


def distance(box, x, y):
    return math.hypot(box.center().x - x, box.center().y - y)


def main(argv):
    interposer, want, datatype = argv[0], float(argv[1]), int(argv[2])
    other = sum(METHODS) - datatype
    dies = [argument.split("=") for argument in argv[3:]]
    carrier, _ = openings(interposer, {f"{name}_layout_flipped" for name, _ in dies})
    free = list(carrier[datatype])
    bad = []
    pads = 0

    def wrong_size(box):
        return max(abs(box.width() - want), abs(box.height() - want)) > SIZE_TOLERANCE

    def other_method(name, found):
        if found[other]:
            bad.append(f"{name}: {len(found[other])} openings of the other method on {LAYER}/{other}")

    other_method("interposer", carrier)
    for name, rest in dies:
        path, place = rest.rsplit("@", 1)
        at_x, at_y = map(float, place.split(","))
        die, box = openings(path)
        pads += len(die[datatype])
        other_method(name, die)
        if not die[datatype]:
            bad.append(f"{name}: no opening on {LAYER}/{datatype}")
        for pad in sorted(die[datatype], key=lambda b: (-b.center().y, b.center().x)):
            x = at_x - (pad.center().x - box.center().x)
            y = at_y + pad.center().y - box.center().y
            under = min(free, key=lambda b: distance(b, x, y), default=None)
            offset = distance(under, x, y) if under else math.inf
            why = []
            if offset > want / 2:
                under = None
                why.append("no opening of the interposer under it")
            elif offset > CENTRE_TOLERANCE:
                why.append(f"{offset:.3f} um beside the interposer's")
            for who, box_of in (("die", pad), ("interposer", under)):
                if box_of and wrong_size(box_of):
                    why.append(f"{who} opening {box_of.width():.3f} x {box_of.height():.3f},"
                               f" the method asks {want:g}")
            if under:
                free.remove(under)
            where = f"{name} pad at {pad.center().x:.3f} {pad.center().y:.3f}"
            beneath = f"interposer {under.width():.3f} offset {offset:.3f}" if under else "interposer none"
            print(f"{where} -> {x:.3f} {y:.3f}: die {pad.width():.3f} {beneath}",
                  "ok" if not why else "RED " + "; ".join(why))
            if why:
                bad.append(f"{where}: " + "; ".join(why))
    bad += [f"interposer opening at {b.center().x:.3f} {b.center().y:.3f} has no die pad" for b in free]
    for line in bad:
        print(line)
    print(f"{pads} die pads, {len(carrier[datatype])} interposer openings, {len(bad)} that do not fit")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
