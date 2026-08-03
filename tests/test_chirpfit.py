#!/usr/bin/env python3
"""Unit tests. Nearly every one is a pair: a case the code must find, and a case it must
not find. A test suite made only of positives passes on a function that always says yes.

Run with:  python3 -m unittest discover -s tests
"""

import hashlib
import json
import pathlib
import sys
import unittest

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from chirpfit import dsp, waveform, trackfit                          # noqa: E402
from chirpfit.constants import TSUN                                   # noqa: E402
from chirpfit.matchedfilter import Filterer                           # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent


def chirp_0pn(mc_msun, fs, duration, f_start, t_coalesce, amplitude=1.0):
    """A time-domain 0PN chirp built by integrating df/dt directly.

    Deliberately NOT built from taylorf2: this is the ground truth the frequency-domain
    waveform and the track fitter are both checked against, so it must not share their
    algebra. It integrates dphi/dt = 2 pi f with f(t) from the closed-form 0PN solution.
    """
    n = int(fs * duration)
    t = np.arange(n) / fs
    tau = t_coalesce - t
    f = waveform.f_of_t_0pn(np.maximum(tau, 1e-6), mc_msun)
    phase = 2 * np.pi * np.cumsum(f) / fs
    h = amplitude * np.sin(phase)
    h[tau <= 0] = 0.0
    h[f < f_start] = 0.0
    return t, h, f


class TestWindows(unittest.TestCase):
    def test_tukey_tapers_at_the_ends_and_is_flat_in_the_middle(self):
        w = dsp.tukey(1000, 0.25)
        self.assertLess(w[0], 1e-9)
        self.assertLess(w[-1], 1e-9)
        self.assertAlmostEqual(w[500], 1.0)

    def test_tukey_alpha_zero_is_rectangular(self):
        # Negative control for the test above: with no taper requested there must be no
        # taper, so a check that only looked for "w[0] is small" would be wrong here.
        w = dsp.tukey(1000, 0.0)
        self.assertEqual(w[0], 1.0)
        np.testing.assert_allclose(w, 1.0)

    def test_tukey_rejects_bad_alpha(self):
        with self.assertRaises(ValueError):
            dsp.tukey(100, 1.5)


class TestPsd(unittest.TestCase):
    def test_white_noise_psd_matches_its_variance(self):
        rng = np.random.default_rng(1)
        fs, var = 4096.0, 3.0
        x = rng.normal(0, np.sqrt(var), 262144)
        f, p, n = dsp.welch_psd(x, fs, 4096)
        # One-sided PSD of white noise: total variance spread over 0..fs/2.
        self.assertGreater(n, 100)
        self.assertAlmostEqual(np.median(p) / (2 * var / fs), 1.0, delta=0.02)

    def test_a_line_shows_up_in_the_psd_only_at_its_own_frequency(self):
        fs = 4096.0
        t = np.arange(131072) / fs
        x = np.sin(2 * np.pi * 300.0 * t)
        f, p, _ = dsp.welch_psd(x, fs, 4096)
        at300 = p[np.argmin(np.abs(f - 300.0))]
        at150 = p[np.argmin(np.abs(f - 150.0))]
        self.assertGreater(at300 / at150, 1e6)

    def test_median_and_mean_agree_on_stationary_noise(self):
        rng = np.random.default_rng(2)
        x = rng.normal(0, 1, 262144)
        _, pm, _ = dsp.welch_psd(x, 4096.0, 4096, average="median")
        _, pa, _ = dsp.welch_psd(x, 4096.0, 4096, average="mean")
        self.assertAlmostEqual(float(np.median(pm / pa)), 1.0, delta=0.02)

    def test_median_beats_mean_when_a_glitch_is_present(self):
        # The reason the pipeline uses a median: one loud transient must not inflate the
        # PSD and so suppress the very signal being searched for.
        rng = np.random.default_rng(3)
        x = rng.normal(0, 1, 262144)
        clean_med = np.median(dsp.welch_psd(x, 4096.0, 4096, average="median")[1])
        clean_mean = np.median(dsp.welch_psd(x, 4096.0, 4096, average="mean")[1])
        x[100000:100400] += 200.0 * np.sin(2 * np.pi * 200 * np.arange(400) / 4096.0)
        med = np.median(dsp.welch_psd(x, 4096.0, 4096, average="median")[1])
        mean = np.median(dsp.welch_psd(x, 4096.0, 4096, average="mean")[1])
        self.assertLess(abs(med / clean_med - 1), 0.05)
        self.assertGreater(abs(mean / clean_mean - 1), abs(med / clean_med - 1))


