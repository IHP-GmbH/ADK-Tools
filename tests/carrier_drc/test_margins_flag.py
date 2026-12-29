"""adk-verify-carrier-drc --margins-dir: the PDK's drc_margins.py after the deck.

Without the flag the gate prints and returns what it did before. With it, the
tool runs once, under the deck's Python with one thread, its output goes to
DIR/margins.log, and one "margins :" line says where the report is or why there
is none. The exit status stays the deck's verdict whatever the tool does.
"""

import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

from carrier_gate import load, put_klayout_on_path, runner

# drc_margins.py: records its argv, says something on each stream, writes the
# report on exit 0, else exits MARGINS_EXIT with its cause on stderr.
DRC_MARGINS = '''import json, os, sys
from pathlib import Path
out = Path(sys.argv[sys.argv.index("-o") + 1])
(out / "argv.json").write_text(json.dumps(sys.argv[1:]))
print("margins: measuring")
code = int(os.environ.get("MARGINS_EXIT", "0"))
if code:
    sys.stderr.write("margins: cannot read the layer map\\\\n")
    sys.exit(code)
(out / "margins.json").write_text("{}")
(out / "margins.txt").write_text("all rules: margin >= 0\\\\n")
'''


class MarginsFlag(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.pdk = self.base / "pdk"
        self.deck = self.pdk / "libs.tech" / "klayout" / "tech" / "drc" / "run_drc.py"
        self.deck.parent.mkdir(parents=True)
        self.put_deck("M1.a")
        self.tool = self.pdk / "libs.tech" / "klayout" / "python" / "drc_margins.py"
        self.tool.parent.mkdir(parents=True)
        self.tool.write_text(DRC_MARGINS)
        self.gds = self.base / "carrier.gds"
        self.gds.write_text("")
        self.baseline = self.base / "baseline.json"
        self.baseline.write_text(json.dumps({"expected": {"M1.a": {"count": 1}}}))
        put_klayout_on_path(self, self.base)
        os.environ.pop("MARGINS_EXIT", None)
        self.drc = load()
        self.drc.PY = sys.executable
        self.runs = 0

    def put_deck(self, *rules):
        self.deck.write_text(runner(rules, reports=("deck.lyrdb",), ran=("M1.a",)))

    def gate(self, *extra):
        self.runs += 1
        run_dir = self.base / ("run%d" % self.runs)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = self.drc.main(["--gds", str(self.gds), "--baseline", str(self.baseline),
                                  "--pdk-root", str(self.pdk), "--interconnect-root",
                                  str(self.base / "ixn"), "--run-dir", str(run_dir), *extra])
        # The run dir differs per run; the rest of the output is compared as is.
        return code, out.getvalue().replace(str(run_dir), "<run>")

    def margins_lines(self, text):
        return [line for line in text.splitlines() if line.startswith("  margins :")]

    def test_without_the_flag_nothing_changes(self):
        code, text = self.gate()
        self.assertEqual(code, 0)
        self.assertEqual(self.margins_lines(text), [])
        self.assertNotIn("margins", text)
        self.assertEqual(text.splitlines()[:4], [
            "carrier DRC on %s" % self.gds,
            "  deck    : %s" % self.deck,
            "  reports : <run>/deck.lyrdb",
            "  total   : 1 marker(s) across 1 rule(s)"])
        self.assertEqual(text.splitlines()[-1], "carrier DRC OK: no rule exceeds its baseline.")

    def test_the_report_and_its_line(self):
        margins = self.base / "outputs" / "margins"
        code, text = self.gate("--margins-dir", str(margins))
        self.assertEqual(code, 0)
        self.assertEqual(self.margins_lines(text), ["  margins : %s" % (margins / "margins.txt")])
        lines = text.splitlines()
        self.assertEqual(lines.index("  margins : %s" % (margins / "margins.txt")), 4)
        self.assertEqual(json.loads((margins / "argv.json").read_text()),
                         [str(self.gds), "-o", str(margins), "--topcell", "INTERPOSER",
                          "--threads", "1"])
        self.assertTrue((margins / "margins.json").exists())
        self.assertIn("margins: measuring", (margins / "margins.log").read_text())
        # Everything but the one line is what the gate prints without the flag.
        _, plain = self.gate()
        self.assertEqual([l for l in lines if not l.startswith("  margins :")],
                         plain.splitlines())

    def test_a_failing_tool_is_named_and_the_deck_stays_the_verdict(self):
        os.environ["MARGINS_EXIT"] = "1"
        for rules, verdict in ((["M1.a"], 0), (["M1.a", "M1.a", "V1.b"], 1)):
            with self.subTest(rules=rules):
                self.put_deck(*rules)
                margins = self.base / ("margins-%d" % verdict)
                code, text = self.gate("--margins-dir", str(margins))
                self.assertEqual(code, verdict)
                self.assertEqual(self.margins_lines(text), [
                    "  margins : not written, drc_margins.py exited 1 (see %s)"
                    % (margins / "margins.log")])
                log = (margins / "margins.log").read_text()
                self.assertIn("margins: cannot read the layer map", log)
                self.assertIn("margins: measuring", log)
                self.assertFalse((margins / "margins.txt").exists())

    def test_a_pdk_without_the_tool(self):
        self.tool.unlink()
        margins = self.base / "margins"
        code, text = self.gate("--margins-dir", str(margins))
        self.assertEqual(code, 0)
        why = "not written, the PDK has no %s" % self.tool
        self.assertEqual(self.margins_lines(text), ["  margins : " + why])
        self.assertEqual((margins / "margins.log").read_text(), why + "\n")


if __name__ == "__main__":
    unittest.main()
