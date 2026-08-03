"""The whole measurement, assembled once so the on-source run and every control run
follow byte-identical code paths.

A control that goes through a different function than the measurement proves nothing, so
`prepare` and `measure` here are called with the same arguments for the real event, for
event-free stretches of the same detector, and for synthetic injections.
"""

import numpy as np

from .dsp import bandpass, welch_psd, whiten
from .matchedfilter import Filterer, bank_scan, half_width  # noqa: F401
from .trackfit import choose_window, threshold_scan, track_fit

FS = 4096.0
PSD_SECONDS = 4.0
BAND = (35.0, 350.0)

# The bank. Fixed here, before any of it is run, so that no grid edge can be nudged
# toward a preferred answer later.
MC_GRID = np.round(np.arange(18.0, 50.01, 0.5), 3)
ETA_GRID = np.array([0.25, 0.23, 0.21, 0.19, 0.17, 0.15, 0.12, 0.10, 0.08, 0.06])
FHIGH_GRID = np.array([120.0, 150.0, 180.0, 220.0, 260.0, 300.0])
FLOW = 35.0
PN_ORDER = 2


def prepare(strain, fs=FS, sign=1.0, psd_seconds=PSD_SECONDS, band=BAND):
    """PSD, whitened series, whitened band-passed series, and a Filterer.

    sign=-1 for L1. The two LIGO interferometers are built with opposite arm orientations
    relative to the sky position of GW150914, so a wave that stretches one arm of H1
    stretches the other arm of L1 and the recorded strain has the opposite sign. This is a
    property of the instruments, not a fitting knob.
    """
    psd_f, psd, nseg = welch_psd(strain, fs, int(psd_seconds * fs))
    w = whiten(strain, fs, psd_f, psd) * sign
    wb = bandpass(w, fs, band[0], band[1])
    return {"psd_freqs": psd_f, "psd": psd, "psd_segments": nseg,
            "whitened": w, "whitened_band": wb,
            "filterer": Filterer(w, fs, psd_f, psd),
            "times": np.arange(len(strain)) / fs}


def measure(prep, search_mask, offsource_mask, windows,
            mc_grid=MC_GRID, eta_grid=ETA_GRID, fhigh_grid=FHIGH_GRID,
            flow=FLOW, pn_order=PN_ORDER, threshold_factors=(2.0, 2.5, 3.0, 3.5, 4.0)):
    """Run both estimators over one prepared data set.

    search_mask   where the by-hand method is allowed to look for the loudest excursion
    offsource_mask what it calls quiet, for the envelope threshold
    windows       named boolean masks scored by the template bank
    """
    times = prep["times"]
    wb = prep["whitened_band"]

    t_start, t_peak, env_peak, env_baseline = choose_window(wb, times, search_mask, offsource_mask)
    hand = track_fit(wb, times, t_start, t_peak)
    hand_scan = threshold_scan(wb, times, search_mask, offsource_mask, threshold_factors)

    bank = bank_scan(prep["filterer"], windows, mc_grid, eta_grid, fhigh_grid, flow, pn_order)
    out = {}
    for name, st in bank.items():
        mc_peak, lo, hi = half_width(mc_grid, st["mc_profile"], drop=0.5)
        out[name] = {
            "best": st["best"],
            "mc_grid": mc_grid.tolist(),
            "mc_profile": st["mc_profile"].tolist(),
            "mc_profile_eta": st["mc_profile_eta"].tolist(),
            "mc_profile_fhigh": st["mc_profile_fhigh"].tolist(),
            "eta_grid": eta_grid.tolist(),
            "eta_profile": st["eta_profile"].tolist(),
            "mc_at_peak": mc_peak, "mc_lo_halfsnr": lo, "mc_hi_halfsnr": hi,
        }
    return {"bank": out,
            "hand": hand,
            "hand_threshold_scan": hand_scan,
            "envelope": {"t_start": t_start, "t_peak": t_peak,
                         "peak": env_peak, "baseline": env_baseline}}


def refine(filterer, window, around, eta, fhigh, flow=FLOW, pn_order=PN_ORDER,
           span=2.0, step=0.05):
    """Fine Mc scan at fixed (eta, fhigh), to read the peak off the coarse grid.

    Returns (mc grid, snr profile).
    """
    grid = np.round(np.arange(around - span, around + span + 1e-9, step), 4)
    prof = np.array([filterer.peak(window, mc, eta, flow, fhigh, pn_order)[0] for mc in grid])
    return grid, prof
