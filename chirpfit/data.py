"""Loading the committed strain arrays and their provenance."""

import hashlib
import io
import json
import pathlib

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


def provenance():
    return json.loads((DATA / "PROVENANCE.json").read_text())


def load(detector):
    """(strain, times, meta) for 'H1' or 'L1'.

    times are seconds from the start of the file, so the GW150914 coalescence sits near
    16.4 s. The arrays are float32 on disk and promoted to float64 here; strain values are
    around 1e-19 and float32 carries seven significant digits, which is twelve orders of
    magnitude below the noise floor.
    """
    prov = provenance()
    meta = prov["files"][detector]
    payload = (DATA / meta["npy"]).read_bytes()
    if hashlib.sha256(payload).hexdigest() != meta["npy_sha256"]:
        raise ValueError(f"{detector} strain SHA-256 mismatch: {meta['npy']}")
    # Decode the same bytes we hashed; reopening the path could read a different file.
    x = np.load(io.BytesIO(payload), allow_pickle=False).astype(np.float64)
    if len(x) != meta["samples"]:
        raise ValueError(f"{detector}: expected {meta['samples']} samples, found {len(x)}")
    fs = float(meta["sample_rate_hz"])
    return x, np.arange(len(x)) / fs, meta
