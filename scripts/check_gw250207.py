#!/usr/bin/env python3
"""Bounded two-detector check of already-catalogued GW250207_115645.

Run with local official 4096 Hz HDF5 files as positional H1 and L1 arguments.
This does not fetch data or write the legacy GW150914 output.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import sys

import h5py
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from chirpfit.pipeline import prepare
from chirpfit.matchedfilter import bank_scan

FS = 4096
FILE_START = 1422962688
FILE_SECONDS = 4096
START = 1422964618
SECONDS = 8
EVENT_OFFSET = 5.3
BASE = "https://gwosc.org/archive/data/O4c1DiscC00_4KHZ_R1/1422917632"
LEDGER = {
    "H1": ("H-H1", 47489228, "7c58179150d5c11e06c07a5d9e17e46d5c5f4a8df375b6a2e90254999157940f"),
    "L1": ("L-L1", 128683834, "3f4b1bd706321ea7ff9e1f5e3946488f141e21b08d838659f6fd7f748120b775"),
}
# Same predetermined grid and window width applied to both detectors and all controls.
MC = np.arange(18.0, 50.01, 0.5)
ETA = (0.25, 0.22, 0.18)
FHIGH = (120.0, 180.0, 260.0)
HALF_WINDOW = 0.125
CONTROL_CENTERS = tuple(np.arange(1.0, 4.51, 0.25)) + (6.5, 6.75, 7.0)


def required_flag(f, keys, name, sec):
    names = [s.decode() for s in f[keys[0]][:]]
    mask = f[keys[1]]
    if (mask.shape != (FILE_SECONDS,) or mask.attrs["Xstart"] != FILE_START
            or mask.attrs["Xspacing"] != 1):
        raise ValueError(f"Wrong GPS axis for {keys[1]}")
    return np.all((mask[sec:sec + SECONDS] & (1 << names.index(name))) != 0)


def verified_slice(path, det):
    prefix, size, expected = LEDGER[det]
    # Bound the read and decode only the immutable bytes used for SHA-256.
    with path.open("rb") as source:
        payload = source.read(size + 1)
    if len(payload) != size or hashlib.sha256(payload).hexdigest() != expected:
        raise ValueError(f"{det} source size or SHA-256 mismatch")
    sec = START - FILE_START
    with h5py.File(io.BytesIO(payload), "r") as f:
        strain = f["strain/Strain"]
        if (f["meta/Detector"][()].decode() != det
                or f["meta/GPSstart"][()] != FILE_START
                or f["meta/Duration"][()] != FILE_SECONDS
                or strain.shape != (FILE_SECONDS * FS,)
                or strain.attrs["Xstart"] != FILE_START
                or strain.attrs["Xspacing"] != 1 / FS):
            raise ValueError(f"{det} detector, sampling rate or GPS metadata mismatch")
        dq = ("quality/simple/DQShortnames", "quality/simple/DQmask")
        inj = ("quality/injections/InjShortnames", "quality/injections/Injmask")
        for keys, flag in ((dq, "DATA"), (dq, "CBC_CAT1"), (inj, "NO_CBC_HW_INJ")):
            if not required_flag(f, keys, flag, sec):
                raise ValueError(f"{det} required quality flag absent: {flag}")
        x = np.asarray(strain[sec * FS:(sec + SECONDS) * FS], dtype="<f8")
    if len(x) != FS * SECONDS or not np.isfinite(x).all():
        raise ValueError(f"{det} input slice is incomplete or nonfinite")
    return x, {"url": f"{BASE}/{prefix}_GWOSC_O4c1DiscC00_4KHZ_R1-{FILE_START}-{FILE_SECONDS}.hdf5",
               "bytes": size, "sha256": expected,
               "slice_float64le_sha256": hashlib.sha256(x.tobytes()).hexdigest()}


def analyze(path, det):
    x, provenance = verified_slice(path, det)
    prep = prepare(x, fs=FS, psd_seconds=2.0)
    t = prep["times"]
    centers = {"on": EVENT_OFFSET, **{f"control_{i}": c for i, c in enumerate(CONTROL_CENTERS)}}
    windows = {k: ((t >= c - HALF_WINDOW) & (t < c + HALF_WINDOW)) for k, c in centers.items()}
    bank = bank_scan(prep["filterer"], windows, MC, ETA, FHIGH)
    peaks = {k: v["best"] for k, v in bank.items()}
    for v in peaks.values():
        v["offset_from_catalog_s"] = v.pop("time") - EVENT_OFFSET
    on = peaks.pop("on")
    control = max(peaks.values(), key=lambda p: p["snr"])
    return {"on_source": on, "loudest_equal_width_control": control,
            "control_count": len(peaks), "control_centers_s": list(CONTROL_CENTERS),
            "psd_segments": prep["psd_segments"], "provenance": provenance}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("h1", type=Path)
    p.add_argument("l1", type=Path)
    a = p.parse_args()
    try:
        results = {det: analyze(path, det) for det, path in [("H1", a.h1), ("L1", a.l1)]}
    except (OSError, KeyError, ValueError) as exc:
        p.exit(2, f"Input/analysis failed: {exc}\n")
    dt = results["H1"]["on_source"]["offset_from_catalog_s"] - results["L1"]["on_source"]["offset_from_catalog_s"]
    print(json.dumps({"event": "GW250207_115645-v1",
                      "event_catalog": "https://gwosc.org/eventapi/html/O4_Discovery_Papers/GW250207_115645/v1/",
                      "license": "CC BY 4.0", "gps_start": START, "duration_s": SECONDS,
                      "sample_rate_hz": FS, "grid": {"detector_frame_mchirp_msun": MC.tolist(), "eta": ETA,
                                                       "band_low_hz": 35.0, "band_high_hz": FHIGH, "pn_order": 2},
                      "peak_delay_H1_minus_L1_s": dt, "detectors": results},
                     indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
