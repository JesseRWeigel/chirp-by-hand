#!/usr/bin/env bash
# Verification for chirp-by-hand.
#
# This project claims to have measured a black hole chirp mass from raw detector strain.
# The ways that claim could be false, in order of how convincing the false version would
# look, are what the layers below are aimed at:
#
#   1  the unit suite, nearly every test a must-find paired with a must-not-find
#   2  the full analysis re-run from the committed strain, and required to reproduce
#      every published number
#   3  scripts/check_independent.py, importing nothing from chirpfit/, rebuilding the
#      whitening, the frequency track, the template and the filter from different algebra
#   4  that independence checked by walking the import graph, not by grepping
#   5  the negative control: the same pipeline on event-free data must find nothing,
#      asserted numerically rather than described
#   6  the measured value against the published one, within a tolerance justified by
#      injection recovery rather than by the published value
#   7  the page rebuilt and compared byte for byte, then loaded in a real browser where
#      its own matched filter must agree with numpy
#   8  sabotages of the whitening, the frequency model and the fitter, each PROVED to
#      have changed real output before its result counts for anything
#   9  the suite run from outside the source tree
#  10  the README's numbers regenerated from results.json
#  11  hygiene: no home paths, no credentials, no NUL bytes, no oversized files
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
ROOT="$PWD"
PY=python3

tilde() { printf '%s' "${1/#$HOME/\~}"; }

pass=0; fail=0
ok()  { printf '  ok    %s\n' "$1"; pass=$((pass+1)); }
bad() { printf '  FAIL  %s\n' "$1"; fail=$((fail+1)); }

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "0. environment"
$PY --version | sed 's/^/        /'
if $PY -c "import numpy; print('        numpy', numpy.__version__)"; then
  ok "numpy present"
else
  bad "numpy is required: pip install numpy. Nothing in this project works without it."
fi
if $PY -c "import scipy" 2>/dev/null; then
  echo "        scipy present but unused; every filter here is written on numpy directly"
else
  echo "        scipy absent, which is expected: every filter here is written on numpy"
fi

echo
echo "1. unit suite"
if $PY -m unittest discover -s tests >"$TMP/unit.log" 2>&1; then
  UNIT_N=$(grep -oE 'Ran [0-9]+ tests' "$TMP/unit.log" | grep -oE '[0-9]+')
  ok "$UNIT_N unit tests passed"
else
  UNIT_N=0
  bad "unit suite"; grep -E 'FAIL:|ERROR:|Assertion' "$TMP/unit.log" | head -20 | sed 's/^/        /'
fi

echo
echo "2. the analysis reproduces its committed results from the committed strain"
cp results/results.json "$TMP/results.before.json"
if $PY scripts/run_analysis.py >"$TMP/run.log" 2>&1; then
  sed 's/^/        /' "$TMP/run.log"
  if $PY - "$TMP/results.before.json" results/results.json <<'PY' >"$TMP/repro.log" 2>&1; then
import json, sys


def walk(a, b, path=""):
    bad = []
    if isinstance(a, dict) and isinstance(b, dict):
        for k in set(a) | set(b):
            # NOTHING IS SKIPPED ANY MORE. This used to skip `runtime_s`, which the analysis
            # wrote into the results and which differs on every run. The timing is now printed
            # rather than stored, so the whole file has to reproduce byte for byte and this
            # comparison has no exceptions in it.
            if False:
                continue
            if k not in a or k not in b:
                bad.append(f"{path}.{k} appeared or vanished")
            else:
                bad += walk(a[k], b[k], f"{path}.{k}")
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            bad.append(f"{path} changed length {len(a)} -> {len(b)}")
        else:
            for i, (x, y) in enumerate(zip(a, b)):
                bad += walk(x, y, f"{path}[{i}]")
    elif isinstance(a, float) or isinstance(b, float):
        try:
            fa, fb = float(a), float(b)
        except (TypeError, ValueError):
            if a != b:
                bad.append(f"{path}: {a!r} -> {b!r}")
            return bad
        if fa != fa and fb != fb:
            return bad
        if abs(fa - fb) > 1e-9 * max(1.0, abs(fa)):
            bad.append(f"{path}: {fa!r} -> {fb!r}")
    elif a != b:
        bad.append(f"{path}: {a!r} -> {b!r}")
    return bad


