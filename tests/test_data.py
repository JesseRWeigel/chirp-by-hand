"""The analysis verifies the exact strain bytes it consumes."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from chirpfit import data

ROOT = Path(__file__).resolve().parents[1]


class TestDataProvenance(unittest.TestCase):
    @staticmethod
    def fixture(directory, samples):
        path = directory / "H1.npy"
        np.save(path, samples)
        meta = {
            "npy": path.name,
            "npy_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "sample_rate_hz": 4096,
            "samples": len(samples),
        }
        (directory / "PROVENANCE.json").write_text(json.dumps({"files": {"H1": meta}}))
        return path

    def test_verified_array_preserves_samples_and_time_axis(self):
        with tempfile.TemporaryDirectory() as raw:
            directory = Path(raw)
            strain = np.array([1e-21, -2e-22, 0], dtype=np.float32)
            self.fixture(directory, strain)
            with patch.object(data, "DATA", directory):
                x, t, meta = data.load("H1")
            self.assertEqual(x.dtype, np.float64)
            np.testing.assert_array_equal(x, strain.astype(np.float64))
            np.testing.assert_array_equal(t, np.arange(3) / 4096)
            self.assertEqual(meta["samples"], len(x))

    def test_quick_analysis_refuses_a_same_size_array_that_does_not_match_its_hash(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            for name in ("scripts", "chirpfit"):
                shutil.copytree(ROOT / name, root / name, ignore=shutil.ignore_patterns("__pycache__"))
            directory = root / "data"
            directory.mkdir()
            strain = np.random.default_rng(1).normal(0, 1e-21, 32 * 4096).astype(np.float32)
            path = self.fixture(directory, strain)
            size = path.stat().st_size
            strain[10] *= 2
            np.save(path, strain)
            self.assertEqual(path.stat().st_size, size)
            result = subprocess.run(
                [sys.executable, str(root / "scripts/run_analysis.py"), "--quick"],
                cwd=root, capture_output=True, text=True, timeout=20,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("H1 strain SHA-256 mismatch", result.stderr)
            self.assertEqual(result.stdout, "")