class TestWhitening(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(4)
        self.fs = 4096.0
        n = 131072
        # Strongly coloured noise: 1/f^2 below 100 Hz, like real strain.
        white = rng.normal(0, 1, n)
        freqs = np.fft.rfftfreq(n, 1 / self.fs)
        shape = 1.0 / (1.0 + (freqs / 100.0) ** 2)
        shape[0] = shape[1]
        self.coloured = np.fft.irfft(np.fft.rfft(white) * shape, n=n)

    def test_whitening_flattens_the_spectrum(self):
        f, p, _ = dsp.welch_psd(self.coloured, self.fs, 4096)
        band_lo = np.median(p[(f > 30) & (f < 60)])
        band_hi = np.median(p[(f > 400) & (f < 800)])
        self.assertGreater(band_lo / band_hi, 100.0)  # it really is coloured

        w = dsp.whiten(self.coloured, self.fs, f, p)
        f2, p2, _ = dsp.welch_psd(w[8192:-8192], self.fs, 4096)
        r_lo = np.median(p2[(f2 > 30) & (f2 < 60)])
        r_hi = np.median(p2[(f2 > 400) & (f2 < 800)])
        self.assertAlmostEqual(r_lo / r_hi, 1.0, delta=0.15)

    def test_whitened_noise_has_unit_variance(self):
        f, p, _ = dsp.welch_psd(self.coloured, self.fs, 4096)
        w = dsp.whiten(self.coloured, self.fs, f, p)
        self.assertAlmostEqual(float(w[8192:-8192].std()), 1.0, delta=0.05)

    def test_on_the_real_data_whitening_is_what_makes_the_event_stand_out(self):
        # The claim the page is built on, measured on the actual GW150914 strain rather
        # than a toy. Chop the file into 0.25 s windows and rank them by peak amplitude.
        # In the raw strain the window holding the loudest gravitational wave ever
        # recorded at that point is unremarkable. After whitening it is first, by a wide
        # margin. Both halves are asserted, so a whitening step that did nothing would
        # fail on the second and a broken ranking would fail on the first.
        from chirpfit.data import load
        x, t, _ = load("H1")
        fs = 4096.0
        f, p, _ = dsp.welch_psd(x, fs, 4 * 4096)
        wb = dsp.bandpass(dsp.whiten(x, fs, f, p), fs, 35, 350)
        width = int(0.25 * fs)
        edge = int(2 * fs)

        def rank_of_event(series):
            s = series[edge:-edge]
            n_win = len(s) // width
            peaks = np.array([np.max(np.abs(s[i * width:(i + 1) * width]))
                              for i in range(n_win)])
            ev = int((16.4 - t[edge]) // 0.25)
            order = np.argsort(peaks)[::-1]
            return int(np.nonzero(order == ev)[0][0]) + 1, n_win, peaks, ev

        raw_rank, n_win, raw_peaks, ev = rank_of_event(x)
        wh_rank, _, wh_peaks, _ = rank_of_event(wb)
        self.assertEqual(n_win, 112)
        self.assertGreater(raw_rank, 10, "the raw strain should not single out the event")
        self.assertEqual(wh_rank, 1, "after whitening the event must be the loudest window")
        margin = wh_peaks[ev] / np.max(np.delete(wh_peaks, ev))
        self.assertGreater(margin, 1.5)


class TestBandpass(unittest.TestCase):
    def test_passes_in_band_and_rejects_out_of_band(self):
        fs = 4096.0
        t = np.arange(65536) / fs
        inb = np.sin(2 * np.pi * 100.0 * t)
        out = np.sin(2 * np.pi * 800.0 * t)
        kept = dsp.bandpass(inb, fs, 35, 350)
        killed = dsp.bandpass(out, fs, 35, 350)
        self.assertGreater(kept.std() / inb.std(), 0.98)
        self.assertLess(killed.std() / out.std(), 1e-6)


class TestCrossings(unittest.TestCase):
    def test_a_sine_gives_back_its_own_frequency(self):
        fs = 4096.0
        t = np.arange(8192) / fs
        x = np.sin(2 * np.pi * 137.0 * t + 0.3)
        tm, fm = dsp.crossing_frequencies(x, t)
        self.assertGreater(len(fm), 100)
        np.testing.assert_allclose(fm, 137.0, rtol=1e-3)

    def test_a_signal_that_never_crosses_zero_yields_nothing(self):
        t = np.arange(8192) / 4096.0
        tm, fm = dsp.crossing_frequencies(np.ones(8192), t)
        self.assertEqual(len(fm), 0)

    def test_envelope_recovers_amplitude(self):
        t = np.arange(8192) / 4096.0
        env = dsp.envelope(3.5 * np.sin(2 * np.pi * 200 * t))
        np.testing.assert_allclose(env[1000:-1000], 3.5, rtol=1e-6)


class TestWaveformAlgebra(unittest.TestCase):
    def test_slope_round_trips_through_chirp_mass(self):
        for mc in (5.0, 30.0, 80.0):
            self.assertAlmostEqual(
                waveform.mc_from_fminus83_slope(waveform.fminus83_slope(mc)), mc, places=9)

    def test_a_rising_frequency_is_required(self):
        # Negative control for the fitter's headline output. A positive slope means the
        # frequency fell, which no inspiral does, so there must be no mass to report.
        self.assertTrue(np.isnan(waveform.mc_from_fminus83_slope(+1e-4)))
        self.assertTrue(np.isfinite(waveform.mc_from_fminus83_slope(-1e-4)))

    def test_f_of_t_and_tau_of_f_are_inverses(self):
        for mc in (12.0, 30.0):
            f = np.array([35.0, 60.0, 120.0, 250.0])
            np.testing.assert_allclose(waveform.f_of_t_0pn(waveform.tau_of_f_0pn(f, mc), mc),
                                       f, rtol=1e-9)

    def test_mass_conversions_round_trip(self):
        for m1, m2 in ((36.0, 29.0), (10.0, 1.4), (50.0, 50.0)):
            mc, eta = waveform.mc_eta_from_masses(m1, m2)
            a, b = waveform.masses_from_mc_eta(mc, eta)
            self.assertAlmostEqual(a, max(m1, m2), places=6)
            self.assertAlmostEqual(b, min(m1, m2), places=6)

    def test_taylorf2_at_0pn_reproduces_the_independently_derived_time_to_merger(self):
        # This is the check that a mistyped constant in the frequency-domain waveform
        # cannot survive. tau_of_f_0pn is written from the df/dt law; the stationary
        # phase time is read numerically out of the complex waveform the matched filter
        # actually uses. They share no expression.
        f = np.array([35.0, 50.0, 80.0, 150.0])
        for eta in (0.25, 0.15, 0.08):
            got = waveform.taylorf2_tau_of_frequency(f, 30.0, eta, 0)
            want = waveform.tau_of_f_0pn(f, 30.0)
            np.testing.assert_allclose(got, want, rtol=2e-3)

    def test_at_0pn_the_mass_ratio_does_not_change_the_waveform_at_all(self):
        # The central claim of the project, as an equality. At leading order the phase
        # depends on the chirp mass and on nothing else about the two masses.
        f = np.linspace(30, 300, 500)
        a = waveform.taylorf2(f, 30.0, 0.25, 0)
        b = waveform.taylorf2(f, 30.0, 0.06, 0)
        np.testing.assert_allclose(np.angle(a), np.angle(b), atol=1e-9)

    def test_beyond_0pn_the_mass_ratio_does_change_the_waveform(self):
        # Negative control for the test above. If this passed too, pn_order would be
        # ignored and the eta axis of the bank would be meaningless.
        f = np.linspace(30, 300, 500)
        a = waveform.taylorf2(f, 30.0, 0.25, 2)
        b = waveform.taylorf2(f, 30.0, 0.06, 2)
        self.assertGreater(np.max(np.abs(np.angle(a) - np.angle(b))), 1.0)

    def test_pn_order_is_consulted(self):
        f = np.linspace(30, 300, 500)
        p0 = np.angle(waveform.taylorf2(f, 30.0, 0.25, 0))
        p2 = np.angle(waveform.taylorf2(f, 30.0, 0.25, 2))
        self.assertGreater(np.max(np.abs(p0 - p2)), 1.0)

    def test_eta_out_of_range_is_refused(self):
        with self.assertRaises(ValueError):
            waveform.taylorf2(np.array([50.0]), 30.0, 0.3)

    def test_tsun_is_right(self):
        self.assertAlmostEqual(TSUN * 1e6, 4.925490947, places=6)


class TestLineFit(unittest.TestCase):
    def test_recovers_an_exact_line_with_no_residual(self):
        x = np.linspace(0, 1, 40)
        slope, intercept, err = trackfit.fit_line(x, 3.5 * x - 2.0)
        self.assertAlmostEqual(slope, 3.5, places=9)
        self.assertAlmostEqual(intercept, -2.0, places=9)
        self.assertLess(err, 1e-9)

    def test_error_grows_with_scatter(self):
        rng = np.random.default_rng(5)
        x = np.linspace(0, 1, 40)
        _, _, small = trackfit.fit_line(x, 3.5 * x + rng.normal(0, 0.01, 40))
        _, _, big = trackfit.fit_line(x, 3.5 * x + rng.normal(0, 1.0, 40))
        self.assertGreater(big, 10 * small)

    def test_refuses_too_few_points(self):
        with self.assertRaises(ValueError):
            trackfit.fit_line([1.0, 2.0], [1.0, 2.0])


class TestTrackFitEndToEnd(unittest.TestCase):
    def test_a_noiseless_0pn_chirp_gives_back_its_own_chirp_mass(self):
        # The fitter is fed a chirp built by integrating df/dt, not by the frequency
        # domain waveform, so this measures the fitter and not a shared bug.
        fs = 4096.0
        for mc_true in (15.0, 30.0, 45.0):
            t, h, _ = chirp_0pn(mc_true, fs, 4.0, 35.0, 3.5)
            # Fit over exactly the stretch where the chirp is present, from 40 Hz to
            # 300 Hz. Feeding in silence outside that would test the window rule, not the
            # fitter, and the window rule is measured separately on the real data.
            t0 = 3.5 - waveform.tau_of_f_0pn(40.0, mc_true)
            t1 = 3.5 - waveform.tau_of_f_0pn(300.0, mc_true)
            fit = trackfit.track_fit(h, t, t0, t1, fmin=30.0, fmax=400.0, pad=0.0)
            self.assertGreater(fit["n_points"], 5)
            self.assertAlmostEqual(fit["mc"] / mc_true, 1.0, delta=0.02)

    def test_noise_alone_does_not_produce_the_right_answer(self):
        # The negative control for the by-hand fit. Over 200 independent stretches of
        # band-limited noise, the fit must almost never land near 30 solar masses, and it
        # must often refuse outright by reporting no rising frequency.
        rng = np.random.default_rng(6)
        fs = 4096.0
        hits, refused, total = 0, 0, 200
        for _ in range(total):
            x = dsp.bandpass(rng.normal(0, 1, 4096), fs, 35, 350)
            t = np.arange(len(x)) / fs
            fit = trackfit.track_fit(x, t, 0.30, 0.70)
            if fit["n_points"] < 3:
                refused += 1
                continue
            if not np.isfinite(fit["mc"]):
                refused += 1
            elif abs(fit["mc"] - 30.0) / 30.0 < 0.10:
                hits += 1
        self.assertGreater(refused / total, 0.20)
        self.assertLess(hits / total, 0.05)


class TestMatchedFilter(unittest.TestCase):
    def setUp(self):
        self.fs = 4096.0
        self.n = 131072
        rng = np.random.default_rng(7)
        self.noise = rng.normal(0, 1, self.n)
        self.psd_f = np.fft.rfftfreq(4096, 1 / self.fs)
        self.psd = np.full(len(self.psd_f), 2.0 / self.fs)

    def test_snr_of_pure_noise_is_rayleigh_with_unit_scale(self):
        # If this drifts the whole SNR scale is meaningless, and every number the project
        # reports would still look plausible.
        f = Filterer(self.noise, self.fs, self.psd_f, self.psd)
        s = f.snr(30.0, 0.25)
        mid = s[8192:-8192]
        self.assertAlmostEqual(float(mid.mean()), np.sqrt(np.pi / 2), delta=0.05)
        self.assertAlmostEqual(float(mid.std()), np.sqrt(2 - np.pi / 2), delta=0.05)

    def test_template_norm_matches_parseval(self):
        f = Filterer(self.noise, self.fs, self.psd_f, self.psd)
        hw, norm = f.template(30.0, 0.25, 35.0, 300.0)
        direct = np.sqrt(np.sum(np.fft.irfft(hw, n=self.n) ** 2))
        self.assertAlmostEqual(norm / direct, 1.0, places=6)

    def test_an_injected_chirp_is_recovered_at_the_right_mass_and_time(self):
        mc_true, eta_true, t_true = 30.0, 0.25, 8.0
        freqs = np.fft.rfftfreq(self.n, 1 / self.fs)
        h = waveform.taylorf2(freqs, mc_true, eta_true, 2) * np.exp(-2j * np.pi * freqs * t_true)
        h[(freqs < 35) | (freqs > 300)] = 0.0
        ht = np.fft.irfft(h, n=self.n)
        ht = ht / np.max(np.abs(ht)) * 6.0
        f = Filterer(self.noise + ht, self.fs, self.psd_f, self.psd)
        times = np.arange(self.n) / self.fs
        win = (times > 7.8) & (times < 8.2)
        best = max(((mc, *f.peak(win, mc, eta_true)) for mc in np.arange(24, 37, 0.25)),
                   key=lambda r: r[1])
        self.assertGreater(best[1], 15.0)
        self.assertAlmostEqual(best[0], mc_true, delta=1.0)
        self.assertAlmostEqual(best[2], t_true, delta=0.02)

    def test_the_same_search_on_the_same_noise_without_the_injection_finds_nothing(self):
        # Negative control for the test above, on the identical noise realisation and the
        # identical window, so the only difference is the presence of the signal.
        f = Filterer(self.noise, self.fs, self.psd_f, self.psd)
        times = np.arange(self.n) / self.fs
        win = (times > 7.8) & (times < 8.2)
        best = max(((mc, *f.peak(win, mc, 0.25)) for mc in np.arange(24, 37, 0.25)),
                   key=lambda r: r[1])
        self.assertLess(best[1], 5.0)


class TestCommittedData(unittest.TestCase):
    def test_the_arrays_match_their_recorded_hashes(self):
        prov = json.loads((ROOT / "data" / "PROVENANCE.json").read_text())
        for det, meta in prov["files"].items():
            path = ROOT / "data" / meta["npy"]
            got = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertEqual(got, meta["npy_sha256"], f"{det} array does not match "
                                                      f"PROVENANCE.json")

    def test_the_strain_looks_like_ligo_strain(self):
        from chirpfit.data import load
        for det in ("H1", "L1"):
            x, t, meta = load(det)
            self.assertEqual(len(x), 131072)
            self.assertAlmostEqual(float(t[-1]), 32.0, delta=0.001)
            self.assertLess(float(np.abs(x).max()), 1e-17)
            self.assertGreater(float(x.std()), 1e-20)


if __name__ == "__main__":
    unittest.main(verbosity=2)