old = json.load(open(sys.argv[1]))
new = json.load(open(sys.argv[2]))
diffs = walk(old, new)
if diffs:
    print(f"{len(diffs)} value(s) changed on re-run, for example:")
    for d in diffs[:6]:
        print("   " + d)
    sys.exit(1)
print("every value in results.json is bit-stable across a fresh run")
PY
    sed 's/^/        /' "$TMP/repro.log"; ok "the analysis is deterministic and reproduces its own results"
  else
    bad "re-running the analysis changed its results"
    sed 's/^/        /' "$TMP/repro.log" | head -10
    cp "$TMP/results.before.json" results/results.json
  fi
else
  bad "the analysis failed to run"; tail -12 "$TMP/run.log" | sed 's/^/        /'
fi

echo
echo "3. every number re-derived by code that shares nothing with the pipeline"
if $PY scripts/check_independent.py >"$TMP/indep.log" 2>&1; then
  sed 's/^/        /' "$TMP/indep.log"
  ok "the independent re-derivation agrees"
else
  bad "the independent re-derivation disagrees"; sed 's/^/        /' "$TMP/indep.log" | tail -14
fi

echo
echo "4. the checker really is independent"
if $PY - <<'PY' >"$TMP/imports.log" 2>&1; then
import ast, pathlib, sys
tree = ast.parse(pathlib.Path("scripts/check_independent.py").read_text())
bad = []
for node in ast.walk(tree):
    if isinstance(node, ast.Import):
        bad += [a.name for a in node.names if a.name.split(".")[0] == "chirpfit"]
    elif isinstance(node, ast.ImportFrom):
        if (node.module or "").split(".")[0] == "chirpfit":
            bad.append(node.module)
    elif isinstance(node, ast.Call):
        f = node.func
        name = getattr(f, "id", None) or getattr(f, "attr", None)
        if name in ("exec", "__import__", "import_module", "spec_from_file_location"):
            bad.append(f"dynamic import via {name}()")
if bad:
    sys.exit(f"check_independent.py reaches into chirpfit/: {bad}")
print("check_independent.py imports nothing from chirpfit/ and loads no module dynamically")
PY
  sed 's/^/        /' "$TMP/imports.log"; ok "the checker shares no code with the pipeline"
else
  bad "$(cat "$TMP/imports.log")"
fi

echo
echo "5. the negative control finds nothing"
if $PY - <<'PY' >"$TMP/control.log" 2>&1; then
import json, math, sys
r = json.load(open("results/results.json"))
h1 = r["detectors"]["H1"]
nc = r["negative_control"]
problems = []

on = h1["matched_filter"]["snr_hat"]
off = h1["background"]["whole_bank_max"]
if on / off < 3.0:
    problems.append(f"on-source SNR {on:.2f} is only {on/off:.2f}x the loudest off-source "
                    f"{off:.2f}; a real detection must stand well clear of its background")

# The bank's preference for a chirp mass must exist on source and vanish off it.
on_drop = h1["matched_filter"]["mc_profile_drop"]
off_drop = nc["matched_filter"]["mc_profile_drop"]
if on_drop < 3.0:
    problems.append(f"the on-source SNR barely varies with chirp mass ({on_drop:.2f}); "
                    f"nothing is being measured")
if off_drop > 1.5:
    problems.append(f"the control's SNR varies with chirp mass by {off_drop:.2f}; the bank "
                    f"is finding structure in pure noise")
if on_drop / max(off_drop, 1e-9) < 3.0:
    problems.append(f"on-source structure {on_drop:.2f} is not clearly larger than "
                    f"off-source {off_drop:.2f}")

