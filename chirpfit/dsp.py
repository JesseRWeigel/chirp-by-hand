"""Signal processing, written directly on numpy.

scipy is not installed on the machine this was built on, so every filter here is
implemented from scratch rather than imported. That is a deliberate choice and it is
stated in the README. numpy 2.5 supplies the FFT and nothing else is needed.

Everything is real-valued float64 time series sampled at a constant rate.
"""

import numpy as np


def tukey(n, alpha=0.25):
    """Tukey (tapered cosine) window of length n.

    alpha is the fraction of the window that is taper, split between the two ends.
    alpha=0 gives a rectangular window, alpha=1 gives a Hann window.
    """
    if not 0.0 <= alpha <= 1.0:
        raise ValueError("alpha must be in [0, 1]")
    w = np.ones(n)
    taper = int(alpha * n / 2)
    if taper < 1:
        return w
    k = np.arange(taper)
    ramp = 0.5 * (1.0 + np.cos(np.pi * (k / taper - 1.0)))
    w[:taper] = ramp
    w[n - taper:] = ramp[::-1]
    return w


def hann(n):
    """Periodic Hann window, the one Welch averaging wants."""
    return np.hanning(n + 1)[:-1]


def welch_psd(x, fs, nperseg, overlap=0.5, average="median"):
    """One-sided power spectral density by Welch's method.

    Returns (freqs, psd) with psd in units of x^2 per Hz.

    average="median" is what gravitational-wave analyses use, because a loud transient in
    one segment biases a mean PSD upward and then the whitening suppresses the very signal
    you are looking for. The median of an exponential distribution is ln(2) times its mean,
    so the median is divided by ln(2) to stay an unbiased estimator of the true PSD.
    """
    nperseg = int(nperseg)
    if nperseg > len(x):
        raise ValueError("nperseg longer than the data")
    step = max(1, int(nperseg * (1.0 - overlap)))
    w = hann(nperseg)
    norm = 2.0 / (fs * np.sum(w**2))
    starts = range(0, len(x) - nperseg + 1, step)
    segs = np.array([np.abs(np.fft.rfft(x[s:s + nperseg] * w))**2 * norm for s in starts])
    if len(segs) == 0:
        raise ValueError("no complete segments")
    if average == "median":
        psd = np.median(segs, axis=0) / np.log(2.0)
    elif average == "mean":
        psd = segs.mean(axis=0)
    else:
        raise ValueError("average must be 'median' or 'mean'")
    return np.fft.rfftfreq(nperseg, 1.0 / fs), psd, len(segs)


def whiten(x, fs, psd_freqs, psd, window_alpha=0.25):
    """Divide out the noise amplitude spectrum so every frequency carries equal weight.

    This is the step that makes GW150914 visible. Raw LIGO strain is dominated by seismic
    noise below 30 Hz and by the violin modes of the mirror suspensions near 500 Hz, both
    orders of magnitude above the astrophysical band. Dividing the Fourier amplitude by
    sqrt(PSD) leaves a series whose noise is white with unit variance, so a deviation of
    three counts really is a three sigma deviation at every frequency.

    The sqrt(2/fs) factor is what makes the output unit variance: with a one-sided PSD
    normalised so that the total variance is the integral of S(f) over positive f, the
    whitened Fourier coefficients need scaling by sqrt(2 * df) * sqrt(N) / sqrt(N), which
    reduces to sqrt(2/fs) once numpy's unnormalised rfft is accounted for.
    """
    n = len(x)
    freqs = np.fft.rfftfreq(n, 1.0 / fs)
    xf = np.fft.rfft(x * tukey(n, window_alpha))
    s = np.interp(freqs, psd_freqs, psd)
    out = np.fft.irfft(xf / np.sqrt(s) * np.sqrt(2.0 / fs), n=n)
    return out


def band_mask(freqs, flow, fhigh, roll=4.0):
    """Smooth band-pass mask, a product of two tanh edges.

    A brick wall in the frequency domain rings in the time domain, which for a signal
    lasting a fifth of a second is fatal. The tanh edges have a transition width of
    roughly 2*roll Hz and no ripple.
    """
    m = 0.5 * (1.0 + np.tanh((freqs - flow) / roll))
    m *= 0.5 * (1.0 - np.tanh((freqs - fhigh) / roll))
    return m


def bandpass(x, fs, flow, fhigh, roll=4.0):
    """Zero-phase band-pass by masking the real FFT."""
    n = len(x)
    freqs = np.fft.rfftfreq(n, 1.0 / fs)
    return np.fft.irfft(np.fft.rfft(x) * band_mask(freqs, flow, fhigh, roll), n=n)


def analytic(x):
    """Analytic signal (Hilbert transform), used only for the envelope.

    Zeroes the negative frequencies and doubles the positive ones.
    """
    n = len(x)
    xf = np.fft.fft(x)
    h = np.zeros(n)
    h[0] = 1.0
    if n % 2 == 0:
        h[n // 2] = 1.0
        h[1:n // 2] = 2.0
    else:
        h[1:(n + 1) // 2] = 2.0
    return np.fft.ifft(xf * h)


def envelope(x):
    return np.abs(analytic(x))


def zero_crossings(x, t):
    """Times where x crosses zero, by linear interpolation between the bracketing samples.

    This is the measurement the whole by-hand method rests on. Successive crossings of a
    nearly sinusoidal signal are half a cycle apart, so the reciprocal of twice the gap is
    an instantaneous frequency. It uses no model of the waveform at all, which is the
    point: the frequency track has to come from the data before any chirp mass can be
    fitted to it.
    """
    s = np.sign(x)
    # A sample sitting exactly on zero would produce two crossings; nudge it.
    s[s == 0] = 1.0
    idx = np.nonzero(np.diff(s))[0]
    if len(idx) == 0:
        return np.array([])
    x0, x1 = x[idx], x[idx + 1]
    t0, t1 = t[idx], t[idx + 1]
    return t0 + (t1 - t0) * (-x0) / (x1 - x0)


def crossing_frequencies(x, t):
    """(midpoint times, instantaneous frequencies) from successive zero crossings."""
    tc = zero_crossings(x, t)
    if len(tc) < 2:
        return np.array([]), np.array([])
    gaps = np.diff(tc)
    return 0.5 * (tc[:-1] + tc[1:]), 1.0 / (2.0 * gaps)
