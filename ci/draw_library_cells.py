# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 IHP GmbH
"""A KLayout macro, two uses, for ci/check_kit_cells.py:

    klayout -zz -nc -r draw_library_cells.py -rd out=FILE
    klayout -zz -nc -r draw_library_cells.py -rd out=FILE -rd library=L -rd cell=C

The first writes the list of parametric cells, a row [library, cell] for each
one of every library KLayout started with, and draws nothing. The second draws
that one cell at its default parameters, the first this process draws, and
writes [number of layers with a shape that is no text, error text].
"""
import json

import pya

given = globals()  # KLayout sets the names from -rd here
# by number: library_by_name finds a library of a technology only with that technology's name
libraries = {each.name(): each for each in map(pya.Library.library_by_id, pya.Library.library_ids())}
if "cell" in given:
    library = libraries[given["library"]]
    layout = pya.Layout()
    layout.technology_name = (library.technologies() or [""])[0]
    drawn = layout.cell(layout.add_pcell_variant(library, library.layout().pcell_id(given["cell"]), {}))
    errors = layout.error_layer()
    layers = []
    for index in layout.layer_indexes():
        shapes = drawn.begin_shapes_rec(index)
        shapes.shape_flags = pya.Shapes.SAll & ~pya.Shapes.STexts
        if index != errors and not shapes.at_end():
            layers.append(index)
    texts = [s.shape().text_string for s in drawn.begin_shapes_rec(errors) if s.shape().is_text()]
    result = [len(layers), " ".join(texts)]
else:
    result = [[key, name] for key, each in libraries.items() for name in each.layout().pcell_names()]
with open(given["out"], "w", encoding="utf-8") as fh:
    json.dump(result, fh)