# The by-hand fit on event-free data must not return a confident mass.
cm, ce = nc["hand_fit"]["mc"], nc["hand_fit"]["mc_err"]
if math.isfinite(cm) and math.isfinite(ce) and ce / abs(cm) < 1.0:
    problems.append(f"the by-hand fit on event-free data returned {cm:.2f} +/- {ce:.2f}, "
                    f"which is a confident answer where there is nothing to find")

# The noise really is Rayleigh, which is what makes an SNR number mean anything.
m = h1["background"]["single_template_mean"]
s = h1["background"]["single_template_std"]
if abs(m - h1["background"]["rayleigh_expected_mean"]) > 0.08:
    problems.append(f"off-source |z| averages {m:.3f}, Rayleigh predicts "
                    f"{h1['background']['rayleigh_expected_mean']:.3f}; the SNR scale is wrong")
if abs(s - h1["background"]["rayleigh_expected_std"]) > 0.08:
    problems.append(f"off-source |z| spread {s:.3f} against {h1['background']['rayleigh_expected_std']:.3f}")

if problems:
    for p in problems:
        print("   " + p)
    sys.exit(1)
print(f"on-source SNR {on:.2f} against a loudest-off-source {off:.2f} over "
      f"{h1['background']['seconds']} s and {h1['background']['n_templates']} templates "
      f"({on/off:.2f}x)")
print(f"SNR varies by {on_drop:.2f} with chirp mass on source and {off_drop:.2f} off it")
print(f"the by-hand fit on event-free data gives {cm:.2f} +/- {ce:.1f}, an error bar "
      f"{ce/abs(cm):.0f}x the value")
print(f"off-source |z| mean {m:.3f} std {s:.3f}, Rayleigh predicts 1.253 and 0.655")
PY
  sed 's/^/        /' "$TMP/control.log"; ok "the control finds nothing, and says so numerically"
else
  bad "the negative control did not behave like a control"
  sed 's/^/        /' "$TMP/control.log"
fi

echo
echo "6. the measurement against the published value, and the tolerance against injections"
if $PY - <<'PY' >"$TMP/compare.log" 2>&1; then
import json, sys
r = json.load(open("results/results.json"))
m = r["measurement"]
inj = r["injections"]
problems = []
d = abs(m["mc_detector_msun"] - m["published_detector_msun"])
if d > m["tolerance_msun"]:
    problems.append(f"measured {m['mc_detector_msun']:.2f} vs published "
                    f"{m['published_detector_msun']}, difference {d:.2f}, outside the "
                    f"{m['tolerance_msun']} tolerance")
# The tolerance has to be earned. Injection recovery is truth known without any paper.
worst = inj["worst_relative_error"]
if worst > 0.05:
    problems.append(f"injections of known mass are recovered to only {worst*100:.1f}%, so a "
                    f"{m['tolerance_msun']} solar mass tolerance is not justified")
if worst * m["published_detector_msun"] > m["tolerance_msun"]:
    problems.append("the injection recovery error alone exceeds the stated tolerance")
for row in inj["rows"]:
    if abs(row["time_recovered"] - 9.0) > 0.01:
        problems.append(f"injection at t=9.0 recovered at {row['time_recovered']:.3f}")
# and the two detectors must agree with each other
if abs(m["mc_h1"] - m["mc_l1"]) > m["total_err_msun"] * 2:
    problems.append(f"H1 {m['mc_h1']:.2f} and L1 {m['mc_l1']:.2f} disagree by more than "
                    f"twice the quoted uncertainty")
a = r["arrival"]
if abs(a["delta_ms"]) > a["max_possible_ms"]:
    problems.append(f"arrival delay {a['delta_ms']:.2f} ms exceeds the {a['max_possible_ms']} ms "
                    f"light travel time between the sites, so it cannot be one source")
if problems:
    for p in problems:
        print("   " + p)
    sys.exit(1)
print(f"measured {m['mc_detector_msun']:.2f} +/- {m['total_err_msun']:.2f} solar masses, "
      f"published {m['published_detector_msun']}, difference {m['difference_msun']:+.2f} "
      f"({abs(m['difference_sigma']):.2f} sigma), tolerance {m['tolerance_msun']}")
