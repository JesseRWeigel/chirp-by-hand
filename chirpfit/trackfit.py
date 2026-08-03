"""The by-hand fit: measure a frequency track from the whitened data, then fit a line.

The whole method is three steps and no waveform model until the very last one.

  1. Find the zero crossings of the whitened, band-passed strain. Half the gap between
     successive crossings is half a cycle, so 1/(2 gap) is an instantaneous frequency.
  2. Raise each frequency to the power -8/3. The 0PN law makes this quantity fall
     linearly with time, at a rate set only by the chirp mass.
  3. Fit a straight line. The slope is the answer.

Two things about this that the finished-result presentations leave out, and that this
implementation is built to expose rather than hide.

First, the analysis window has to be chosen by a rule stated before looking at the
answer, because the fitted mass is genuinely sensitive to it. The rule here: start at the
last time before the envelope peak at which the envelope was still below a threshold set
from off-source noise, end at the envelope peak. No hand tuning, and the sensitivity is
reported by scanning the threshold rather than by picking one.

Second, the 0PN law is only valid while the orbital velocity is small, and zero crossings
only resolve the signal once it is loud, which for GW150914 is above about 100 Hz where
v/c is already near 0.5. Those two conditions barely overlap. The fit therefore comes out
biased, and quantifying that bias is a result of this project, not an embarrassment in it.
"""

import numpy as np

from .dsp import crossing_frequencies, envelope
from .waveform import mc_from_fminus83_slope


def fit_line(x, y):
    """Ordinary least squares slope and intercept, plus the standard error on the slope.

    Written out rather than pulled from a library so the uncertainty is visible: the
    residual variance divided by the spread of x, which is the textbook OLS result.
    """
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    n = len(x)
    if n < 3:
        raise ValueError("need at least 3 points for a slope with an error bar")
    xm, ym = x.mean(), y.mean()
    sxx = np.sum((x - xm) ** 2)
    if sxx <= 0:
        raise ValueError("all points at the same time")
    slope = np.sum((x - xm) * (y - ym)) / sxx
    intercept = ym - slope * xm
    resid = y - (slope * x + intercept)
    s2 = np.sum(resid**2) / (n - 2)
    return slope, intercept, np.sqrt(s2 / sxx)


def choose_window(whitened_band, times, search, offsource, threshold_factor=2.5):
    """(start time, peak time) for the frequency track, by a rule that does not look at
    the fitted mass.

    search and offsource are boolean masks over `times`.
    """
    env = envelope(whitened_band)
    baseline = float(np.median(env[offsource]))
    sub_t = times[search]
    sub_e = env[search]
    i = int(np.argmax(sub_e))
    t_peak = float(sub_t[i])
    thr = threshold_factor * baseline
    before = sub_t[: i + 1]
    quiet = before[sub_e[: i + 1] < thr]
    t_start = float(quiet[-1]) if len(quiet) else float(before[0])
    return t_start, t_peak, float(sub_e[i]), baseline


def track_fit(whitened_band, times, t_start, t_end, fmin=30.0, fmax=400.0, pad=0.01):
    """Measure the frequency track in [t_start, t_end + pad] and fit f^(-8/3) against t.

    Returns a dict. mc is NaN when the fitted slope is not negative, which is what a
    stretch of noise with no chirp in it should produce.
    """
    m = (times >= t_start) & (times <= t_end + pad)
    tm, fm = crossing_frequencies(whitened_band[m], times[m])
    keep = (fm > fmin) & (fm < fmax)
    tm, fm = tm[keep], fm[keep]
    out = {"n_points": int(len(tm)), "t_start": float(t_start), "t_end": float(t_end),
           "times": tm.tolist(), "freqs": fm.tolist()}
    if len(tm) < 3:
        out.update({"mc": float("nan"), "slope": float("nan"), "mc_err": float("nan"),
                    "reason": "fewer than 3 usable crossings"})
        return out
    y = fm ** (-8.0 / 3.0)
    slope, intercept, slope_err = fit_line(tm, y)
    mc = mc_from_fminus83_slope(slope)
    # Propagate the slope error through Mc ~ (-slope)^(3/5): dMc/Mc = 0.6 dslope/slope.
    mc_err = abs(0.6 * mc * slope_err / slope) if np.isfinite(mc) and slope != 0 else float("nan")
    out.update({"mc": float(mc), "slope": float(slope), "intercept": float(intercept),
                "slope_err": float(slope_err), "mc_err": float(mc_err),
                "t_coalescence": float(-intercept / slope) if slope != 0 else float("nan"),
                "reason": "ok" if np.isfinite(mc) else "fitted slope was not negative, so "
                                                       "the frequency was not rising"})
    return out


def threshold_scan(whitened_band, times, search, offsource, factors):
    """Refit for a range of envelope thresholds. The spread is the systematic."""
    rows = []
    for factor in factors:
        t0, t1, _, _ = choose_window(whitened_band, times, search, offsource, factor)
        fit = track_fit(whitened_band, times, t0, t1)
        rows.append({"threshold_factor": float(factor), "t_start": t0,
                     "n_points": fit["n_points"], "mc": fit["mc"]})
    return rows
