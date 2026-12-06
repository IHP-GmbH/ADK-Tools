# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 IHP GmbH
"""The interpreter bin/adk-verify-carrier-drc starts the PDK's runners with.

A verification run starts the script under the venv's python3 in an emptied
environment, so with ADK_PYTHON unset and no image venv it runs them under the
interpreter it is running in, that venv's.

Usage: python3 -B -m unittest discover -s tests/carrier_drc
"""
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
import os
from pathlib import Path
import sys
import unittest
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[2] / "bin" / "adk-verify-carrier-drc"


def load():
    loader = SourceFileLoader("adk_verify_carrier_drc_interpreter", str(SCRIPT))
    module = module_from_spec(spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


class Interpreter(unittest.TestCase):
    def test_adk_python_wins(self):
        with mock.patch.dict(os.environ, {"ADK_PYTHON": "/x/python"}):
            self.assertEqual(load().PY, "/x/python")

    @unittest.skipIf(os.path.exists("/opt/adk-tools/venv/bin/python3"), "the image's venv is here")
    def test_without_adk_python_or_the_image_it_is_its_own_interpreter(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("ADK_PYTHON", None)
            self.assertEqual(load().PY, sys.executable)


if __name__ == "__main__":
    unittest.main()
