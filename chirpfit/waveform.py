"""The two pieces of physics this project fits, and nothing else.

1. How the gravitational-wave frequency of a circular binary sweeps upward as the orbit
   decays. At leading (Newtonian, "0PN") order this is

       df/dt = (96/5) * pi^(8/3) * (G Mc / c^3)^(5/3) * f^(11/3)

   which is remarkable in that the ONLY property of the binary appearing in it is the
   chirp mass Mc = (m1 m2)^(3/5) / (m1 + m2)^(1/5). Two very different pairs of masses
   with the same Mc sweep through the band identically at this order. That is the central
   fact of this project, and it is why the fit measures Mc and does not measure m1 and m2.

2. The stationary-phase-approximation frequency-domain waveform, TaylorF2, which is what
   a matched filter needs. Its phase to 2PN order is

       Psi(f) = 2 pi f t_c - phi_c - pi/4
                + (3 / (128 eta v^5)) [ 1
                                       + (3715/756 + 55 eta/9) v^2
                                       - 16 pi v^3
                                       + (15293365/508032 + 27145 eta/504
                                          + 3085 eta^2/72) v^4 ]

   with v = (pi M f)^(1/3), M the total mass in seconds, eta = m1 m2 / M^2 the symmetric
   mass ratio. Set eta and M through (Mc, eta): M = Mc / eta^(3/5).

   Note where eta appears. The leading term carries 1/(eta v^5) = 1/(eta (pi M f)^(5/3)),
   and eta * M^(5/3) = Mc^(5/3) exactly, so eta cancels out of the leading term. It only
   enters from the 1PN term onward, multiplied by v^2. That is the quantitative form of
   "the frequency sweep pins the chirp mass and barely constrains the mass ratio".
"""

import numpy as np

from .constants import TSUN

# 3/8 * 5/96 / pi^(8/3), collected once so the two directions cannot drift apart.
_DFDT_COEFF = (96.0 / 5.0) * np.pi ** (8.0 / 3.0)


def dfdt_coefficient(mc_msun):
    """The k in df/dt = k f^(11/3), for a chirp mass in solar masses. Units s^(5/3)."""
    return _DFDT_COEFF * (mc_msun * TSUN) ** (5.0 / 3.0)


def fminus83_slope(mc_msun):
    """d(f^(-8/3))/dt, which the 0PN law makes a constant.

    Differentiating f^(-8/3) and substituting df/dt = k f^(11/3) gives -(8/3) k, with no
    residual frequency dependence. So a plot of f^(-8/3) against t is a straight line
    whose slope is the entire measurement. This is the "by hand" fit.
    """
    return -(8.0 / 3.0) * dfdt_coefficient(mc_msun)


def mc_from_fminus83_slope(slope):
    """Invert fminus83_slope. Returns a chirp mass in solar masses.

    A non-negative slope means the measured frequency was not rising, so no chirp mass
    exists that could have produced it. That returns NaN rather than a complex number or
    a silently wrong magnitude, because "the fit found nothing" has to stay
    distinguishable from "the fit found a small mass". The negative control depends on it.
    """
    slope = np.asarray(slope, dtype=float)
    with np.errstate(invalid="ignore"):
        k = -slope * 3.0 / 8.0
        out = np.where(k > 0, (np.abs(k) / _DFDT_COEFF) ** 0.6 / TSUN, np.nan)
    return out if out.ndim else float(out)


def f_of_t_0pn(tau, mc_msun):
    """Frequency at a time tau BEFORE coalescence, 0PN. tau in seconds."""
    mc = mc_msun * TSUN
    tau = np.asarray(tau, dtype=float)
    return (1.0 / np.pi) * (5.0 / (256.0 * np.maximum(tau, 1e-12))) ** 0.375 * mc ** (-0.625)


def tau_of_f_0pn(f, mc_msun):
    """Time to coalescence from frequency f, 0PN. Inverse of f_of_t_0pn."""
    mc = mc_msun * TSUN
    return (5.0 / 256.0) * (np.pi * np.asarray(f, dtype=float)) ** (-8.0 / 3.0) * mc ** (-5.0 / 3.0)


def masses_from_mc_eta(mc_msun, eta):
    """(m1, m2) in solar masses. eta = 0.25 is equal mass; smaller eta is more unequal."""
    eta = np.asarray(eta, dtype=float)
    m_total = mc_msun / eta ** 0.6
    disc = np.sqrt(np.maximum(1.0 - 4.0 * eta, 0.0))
    return 0.5 * m_total * (1.0 + disc), 0.5 * m_total * (1.0 - disc)


def mc_eta_from_masses(m1, m2):
    m_total = m1 + m2
    return (m1 * m2) ** 0.6 / m_total ** 0.2, m1 * m2 / m_total**2


def taylorf2(freqs, mc_msun, eta, pn_order=2):
    """One-sided TaylorF2 waveform, unit amplitude scale, t_c = 0 and phi_c = 0.

    Amplitude goes as f^(-7/6), which also falls out of the stationary phase
    approximation. pn_order selects how much of the phase series to keep: 0 gives the
    Newtonian term alone, which depends only on the chirp mass.
    """
    if pn_order not in (0, 1, 2):
        raise ValueError("pn_order must be 0, 1 or 2")
    if not 0.0 < eta <= 0.25:
        raise ValueError("eta must be in (0, 0.25]")
    mc = mc_msun * TSUN
    m_total = mc / eta**0.6
    f = np.maximum(np.asarray(freqs, dtype=float), 1e-3)
    v = (np.pi * m_total * f) ** (1.0 / 3.0)

    series = np.ones_like(v)
    if pn_order >= 1:
        series = series + (3715.0 / 756.0 + 55.0 * eta / 9.0) * v**2 - 16.0 * np.pi * v**3
    if pn_order >= 2:
        series = series + (15293365.0 / 508032.0 + 27145.0 * eta / 504.0
                           + 3085.0 * eta**2 / 72.0) * v**4
    psi = series * 3.0 / (128.0 * eta * v**5)
    return f ** (-7.0 / 6.0) * np.exp(-1j * psi)


def taylorf2_tau_of_frequency(freqs, mc_msun, eta, pn_order=2):
    """Time to coalescence implied by the TaylorF2 phase, by the stationary phase
    condition tau(f) = -(1/2pi) dPsi/df, evaluated numerically from taylorf2 itself.

    Kept separate so it can be checked against the independently derived 0PN closed form
    tau_of_f_0pn. If a PN coefficient in taylorf2 is mistyped, the 0PN limit of this
    function stops matching tau_of_f_0pn and the test says so. Reading the phase back out
    of the complex waveform (rather than recomputing the series here) is what makes the
    check bite: it exercises the same code path the matched filter uses.
    """
    f = np.atleast_1d(np.asarray(freqs, dtype=float))
    step = f * 1e-4
    # -angle() recovers psi modulo 2pi; the derivative is taken from a small enough step
    # that the wrap can be undone by choosing the branch nearest zero difference.
    hi = -np.angle(taylorf2(f + step, mc_msun, eta, pn_order))
    lo = -np.angle(taylorf2(f - step, mc_msun, eta, pn_order))
    d = hi - lo
    d = d - 2.0 * np.pi * np.round(d / (2.0 * np.pi))
    return -d / (2.0 * step) / (2.0 * np.pi)
