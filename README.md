# chirp-by-hand

Measure the chirp mass of GW150914 from the real LIGO strain data, starting from a text file
published by GWOSC and ending at a number with an error bar.

**[Fit the GW150914 chirp by hand →](https://jesserweigel.github.io/chirp-by-hand/)**

The answer is **29.32 ± 2.67 solar masses** in the detector frame. The published value is
**31.2**. The difference is 0.7σ, inside the **3.0** solar mass tolerance the analysis committed
to before it ran.

Catalog task `EDU-036`. Part of [722 things to build](https://github.com/JesseRWeigel/722-things-to-build).

## The point

The interesting thing about GW150914 is not that a computer found it. It is that the signal is
*there*, in a file anyone can download, and you can get to the published answer with a few
hundred lines of numpy and no gravitational-wave library at all.

This does that, and keeps every intermediate step visible, because the steps are where the
learning is:

1. **Load** 32 seconds of 4096 Hz strain from H1 and L1, checked against the SHA-256 recorded
   next to the GWOSC source URL.
2. **Estimate the noise** with Welch's method, Hann window, 50% overlap, **median** averaged with
   the ln(2) bias correction.
3. **Whiten** the strain, which is the step that makes the event visible at all.
4. **Read the track by hand**, 8 points off the spectrogram, and fit `df/dt ∝ f^(11/3)`.
5. **Matched filter** against a bank of **3,900** TaylorF2 templates at 2PN.
6. **Check it is not noise**, against off-source data, injections, and the other detector.

## What whitening does, quantified

Split the strain into 112 windows of 0.25 s and rank them by peak amplitude. In the raw data the
window containing GW150914 ranks **31st** in H1 and **61st** in L1. It is not visible, and it is
not even unusual.

After whitening it ranks **1st** in both, with margins of 1.83 and 1.38 over the next loudest
window.

Nothing was added. Whitening only divides each frequency by how noisy that frequency is, and the
event goes from invisible to the loudest thing in the file. That single step is most of why the
detection was possible.

## Reading it by hand gives the wrong answer, and that is the lesson

Eyeballing 8 points off the spectrogram and fitting the chirp relation gives **19.7** solar
masses. The matched filter over the same data gives 29.3.

The hand fit is 33% low, and it is *supposed* to be in this write-up. The frequency track you can
see by eye is the loudest part of the chirp, which is the late inspiral where the 2PN corrections
this simple model ignores are largest, and eight hand-placed points carry no weighting by how
certain each one is.

This is the honest reason matched filtering exists. It uses the whole waveform, weighted by the
noise at each frequency, rather than the part your eye can pick out. Both numbers are in
`results/results.json`. The by-hand one is not hidden because it disagrees.

## Is it a real signal?

| check | result |
|---|---|
| H1 peak SNR | **16.84** |
| L1 peak SNR | **11.40** |
| loudest off-source SNR, same code, event-free data | **4.90** |
| arrival time difference H1 to L1 | 6.35 ms, published 6.9 ms |
| light travel time between the detectors | 10 ms |

The off-source run is the control that matters. The same pipeline, the same template bank, 4
seconds of the same file with no event in it, peaks at 4.90. A pipeline that finds a chirp
anywhere would have found one there.

The arrival difference is the check nothing in the analysis could fake: two detectors 3,000 km
apart, separately, agreeing to within a fraction of the light travel time between them.

Injections of known chirp masses into event-free strain recover 22.0 → 22.0, 30.0 → 29.15 and
38.0 → 39.0, which is what sets the confidence that the recovered number means anything.

## Where the error bar comes from

- **Statistical, 0.5 M☉**, the width of the peak in the fine chirp-mass scan.
- **Systematic, 2.63 M☉**, the spread across upper cutoff frequencies from 100 to 300 Hz. The
  recovered mass moves from 33.5 down to 28.0 as the cutoff rises, because chirp mass and mass
  ratio are degenerate and the cutoff decides how much of the merger is included.

The systematic term is five times the statistical one. Quoting only the statistical error would
have produced a much more impressive and much wronger 29.3 ± 0.5.

## Running it

```bash
python3 scripts/fetch_data.py          # optional; checks pinned source hashes before replacing either array
python3 scripts/run_analysis.py        # about 210 s, writes results/results.json
python3 scripts/build_docs.py          # regenerates docs/index.html from those results
bash scripts/verify.sh                 # everything below
```

Python 3 and numpy. No gravitational-wave library: the DSP, the TaylorF2 waveform and the matched
filter are all in `chirpfit/`, which is the point of the exercise.

## Verification

**52** tests, including the analysis unit tests and reproduction-report guards, plus an independent re-derivation in
`scripts/check_independent.py` that shares no code with `chirpfit/` and is checked for that by
walking its import graph with `ast`.

Sabotages come in two classes, and the distinction is load-bearing:

- **`attack`**: the sabotage must be proved to have applied, *and* proved to have changed the
  measurement, before anyone asks whether the checks noticed. An attack that quietly changes
  nothing passes every check and teaches you to weaken a check that was fine.
- **`attack_guard`**: for defensive code that rejects input this data does not contain, such as
  a falling frequency track. Removing such a guard cannot move the measurement, so the
  requirement is replaced rather than relaxed, and the replacement is stricter in one direction:
  the measurement must be **unchanged**, proving the guard really is dormant, and the unit suite
  must **fail**, proving a test constructs the input the guard exists for. A sabotage that moves
  the measurement fails this check, because that would mean it was on the live path all along.

The suite is also run with `CWD=/` against a copy of the tree at a different path, which catches
tests that only pass because of where they were started.

## What running the page in a real browser found

The Python side was correct throughout. The page built from it was not, and every defect below
was invisible to the Python checks:

**The interactive matched filter never worked.** The page ships the noise PSD as base64 float32.
Strain PSD values are around 1e-44, and float32's smallest subnormal is about 1.4e-45, so
**1,827 of the 1,921 values packed to exactly zero** and every survivor was subnormal. The page
computed `amp / sqrt(0)` = Infinity, then `Infinity * cos(psi)` where the cosine is near zero
gives NaN, so every SNR came back NaN and the peak search returned its `-1` sentinel.

The PSD is now normalised by its median before packing. That is exact rather than an
approximation: scaling the PSD by a constant divides both the template spectrum and its norm by
the same square root, and the SNR is their ratio. The page's filter now agrees with numpy to
1 part in 10⁸ across five mass pairs.

**A chart drew outside its own axes.** At a fixed chirp mass, m₁ runs past 1000 M☉ as m₂ falls,
while that chart's axis stops at 110, so the path extended to x = 1039 in a 760-unit viewBox. SVG
clips at its viewport, so the result was invisible rather than ugly, which is why it survived.
The line helper now clips to the plot domain and interpolates the crossing so the curve still
reaches the edge.

**`results.json` was not valid JSON.** Python's `json` emits a bare `NaN` token by default, and
one reached the file from a threshold scan where no fit exists. Python reads its own non-standard
output back happily; browsers, `jq`, Go and Rust all reject it. Non-finite values are now written
as `null` and `allow_nan=False` makes a silent recurrence impossible.

None of these were found by reading the code. They were found by a browser executing it, which is
the argument for the browser check existing at all. It had been failing to load playwright and
exiting 2, and the exit-2 path was being treated as a skip.

## Status

```
19 passed, 0 failed
VERIFY OK
```

## Data

Strain from the [Gravitational Wave Open Science Center](https://gwosc.org), CC0 1.0. The two
`.npy` arrays in `data/` are committed with their source URLs and SHA-256 in
`data/PROVENANCE.json`. The analysis checks the exact bytes it loads against those hashes,
and `verify.sh` independently re-checks them.

Published comparison values are from Abbott et al. 2019, GWTC-1, Phys. Rev. X 9, 031040, Table I.

MIT.

A separate [short two-detector check on GW250207_115645](docs/gw250207-check.md) uses official local HDF5 inputs without changing the GW150914 analysis.
