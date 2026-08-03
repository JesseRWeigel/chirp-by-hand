"""Physical constants, in SI and in the geometrised units the waveform algebra uses.

Values are CODATA 2018 / IAU nominal. TSUN is the one that matters: it is the time a
light ray takes to cross half a Schwarzschild radius of one solar mass, and it converts a
mass in solar masses into the seconds that appear in every post-Newtonian expression.
"""

G_SI = 6.67430e-11          # m^3 kg^-1 s^-2, CODATA 2018
C_SI = 2.99792458e8         # m s^-1, exact by definition
# The solar mass enters every formula here only through GM/c^3, and GM_sun is known to
# nine digits while G alone is known to five. Taking the product as primary, the way LAL
# does, keeps TSUN at the accuracy the measurement deserves.
GM_SUN_SI = 1.32712442099e20      # m^3 s^-2, IAU 2015 nominal
TSUN = GM_SUN_SI / C_SI**3        # seconds per solar mass, 4.925490947e-6
MSUN_SI = GM_SUN_SI / G_SI        # kg, implied

# GW150914, the published numbers this project is checked against.
# Source: LIGO/Virgo GWTC-1, Abbott et al. 2019, Phys. Rev. X 9, 031040, Table I.
# The chirp mass a matched filter measures is the DETECTOR-frame one, redshifted by
# (1 + z). GWTC-1 quotes source-frame Mc = 28.6 (+1.7 -1.5) and z = 0.09 (+0.03 -0.03),
# so the detector-frame value is 28.6 * 1.09 = 31.2, quoted in the same table as 31.2.
PUBLISHED = {
    "event": "GW150914",
    "gps": 1126259462.4,
    "mc_source_msun": 28.6,
    "mc_source_hi": 1.7,
    "mc_source_lo": 1.5,
    "redshift": 0.09,
    "mc_detector_msun": 31.2,
    "mc_detector_hi": 1.9,
    "mc_detector_lo": 1.6,
    "m1_source_msun": 35.6,
    "m2_source_msun": 30.6,
    "network_snr": 24.4,
    "reference": "Abbott et al. 2019, GWTC-1, Phys. Rev. X 9, 031040, Table I",
}
