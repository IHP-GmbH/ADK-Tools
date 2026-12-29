# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 IHP GmbH
"""The interpreter bin/adk-verify-carrier-drc and the PDK's runners run under.

A verification run starts the script under the venv's python3 in an emptied
environment, so with ADK_PYTHON unset and no image venv it runs them under the
interpreter it is running in, that venv's.

Usage: python3 -B -m unittest discover -s tests/carrier_drc
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from carrier_gate import SCRIPT, load


class Interpreter(unittest.TestCase):
    def test_adk_python_wins(self):
        with mock.patch.dict(os.environ, {"ADK_PYTHON": "/x/python"}):
            self.assertEqual(load().PY, "/x/python")

    @unittest.skipIf(os.path.exists("/opt/adk-tools/venv/bin/python3"), "the image's venv is here")
    def test_without_adk_python_or_the_image_it_is_its_own_interpreter(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("ADK_PYTHON", None)
            self.assertEqual(load().PY, sys.executable)

    def start(self, adk_python):
        env = {**os.environ, "ADK_PYTHON": str(adk_python)}
        return subprocess.run([sys.executable, "-B", str(SCRIPT), "--help"], env=env,
                              capture_output=True, text=True, timeout=60)

    def test_the_script_runs_once_more_under_adk_python(self):
        """The stand-in is a wrapper, whose sys.executable is another path: it is
        started once, and gets the arguments."""
        with tempfile.TemporaryDirectory() as tmp:
            log, python = Path(tmp, "log"), Path(tmp, "python")
            python.write_text(f'#!/bin/sh\necho "$@" >> {log}\nexec {sys.executable} -B "$@"\n')
            python.chmod(0o755)
            run = self.start(python)
            self.assertEqual((run.returncode, run.stderr), (0, ""))
            self.assertIn("usage:", run.stdout)
            self.assertEqual(log.read_text(), f"{SCRIPT} --help\n")

    def test_an_adk_python_that_is_not_there_leaves_the_script_where_it_is(self):
        self.assertEqual(self.start("/nonexistent/python").returncode, 0)


if __name__ == "__main__":
    unittest.main()
