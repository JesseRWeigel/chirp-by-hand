"""The GW150914 regeneration CLI must not bless changed cached source bytes."""

import gzip
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from scripts import fetch_data

ROOT = Path(__file__).resolve().parents[1]
PROVENANCE = json.loads((ROOT / "data/PROVENANCE.json").read_text())


class TestFetchData(unittest.TestCase):
    def setup_fixture(self, root, *, alter_l1=False):
        data = root / "data"
        data.mkdir()
        cache = root / "cache"
        cache.mkdir()
        scripts = root / "scripts"
        scripts.mkdir()
        code = (ROOT / "scripts/fetch_data.py").read_text()
        for detector, meta in PROVENANCE["files"].items():
            # Exercise the same release-sized input path with small compressed fixtures.
            body = b"# synthetic strain fixture\n" + b"1e-21\n" * meta["samples"]
            expected = gzip.compress(body, mtime=0, compresslevel=0)
            payload = expected
            if detector == "L1" and alter_l1:
                altered = body.replace(b"1e-21", b"2e-21", 1)
                payload = gzip.compress(altered, mtime=0, compresslevel=0)
                self.assertEqual(len(payload), len(expected))
            code = code.replace(str(meta["source_bytes"]), str(len(expected))).replace(
                meta["source_sha256"], hashlib.sha256(expected).hexdigest()
            )
            (cache / meta["source_filename"]).write_bytes(payload)
        script = scripts / "fetch_data.py"
        script.write_text(code)
        return data, cache, script

    def run_cli(self, script, cache):
        return subprocess.run(
            [sys.executable, str(script), "--cache", str(cache)],
            capture_output=True, text=True, timeout=20,
        )

    def test_changed_cached_release_refused_without_touching_existing_outputs(self):
        with tempfile.TemporaryDirectory() as raw:
            data, cache, script = self.setup_fixture(Path(raw), alter_l1=True)
            files = ["PROVENANCE.json"] + [m["npy"] for m in PROVENANCE["files"].values()]
            for name in files:
                (data / name).write_bytes(b"existing published output")
            result = self.run_cli(script, cache)
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertIn("L1 source size or SHA-256 mismatch", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            for name in files:
                self.assertEqual((data / name).read_bytes(), b"existing published output")
            self.assertEqual(len(list(cache.iterdir())), 2)

    def test_matching_pinned_cache_regenerates_arrays_and_source_evidence(self):
        with tempfile.TemporaryDirectory() as raw:
            data, cache, script = self.setup_fixture(Path(raw))
            result = self.run_cli(script, cache)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads((data / "PROVENANCE.json").read_text())
            for meta in report["files"].values():
                raw_source = (cache / meta["source_filename"]).read_bytes()
                self.assertEqual(meta["source_sha256"], hashlib.sha256(raw_source).hexdigest())
                self.assertEqual(meta["source_bytes"], len(raw_source))
                np.testing.assert_array_equal(
                    np.load(data / meta["npy"], allow_pickle=False),
                    np.full(meta["samples"], 1e-21, dtype=np.float32),
                )

    def test_uncached_wrong_response_is_not_written_and_valid_retry_is_cached(self):
        fixture = b"known data"
        invalid = b"changedata"
        self.assertEqual(len(fixture), len(invalid))
        pin = (len(fixture), hashlib.sha256(fixture).hexdigest())
        name = "H1.gz"
        with tempfile.TemporaryDirectory() as raw:
            cache = Path(raw)
            with patch.dict(fetch_data.SOURCE_PINS, {"H1": pin}), patch.object(
                fetch_data.urllib.request, "urlopen",
                side_effect=[io.BytesIO(invalid), io.BytesIO(fixture)],
            ) as fetch:
                with self.assertRaisesRegex(ValueError, "H1 source size or SHA-256 mismatch"):
                    fetch_data.source_payload("H1", name, cache)
                self.assertEqual(list(cache.iterdir()), [])
                self.assertEqual(fetch_data.source_payload("H1", name, cache), fixture)
                self.assertEqual((cache / name).read_bytes(), fixture)
                self.assertEqual(fetch_data.source_payload("H1", name, cache), fixture)
                self.assertEqual(fetch.call_count, 2)

    def test_release_pins_match_the_committed_source_records(self):
        for detector, meta in PROVENANCE["files"].items():
            self.assertEqual(fetch_data.SOURCES[detector], meta["source_filename"])
            self.assertEqual(fetch_data.SOURCE_PINS[detector],
                             (meta["source_bytes"], meta["source_sha256"]))
