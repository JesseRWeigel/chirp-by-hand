"""Offline fixtures for writing the generated GW150914 report."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.run_analysis import write_results


ROOT = Path(__file__).resolve().parents[1]


class AnalysisReportTests(unittest.TestCase):
    def test_existing_report_is_replaced_with_strict_json(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "results.json"
            path.write_text('{"old": true}\n')
            write_results(path, {"mass": 30.0, "missing": float("nan")})
            self.assertEqual(path.read_text(), '{\n "mass": 30.0,\n "missing": null\n}\n')
            self.assertEqual(list(path.parent.iterdir()), [path])

    @unittest.skipUnless(sys.platform.startswith("linux"), "uses Linux file size limits")
    def test_file_size_limit_preserves_existing_report(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "results.json"
            previous = b'{"known_good": true}\n'
            path.write_bytes(previous)
            proc = subprocess.run(
                [sys.executable, "-c", """
import errno, pathlib, resource, signal, sys
from scripts.run_analysis import write_results

signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
resource.setrlimit(resource.RLIMIT_FSIZE, (256, 256))
try:
    write_results(pathlib.Path(sys.argv[1]), {"payload": "x" * 8192})
except OSError as error:
    if error.errno != errno.EFBIG:
        raise
else:
    raise AssertionError("file size limit did not interrupt the write")
""", str(path)], cwd=ROOT, capture_output=True, text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(path.read_bytes(), previous)
            self.assertEqual(list(path.parent.iterdir()), [path])
