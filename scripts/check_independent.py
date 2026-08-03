#!/usr/bin/env python3
"""An independent re-derivation of the published numbers, importing nothing from chirpfit.

A validator that shares code with the thing it validates inherits its bugs. This file
therefore reads only data/*.npy and results/results.json, and rebuilds every step with a
different algorithm:

  whitening      the pipeline estimates a power spectral density from 4 second Hann
                 segments overlapped by half and takes the median across segments. This
                 estimates an AMPLITUDE spectrum from 1 second segments that do not
                 overlap at all and takes the mean, then divides the single 32 second
                 transform by it. Different segment length, different overlap, different
                 statistic, different quantity.
  frequency track the pipeline counts zero crossings. This takes the ridge of a short
                 time Fourier transform, which never looks at the sign of the data.
  template       the pipeline uses a frequency-domain stationary phase waveform. This
                 integrates dphi/dt = 2 pi f(t) in the time domain from the closed-form
                 0PN frequency evolution. No expression is shared.
  fit            written out here from the df/dt law again, so a mistyped constant on
                 either side shows up as a disagreement.

The comparison against the pipeline is done at 0PN, because that is the one place where
the two template constructions describe the same physics exactly. results.json records
the pipeline's 0PN answer in systematics.pn_scan for exactly this purpose.

Exit code 0 means every re-derivation agreed within its stated tolerance.
"""

import json
import pathlib
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
FS = 4096.0
# Written from scratch: GM_sun / c^3 in seconds.
TSUN_LOCAL = 1.32712442099e20 / (2.99792458e8) ** 3
EVENT_T = 16.4

failures = []
notes = []


def check(name, ok, detail):
    mark = "ok  " if ok else "FAIL"
    print(f"  {mark}  {name}: {detail}")
    if not ok:
        failures.append(f"{name}: {detail}")


# --------------------------------------------------------------------- independent DSP
def taper(n, frac=0.125):
    w = np.ones(n)
    k = int(n * frac)
    ramp = np.sin(np.linspace(0, np.pi / 2, k)) ** 2
    w[:k] = ramp
    w[n - k:] = ramp[::-1]
    return w


def amplitude_spectrum(x, seg=4096):
    """Mean amplitude spectrum over 1 second Hann segments that do not overlap.

    A running median across frequency was tried first and is wrong for this data, in a
    way worth recording: a median over neighbouring bins treats a narrow instrumental
    line as an outlier and leaves it in place, so the whitened series stays dominated by
    the power mains harmonics and the mirror suspension violin modes, and the event does
    not stand out at all. Estimating the spectrum per bin, across time, is what removes a
    line. The pipeline reaches the same conclusion by a different route.
    """
    w = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(seg) / seg)
    n_seg = len(x) // seg
    mags = np.array([np.abs(np.fft.rfft(x[i * seg:(i + 1) * seg] * w))
                     for i in range(n_seg)])
    return (np.fft.rfftfreq(seg, 1.0 / FS),
            mags.mean(axis=0) / np.sqrt(np.sum(w**2)), n_seg)


def whiten_independently(x, f_lo=15.0, f_hi=1200.0):
    """Whitened series, normalised so its event-free stretch has unit variance.

    Bins outside f_lo..f_hi are dropped rather than whitened. Below 15 Hz the detector
    has no astrophysical sensitivity and the spectrum falls too steeply for any estimator
    on this record to follow; keeping those bins lets them dominate the variance and
    makes every downstream ratio meaningless.
    """
    n = len(x)
    xf = np.fft.rfft(x * taper(n))
    freqs = np.fft.rfftfreq(n, 1.0 / FS)
    fa, asd, _ = amplitude_spectrum(x)
    a = np.interp(freqs, fa, asd)
    a[a <= 0] = np.min(a[a > 0])
    wf = xf / a
    wf[(freqs < f_lo) | (freqs > f_hi)] = 0.0
    w = np.fft.irfft(wf, n=n)
    return w / w[int(5 * FS):int(15 * FS)].std()


def band_limit(x, lo, hi):
    n = len(x)
    f = np.fft.rfftfreq(n, 1.0 / FS)
    keep = ((f >= lo) & (f <= hi)).astype(float)
    # cosine edges, 4 Hz wide, written differently from the pipeline's tanh edges
    edge = 4.0
    ramp_lo = np.clip((f - (lo - edge)) / edge, 0, 1)
    ramp_hi = np.clip(((hi + edge) - f) / edge, 0, 1)
    win = np.minimum(ramp_lo, ramp_hi)
    del keep
    return np.fft.irfft(np.fft.rfft(x) * win, n=n)