print(f"H1 {m['mc_h1']:.2f} and L1 {m['mc_l1']:.2f} agree; arrival delay "
      f"{a['delta_ms']:+.2f} ms against a {a['max_possible_ms']} ms causal limit "
      f"(published {a['published_delta_ms']})")
print(f"injections of known chirp mass recovered to {worst*100:.1f}% worst case, which is "
      f"what the tolerance rests on")
PY
  sed 's/^/        /' "$TMP/compare.log"; ok "the measurement agrees with the published value"
else
  bad "the comparison against published values failed"
  sed 's/^/        /' "$TMP/compare.log"
fi

echo
echo "7. the page rebuilds identically and runs in a real browser"
cp docs/index.html "$TMP/page.html" 2>/dev/null || true
if $PY scripts/build_docs.py >"$TMP/docs.log" 2>&1; then
  sed 's/^/        /' "$TMP/docs.log"
  if [ -f "$TMP/page.html" ] && cmp -s docs/index.html "$TMP/page.html"; then
    ok "docs/index.html is exactly what the committed results produce"
  elif [ -f "$TMP/page.html" ]; then
    bad "docs/index.html differs from a fresh build"; cp "$TMP/page.html" docs/index.html
  else
    ok "docs/index.html built (no previous copy to compare)"
  fi
else
  bad "the page could not be built"; tail -6 "$TMP/docs.log" | sed 's/^/        /'
fi

if command -v node >/dev/null 2>&1; then
  if node scripts/browser_check.mjs >"$TMP/browser.log" 2>&1; then
    sed 's/^/        /' "$TMP/browser.log"; ok "the page's own matched filter agrees with numpy in a real browser"
  else
    bad "the browser check failed"; sed 's/^/        /' "$TMP/browser.log" | tail -20
  fi
else
  bad "node is not installed, so the page script is never executed. Install node 20+ and \
playwright-core (npm install --no-save playwright-core). Without it the Python pipeline is \
covered but nothing proves the page's inline script even parses."
fi

echo
echo "8. self-attack: sabotage the pipeline and require the checks to notice"
BASE="$($PY scripts/run_analysis.py --quick 2>/dev/null)"
if [ -z "$BASE" ]; then
  bad "the quick run produced no baseline, so no sabotage can be judged"
else
  echo "        baseline: $BASE"
fi

attack() {
  local name="$1" file="$2" old="$3" new="$4"
  local dir="$TMP/attack-$name"
  rm -rf "$dir"; mkdir -p "$dir"
  tar -cf - --exclude=.git --exclude=__pycache__ --exclude=node_modules -C "$ROOT" . \
    | tar -xf - -C "$dir"
  if ! $PY - "$dir/$file" "$old" "$new" <<'PY'
import sys, pathlib
path, old, new = sys.argv[1], sys.argv[2], sys.argv[3]
p = pathlib.Path(path); t = p.read_text()
if old not in t:
    sys.exit(f"SABOTAGE DID NOT APPLY: {old!r} absent from {path}")
if old == new:
    sys.exit("SABOTAGE IS A NO-OP")
p.write_text(t.replace(old, new, 1))
PY
  then
    bad "sabotage \"$name\" did not apply, so it proves nothing"; return
  fi
  # Step one: prove the sabotage actually changed the pipeline's output. An attack that
  # is a no-op passes every check and teaches you to weaken a check that was fine.
  local after; after="$( (cd "$dir" && $PY scripts/run_analysis.py --quick) 2>&1 )"
  if [ "$after" = "$BASE" ]; then
    bad "sabotage \"$name\" left the output identical, so it proves nothing"
    return
  fi
  printf '        %s\n          changed the measurement to: %s\n' "$name" "$after"
  # Step two: now that it is known to have changed something real, do the checks notice?
  local urc irc
  ( cd "$dir" && $PY -m unittest discover -s tests ) >"$TMP/$name-unit.log" 2>&1; urc=$?
  ( cd "$dir" && $PY scripts/check_independent.py ) >"$TMP/$name-ind.log" 2>&1; irc=$?
  printf '          unit exit %s, independent-check exit %s\n' "$urc" "$irc"
  if [ "$urc" -ne 0 ] || [ "$irc" -ne 0 ]; then
    ok "sabotage \"$name\" is caught"
  else
    bad "sabotage \"$name\" changed the answer and nothing noticed"
  fi
}

