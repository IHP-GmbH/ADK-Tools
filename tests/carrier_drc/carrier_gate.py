# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 IHP GmbH
"""What the tests of adk-verify-carrier-drc share: the script as a module, a
stand-in for a PDK's deck runner, and a klayout on PATH."""
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
import os
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[2] / "bin" / "adk-verify-carrier-drc"
COMPLETE = "DRC check complete for interposer backend layers"


def load():
    loader = SourceFileLoader("adk_verify_carrier_drc", str(SCRIPT))
    module = module_from_spec(spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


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
        lines.append(f"print({'Violated rules: ' + repr(sorted(set(rules)))!r})")
    lines.append(f"sys.exit({(1 if rules else 0) if code is None else code})")
    return "\n".join(lines) + "\n"


def put_klayout_on_path(case, base):
    """The gate wants a klayout on PATH; the stand-in runner needs none. The whole
    environment is put back after the case."""
    bindir = base / "bin"
    bindir.mkdir()
    (bindir / "klayout").write_text("#!/bin/sh\n")
    (bindir / "klayout").chmod(0o755)
    path = mock.patch.dict(os.environ, {"PATH": f"{bindir}:{os.environ.get('PATH', '')}"})
    path.start()
    case.addCleanup(path.stop)
