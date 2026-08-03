#!/usr/bin/env python3
"""Download the GW150914 strain release from GWOSC and write the committed arrays.

The source files are the 32 second, 4096 Hz plain text segments published at
https://gwosc.org/events/GW150914/ under CC0. They are about 1.2 MB each gzipped and are
cached OUTSIDE this repository, under $GWOSC_CACHE or ~/.cache/gwosc-chirp-by-hand, so a
re-run does not re-download and the repository does not carry them.

What gets committed is the same samples as float32 .npy, 512 KB per detector, together
with PROVENANCE.json recording the source URL, the SHA-256 of the downloaded file, and
the SHA-256 of the array that came out of it. Nothing is filtered, resampled or clipped
on the way in. Run this only to regenerate; the committed arrays are what every other
script reads, so the analysis and the verification never need the network.
"""

import argparse
import gzip
import hashlib
import json
import os
import pathlib
import sys
import urllib.request

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

BASE = "https://gwosc.org/s/events/GW150914"
SOURCES = {
    "H1": "H-H1_LOSC_4_V2-1126259446-32.txt.gz",
    "L1": "L-L1_LOSC_4_V2-1126259446-32.txt.gz",
}
GPS_START = 1126259446
DURATION = 32
SAMPLE_RATE = 4096


def cache_dir():
    d = os.environ.get("GWOSC_CACHE")
    if d:
        return pathlib.Path(d)
    return pathlib.Path.home() / ".cache" / "gwosc-chirp-by-hand"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def download(name, cache):
    dest = cache / name
    if dest.exists():
        print(f"  cached  {name} ({dest.stat().st_size} bytes)")
        return dest
    url = f"{BASE}/{name}"
    print(f"  fetch   {url}")
    try:
        with urllib.request.urlopen(url, timeout=120) as r, open(dest, "wb") as out:
            out.write(r.read())
    except Exception as exc:
        dest.unlink(missing_ok=True)
        sys.exit(f"could not download {url}: {exc}\n"
                 f"GWOSC was unreachable. This script is the only part of the project "
                 f"that needs the network; the committed arrays under data/ are what the "
                 f"analysis reads.")
    print(f"  saved   {dest} ({dest.stat().st_size} bytes)")
    return dest


def parse(path):
    """One strain value per line, comment lines start with '#'."""
    header = []
    values = []
    with gzip.open(path, "rt") as fh:
        for line in fh:
            if line.startswith("#"):
                header.append(line.strip().lstrip("# ").strip())
            elif line.strip():
                values.append(float(line))
    return np.array(values, dtype=np.float64), header


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default=None)
    args = ap.parse_args()

    cache = pathlib.Path(args.cache) if args.cache else cache_dir()
    cache.mkdir(parents=True, exist_ok=True)
    DATA.mkdir(parents=True, exist_ok=True)
    print(f"cache: {cache}")

    prov = {
        "event": "GW150914",
        "source": "GWOSC (Gravitational Wave Open Science Center), https://gwosc.org",
        "release": "https://gwosc.org/events/GW150914/",
        "licence": "CC0 1.0, https://gwosc.org/license/",
        "citation": "LIGO Scientific Collaboration and Virgo Collaboration, "
                    "GWOSC strain data release for GW150914",
        "gps_start": GPS_START,
        "duration_s": DURATION,
        "sample_rate_hz": SAMPLE_RATE,
        "processing": "none; the text file's samples are stored verbatim as float32",
        "files": {},
    }

    for det, name in SOURCES.items():
        src = download(name, cache)
        x, header = parse(src)
        expected = DURATION * SAMPLE_RATE
        if len(x) != expected:
            sys.exit(f"{det}: expected {expected} samples, parsed {len(x)}")
        x32 = x.astype(np.float32)
        rel = np.max(np.abs(x32.astype(np.float64) - x)) / np.max(np.abs(x))
        npy = f"{det}_GW150914_32s_4096Hz.npy"
        np.save(DATA / npy, x32)
        prov["files"][det] = {
            "url": f"{BASE}/{name}",
            "source_filename": name,
            "source_sha256": sha256(src),
            "source_bytes": src.stat().st_size,
            "header": header,
            "npy": npy,
            "npy_sha256": sha256(DATA / npy),
            "samples": int(len(x32)),
            "sample_rate_hz": SAMPLE_RATE,
            "gps_start": GPS_START,
            "float32_max_relative_error": float(rel),
        }
        print(f"  {det}: {len(x32)} samples, float32 round trip error {rel:.2e}")

    (DATA / "PROVENANCE.json").write_text(json.dumps(prov, indent=2) + "\n")
    print(f"wrote {DATA / 'PROVENANCE.json'}")


if __name__ == "__main__":
    main()