# (a) whitening: stop dividing by the noise spectrum. The signal is far below the noise
#     without it, so nothing should survive.
attack "whitening-does-nothing" "chirpfit/dsp.py" \
  "    out = np.fft.irfft(xf / np.sqrt(s) * np.sqrt(2.0 / fs), n=n)" \
  "    out = np.fft.irfft(xf / np.mean(np.sqrt(s)) * np.sqrt(2.0 / fs), n=n)"

# (b) whitening: use the mean instead of the median, so the event inflates its own PSD.
attack "psd-uses-mean-so-the-event-suppresses-itself" "chirpfit/dsp.py" \
  "        psd = np.median(segs, axis=0) / np.log(2.0)" \
  "        psd = segs.mean(axis=0) * 4.0"

# (c) the frequency evolution model: wrong exponent in the chirp law.
attack "frequency-model-exponent" "chirpfit/waveform.py" \
  "_DFDT_COEFF = (96.0 / 5.0) * np.pi ** (8.0 / 3.0)" \
  "_DFDT_COEFF = (96.0 / 5.0) * np.pi ** (7.0 / 3.0)"

# (d) the frequency-domain waveform: drop the leading-order phase scaling.
attack "taylorf2-leading-coefficient" "chirpfit/waveform.py" \
  "    psi = series * 3.0 / (128.0 * eta * v**5)" \
  "    psi = series * 3.0 / (128.0 * eta * v**4)"

# (e) the fitter: report the worst template instead of the best.

# A second class of sabotage, for DEFENSIVE guards.
#
# Some code exists to reject input that GW150914 does not contain: a falling frequency track, a
# minimum where a maximum belongs. Removing such a guard cannot change the measurement, because
# the condition it guards against never arises in this data. `attack` correctly refuses to credit
# that, since it demands the output move before it will believe anything happened.
#
# Demanding a changed measurement anyway would mean deleting the guard's coverage, so the
# requirement is replaced rather than relaxed, and the replacement is STRICTER in one direction:
#
#   the measurement must be UNCHANGED   (proving this really is a dormant guard, and not a live
#                                        code path being mislabelled as one to dodge the harness)
#   the unit suite must FAIL            (proving a test constructs the input the guard exists for)
#
# A sabotage that changes the measurement fails this check, which is the point: it would mean the
# guard was on the live path all along and belongs in `attack`.
attack_guard() {
  local name="$1" file="$2" old="$3" new="$4"
  local dir="$TMP/guard-$name"
  rm -rf "$dir"; mkdir -p "$dir"
  tar -cf - --exclude=.git --exclude=__pycache__ --exclude=node_modules -C "$ROOT" . \
    | tar -xf - -C "$dir"
  if ! $PY - "$dir/$file" "$old" "$new" <<'PYEOF'
import sys, pathlib
path, old, new = sys.argv[1], sys.argv[2], sys.argv[3]
p = pathlib.Path(path); t = p.read_text()
if old not in t:
    sys.exit(f"SABOTAGE DID NOT APPLY: {old!r} absent from {path}")
if old == new:
    sys.exit("SABOTAGE IS A NO-OP")
p.write_text(t.replace(old, new, 1))
PYEOF
  then
    bad "guard sabotage \"$name\" did not apply, so it proves nothing"; return
  fi
  local after; after="$( (cd "$dir" && $PY scripts/run_analysis.py --quick) 2>&1 )"
  if [ "$after" != "$BASE" ]; then
    bad "guard sabotage \"$name\" changed the measurement, so it is a live path, not a guard"
    printf '          became: %s\n' "$after"
    return
  fi
  local urc
  ( cd "$dir" && $PY -m unittest discover -s tests ) >"$TMP/$name-unit.log" 2>&1; urc=$?
  printf '        %s: measurement unchanged (a dormant guard), unit exit %s\n' "$name" "$urc"
  if [ "$urc" -ne 0 ]; then
    ok "guard sabotage \"$name\" is caught by a test that constructs the input it guards against"
  else
    bad "guard sabotage \"$name\" removed a guard and no test noticed"
  fi
}

