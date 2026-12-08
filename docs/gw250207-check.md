# A short two-detector check on GW250207_115645

This is a targeted check of an **already catalogued** event. It uses the same
approximate inspiral bank machinery on a second event, not the original
GW150914 files or the full O4c strain release.

[GWOSC event v1](https://gwosc.org/eventapi/html/O4_Discovery_Papers/GW250207_115645/v1/)
gives GPS 1422964623.3, approximate source-frame chirp mass 28.57 solar
masses, and redshift 0.04. Converting those catalog medians gives an
approximate detector-frame comparison value of 29.71 solar masses.
That product is not a posterior estimate or interval.

## Run it

Use Python 3.11 or newer with NumPy and h5py. Download only the H1 and L1
4096-second **4 kHz HDF** links on the event page (47,489,228 and
128,683,834 bytes respectively). The script checks their sizes and pinned
SHA-256 hashes, HDF5 timing and detector metadata, and the flags for each
selected second. The decoder reads the exact verified bytes, one input file
at a time (up to about 123 MiB of input held in memory). It reads an 8-second common interval, GPS
[1422964618, 1422964626), at 4096 Hz with DATA, CBC_CAT1 and NO_CBC_HW_INJ
all set in both detectors. A 32-second window centred on the catalog time
would include invalid H1 samples. No padding, interpolation over gaps,
or resampling is used.

```sh
python scripts/check_gw250207.py /path/to/H1.hdf5 /path/to/L1.hdf5
```

The script leaves the original results untouched and emits JSON to stdout.
It uses 2-second Welch segments (seven overlapping segments) on the
short interval, a 2PN inspiral bank spanning 18–50 solar masses in fixed
0.5 solar mass steps, three symmetric mass-ratio values and three upper
frequency cutoffs. The on-source window is 0.25 s wide, centred on the
catalog time; 18 off-source windows of the same width have centres
1.00–4.50 s every 0.25 s and 6.50, 6.75 and 7.00 s from slice start.
The same grid and windows are used for both detectors, with no
cross-detector alignment or polarity assumption.

| Detector | On-source filter statistic | Largest local control | Best grid chirp mass, detector frame |
| --- | ---: | ---: | ---: |
| H1 | 37.23 | 4.46 | 30.5 solar masses |
| L1 | 36.24 | 3.80 | 29.0 solar masses |

The H1 peak precedes the L1 peak by 8.54 ms in this run. The two grid
values lie near the comparison value; both best fits hit the upper
symmetric mass-ratio boundary. These are **coarse approximate filter
results**, not credible intervals, catalog SNR estimates, catalog parameter
replication, or a detection/significance calculation. Short local
controls share a noise estimate and cannot establish a false-alarm rate.
The event-supplied timing is used to restrict the search.

This research has made use of data from the Gravitational Wave Open
Science Center, a service of LIGO Laboratory, the LIGO Scientific
Collaboration, the Virgo Collaboration, and KAGRA. The event release
lists [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) for data;
no raw data is redistributed here.