# ------------------------------------------------------------------ independent physics
def frequency_of_tau(tau, mc_msun):
    """0PN frequency at a time tau before merger, derived here and not imported.

    Starting from df/dt = (96/5) pi^(8/3) (G Mc/c^3)^(5/3) f^(11/3) and separating,
    f^(-8/3) = (8/3)(96/5) pi^(8/3) mc^(5/3) tau, hence f = [(8/3) k tau]^(-3/8).
    """
    k = (96.0 / 5.0) * np.pi ** (8.0 / 3.0) * (mc_msun * TSUN_LOCAL) ** (5.0 / 3.0)
    return ((8.0 / 3.0) * k * np.maximum(tau, 1e-9)) ** (-3.0 / 8.0)


def chirp_mass_from_slope(slope):
    """Invert d(f^(-8/3))/dt = -(8/3) k. Independent algebra, same physics."""
    if slope >= 0:
        return float("nan")
    k = -slope * 3.0 / 8.0
    mc_seconds = (k / ((96.0 / 5.0) * np.pi ** (8.0 / 3.0))) ** 0.6
    return mc_seconds / TSUN_LOCAL


def time_domain_template(mc_msun, n, t_merge, f_lo, f_hi):
    """A 0PN chirp built in the time domain by integrating the phase.

    The pipeline never builds a waveform this way, so agreement between the two is
    evidence about the physics rather than about a shared subroutine.
    """
    t = np.arange(n) / FS
    tau = t_merge - t
    f = frequency_of_tau(tau, mc_msun)
    live = (tau > 0) & (f >= f_lo) & (f <= f_hi)
    phase = 2.0 * np.pi * np.cumsum(np.where(live, f, 0.0)) / FS
    h = np.where(live, f ** (2.0 / 3.0) * np.cos(phase), 0.0)
    # soften the two ends over 5 ms so the abrupt start does not ring
    idx = np.nonzero(live)[0]
    if len(idx) > 40:
        k = min(20, len(idx) // 4)
        ramp = np.sin(np.linspace(0, np.pi / 2, k)) ** 2
        h[idx[:k]] *= ramp
        h[idx[-k:]] *= ramp[::-1]
    return h


TEMPLATE_MERGER_T = 0.5     # where the chirp's coalescence sits inside its own buffer


def correlate_snr(data, template, offsource):
    """Phase-maximised correlation of a real template against whitened data.

    Built from an explicit quadrature pair rather than from a one-sided spectrum, so it
    shares no construction with the pipeline's filter, and normalised EMPIRICALLY rather
    than from Parseval: the output is divided by whatever scale makes its mean over
    event-free data equal sqrt(pi/2), the mean of a unit Rayleigh. The pipeline normalises
    analytically. Getting the same SNR two ways is a check on both.

    Index k of the returned series corresponds to a coalescence at
    t = k / FS + TEMPLATE_MERGER_T.
    """
    n = len(data)
    tf = np.fft.rfft(template)
    quad = np.fft.irfft(tf * -1j, n=n)          # the same template, 90 degrees rotated
    df = np.fft.rfft(data)
    c1 = np.fft.irfft(df * np.conj(tf), n=n)
    c2 = np.fft.irfft(df * np.conj(np.fft.rfft(quad)), n=n)
    z = np.hypot(c1, c2)
    scale = z[offsource].mean() / np.sqrt(np.pi / 2)
    return z / scale


def lag_mask(n, lo, hi):
    """Boolean mask over correlation lags whose coalescence time falls in [lo, hi]."""
    t_of_lag = np.arange(n) / FS + TEMPLATE_MERGER_T
    return (t_of_lag >= lo) & (t_of_lag <= hi)


def stft_ridge(x, t, n_win=256, hop=32, f_lo=30.0, f_hi=350.0):
    """Track the loudest frequency bin over time. No zero crossings anywhere."""
    w = np.hanning(n_win)
    freqs = np.fft.rfftfreq(n_win, 1.0 / FS)
    band = (freqs >= f_lo) & (freqs <= f_hi)
    starts = np.arange(0, len(x) - n_win, hop)
    centres = t[starts] + n_win / (2 * FS)
    mags = np.array([np.abs(np.fft.rfft(x[s:s + n_win] * w))[band] for s in starts])
    ridge = freqs[band][np.argmax(mags, axis=1)]
    power = mags.max(axis=1)
    return centres, ridge, power


def least_squares_line(x, y):
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    a = np.vstack([x, np.ones_like(x)]).T
    coef, *_ = np.linalg.lstsq(a, y, rcond=None)
    return float(coef[0]), float(coef[1])


# ------------------------------------------------------------------------------- checks
def main():
    res = json.loads((ROOT / "results" / "results.json").read_text())
    prov = json.loads((ROOT / "data" / "PROVENANCE.json").read_text())
    strain = {d: np.load(ROOT / "data" / prov["files"][d]["npy"]).astype(np.float64)
              for d in ("H1", "L1")}
    t = np.arange(len(strain["H1"])) / FS

    print("independent re-derivation (imports nothing from chirpfit)")

    # 1. whitening, by a different estimator, must also make the event the loudest window
    wh = {}
    for det, sign in (("H1", 1.0), ("L1", -1.0)):
        wh[det] = band_limit(whiten_independently(strain[det]), 35.0, 350.0) * sign
    width = int(0.25 * FS)
    edge = int(2 * FS)
    s = wh["H1"][edge:-edge]
    n_win = len(s) // width
    peaks = np.array([np.abs(s[i * width:(i + 1) * width]).max() for i in range(n_win)])
    ev = int((EVENT_T - t[edge]) // 0.25)
    rank = int(np.argsort(peaks)[::-1].tolist().index(ev)) + 1
    check("independent whitening finds the same loudest window", rank == 1,
          f"the event window ranks {rank} of {n_win} by peak amplitude, margin "
          f"{peaks[ev] / np.max(np.delete(peaks, ev)):.2f}x")

    raw = strain["H1"][edge:-edge]
    raw_peaks = np.array([np.abs(raw[i * width:(i + 1) * width]).max()
                          for i in range(n_win)])
    raw_rank = int(np.argsort(raw_peaks)[::-1].tolist().index(ev)) + 1
    check("and the raw strain does not", raw_rank > 10,
          f"before whitening the same window ranks {raw_rank} of {n_win}")

    # 2. frequency track from a spectrogram ridge, fitted for a chirp mass
    centres, ridge, power = stft_ridge(wh["H1"], t)
    near = (centres > EVENT_T - 0.25) & (centres < EVENT_T + 0.05)
    quiet_power = np.median(power[(centres > 2) & (centres < 15)])
    sel = near & (power > 3.0 * quiet_power) & (ridge > 30) & (ridge < 330)
    n_sel = int(sel.sum())
    if n_sel >= 4:
        slope, _ = least_squares_line(centres[sel], ridge[sel] ** (-8.0 / 3.0))
        mc_ridge = chirp_mass_from_slope(slope)
    else:
        mc_ridge = float("nan")
    check("the spectrogram ridge yields a chirp mass in the right decade",
          np.isfinite(mc_ridge) and 10.0 < mc_ridge < 60.0,
          f"{mc_ridge:.2f} solar masses from {n_sel} ridge points, "
          f"{centres[sel].min():.3f} to {centres[sel].max():.3f} s")
    notes.append(("ridge_track_mc", mc_ridge, n_sel))

    # 3. an independently constructed 0PN template must peak where the pipeline's does
    pn0 = [r for r in res["systematics"]["pn_scan"] if r["pn_order"] == 0][0]
    grid = np.arange(24.0, 46.01, 0.25)
    n_all = len(wh["H1"])
    win = lag_mask(n_all, 16.30, 16.55)
    off = lag_mask(n_all, 2.0, 15.0)
    best_mc, best_snr, best_off, best_time = None, -1.0, 0.0, 0.0
    for mc in grid:
        tmpl = time_domain_template(mc, n_all, TEMPLATE_MERGER_T, 35.0, 300.0)
        snr = correlate_snr(wh["H1"], tmpl, off)
        v = snr[win].max()
        if v > best_snr:
            best_mc, best_snr, best_off = float(mc), float(v), float(snr[off].max())
            best_time = float((np.arange(n_all) / FS + TEMPLATE_MERGER_T)[win][
                int(np.argmax(snr[win]))])
    notes.append(("independent_time_domain_snr", best_snr, best_time))
    tol = 3.0
    check("a time-domain 0PN template peaks at the same chirp mass as the "
          "frequency-domain one",
          abs(best_mc - pn0["mc"]) <= tol,
          f"independent {best_mc:.2f}, pipeline 0PN {pn0['mc']:.2f}, "
          f"difference {best_mc - pn0['mc']:+.2f}, tolerance {tol}")
    check("and its loudest off-source excursion is far below the event",
          best_snr / best_off > 2.5,
          f"on-source {best_snr:.2f}, loudest in 13 s of event-free data {best_off:.2f}, "
          f"ratio {best_snr / best_off:.2f}")

    # 4. the negative control, re-derived: the same search over a stretch with no event
    ctrl = lag_mask(n_all, 8.0, 12.0)
    ctrl_best, ctrl_mc = -1.0, None
    for mc in grid:
        tmpl = time_domain_template(mc, n_all, TEMPLATE_MERGER_T, 35.0, 300.0)
        v = float(correlate_snr(wh["H1"], tmpl, off)[ctrl].max())
        if v > ctrl_best:
            ctrl_best, ctrl_mc = v, float(mc)
    check("the same search on event-free data finds nothing",
          ctrl_best < 0.4 * best_snr,
          f"best off-source SNR {ctrl_best:.2f} at Mc {ctrl_mc:.1f}, versus {best_snr:.2f} "
          f"on-source; the fitted mass there is meaningless because nothing is there")

    # 5. the ridge track on event-free data must not produce a credible chirp
    ctrl_sel = (centres > 9.0) & (centres < 11.0) & (power > 3.0 * quiet_power)
    if int(ctrl_sel.sum()) >= 4:
        cslope, _ = least_squares_line(centres[ctrl_sel], ridge[ctrl_sel] ** (-8.0 / 3.0))
        cmc = chirp_mass_from_slope(cslope)
    else:
        cmc = float("nan")
    check("the ridge fit on event-free data does not return the event's answer",
          (not np.isfinite(cmc)) or abs(cmc - mc_ridge) / mc_ridge > 0.25,
          f"control ridge fit gives {cmc if np.isfinite(cmc) else 'nothing'} from "
          f"{int(ctrl_sel.sum())} points, against {mc_ridge:.2f} on-source")

    # 6. the two detectors, timed independently of the pipeline
    delays = []
    for det in ("H1", "L1"):
        env = np.abs(np.fft.ifft(np.fft.fft(wh[det]) * hilbert_mask(len(wh[det]))))
        near_m = (t > 16.2) & (t < 16.6)
        delays.append(float(t[near_m][int(np.argmax(env[near_m]))]))
    delta_ms = (delays[0] - delays[1]) * 1e3
    check("the two detectors are separated by less than the light travel time",
          abs(delta_ms) < 10.0,
          f"H1 at {delays[0]:.5f} s, L1 at {delays[1]:.5f} s, difference "
          f"{delta_ms:+.2f} ms, and Hanford to Livingston is 10 ms of light travel")

    # 7. the published headline must be inside the published tolerance
    m = res["measurement"]
    check("results.json's own headline is self-consistent",
          abs(m["mc_detector_msun"] - m["published_detector_msun"]) <= m["tolerance_msun"]
          and m["within_tolerance"],
          f"{m['mc_detector_msun']:.2f} vs published {m['published_detector_msun']}, "
          f"difference {m['difference_msun']:+.2f}, tolerance {m['tolerance_msun']}")

    # 8. the strain arrays really are the ones GWOSC published
    import hashlib
    for det, meta in prov["files"].items():
        got = hashlib.sha256((ROOT / "data" / meta["npy"]).read_bytes()).hexdigest()
        check(f"{det} array matches its recorded hash", got == meta["npy_sha256"],
              got[:16] + "...")

    print()
    if failures:
        print(f"{len(failures)} independent check(s) failed")
        for f in failures:
            print("   " + f)
        return 1
    print("every independent re-derivation agreed")
    return 0


def hilbert_mask(n):
    h = np.zeros(n)
    h[0] = 1.0
    if n % 2 == 0:
        h[n // 2] = 1.0
        h[1:n // 2] = 2.0
    else:
        h[1:(n + 1) // 2] = 2.0
    return h


if __name__ == "__main__":
    sys.exit(main())