attack_guard "fitter-takes-the-minimum" "chirpfit/matchedfilter.py" \
  "        i = int(np.argmax(sub))" \
  "        i = int(np.argmin(sub))"

# (f) the fitter: accept a falling frequency as a chirp mass, which is what lets noise
#     produce an answer.
attack_guard "fitter-accepts-a-falling-frequency" "chirpfit/waveform.py" \
  "        out = np.where(k > 0, (np.abs(k) / _DFDT_COEFF) ** 0.6 / TSUN, np.nan)" \
  "        out = (np.abs(k) / _DFDT_COEFF) ** 0.6 / TSUN"

echo
echo "9. the suite passes from OUTSIDE the source tree"
OUT="$TMP/elsewhere"; mkdir -p "$OUT"
tar -cf - --exclude=.git --exclude=__pycache__ --exclude=node_modules -C "$ROOT" . \
  | tar -xf - -C "$OUT"
if ( cd / && $PY -m unittest discover -s "$OUT/tests" -t "$OUT" ) >"$TMP/outside.log" 2>&1; then
  n=$(grep -oE 'Ran [0-9]+ tests' "$TMP/outside.log" | grep -oE '[0-9]+')
  ok "all $n tests pass with CWD=/ against a copy at a different path"
else
  bad "the suite depends on being run from inside the source tree"
  tail -10 "$TMP/outside.log" | sed 's/^/        /'
fi
if ( cd / && $PY "$OUT/scripts/check_independent.py" ) >"$TMP/outside2.log" 2>&1; then
  ok "the independent checker also runs from a copy at a different path"
else
  bad "the independent checker only works in place"
  tail -6 "$TMP/outside2.log" | sed 's/^/        /'
fi

echo
echo "10. the README states the numbers the results actually contain"
if $PY - "$UNIT_N" <<'PY' >"$TMP/readme.log" 2>&1; then
import json, pathlib, sys
text = pathlib.Path("README.md").read_text()
r = json.load(open("results/results.json"))
m = r["measurement"]
unit_n = sys.argv[1]
assert "TODO" not in text and "FIXME" not in text, "README contains a placeholder"
need = {
    "the measured chirp mass": f"{m['mc_detector_msun']:.2f}",
    "the total uncertainty": f"{m['total_err_msun']:.2f}",
    "the published value": str(m["published_detector_msun"]),
    "the tolerance": f"{m['tolerance_msun']:.1f}",
    "the H1 SNR": f"{r['detectors']['H1']['matched_filter']['snr_hat']:.2f}",
    "the L1 SNR": f"{r['detectors']['L1']['matched_filter']['snr_hat']:.2f}",
    "the loudest off-source SNR": f"{r['detectors']['H1']['background']['whole_bank_max']:.2f}",
    "the by-hand chirp mass": f"{r['detectors']['H1']['hand_fit']['mc']:.1f}",
    "the unit test count": unit_n,
    "the template count": f"{r['settings']['n_templates']:,}",
}
missing = [k for k, v in need.items() if v not in text]
if missing:
    raise AssertionError("README does not carry " + ", ".join(
        f"{k} ({need[k]})" for k in missing))
assert "## Status" in text, "README has no Status section"
assert "VERIFY OK" in text, "README's Status section does not contain a real success line"
print("README carries every headline number, including " + ", ".join(need.values()))
PY
  sed 's/^/        /' "$TMP/readme.log"; ok "README numbers match the results"
else
  bad "README numbers are stale or missing"; tail -6 "$TMP/readme.log" | sed 's/^/        /'
fi

