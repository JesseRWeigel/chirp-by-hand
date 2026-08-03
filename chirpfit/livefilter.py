"""A deliberately plain matched filter, written so a JavaScript copy can mirror it exactly.

The published page recomputes the matched filter in the browser every time the reader
drags a mass slider. That JavaScript is a second, independent implementation of the same
arithmetic, and the browser check compares it against the numbers this module produces.
Neither is allowed to be the definition of correct on its own.

Everything here is index arithmetic on a real FFT of a fixed-length buffer, with no
interpolation and no windowing, so the two implementations have nothing to disagree about
except the physics.
"""

import numpy as np

from .waveform import taylorf2


def live_snr(data, fs, psd, k0, k1, mc, eta, flow=35.0, fhigh=300.0, roll=4.0, pn_order=2):
    """Matched filter SNR time series.

    data  whitened strain, length n, a power of two
    psd   noise PSD for FFT bins k0..k1 inclusive, length k1 - k0 + 1
    k0,k1 the only bins the template is allowed to occupy; everything else is zeroed

    Returns |z(t)| / ||h||, which for whitened Gaussian noise is Rayleigh with unit scale.
    """
    n = len(data)
    freqs = np.arange(k0, k1 + 1) * (fs / n)
    h = taylorf2(freqs, mc, eta, pn_order)
    mask = 0.5 * (1.0 + np.tanh((freqs - flow) / roll))
    mask *= 0.5 * (1.0 - np.tanh((freqs - fhigh) / roll))
    hw = h * mask / np.sqrt(psd)

    spec = np.zeros(n, dtype=complex)
    spec[k0:k1 + 1] = 2.0 * hw
    # Parseval over the one-sided spectrum: every bin here is strictly interior, so each
    # counts twice and neither DC nor Nyquist needs a special case.
    norm = np.sqrt(2.0 * np.sum(np.abs(hw) ** 2) / n)
    z = np.fft.ifft(np.fft.fft(data) * np.conj(spec))
    return np.abs(z) / norm
