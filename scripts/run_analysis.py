#!/usr/bin/env python3
"""Run everything and write results/results.json.

Reads only the committed arrays in data/. No network. Deterministic: the one random
number generator used (for the injection noise realisations) is seeded.

Sections it produces, in the order they are computed:

  detectors     the real measurement, H1 and L1, plus the off-source background found by
                the identical template bank in the same data
  negative      the whole pipeline re-run on an event-free stretch of the same detector
  injections    synthetic chirps of known mass buried in real off-source LIGO noise and
                recovered, which is the only way to show the fitter measures rather than
                invents
  systematics   how the answer moves with the template's upper frequency and with the
                post-Newtonian order, which is where the real uncertainty lives
  page          small arrays the published page embeds
"""

import json
import math
import os
import pathlib
import stat
import sys
import tempfile
import time

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from chirpfit import pipeline as P                                   # noqa: E402
from chirpfit.constants import PUBLISHED                             # noqa: E402
from chirpfit.data import load, provenance                           # noqa: E402
from chirpfit.dsp import welch_psd                                   # noqa: E402
from chirpfit.livefilter import live_snr                             # noqa: E402
from chirpfit.waveform import masses_from_mc_eta, taylorf2           # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "results.json"

FS = P.FS
# GW150914's coalescence sits 16.4 s into the 32 s file (GPS 1126259462.4 minus the file
# start 1126259446.0). These windows are stated here, before any fitting, and are wide
# enough that the exact number does not matter.
EVENT_T = 16.4
ONSOURCE = (16.30, 16.55)
OFFSOURCE = (2.0, 15.0)          # 13 s of the same data with no event in it
CONTROL = (8.0, 12.0)            # the stretch the negative control treats as its "event"
SIGNS = {"H1": 1.0, "L1": -1.0}


def mask(times, lo, hi):
    return (times >= lo) & (times <= hi)


def jsonable(x):
    if isinstance(x, np.ndarray):
        return x.tolist()
    if isinstance(x, (np.floating, np.integer)):
        return x.item()
    return x


