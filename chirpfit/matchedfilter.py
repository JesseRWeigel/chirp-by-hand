"""Matched filtering against a bank of TaylorF2 templates.

The normalisation is chosen so the output is directly interpretable: for whitened data
that is pure Gaussian noise, |z(t)| is Rayleigh distributed with unit scale, so its mean
is sqrt(pi/2) = 1.253 and its standard deviation is 0.655. That is not asserted from
theory alone. verify.sh measures it on real off-source LIGO noise, because a matched
filter whose normalisation is wrong produces a plausible-looking number for every input
and is exactly the failure mode this project has to rule out.
"""

import numpy as np

from .dsp import band_mask
from .waveform import taylorf2


class Filterer:
    """Holds the parts of the calculation that do not change from template to template.

    The whitened data's FFT and the interpolated PSD are computed once. A bank scan over
    a few thousand templates then costs one inverse FFT each instead of five.
    """

    def __init__(self, whitened, fs, psd_freqs, psd):
        self.n = len(whitened)
        self.fs = float(fs)
        self.freqs = np.fft.rfftfreq(self.n, 1.0 / self.fs)
        self.data_fft = np.fft.fft(whitened)
        self.psd = np.interp(self.freqs, psd_freqs, psd)
        self.times = np.arange(self.n) / self.fs

    def template(self, mc_msun, eta, flow, fhigh, pn_order=2, roll=4.0):
        """Whitened one-sided template spectrum, and its time-domain norm."""
        hw = taylorf2(self.freqs, mc_msun, eta, pn_order)
        hw = hw * band_mask(self.freqs, flow, fhigh, roll) / np.sqrt(self.psd)
        hw[0] = 0.0
        # Parseval: sum over the real time series of h^2, from the one-sided spectrum.
        power = np.abs(hw) ** 2
        total = power[0] + 2.0 * power[1:-1].sum() + power[-1]
        return hw, np.sqrt(total / self.n)

    def snr(self, mc_msun, eta, flow=35.0, fhigh=300.0, pn_order=2, roll=4.0):
        """Complex-magnitude matched filter SNR as a function of time.

        Correlating against the ANALYTIC template (positive frequencies only, doubled)
        rather than the real one is what maximises over the unknown coalescence phase
        without a search: the magnitude of the complex output is already the phase
        maximised statistic.
        """
        hw, norm = self.template(mc_msun, eta, flow, fhigh, pn_order, roll)
        if not np.isfinite(norm) or norm <= 0:
            raise ValueError("template has zero norm; check the band edges")
        spec = np.zeros(self.n, dtype=complex)
        spec[: len(self.freqs)] = 2.0 * hw
        z = np.fft.ifft(self.data_fft * np.conj(spec))
        return np.abs(z) / norm

    def peak(self, window, mc_msun, eta, flow=35.0, fhigh=300.0, pn_order=2, roll=4.0):
        """(max SNR, time of max) restricted to a boolean time mask."""
        s = self.snr(mc_msun, eta, flow, fhigh, pn_order, roll)
        sub = s[window]
        i = int(np.argmax(sub))
        return float(sub[i]), float(self.times[window][i])


def bank_scan(filterer, windows, mcs, etas, fhighs, flow=35.0, pn_order=2):
    """Sweep a three dimensional bank once, scoring every named time window as it goes.

    fhigh is treated as a template parameter rather than a fixed analysis choice. The
    reason is worth stating plainly: TaylorF2 describes an inspiral, and GW150914 ends in
    a merger and ringdown that no inspiral model contains. Where to stop the template is
    therefore part of the model, not a setting, and letting the data choose it beats
    fixing it by hand at a value that flatters the answer.

    windows maps a name to a boolean mask over filterer.times. The same template is scored
    against all of them in one pass, which is what makes the on-source measurement and its
    off-source background cost the same as the measurement alone.

    Returns {name: {"best": ..., "mc_profile": ..., "eta_profile": ...}}.
    """
    mcs = np.asarray(mcs, dtype=float)
    etas = np.asarray(etas, dtype=float)
    state = {name: {"best": {"snr": -1.0},
                    "mc_profile": np.full(len(mcs), -1.0),
                    "mc_profile_eta": np.zeros(len(mcs)),
                    "mc_profile_fhigh": np.zeros(len(mcs)),
                    "eta_profile": np.full(len(etas), -1.0)}
             for name in windows}
    for ei, eta in enumerate(etas):
        for fhigh in fhighs:
            for i, mc in enumerate(mcs):
                series = filterer.snr(mc, eta, flow, fhigh, pn_order)
                for name, mask in windows.items():
                    sub = series[mask]
                    j = int(np.argmax(sub))
                    s = float(sub[j])
                    st = state[name]
                    if s > st["mc_profile"][i]:
                        st["mc_profile"][i] = s
                        st["mc_profile_eta"][i] = eta
                        st["mc_profile_fhigh"][i] = fhigh
                    if s > st["eta_profile"][ei]:
                        st["eta_profile"][ei] = s
                    if s > st["best"]["snr"]:
                        st["best"] = {"snr": s, "mc": float(mc), "eta": float(eta),
                                      "fhigh": float(fhigh),
                                      "time": float(filterer.times[mask][j])}
    return state


def half_width(mcs, profile, drop=0.5):
    """Range of Mc where the SNR profile stays within `drop` of its peak.

    Returns (mc_at_peak, lo, hi). Used for the uncertainty, with the interval width
    justified in the README rather than assumed here.
    """
    mcs = np.asarray(mcs, dtype=float)
    profile = np.asarray(profile, dtype=float)
    i = int(np.argmax(profile))
    inside = profile >= profile[i] - drop
    return float(mcs[i]), float(mcs[inside].min()), float(mcs[inside].max())
