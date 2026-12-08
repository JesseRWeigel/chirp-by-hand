"""The analysis verifies the exact strain bytes it consumes."""
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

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


class TestKnownEventHdfProvenance(unittest.TestCase):
    def setUp(self):
        # Keep h5py optional in the standard, no-download verification suite.
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "known_event_check", ROOT / "scripts/check_gw250207.py"
        )
        self.check = importlib.util.module_from_spec(spec)
        self.h5py = Mock()
        with patch.dict(sys.modules, {"h5py": self.h5py}):
            spec.loader.exec_module(self.check)

    def test_hdf_decoder_consumes_the_same_bytes_used_for_the_reported_digest(self):
        original, replacement = b"sourceA", b"sourceB"
        expected = hashlib.sha256(original).hexdigest()
        # Model a path replaced as soon as its verified descriptor is closed.
        path = Mock()
        path.stat.return_value.st_size = len(original)
        path.open.side_effect = (io.BytesIO(original), io.BytesIO(replacement))
        observed = []
        class DecoderReached(Exception):
            pass

        def decode(source, mode):
            self.assertEqual(mode, "r")
            observed.append(source.read() if isinstance(source, io.BytesIO) else source.open("rb").read())
            raise DecoderReached

        self.h5py.File.side_effect = decode
        with patch.object(self.check, "LEDGER", {"H1": ("H-H1", len(original), expected)}):
            with self.assertRaises(DecoderReached):
                self.check.verified_slice(path, "H1")
        self.assertEqual(observed, [original])
        self.assertEqual(path.open.call_count, 1)

    def test_same_size_corrupt_hdf_is_rejected_before_decoding(self):
        original, corrupt = b"sourceA", b"sourceB"
        expected = hashlib.sha256(original).hexdigest()
        path = Mock()
        path.stat.return_value.st_size = len(original)
        path.open.return_value = io.BytesIO(corrupt)
        with patch.object(self.check, "LEDGER", {"H1": ("H-H1", len(original), expected)}):
            with self.assertRaisesRegex(ValueError, "source size or SHA-256 mismatch"):
                self.check.verified_slice(path, "H1")
        self.h5py.File.assert_not_called()