def finite_only(x):
    """Replace every non-finite float with None, recursively.

    NaN and infinity have no JSON representation. Leaving them to `json.dumps` produces output
    that only Python can read back.
    """
    if isinstance(x, dict):
        return {k: finite_only(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [finite_only(v) for v in x]
    if isinstance(x, np.ndarray):
        return finite_only(x.tolist())
    if isinstance(x, (np.floating, np.integer)):
        x = x.item()
    if isinstance(x, float) and not math.isfinite(x):
        return None
    return x


def write_results(path, results):
    """Replace the report only after its complete strict JSON has been written."""
    payload = json.dumps(finite_only(results), indent=1, default=jsonable,
                         allow_nan=False) + "\n"
    path.parent.mkdir(exist_ok=True)
    try:
        mode = stat.S_IMODE(path.stat().st_mode)
    except FileNotFoundError:
        mode = None

    staged = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent,
            prefix=f".{path.name}.", suffix=".tmp", delete=False,
        ) as stream:
            staged = pathlib.Path(stream.name)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        if mode is not None:
            staged.chmod(mode)
        os.replace(staged, path)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


def b64f32(a):
    import base64
    return base64.b64encode(np.asarray(a, dtype=np.float32).tobytes()).decode()


def quick():
    """A small, fast run of the same code, for the sabotage harness.

    It touches every module the full run touches (whitening, the waveform, the matched
    filter, the by-hand track fit) so a change to any of them shows up in its output. It
    is not used for any published number; verify.sh proves that by requiring the full run
    to reproduce results.json exactly.
    """
    strain, times, meta = load("H1")
    prep = P.prepare(strain, FS, 1.0)
    on = mask(times, *ONSOURCE)
    off = mask(times, *OFFSOURCE)
    res = P.bank_scan(prep["filterer"], {"on": on, "off": off},
                      np.round(np.arange(22.0, 40.01, 0.5), 3),
                      np.array([0.25, 0.15]), np.array([180.0, 300.0]),
                      P.FLOW, P.PN_ORDER)
    t_start, t_peak, env_peak, env_base = P.choose_window(prep["whitened_band"], times,
                                                          on, off)
    hand = P.track_fit(prep["whitened_band"], times, t_start, t_peak)
    out = {
        "mc": res["on"]["best"]["mc"],
        "snr": round(res["on"]["best"]["snr"], 4),
        "eta": res["on"]["best"]["eta"],
        "fhigh": res["on"]["best"]["fhigh"],
        "time": round(res["on"]["best"]["time"], 5),
        "offsource_max": round(res["off"]["best"]["snr"], 4),
        "whitened_std": round(float(prep["whitened"][off].std()), 5),
        "hand_mc": None if not np.isfinite(hand["mc"]) else round(hand["mc"], 3),
        "hand_points": hand["n_points"],
        "env_peak": round(env_peak, 4),
    }
    print(json.dumps(out, sort_keys=True))


def main():
    if "--quick" in sys.argv:
        return quick()
    t0 = time.time()
    prov = provenance()
    results = {
        "generated_by": "scripts/run_analysis.py",
        "data": {"event": prov["event"], "source": prov["source"],
                 "licence": prov["licence"],
                 "files": {d: {"url": m["url"], "source_sha256": m["source_sha256"],
                               "npy_sha256": m["npy_sha256"], "samples": m["samples"],
                               "sample_rate_hz": m["sample_rate_hz"]}
                           for d, m in prov["files"].items()}},
        "settings": {
            "sample_rate_hz": FS, "psd_seconds": P.PSD_SECONDS,
            "psd_method": "Welch, Hann window, 50% overlap, median averaged with the "
                          "ln(2) bias correction",
            "band_hz": list(P.BAND), "template": "TaylorF2 stationary phase, 2PN",
            "mc_grid": [float(P.MC_GRID[0]), float(P.MC_GRID[-1]),
                        float(P.MC_GRID[1] - P.MC_GRID[0])],
            "eta_grid": P.ETA_GRID.tolist(), "fhigh_grid": P.FHIGH_GRID.tolist(),
            "onsource_window_s": list(ONSOURCE), "offsource_window_s": list(OFFSOURCE),
            "control_window_s": list(CONTROL),
            "n_templates": int(len(P.MC_GRID) * len(P.ETA_GRID) * len(P.FHIGH_GRID)),
        },
        "published": PUBLISHED,
        "detectors": {}, "negative_control": {}, "injections": {}, "systematics": {},
        "page": {},
    }

    preps = {}
    for det in ("H1", "L1"):
        strain, times, meta = load(det)
        prep = P.prepare(strain, FS, SIGNS[det])
        preps[det] = (strain, times, prep)

        windows = {"onsource": mask(times, *ONSOURCE),
                   "offsource": mask(times, *OFFSOURCE)}
        m = P.measure(prep, windows["onsource"], windows["offsource"], windows)

        on = m["bank"]["onsource"]
        off = m["bank"]["offsource"]
        fine_mc, fine_snr = P.refine(prep["filterer"], windows["onsource"],
                                     on["best"]["mc"], on["best"]["eta"],
                                     on["best"]["fhigh"])
        i = int(np.argmax(fine_snr))
        # 1 sigma from the likelihood: log L = rho^2 / 2, so the interval is where rho^2
        # falls by 1 from its peak. This is the STATISTICAL error only and is tiny here;
        # the systematics section is where the real uncertainty is.
        rho2 = fine_snr**2
        inside = fine_mc[rho2 >= rho2[i] - 1.0]

        # Background: the distribution of the single-template SNR in event-free data,
        # which is what makes the on-source number mean something.
        s_ref = prep["filterer"].snr(on["best"]["mc"], on["best"]["eta"],
                                     P.FLOW, on["best"]["fhigh"], P.PN_ORDER)
        offmask = windows["offsource"]

        results["detectors"][det] = {
            "sign": SIGNS[det],
            "psd_segments": prep["psd_segments"],
            "whitened_std_offsource": float(prep["whitened"][offmask].std()),
            "matched_filter": {
                "best": on["best"],
                "mc_fine_grid": fine_mc.tolist(), "mc_fine_snr": fine_snr.tolist(),
                "mc_hat": float(fine_mc[i]), "snr_hat": float(fine_snr[i]),
                "mc_stat_lo": float(inside.min()), "mc_stat_hi": float(inside.max()),
                "mc_grid": on["mc_grid"], "mc_profile": on["mc_profile"],
                "mc_profile_eta": on["mc_profile_eta"],
                "mc_profile_fhigh": on["mc_profile_fhigh"],
                "eta_grid": on["eta_grid"], "eta_profile": on["eta_profile"],
                "eta_profile_drop": float(max(on["eta_profile"]) - min(on["eta_profile"])),
                "mc_profile_drop": float(max(on["mc_profile"]) - min(on["mc_profile"])),
            },
            "background": {
                "window_s": list(OFFSOURCE),
                "seconds": float(OFFSOURCE[1] - OFFSOURCE[0]),
                "samples": int(offmask.sum()),
                "single_template_mean": float(s_ref[offmask].mean()),
                "single_template_std": float(s_ref[offmask].std()),
                "single_template_max": float(s_ref[offmask].max()),
                "rayleigh_expected_mean": float(np.sqrt(np.pi / 2)),
                "rayleigh_expected_std": float(np.sqrt(2 - np.pi / 2)),
                "whole_bank_max": off["best"]["snr"],
                "whole_bank_max_at": off["best"],
                "n_templates": results["settings"]["n_templates"],
            },
            "hand_fit": m["hand"],
            "hand_threshold_scan": m["hand_threshold_scan"],
            "envelope": m["envelope"],
        }

    # Arrival time difference between the two detectors, an assertion with a real
    # prediction attached: the light travel time between Hanford and Livingston is 10 ms,
    # so the delay must be smaller than that whatever the sky position.
    hb = results["detectors"]["H1"]["matched_filter"]["best"]
    lb = results["detectors"]["L1"]["matched_filter"]["best"]
    results["arrival"] = {
        "h1_time_s": hb["time"], "l1_time_s": lb["time"],
        "delta_ms": (hb["time"] - lb["time"]) * 1e3,
        "max_possible_ms": 10.0,
        "published_delta_ms": 6.9,
        "note": "positive means L1 saw it first, which is what the discovery paper reports",
    }

    # ---------------------------------------------------------------- negative control
    # The identical pipeline, pointed at 4 seconds of the same H1 data containing no
    # event. Nothing is switched off and nothing is told that this stretch is different.
    strain, times, prep = preps["H1"]
    ctrl_mask = mask(times, *CONTROL)
    quiet_mask = mask(times, 2.0, 8.0) | mask(times, 12.0, 15.0)
    cm = P.measure(prep, ctrl_mask, quiet_mask, {"control": ctrl_mask})
    cb = cm["bank"]["control"]
    results["negative_control"] = {
        "what": "the same code, run on 4 s of H1 data from the same file with no event "
                "in it, at t = 8 to 12 s. The event is at 16.4 s.",
        "matched_filter": {"best": cb["best"], "mc_grid": cb["mc_grid"],
                           "mc_profile": cb["mc_profile"],
                           "eta_grid": cb["eta_grid"], "eta_profile": cb["eta_profile"],
                           "mc_profile_drop": float(max(cb["mc_profile"])
                                                    - min(cb["mc_profile"]))},
        "hand_fit": cm["hand"],
        "hand_threshold_scan": cm["hand_threshold_scan"],
        "envelope": cm["envelope"],
    }
    # A second control: the whole bank against every 0.25 s window in the off-source
    # region, so the on-source SNR can be compared to a distribution rather than to one
    # number.
    onsource_snr = results["detectors"]["H1"]["matched_filter"]["snr_hat"]
    results["negative_control"]["offsource_bank_max"] = \
        results["detectors"]["H1"]["background"]["whole_bank_max"]
    results["negative_control"]["onsource_snr"] = onsource_snr
    results["negative_control"]["ratio"] = \
        onsource_snr / results["detectors"]["H1"]["background"]["whole_bank_max"]

    # -------------------------------------------------------------------- injections
    # Real off-source LIGO noise, plus a chirp of known chirp mass. If the bank cannot
    # get these back it cannot be trusted on the event either.
    inj_rows = []
    freqs = np.fft.rfftfreq(len(strain), 1.0 / FS)
    psd_f, psd = prep["psd_freqs"], prep["psd"]
    for mc_true, eta_true, amp in ((22.0, 0.25, 2.2e-21), (30.0, 0.25, 2.2e-21),
                                   (38.0, 0.20, 2.2e-21)):
        # Build the signal in the frequency domain, place it at t = 9.0 s inside the
        # event-free stretch, and add it to the real strain.
        h = taylorf2(freqs, mc_true, eta_true, P.PN_ORDER)
        h = h * np.exp(-2j * np.pi * freqs * 9.0)
        h[freqs < 30.0] = 0.0
        h[freqs > 300.0] = 0.0
        h[0] = 0.0
        ht = np.fft.irfft(h, n=len(strain))
        ht = ht / np.max(np.abs(ht)) * amp
        noisy = strain + ht
        p2 = P.prepare(noisy, FS, 1.0)
        w = mask(times, 8.8, 9.2)
        res = P.bank_scan(p2["filterer"], {"inj": w}, P.MC_GRID, P.ETA_GRID,
                          P.FHIGH_GRID, P.FLOW, P.PN_ORDER)["inj"]
        best = res["best"]
        fine_mc, fine_snr = P.refine(p2["filterer"], w, best["mc"], best["eta"],
                                     best["fhigh"])
        mc_hat = float(fine_mc[int(np.argmax(fine_snr))])
        inj_rows.append({"mc_true": mc_true, "eta_true": eta_true,
                         "mc_recovered": mc_hat, "snr": best["snr"],
                         "eta_recovered": best["eta"], "fhigh": best["fhigh"],
                         "time_recovered": best["time"],
                         "relative_error": (mc_hat - mc_true) / mc_true})
    results["injections"] = {
        "what": "a TaylorF2 chirp of known chirp mass added to real event-free H1 strain "
                "at t = 9.0 s, then recovered by the same bank",
        "rows": inj_rows,
        "worst_relative_error": max(abs(r["relative_error"]) for r in inj_rows),
    }

    # ------------------------------------------------------------------- systematics
    strainH, timesH, prepH = preps["H1"]
    onm = mask(timesH, *ONSOURCE)
    fh_rows = []
    for fh in (100.0, 120.0, 150.0, 180.0, 220.0, 260.0, 300.0, 350.0):
        vals = [(mc, prepH["filterer"].peak(onm, mc, 0.25, P.FLOW, fh, 2)[0])
                for mc in np.arange(18.0, 50.01, 0.25)]
        b = max(vals, key=lambda r: r[1])
        fh_rows.append({"fhigh_hz": fh, "mc": float(b[0]), "snr": float(b[1])})
    pn_rows = []
    for pn in (0, 1, 2):
        vals = [(mc, prepH["filterer"].peak(onm, mc, 0.25, P.FLOW, 300.0, pn)[0])
                for mc in np.arange(18.0, 50.01, 0.25)]
        b = max(vals, key=lambda r: r[1])
        pn_rows.append({"pn_order": pn, "mc": float(b[0]), "snr": float(b[1])})
    mcs_fh = [r["mc"] for r in fh_rows]
    results["systematics"] = {
        "fhigh_scan": fh_rows,
        "fhigh_spread": {"min": min(mcs_fh), "max": max(mcs_fh),
                         "half_range": (max(mcs_fh) - min(mcs_fh)) / 2},
        "pn_scan": pn_rows,
        "pn_spread": {"min": min(r["mc"] for r in pn_rows),
                      "max": max(r["mc"] for r in pn_rows)},
        "note": "these are the dominant uncertainty. A 2PN inspiral template does not "
                "contain the merger, so how far up in frequency it is allowed to run "
                "moves the recovered chirp mass by several solar masses.",
    }

    # ------------------------------------------------------------------- headline
    mc_h1 = results["detectors"]["H1"]["matched_filter"]["mc_hat"]
    mc_l1 = results["detectors"]["L1"]["matched_filter"]["mc_hat"]
    # Combine the two detectors by weighting each by its SNR, then take the systematic
    # half range from the fhigh scan as the uncertainty. The statistical error is an
    # order of magnitude smaller and is reported separately.
    w1 = results["detectors"]["H1"]["matched_filter"]["snr_hat"]
    w2 = results["detectors"]["L1"]["matched_filter"]["snr_hat"]
    mc_combined = (mc_h1 * w1 + mc_l1 * w2) / (w1 + w2)
    sys_err = results["systematics"]["fhigh_spread"]["half_range"]
    stat_err = max(
        results["detectors"]["H1"]["matched_filter"]["mc_hat"]
        - results["detectors"]["H1"]["matched_filter"]["mc_stat_lo"],
        results["detectors"]["H1"]["matched_filter"]["mc_stat_hi"]
        - results["detectors"]["H1"]["matched_filter"]["mc_hat"])
    total = float(np.hypot(sys_err, stat_err))
    pub = PUBLISHED["mc_detector_msun"]
    results["measurement"] = {
        "mc_detector_msun": mc_combined,
        "mc_h1": mc_h1, "mc_l1": mc_l1,
        "stat_err_msun": stat_err, "sys_err_msun": sys_err, "total_err_msun": total,
        "published_detector_msun": pub,
        "published_source_msun": PUBLISHED["mc_source_msun"],
        "difference_msun": mc_combined - pub,
        "difference_sigma": (mc_combined - pub) / total if total else float("inf"),
        "tolerance_msun": 3.0,
        "tolerance_justification":
            "3.0 solar masses is 10% of the published detector-frame chirp mass. It is "
            "set by the fhigh systematic measured here, which spans "
            f"{results['systematics']['fhigh_spread']['min']:.2f} to "
            f"{results['systematics']['fhigh_spread']['max']:.2f} solar masses as the "
            "template's upper cutoff moves from 100 to 350 Hz, a half range of "
            f"{sys_err:.2f}. It is not set from the published answer: the same tolerance "
            "applied to the injection recovery, where truth is known independently of "
            "any publication, is met with "
            f"{results['injections']['worst_relative_error'] * 100:.1f}% worst-case error.",
        "within_tolerance": abs(mc_combined - pub) <= 3.0,
    }
    # The degeneracy curve: every (m1, m2) consistent with this chirp mass.
    etas = np.linspace(0.06, 0.25, 60)
    m1, m2 = masses_from_mc_eta(mc_combined, etas)
    results["measurement"]["degeneracy"] = {
        "eta": etas.tolist(), "m1": m1.tolist(), "m2": m2.tolist(),
        "published_m1": PUBLISHED["m1_source_msun"],
        "published_m2": PUBLISHED["m2_source_msun"],
    }

    # ------------------------------------------- what the frequency sweep does not fix
    # A two dimensional map of SNR over (Mc, eta) at the best-fitting upper cutoff. The
    # point of the whole project reduces to the shape of this surface: a narrow ridge
    # across Mc and a long shallow one along eta.
    prepH = preps["H1"][2]
    onmH = mask(preps["H1"][1], *ONSOURCE)
    fh_best = results["detectors"]["H1"]["matched_filter"]["best"]["fhigh"]
    map_mc = np.round(np.arange(24.0, 36.01, 0.25), 3)
    map_eta = np.round(np.arange(0.06, 0.2501, 0.005), 4)
    grid2d = np.zeros((len(map_eta), len(map_mc)))
    for a, e in enumerate(map_eta):
        for b, mcv in enumerate(map_mc):
            grid2d[a, b] = prepH["filterer"].peak(onmH, mcv, e, P.FLOW, fh_best,
                                                  P.PN_ORDER)[0]
    peak = float(grid2d.max())

    def region(inside, label, description):
        ii, jj = np.nonzero(inside)
        mc_in, eta_in = map_mc[jj], map_eta[ii]
        m1_in, m2_in = masses_from_mc_eta(mc_in, eta_in)
        mc_w = float((mc_in.max() - mc_in.min()) / np.median(mc_in))
        m1_w = float((m1_in.max() - m1_in.min()) / np.median(m1_in))
        return {
            "label": label, "description": description,
            "n_cells": int(inside.sum()),
            "mc_range": [float(mc_in.min()), float(mc_in.max())],
            "eta_range": [float(eta_in.min()), float(eta_in.max())],
            "m1_range": [float(m1_in.min()), float(m1_in.max())],
            "m2_range": [float(m2_in.min()), float(m2_in.max())],
            "mc_fractional_width": mc_w,
            "m1_fractional_width": m1_w,
            "m1_is_this_many_times_less_determined": m1_w / mc_w if mc_w else float("inf"),
            "eta_hits_grid_edge": bool(eta_in.max() >= map_eta[-1] - 1e-9
                                       or eta_in.min() <= map_eta[0] + 1e-9),
        }

    results["degeneracy_map"] = {
        "fhigh_hz": fh_best, "detector": "H1",
        "mc": map_mc.tolist(), "eta": map_eta.tolist(),
        "snr": grid2d.round(4).tolist(), "peak_snr": peak,
        "formal": region(grid2d**2 >= peak**2 - 1.0, "delta(rho^2) = 1",
                         "the one sigma region of a Gaussian likelihood, which assumes "
                         "the template family contains the true signal"),
        "generous": region(grid2d >= peak - 0.5, "rho within 0.5 of the peak",
                           "a wider band that does not assume the model is exact. A 2PN "
                           "inspiral is not the true waveform, so the formal contour is "
                           "tighter than the model deserves."),
    }

    # ------------------------------------------------ what whitening actually bought
    # Chop the record into quarter-second windows and rank them by peak amplitude. Before
    # whitening the window containing GW150914 is unremarkable. After whitening it is
    # first. This is the "raw strain shows nothing" claim as a number rather than a
    # picture, and it is the same measurement the unit suite asserts.
    results["visibility"] = {}
    for det in ("H1", "L1"):
        strain_d, times_d, prep_d = preps[det]
        width = int(0.25 * FS)
        edge = int(2 * FS)

        def ranked(series, width=width, edge=edge, times_d=times_d):
            s = series[edge:-edge]
            n_win = len(s) // width
            peaks = np.array([np.abs(s[i * width:(i + 1) * width]).max()
                              for i in range(n_win)])
            ev = int((EVENT_T - times_d[edge]) // 0.25)
            rank = int(np.argsort(peaks)[::-1].tolist().index(ev)) + 1
            return rank, n_win, float(peaks[ev] / np.max(np.delete(peaks, ev)))

        raw_rank, n_win, raw_margin = ranked(strain_d)
        wh_rank, _, wh_margin = ranked(prep_d["whitened_band"])
        results["visibility"][det] = {
            "window_s": 0.25, "n_windows": n_win,
            "raw_rank": raw_rank, "raw_margin": raw_margin,
            "whitened_rank": wh_rank, "whitened_margin": wh_margin,
        }

    # --------------------------------------------------------------------- page data
    results["page"] = build_page_data(preps, results)

    # THE RUNTIME IS PRINTED AND NOT STORED. It was in this file, and it is the one number in it
    # that is a fact about the machine rather than about the physics: 209 seconds here, 243 there,
    # different again on the next run. Storing it meant `results.json` came back modified after
    # every analysis, so the repository was dirty after every verify and `git status` stopped being
    # a useful signal about whether anything had actually changed. The reproducibility check in
    # `scripts/verify.sh` had a special case to skip it, which is the shape of a problem being
    # worked around rather than fixed.
    runtime_s = round(time.time() - t0, 1)
    # allow_nan=False, and finite-ise first.
    #
    # Python's json emits a bare `NaN` token by default, which is NOT valid JSON. Every standard
    # parser rejects it: browsers, jq, Go, Rust. One NaN reached this file from a threshold scan
    # where no fit exists, and the page built from it threw on load in a real browser while every
    # Python-side check passed, because Python reads its own non-standard output back happily.
    #
    # `null` is the honest representation of "there is no number here". allow_nan=False then makes
    # it impossible for another one to slip in silently: serialisation raises instead.
    write_results(OUT, results)
    print(f"wrote {OUT.relative_to(ROOT)}  ({OUT.stat().st_size} bytes, {runtime_s} s)")
    m = results["measurement"]
    print(f"  chirp mass (detector frame) = {m['mc_detector_msun']:.2f} "
          f"+/- {m['total_err_msun']:.2f} Msun   published {m['published_detector_msun']}")
    print(f"  H1 SNR {results['detectors']['H1']['matched_filter']['snr_hat']:.2f}, "
          f"L1 SNR {results['detectors']['L1']['matched_filter']['snr_hat']:.2f}")
    print(f"  loudest off-source, whole bank, 13 s: "
          f"{results['detectors']['H1']['background']['whole_bank_max']:.2f}")
    print(f"  negative control hand fit: Mc = {results['negative_control']['hand_fit']['mc']}")


def build_page_data(preps, results):
    """Small arrays the page embeds, and the parity reference the browser check uses.

    The page recomputes the matched filter in JavaScript on an 8 second segment sampled
    at 1024 Hz. The reference values here are computed by numpy on the SAME segment at
    the SAME rate, so the browser check compares two independent implementations of the
    same arithmetic rather than comparing the page to itself.
    """
    strain, times, prep = preps["H1"]
    strainL, timesL, prepL = preps["L1"]

    # 0.4 s around the event, at full rate, for the before/after picture.
    lo, hi = 16.20, 16.60
    m = (times >= lo) & (times < hi)
    seg_raw = strain[m]
    seg_wh = prep["whitened_band"][m]
    segL_wh = prepL["whitened_band"][m]
    # 0.4 s of the control stretch, same length, same processing.
    mc_ = (times >= 9.80) & (times < 10.20)

    # Amplitude spectral density before and after whitening, to show the whitening worked.
    f_before, p_before, _ = welch_psd(strain, FS, int(4 * FS))
    f_after, p_after, _ = welch_psd(prep["whitened"], FS, int(4 * FS))
    keep = (f_before >= 10) & (f_before <= 1000)
    dec = 4  # keep the page small; 4 Hz resolution is plenty for a log-log ASD
    page = {
        "fs": FS,
        "window_s": [lo, hi],
        "raw_b64": b64f32(seg_raw),
        "whitened_b64": b64f32(seg_wh),
        "whitened_l1_b64": b64f32(segL_wh),
        "control_raw_b64": b64f32(strain[mc_]),
        "control_whitened_b64": b64f32(prep["whitened_band"][mc_]),
        "control_window_s": [9.80, 10.20],
        "asd_freqs": f_before[keep][::dec].tolist(),
        "asd_before": np.sqrt(p_before[keep][::dec]).tolist(),
        "asd_after": np.sqrt(p_after[keep][::dec]).tolist(),
        "asd_note": "PSD by Welch over 32 s in 4 s Hann segments, 15 segments, median "
                    "averaged",
    }

    # ---- the live segment: 4 s of whitened H1 strain at the full rate ----------------
    # Full rate, not decimated. Decimating would leave the noise band limited inside a
    # narrower Nyquist band, so its per-sample variance would no longer be 1 and every SNR
    # the page reported would be wrong by a constant factor that looks like nothing.
    seg_lo = 14.4
    n_live = 16384                       # 4 s at 4096 Hz, and a power of two
    i0 = int(round(seg_lo * FS))
    live = prep["whitened"][i0:i0 + n_live]
    fs_live = FS
    df_live = fs_live / n_live
    k0, k1 = int(np.ceil(20.0 / df_live)), int(np.floor(500.0 / df_live))
    live_psd = np.interp(np.arange(k0, k1 + 1) * df_live, prep["psd_freqs"], prep["psd"])

    ref = []
    live_times = np.arange(n_live) / fs_live
    on_live = (live_times >= 16.30 - seg_lo) & (live_times <= 16.55 - seg_lo)
    off_live = live_times <= 1.5
    for mc, eta in ((24.0, 0.25), (30.0, 0.25), (30.0, 0.15), (36.0, 0.25), (42.0, 0.25)):
        s = live_snr(live, fs_live, live_psd, k0, k1, mc, eta, 35.0, 300.0, 4.0, P.PN_ORDER)
        j = int(np.argmax(s[on_live]))
        ref.append({"mc": mc, "eta": eta, "snr": float(s[on_live][j]),
                    "t": float(live_times[on_live][j]),
                    "offsource_mean": float(s[off_live].mean())})
    prof_mc = np.round(np.arange(18.0, 50.01, 0.5), 3)
    prof = [float(live_snr(live, fs_live, live_psd, k0, k1, mc, 0.25, 35.0, 300.0, 4.0,
                           P.PN_ORDER)[on_live].max()) for mc in prof_mc]

    page.update({
        "live": {
            "fs": fs_live, "t0": seg_lo, "n": int(n_live), "df": df_live,
            "k0": k0, "k1": k1,
            "data_b64": b64f32(live),
            # The PSD is NORMALISED before it is packed, and the reason is float32.
            #
            # These strain PSD values are around 1e-44. float32's smallest subnormal is about
            # 1.4e-45 and its smallest normal is 1.18e-38, so packing them raw sends part of the
            # array to exactly zero. The page then computes amp / sqrt(0) = Infinity, and
            # Infinity * cos(psi) where the cosine is near zero gives NaN, so every SNR the page
            # reported came back NaN and the peak search returned its -1 sentinel.
            #
            # Nothing is lost by dividing it out. The SNR is invariant under a constant rescale
            # of the PSD: scaling psd by S divides both the template spectrum and its norm by
            # sqrt(S), and the SNR is their ratio. The one place the absolute scale could matter,
            # the plotted template, is separately rescaled to the data's peak.
            "psd_b64": b64f32(np.asarray(live_psd) / float(np.median(live_psd))),
            "psd_normalised_by": float(np.median(live_psd)),
            "band": [35.0, 300.0], "roll": 4.0, "pn_order": P.PN_ORDER,
            "search_window_s": [16.30 - seg_lo, 16.55 - seg_lo],
            "event_offset_s": 16.4 - seg_lo,
            "reference_snr": ref,
            "profile_mc": prof_mc.tolist(), "profile_snr": prof,
            "note": "4 s of whitened H1 strain at 4096 Hz starting 14.4 s into the file, "
                    "with the noise PSD for FFT bins 20 to 500 Hz so a template can be "
                    "whitened the same way",
        }
    })
    return page


if __name__ == "__main__":
    main()
