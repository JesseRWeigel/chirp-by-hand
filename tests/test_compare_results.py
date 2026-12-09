"""Run the report comparison exactly as the full verifier invokes it."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[1] / "scripts" / "compare_results.py"


class TestCompareResults(unittest.TestCase):
    def compare(self, expected, actual):
        with tempfile.TemporaryDirectory() as d:
            old = Path(d) / "expected.json"
            new = Path(d) / "actual.json"
            old.write_text(expected, encoding="utf-8")
            new.write_text(actual, encoding="utf-8")
            return subprocess.run(
                [sys.executable, str(CLI), str(old), str(new)],
                cwd=d, check=False, capture_output=True, text=True,
            )

    def test_rounding_drift_and_object_order_can_differ(self):
        run = self.compare('{"snr":20.0,"ok":true}', '{"ok":true,"snr":20.00000001}')
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_changed_measurement_and_array_shape_fail(self):
        for actual in ['{"peaks":[25.0]}', '{"peaks":[20.0,21.0]}', '{}',
                       '{"peaks":[20.0],"extra":null}']:
            with self.subTest(actual=actual):
                run = self.compare('{"peaks":[20.0]}', actual)
                self.assertEqual(run.returncode, 1)
                self.assertIn("changed on re-run", run.stdout)

    def test_non_finite_number_fails_even_when_both_files_agree(self):
        for token in ["NaN", "Infinity", "-Infinity", "1e9999"]:
            value = '{"x":' + token + '}'
            for old, new in [('{"x":20.0}', value), (value, '{"x":20.0}'), (value, value)]:
                with self.subTest(old=old, new=new):
                    run = self.compare(old, new)
                    self.assertEqual(run.returncode, 2)
                    self.assertIn("non-finite", run.stderr)
                    self.assertFalse(run.stdout)

    def test_numbers_booleans_and_strings_are_not_interchangeable(self):
        for old, new in [('{"x":1.0}', '{"x":"1.0"}'), ('{"x":1.0}', '{"x":true}'),
                         ('{"x":1}', '{"x":true}')]:
            with self.subTest(old=old, new=new):
                run = self.compare(old, new)
                self.assertEqual(run.returncode, 1)
                self.assertIn("x", run.stdout)

    def test_ambiguous_duplicate_measurement_keys_fail(self):
        run = self.compare('{"snr":20.0}', '{"snr":99.0,"snr":20.0}')
        self.assertEqual(run.returncode, 2)
        self.assertIn("duplicate", run.stderr)

    def test_small_scientific_values_are_compared_at_their_own_scale(self):
        expected = '{"page":{"asd_before":[2e-22],"live":{"psd_normalised_by":9e-47}}}'
        for actual, field in [
            (expected.replace("2e-22", "0"), "$.page.asd_before[0]"),
            (expected.replace("9e-47", "9e-46"), "$.page.live.psd_normalised_by"),
            (expected.replace("9e-47", "-9e-47"), "$.page.live.psd_normalised_by"),
        ]:
            with self.subTest(actual=actual):
                run = self.compare(expected, actual)
                self.assertEqual(run.returncode, 1, run.stdout + run.stderr)
                self.assertIn(field, run.stdout)

        run = self.compare(expected, expected.replace("9e-47", "9.000000001e-47"))
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def test_expected_zero_is_not_interchangeable_with_nonzero(self):
        run = self.compare('{"relative_error":0.0}', '{"relative_error":1e-12}')
        self.assertEqual(run.returncode, 1, run.stdout + run.stderr)
        self.assertIn("$.relative_error", run.stdout)