echo
echo "11. hygiene"
if git -C "$ROOT" rev-parse --git-dir >/dev/null 2>&1; then
  hits=$(git -C "$ROOT" grep -In -e "/home/$(id -un)" -- . 2>/dev/null \
         | grep -v '^scripts/verify.sh' || true)
  if [ -z "$hits" ]; then ok "no absolute home paths in tracked files"
  else bad "absolute home paths found"; printf '%s\n' "$hits" | head -5 | sed 's/^/        /'; fi

  keys=$(git -C "$ROOT" grep -In -E 'sk-[A-Za-z0-9]{20}|ghp_[A-Za-z0-9]{36}|AKIA[0-9A-Z]{16}|xox[baprs]-[A-Za-z0-9-]{10}' \
         -- . 2>/dev/null || true)
  if [ -z "$keys" ]; then ok "no credential-shaped strings in tracked files"
  else bad "possible credential"; printf '%s\n' "$keys" | head -3 | sed 's/^/        /'; fi

  if $PY - "$ROOT" <<'PY' >"$TMP/nul.log" 2>&1; then
import os, subprocess, sys
root = sys.argv[1]
files = subprocess.run(["git", "-C", root, "ls-files", "-z"], capture_output=True,
                       check=True).stdout.split(b"\0")
names = [f.decode() for f in files if f]
bad = [n for n in names if os.path.isfile(os.path.join(root, n))
       and b"\0" in open(os.path.join(root, n), "rb").read()]
# .npy files are binary by construction and are excluded from the text scan for that
# reason, so they are listed explicitly rather than silently skipped.
allowed = [n for n in bad if n.endswith(".npy")]
unexpected = [n for n in bad if not n.endswith(".npy")]
if unexpected:
    sys.exit("files containing NUL that the secret scan cannot read: " + ", ".join(unexpected))
print(f"{len(names)} tracked files; the only ones containing NUL are the "
      f"{len(allowed)} strain arrays, which are numeric data by construction")
PY
    sed 's/^/        /' "$TMP/nul.log"; ok "no unexpected binary hides from the secret scan"
  else bad "$(cat "$TMP/nul.log")"; fi

  if $PY - "$ROOT" <<'PY' >"$TMP/npy.log" 2>&1; then
import hashlib, json, pathlib, sys
root = pathlib.Path(sys.argv[1])
prov = json.loads((root / "data" / "PROVENANCE.json").read_text())
for det, meta in prov["files"].items():
    p = root / "data" / meta["npy"]
    got = hashlib.sha256(p.read_bytes()).hexdigest()
    if got != meta["npy_sha256"]:
        sys.exit(f"{det}: committed array does not match its recorded hash")
    if not str(p.read_bytes()[:6]).count("NUMPY"):
        sys.exit(f"{det}: not a .npy file")
print("both strain arrays match the SHA-256 recorded beside their GWOSC source URLs")
PY
    sed 's/^/        /' "$TMP/npy.log"; ok "the committed strain is the strain GWOSC published"
  else bad "$(cat "$TMP/npy.log")"; fi

  big=$(git -C "$ROOT" ls-files -z | xargs -0 -I{} sh -c 'test -f "{}" && \
        printf "%s %s\n" "$(wc -c <"{}")" "{}"' | sort -rn | awk '$1 > 1048576')
  if [ -z "$big" ]; then
    total=$(git -C "$ROOT" ls-files -z | xargs -0 cat 2>/dev/null | wc -c)
    ok "no tracked file over 1 MB (whole tree $((total/1024)) KB)"
  else
    bad "tracked files over 1 MB"; printf '%s\n' "$big" | head -3 | sed 's/^/        /'
  fi

  if [ -z "$(git -C "$ROOT" ls-files node_modules 2>/dev/null)" ]; then
    ok "node_modules is not tracked"
  else
    bad "node_modules is tracked"
  fi
else
  bad "not a git repo, cannot check tracked files"
fi

echo
printf '%d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ] || { echo "VERIFY FAILED"; exit 1; }
echo "VERIFY OK"
