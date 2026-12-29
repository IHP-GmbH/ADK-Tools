# SPDX-FileCopyrightText: 2026 IHP GmbH
# SPDX-License-Identifier: GPL-3.0-or-later
"""Is the interposer file the interposer of the system file plus its metal fill, shape by shape?

    same_interposer.py <system.oas> <interposer.oas>

The flow names the dies in a system <name>_layout_flipped. Those cells and their places are left
out; every other cell has to stand in both files with the same places, polygons and texts, each
as often. The flow writes the metal fill, datatype 22, into the interposer file alone. It is
counted per layer, and none may stand in the system file. Exit 1 when anything else differs.
Needs the klayout Python module.
"""
import collections
import sys

import klayout.db as kdb

DIE = "_layout_flipped"
FILL = "/22"


def content(path):
    """Everything in a layout but its dies, counted, and the names of the dies."""
    layout = kdb.Layout()
    layout.read(path)
    found, dies = collections.Counter(), set()
    for cell in layout.each_cell():
        if cell.name.endswith(DIE):
            dies.add(cell.name)
            continue
        found["cell", cell.name] += 1
        for place in cell.each_inst():
            if not place.cell.name.endswith(DIE):
                grid = (place.a, place.b, place.na, place.nb)
                found["place", cell.name, place.cell.name, str(place.cplx_trans), str(grid)] += 1
        for index in layout.layer_indexes():
            layer = str(layout.get_info(index))
            for shape in cell.shapes(index).each():
                if shape.is_text():
                    found["text", cell.name, layer, str(shape.text)] += 1
                else:
                    found["polygon", cell.name, layer, str(shape.polygon)] += 1
    return found, dies


def main(argv):
    if len(argv) != 3:
        sys.exit(__doc__)
    (system, dies), (interposer, none) = content(argv[1]), content(argv[2])
    if not dies or none:
        sys.exit("the first file has to hold the dies and the second none")
    print("dies left out:", ", ".join(sorted(dies)))
    for kind in ("cell", "place", "polygon", "text"):
        print(f"{kind}s: {sum(n for key, n in system.items() if key[0] == kind)}")
    fill = collections.Counter()
    for key in [key for key in interposer if key[0] == "polygon" and key[2].endswith(FILL)]:
        fill[key[2]] += interposer.pop(key)
    for layer, count in sorted(fill.items()):
        print(f"fill on {layer}, in the interposer file alone: {count}")
    only = (system - interposer) + (interposer - system)
    for key in sorted(only)[:10]:
        print("differs:", *key)
    print(f"{sum(only.values())} differences")
    return 1 if only else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
