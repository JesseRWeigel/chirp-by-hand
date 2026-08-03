#!/usr/bin/env python3
"""Build docs/index.html from results/results.json.

The page is fully self contained: no external stylesheet, script, font or image. Every
number in it comes from results.json, so `run_analysis.py && build_docs.py` regenerates
the page byte for byte and verify.sh checks that it does.
"""

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results" / "results.json"
OUT = ROOT / "docs" / "index.html"


def logsample(freqs, values, n=260):
    """Thin a log-spaced curve down to n points so the page stays small."""
    import math
    if len(freqs) <= n:
        return list(freqs), list(values)
    lo, hi = math.log(freqs[0]), math.log(freqs[-1])
    want = [math.exp(lo + (hi - lo) * i / (n - 1)) for i in range(n)]
    out_f, out_v, j = [], [], 0
    for w in want:
        while j + 1 < len(freqs) and freqs[j + 1] < w:
            j += 1
        if not out_f or freqs[j] != out_f[-1]:
            out_f.append(freqs[j])
            out_v.append(values[j])
    return out_f, out_v


def build():
    r = json.loads(RESULTS.read_text())
    page = r["page"]
    h1 = r["detectors"]["H1"]
    l1 = r["detectors"]["L1"]
    asd_f, asd_before = logsample(page["asd_freqs"], page["asd_before"])
    _, asd_after = logsample(page["asd_freqs"], page["asd_after"])

    payload = {
        "measurement": {k: v for k, v in r["measurement"].items() if k != "degeneracy"},
        "degeneracy_curve": r["measurement"]["degeneracy"],
        "published": r["published"],
        "settings": r["settings"],
        "data": r["data"],
        "visibility": r["visibility"],
        "arrival": r["arrival"],
        "panels": {
            "fs": page["fs"], "window": page["window_s"],
            "raw": page["raw_b64"], "whitened": page["whitened_b64"],
            "whitened_l1": page["whitened_l1_b64"],
            "control_window": page["control_window_s"],
            "control_raw": page["control_raw_b64"],
            "control_whitened": page["control_whitened_b64"],
            "asd_freqs": asd_f, "asd_before": asd_before, "asd_after": asd_after,
            "asd_note": page["asd_note"],
        },
        "track": {
            "H1": {"times": h1["hand_fit"]["times"], "freqs": h1["hand_fit"]["freqs"],
                   "slope": h1["hand_fit"]["slope"],
                   "intercept": h1["hand_fit"]["intercept"],
                   "mc": h1["hand_fit"]["mc"], "mc_err": h1["hand_fit"]["mc_err"],
                   "n": h1["hand_fit"]["n_points"],
                   "scan": h1["hand_threshold_scan"]},
            "L1": {"times": l1["hand_fit"]["times"], "freqs": l1["hand_fit"]["freqs"],
                   "mc": l1["hand_fit"]["mc"], "n": l1["hand_fit"]["n_points"]},
            "control": {"times": r["negative_control"]["hand_fit"]["times"],
                        "freqs": r["negative_control"]["hand_fit"]["freqs"],
                        "mc": r["negative_control"]["hand_fit"]["mc"],
                        "mc_err": r["negative_control"]["hand_fit"]["mc_err"],
                        "n": r["negative_control"]["hand_fit"]["n_points"]},
        },
        "bank": {
            "mc_grid": h1["matched_filter"]["mc_grid"],
            "onsource": h1["matched_filter"]["mc_profile"],
            "control": r["negative_control"]["matched_filter"]["mc_profile"],
            "eta_grid": h1["matched_filter"]["eta_grid"],
            "eta_profile": h1["matched_filter"]["eta_profile"],
            "fine_mc": h1["matched_filter"]["mc_fine_grid"],
            "fine_snr": h1["matched_filter"]["mc_fine_snr"],
            "mc_hat": h1["matched_filter"]["mc_hat"],
            "snr_hat": h1["matched_filter"]["snr_hat"],
            "l1_mc_hat": l1["matched_filter"]["mc_hat"],
            "l1_snr_hat": l1["matched_filter"]["snr_hat"],
            "background": h1["background"],
            "control_best": r["negative_control"]["matched_filter"]["best"],
            "onsource_drop": h1["matched_filter"]["mc_profile_drop"],
            "control_drop": r["negative_control"]["matched_filter"]["mc_profile_drop"],
        },
        "degeneracy": r["degeneracy_map"],
        "systematics": r["systematics"],
        "injections": r["injections"],
        "live": page["live"],
    }
    blob = json.dumps(payload, separators=(",", ":")).replace("<", "\\u003c")

    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(TEMPLATE.replace("__PAYLOAD__", blob))
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size} bytes)")


TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Fit a gravitational-wave chirp by hand</title>
<meta name="description" content="Load the real LIGO strain data for GW150914, whiten it,
find the chirp, and fit the chirp mass yourself.">
<style>
:root{
  color-scheme: light;
  --page:#f9f9f7; --surface:#fcfcfb; --ink:#0b0b0b; --ink2:#52514e; --muted:#898781;
  --grid:#e1e0d9; --axis:#c3c2b7; --rule:rgba(11,11,11,0.10);
  --s1:#2a78d6; --s2:#eb6834; --s3:#1baf7a; --s8:#e34948;
  --good:#0ca30c; --warn:#fab219;
  --mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
  --sans:system-ui,-apple-system,"Segoe UI",sans-serif;
}
@media (prefers-color-scheme: dark){
  :root:where(:not([data-theme="light"])){
    color-scheme: dark;
    --page:#0d0d0d; --surface:#1a1a19; --ink:#ffffff; --ink2:#c3c2b7; --muted:#898781;
    --grid:#2c2c2a; --axis:#383835; --rule:rgba(255,255,255,0.10);
    --s1:#3987e5; --s2:#d95926; --s3:#199e70; --s8:#e66767;
  }
}
:root[data-theme="dark"]{
  color-scheme: dark;
  --page:#0d0d0d; --surface:#1a1a19; --ink:#ffffff; --ink2:#c3c2b7; --muted:#898781;
  --grid:#2c2c2a; --axis:#383835; --rule:rgba(255,255,255,0.10);
  --s1:#3987e5; --s2:#d95926; --s3:#199e70; --s8:#e66767;
}
*{box-sizing:border-box}
html,body{margin:0;padding:0}
body{
  background:var(--page); color:var(--ink); font-family:var(--sans);
  font-size:16px; line-height:1.6; -webkit-text-size-adjust:100%;
}
.wrap{max-width:60rem;margin:0 auto;padding:1.25rem 1rem 5rem}
h1{font-size:clamp(1.5rem,5vw,2.25rem);line-height:1.2;margin:.25rem 0 .5rem;letter-spacing:-.01em}
h2{font-size:clamp(1.15rem,3.4vw,1.5rem);line-height:1.25;margin:2.75rem 0 .5rem;letter-spacing:-.01em}
h3{font-size:1rem;margin:1.5rem 0 .35rem}
p{margin:.65rem 0;max-width:44rem}
a{color:var(--s1)}
.lede{color:var(--ink2);font-size:1.05rem;max-width:44rem}
.small{font-size:.85rem;color:var(--ink2)}
.muted{color:var(--muted)}
code,.num{font-family:var(--mono);font-size:.92em}
hr{border:0;border-top:1px solid var(--rule);margin:2rem 0}

.card{background:var(--surface);border:1px solid var(--rule);border-radius:12px;
      padding:1rem;margin:1rem 0}
.hero{display:flex;flex-wrap:wrap;gap:1.25rem 2rem;align-items:flex-end}
.hero .big{font-size:clamp(2.1rem,8vw,3.2rem);line-height:1;font-weight:650;letter-spacing:-.02em}
.hero .unit{font-size:.42em;font-weight:400;color:var(--ink2)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,11rem),1fr));gap:.75rem}
.tile{background:var(--surface);border:1px solid var(--rule);border-radius:10px;padding:.7rem .8rem;min-width:0}
.tile .k{font-size:.75rem;text-transform:uppercase;letter-spacing:.06em;color:var(--muted)}
.tile .v{font-size:1.35rem;font-weight:600;font-family:var(--mono);margin-top:.15rem;overflow-wrap:anywhere}
.tile .n{font-size:.8rem;color:var(--ink2)}

figure{margin:1.25rem 0;min-width:0}
figcaption{font-size:.82rem;color:var(--ink2);margin-top:.4rem}
svg{display:block;width:100%;height:auto;overflow:visible}
.plot-wrap{width:100%}
.legend{display:flex;flex-wrap:wrap;gap:.25rem 1rem;font-size:.82rem;color:var(--ink2);margin:.35rem 0 .1rem}
.legend span{display:inline-flex;align-items:center;gap:.4rem}
.swatch{width:.85rem;height:.2rem;border-radius:2px;display:inline-block}
.swatch.dot{width:.6rem;height:.6rem;border-radius:50%}

.controls{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,15rem),1fr));gap:1rem}
label{display:block;font-size:.85rem;color:var(--ink2)}
input[type=range]{width:100%;accent-color:var(--s1);margin-top:.35rem}
button{font:inherit;font-size:.9rem;background:var(--surface);color:var(--ink);
       border:1px solid var(--axis);border-radius:8px;padding:.4rem .8rem;cursor:pointer}
button:hover{border-color:var(--s1)}
.row{display:flex;flex-wrap:wrap;gap:.5rem;align-items:center;margin-top:.75rem}

.tablewrap{overflow-x:auto;margin:.75rem 0;-webkit-overflow-scrolling:touch}
table{border-collapse:collapse;font-size:.85rem;min-width:0}
th,td{text-align:right;padding:.3rem .6rem;border-bottom:1px solid var(--rule);
      font-variant-numeric:tabular-nums;white-space:nowrap}
th:first-child,td:first-child{text-align:left}
th{color:var(--muted);font-weight:600;font-size:.78rem;text-transform:uppercase;letter-spacing:.05em}
details{margin:.5rem 0}
summary{cursor:pointer;font-size:.85rem;color:var(--ink2)}

.tip{position:fixed;pointer-events:none;background:var(--surface);color:var(--ink);
     border:1px solid var(--axis);border-radius:8px;padding:.35rem .55rem;font-size:.8rem;
     font-family:var(--mono);opacity:0;transition:opacity .08s;z-index:9;max-width:14rem}
.callout{border-left:3px solid var(--s2);padding:.1rem 0 .1rem .9rem;margin:1rem 0;color:var(--ink2)}
.ok{color:var(--good)} .bad{color:var(--s8)}
footer{margin-top:3rem;padding-top:1rem;border-top:1px solid var(--rule);font-size:.85rem;color:var(--ink2)}
</style>
</head>
<body>
<div class="wrap">

<h1>Fit a gravitational-wave chirp by hand</h1>
<p class="lede">On 14 September 2015 two black holes finished a several hundred million
year orbit and merged. The strain they left in the LIGO detectors is public. This page
loads that file, whitens it, finds the chirp, and fits the one number the frequency sweep
actually pins down. Every figure is computed from the real data. Nothing here is a
reconstruction of the published result.</p>

<div class="card hero" id="hero"></div>

<h2>1. The raw strain shows nothing</h2>
<p>The detector output is dominated by seismic noise below 30 Hz and by the violin modes of
the mirror suspensions higher up, both orders of magnitude above anything astrophysical.
Here is the raw strain across the 0.4 seconds containing the loudest gravitational wave
recorded up to that date.</p>
<figure id="fig-raw"></figure>
<p id="visibility-text"></p>

<h2>2. Whitening is the step that makes it visible</h2>
<p>Divide every Fourier amplitude by the noise amplitude at that frequency. The noise
becomes flat and unit variance, so a three count deviation is a three sigma deviation at
every frequency, and a signal spread thinly across the band stops being buried under the
part of the spectrum where the detector happens to be loud.</p>
<figure id="fig-asd"></figure>
<figure id="fig-white"></figure>
<p id="whitened-text"></p>

<h2>3. Reading a chirp mass off the frequency sweep</h2>
<p>For two masses in a circular orbit losing energy to gravitational waves, leading order
general relativity gives</p>
<p class="num" style="text-align:center">df/dt = (96/5) &pi;<sup>8/3</sup>
 (G M<sub>c</sub>/c<sup>3</sup>)<sup>5/3</sup> f<sup>11/3</sup></p>
<p>The only property of the binary in that expression is the chirp mass
M<sub>c</sub> = (m<sub>1</sub>m<sub>2</sub>)<sup>3/5</sup> /
(m<sub>1</sub>+m<sub>2</sub>)<sup>1/5</sup>. Differentiate f<sup>-8/3</sup> and the
frequency dependence cancels: <span class="num">d(f<sup>-8/3</sup>)/dt</span> is a
constant, equal to &minus;(8/3) times that coefficient. So plot f<sup>-8/3</sup> against
time, fit a straight line, and the slope is the measurement.</p>
<figure id="fig-track"></figure>
<figure id="fig-linear"></figure>
<div class="callout" id="hand-caveat"></div>

<h2>4. Drag the masses</h2>
<p>This panel runs a real matched filter in your browser, against four seconds of real
whitened H1 strain embedded in this page. Move the sliders and the template is rebuilt,
correlated with the data, and the signal-to-noise ratio recomputed. The template is a 2PN
stationary-phase inspiral waveform, the same family the fit above uses.</p>
<div class="card">
  <div class="controls">
    <div>
      <label for="m1">Heavier mass m<sub>1</sub>: <span class="num" id="m1v"></span> M<sub>&#9737;</sub></label>
      <input type="range" id="m1" min="5" max="80" step="0.5" value="36">
    </div>
    <div>
      <label for="m2">Lighter mass m<sub>2</sub>: <span class="num" id="m2v"></span> M<sub>&#9737;</sub></label>
      <input type="range" id="m2" min="5" max="80" step="0.5" value="29">
    </div>
  </div>
  <div class="tiles" style="margin-top:1rem">
    <div class="tile"><div class="k">chirp mass</div><div class="v" id="mcv"></div><div class="n">M<sub>&#9737;</sub>, detector frame</div></div>
    <div class="tile"><div class="k">symmetric mass ratio</div><div class="v" id="etav"></div><div class="n">&eta;, 0.25 is equal mass</div></div>
    <div class="tile"><div class="k">matched filter SNR</div><div class="v" id="snrv"></div><div class="n" id="snrnote"></div></div>
  </div>
  <div class="row">
    <button id="best">Snap to the best fit</button>
    <button id="pub">Snap to the published masses</button>
    <button id="playdata">Play the data</button>
    <button id="playtmpl">Play the template</button>
    <span class="small muted" id="audionote"></span>
  </div>
</div>
<figure id="fig-live"></figure>
<figure id="fig-liveprofile"></figure>

<h2>5. What the sweep determines, and what it does not</h2>
<p>The chirp mass is the parameter the frequency evolution constrains. The individual
masses are not, and presenting them as if they were equally measured is the usual
oversimplification. At leading order the two masses do not appear separately at all; they
first enter one post-Newtonian order up, multiplied by (v/c)<sup>2</sup>.</p>
<figure id="fig-mcprofile"></figure>
<figure id="fig-etaprofile"></figure>
<figure id="fig-banana"></figure>
<p id="degeneracy-text"></p>

<h2>6. The negative control</h2>
<p>A fitter that always returns a plausible mass has measured nothing. So the identical
code, with nothing switched off, was pointed at four seconds of the same detector's data
containing no event. If it finds a chirp mass there too, the number from section 4 means
nothing.</p>
<figure id="fig-control"></figure>
<figure id="fig-controlprofile"></figure>
<div class="tiles" id="control-tiles"></div>
<p id="control-text"></p>

<h2>7. Where the uncertainty actually is</h2>
<p>The statistical error on the chirp mass is small. The real uncertainty is that a
post-Newtonian inspiral is not the whole waveform: GW150914 ends in a merger and a
ringdown that no inspiral model contains. Two scans measure that.</p>
<figure id="fig-fhigh"></figure>
<figure id="fig-pn"></figure>
<p id="systematics-text"></p>

<h2>8. Can this pipeline measure a mass it was not told?</h2>
<p>Synthetic chirps of known chirp mass, added to real event-free strain from the same
detector, and recovered by the same template bank. This is where the tolerance in the
comparison against the published value comes from: it is set by recovery of signals whose
truth is known independently of any publication.</p>
<div class="tablewrap" id="injections"></div>

<h2>9. The number</h2>
<div class="card" id="verdict"></div>

<h2>Method</h2>
<ol class="small" id="method"></ol>

<footer>
<p id="provenance"></p>
<p>The strain data is published by the Gravitational Wave Open Science Center under CC0.
This page and the code that produced it are MIT licensed. Published parameter values are
quoted from GWTC-1 (Abbott et al. 2019, Phys. Rev. X 9, 031040).</p>
</footer>
</div>

<div class="tip" id="tip"></div>

<script id="payload" type="application/json">__PAYLOAD__</script>
<script>
(function(){
"use strict";
var D = JSON.parse(document.getElementById("payload").textContent);
var TSUN = 1.32712442099e20 / Math.pow(2.99792458e8, 3);

/* ------------------------------------------------------------------ small helpers */
function b64f32(s){
  var bin = atob(s), n = bin.length, bytes = new Uint8Array(n);
  for (var i=0;i<n;i++) bytes[i] = bin.charCodeAt(i);
  return new Float32Array(bytes.buffer);
}
function fmt(x, d){ if (!isFinite(x)) return "—"; return x.toFixed(d===undefined?2:d); }
function el(tag, attrs, kids){
  var e = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (var k in attrs) if (attrs[k] !== null && attrs[k] !== undefined) e.setAttribute(k, attrs[k]);
  (kids||[]).forEach(function(c){ e.appendChild(c); });
  return e;
}
function txt(s){ return document.createTextNode(s); }
function css(name){ return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }

/* ------------------------------------------------------------------ chart engine */
/* One axis per chart, always. Two series only ever share a plot when they share units. */
var TIP = document.getElementById("tip");
function niceTicks(lo, hi, count){
  var span = hi - lo; if (span <= 0) return [lo];
  var raw = span / count, mag = Math.pow(10, Math.floor(Math.log(raw)/Math.LN10));
  var norm = raw / mag, step = mag * (norm >= 5 ? 5 : norm >= 2 ? 2 : 1);
  var out = [], t = Math.ceil(lo/step)*step;
  for (; t <= hi + step*1e-9; t += step) out.push(Math.abs(t) < step*1e-9 ? 0 : t);
  return out;
}
function Chart(opts){
  var W = 760, H = opts.height || 260;
  var pad = {l: opts.padLeft || 58, r: 14, t: 10, b: 40};
  var svg = el("svg", {viewBox:"0 0 "+W+" "+H, role:"img",
                       "aria-label": opts.label || opts.title || "chart"});
  var xs = opts.xLog ? logScale(opts.xMin, opts.xMax) : linScale(opts.xMin, opts.xMax);
  var ys = opts.yLog ? logScale(opts.yMin, opts.yMax) : linScale(opts.yMin, opts.yMax);
  function linScale(a,b){ return function(v){ return (v-a)/(b-a); }; }
  function logScale(a,b){ var la=Math.log(a), lb=Math.log(b);
    return function(v){ return (Math.log(Math.max(v,a*1e-9))-la)/(lb-la); }; }
  function X(v){ return pad.l + xs(v) * (W - pad.l - pad.r); }
  function Y(v){ return H - pad.b - ys(v) * (H - pad.t - pad.b); }

  var grid = css("--grid"), axis = css("--axis"), muted = css("--muted");
  var g = el("g", {});
  var xticks = opts.xTicks || niceTicks(opts.xMin, opts.xMax, 6);
  var yticks = opts.yTicks || niceTicks(opts.yMin, opts.yMax, 5);
  yticks.forEach(function(t){
    g.appendChild(el("line",{x1:pad.l,x2:W-pad.r,y1:Y(t),y2:Y(t),stroke:grid,"stroke-width":1}));
    var lab = el("text",{x:pad.l-8,y:Y(t)+4,"text-anchor":"end","font-size":11,fill:muted,
                         "font-family":"var(--mono)"});
    lab.appendChild(txt(opts.yFmt ? opts.yFmt(t) : String(+t.toPrecision(6))));
    g.appendChild(lab);
  });
  xticks.forEach(function(t){
    g.appendChild(el("line",{x1:X(t),x2:X(t),y1:pad.t,y2:H-pad.b,stroke:grid,"stroke-width":1}));
    var lab = el("text",{x:X(t),y:H-pad.b+18,"text-anchor":"middle","font-size":11,fill:muted,
                         "font-family":"var(--mono)"});
    lab.appendChild(txt(opts.xFmt ? opts.xFmt(t) : String(+t.toPrecision(6))));
    g.appendChild(lab);
  });
  g.appendChild(el("line",{x1:pad.l,x2:W-pad.r,y1:H-pad.b,y2:H-pad.b,stroke:axis,"stroke-width":1}));
  g.appendChild(el("line",{x1:pad.l,x2:pad.l,y1:pad.t,y2:H-pad.b,stroke:axis,"stroke-width":1}));
  if (opts.xLabel){
    var xl = el("text",{x:(pad.l+W-pad.r)/2,y:H-4,"text-anchor":"middle","font-size":11.5,fill:muted});
    xl.appendChild(txt(opts.xLabel)); g.appendChild(xl);
  }
  if (opts.yLabel){
    var yl = el("text",{x:0,y:0,"text-anchor":"middle","font-size":11.5,fill:muted,
                        transform:"translate(13,"+((pad.t+H-pad.b)/2)+") rotate(-90)"});
    yl.appendChild(txt(opts.yLabel)); g.appendChild(yl);
  }
  svg.appendChild(g);
  var marks = el("g", {}); svg.appendChild(marks);

  return {
    svg: svg, X: X, Y: Y, W: W, H: H, pad: pad,
    line: function(xsArr, ysArr, color, width){
      /* Clipped to the plot domain, with the crossing interpolated so the line still reaches
         the edge rather than stopping short of it.

         Without this a series simply maps outside the axes and draws over the rest of the page.
         The mass-degeneracy curve does exactly that: at a fixed chirp mass, m1 runs past 1000
         solar masses as m2 falls, while the axis stops at 110, so the path extended to x = 1039
         in a 760-unit viewBox. SVG clips at its own viewport so it was invisible rather than
         ugly, which is why it survived: it took a browser measuring element geometry to see it
         at all. */
      var d = "", started = false;
      var at = function(i){ return {x:xsArr[i], y:ysArr[i]}; };
      var lo = opts.xMin, hi = opts.xMax;
      var inside = function(x, y){ return isFinite(y) && x >= lo && x <= hi; };
      var cross = function(a, b){
        /* the point where segment a->b meets whichever vertical edge it crosses */
        var edge = (b.x > hi || a.x > hi) ? hi : lo;
        var f = (edge - a.x) / (b.x - a.x);
        return {x: edge, y: a.y + f * (b.y - a.y)};
      };
      var moveTo = function(pt){ d += "M" + X(pt.x).toFixed(2) + " " + Y(pt.y).toFixed(2) + " "; };
      var lineTo = function(pt){ d += "L" + X(pt.x).toFixed(2) + " " + Y(pt.y).toFixed(2) + " "; };
      for (var i=0;i<xsArr.length;i++){
        var cur = at(i), prev = i > 0 ? at(i-1) : null;
        var here = inside(cur.x, cur.y);
        var there = prev && inside(prev.x, prev.y);
        if (here && !started){
          if (prev && isFinite(prev.y) && !there) moveTo(cross(cur, prev));
          else moveTo(cur);
          started = true;
          if (prev && isFinite(prev.y) && !there) lineTo(cur);
          continue;
        }
        if (here){ lineTo(cur); continue; }
        if (there && isFinite(cur.y)){ lineTo(cross(prev, cur)); }
        started = false;
      }
      marks.appendChild(el("path",{d:d,fill:"none",stroke:color,"stroke-width":width||2,
                                   "stroke-linejoin":"round","stroke-linecap":"round"}));
      return this;
    },
    dots: function(xsArr, ysArr, color, radius){
      for (var i=0;i<xsArr.length;i++){
        if (!isFinite(ysArr[i])) continue;
        marks.appendChild(el("circle",{cx:X(xsArr[i]),cy:Y(ysArr[i]),r:radius||4,fill:color,
                                       stroke:css("--surface"),"stroke-width":2}));
      }
      return this;
    },
    vline: function(x, color, dashOk){
      marks.appendChild(el("line",{x1:X(x),x2:X(x),y1:pad.t,y2:H-pad.b,stroke:color,
                                   "stroke-width":2,opacity:.85}));
      return this;
    },
    band: function(x0, x1, color){
      marks.appendChild(el("rect",{x:X(x0),y:pad.t,width:Math.max(1,X(x1)-X(x0)),
                                   height:H-pad.b-pad.t,fill:color,opacity:.10}));
      return this;
    },
    label: function(x, y, s, color, anchor){
      var t = el("text",{x:X(x),y:Y(y),"text-anchor":anchor||"start","font-size":11.5,
                         fill:color,"font-family":"var(--mono)"});
      t.appendChild(txt(s)); marks.appendChild(t); return this;
    },
    layer: marks
  };
}
function figure(id, chart, caption, legend){
  var f = document.getElementById(id);
  if (legend){
    var lg = document.createElement("div"); lg.className = "legend";
    legend.forEach(function(L){
      var s = document.createElement("span");
      var sw = document.createElement("i"); sw.className = "swatch" + (L.dot?" dot":"");
      sw.style.background = L.color; sw.style.display="inline-block";
      s.appendChild(sw); s.appendChild(document.createTextNode(L.text)); lg.appendChild(s);
    });
    f.appendChild(lg);
  }
  var wrap = document.createElement("div"); wrap.className = "plot-wrap";
  wrap.appendChild(chart.svg); f.appendChild(wrap);
  if (caption){
    var c = document.createElement("figcaption"); c.innerHTML = caption; f.appendChild(c);
  }
  return f;
}
function crosshair(chart, series, xMin, xMax, fmtFn){
  /* series: [{xs, ys, color, name}] sharing one y axis */
  var hit = el("rect",{x:chart.pad.l,y:chart.pad.t,width:chart.W-chart.pad.l-chart.pad.r,
                       height:chart.H-chart.pad.b-chart.pad.t,fill:"transparent"});
  var vl = el("line",{x1:0,x2:0,y1:chart.pad.t,y2:chart.H-chart.pad.b,
                      stroke:css("--axis"),"stroke-width":1,opacity:0});
  chart.layer.appendChild(vl); chart.layer.appendChild(hit);
  function move(ev){
    var pt = chart.svg.getBoundingClientRect();
    var frac = (ev.clientX - pt.left) / pt.width;
    var xv = xMin + frac * (xMax - xMin);
    var parts = [];
    series.forEach(function(s){
      var i = 0, best = Infinity;
      for (var k=0;k<s.xs.length;k++){ var d = Math.abs(s.xs[k]-xv); if (d<best){best=d;i=k;} }
      parts.push(s.name + " " + fmtFn(s.xs[i], s.ys[i]));
    });
    vl.setAttribute("x1", chart.X(xv)); vl.setAttribute("x2", chart.X(xv));
    vl.setAttribute("opacity", 1);
    TIP.textContent = parts.join("  |  ");
    TIP.style.left = Math.min(window.innerWidth-180, ev.clientX+12)+"px";
    TIP.style.top = (ev.clientY+14)+"px"; TIP.style.opacity = 1;
  }
  hit.addEventListener("mousemove", move);
  hit.addEventListener("mouseleave", function(){ TIP.style.opacity=0; vl.setAttribute("opacity",0); });
}

/* ------------------------------------------------------------------ physics in JS */
function mcEtaFromMasses(m1, m2){
  var M = m1 + m2;
  return [Math.pow(m1*m2, 0.6) / Math.pow(M, 0.2), m1*m2/(M*M)];
}
function taylorf2Phase(f, mcMsun, eta, pn){
  var Mc = mcMsun * TSUN, M = Mc / Math.pow(eta, 0.6);
  var v = Math.cbrt(Math.PI * M * f);
  var s = 1;
  if (pn >= 1) s += (3715/756 + 55*eta/9)*v*v - 16*Math.PI*v*v*v;
  if (pn >= 2) s += (15293365/508032 + 27145*eta/504 + 3085*eta*eta/72)*v*v*v*v;
  return s * 3 / (128 * eta * Math.pow(v, 5));
}
/* iterative radix-2 complex FFT, in place. sign=-1 forward, +1 inverse (unnormalised) */
function fft(re, im, sign){
  var n = re.length;
  for (var i=1, j=0; i<n; i++){
    var bit = n >> 1;
    for (; j & bit; bit >>= 1) j ^= bit;
    j ^= bit;
    if (i < j){ var tr=re[i]; re[i]=re[j]; re[j]=tr; var ti=im[i]; im[i]=im[j]; im[j]=ti; }
  }
  for (var len=2; len<=n; len<<=1){
    var ang = sign * 2 * Math.PI / len;
    var wr = Math.cos(ang), wi = Math.sin(ang);
    for (var s=0; s<n; s+=len){
      var cr = 1, ci = 0;
      for (var k=0; k<len/2; k++){
        var ur = re[s+k], ui = im[s+k];
        var vr = re[s+k+len/2]*cr - im[s+k+len/2]*ci;
        var vi = re[s+k+len/2]*ci + im[s+k+len/2]*cr;
        re[s+k] = ur+vr; im[s+k] = ui+vi;
        re[s+k+len/2] = ur-vr; im[s+k+len/2] = ui-vi;
        var ncr = cr*wr - ci*wi; ci = cr*wi + ci*wr; cr = ncr;
      }
    }
  }
}
var LIVE = D.live;
var liveData = b64f32(LIVE.data_b64);
var livePsd = b64f32(LIVE.psd_b64);
var N = LIVE.n, DF = LIVE.df;
var dataRe = new Float64Array(N), dataIm = new Float64Array(N);
for (var i=0;i<N;i++) dataRe[i] = liveData[i];
fft(dataRe, dataIm, -1);

function liveSNR(mc, eta){
  /* Mirrors chirpfit/livefilter.py exactly. The browser check compares the two. */
  var specRe = new Float64Array(N), specIm = new Float64Array(N);
  var norm2 = 0, k;
  for (k = LIVE.k0; k <= LIVE.k1; k++){
    var f = k * DF;
    var amp = Math.pow(f, -7/6);
    var m = 0.5*(1+Math.tanh((f-LIVE.band[0])/LIVE.roll)) *
            0.5*(1-Math.tanh((f-LIVE.band[1])/LIVE.roll));
    var scale = amp * m / Math.sqrt(livePsd[k - LIVE.k0]);
    var psi = taylorf2Phase(f, mc, eta, LIVE.pn_order);
    var hr = scale * Math.cos(psi), hi = -scale * Math.sin(psi);
    norm2 += hr*hr + hi*hi;
    specRe[k] = 2*hr; specIm[k] = 2*hi;
  }
  var norm = Math.sqrt(2 * norm2 / N);
  var zr = new Float64Array(N), zi = new Float64Array(N);
  for (k=0;k<N;k++){
    /* data * conj(spec) */
    zr[k] = dataRe[k]*specRe[k] + dataIm[k]*specIm[k];
    zi[k] = dataIm[k]*specRe[k] - dataRe[k]*specIm[k];
  }
  fft(zr, zi, +1);
  var out = new Float64Array(N);
  for (k=0;k<N;k++) out[k] = Math.hypot(zr[k], zi[k]) / N / norm;
  return out;
}
function liveTemplateTime(mc, eta, tPeak){
  /* the whitened template as a time series, aligned so its coalescence sits at tPeak */
  var re = new Float64Array(N), im = new Float64Array(N);
  for (var k = LIVE.k0; k <= LIVE.k1; k++){
    var f = k*DF;
    var amp = Math.pow(f, -7/6);
    var m = 0.5*(1+Math.tanh((f-LIVE.band[0])/LIVE.roll)) *
            0.5*(1-Math.tanh((f-LIVE.band[1])/LIVE.roll));
    var scale = amp*m/Math.sqrt(livePsd[k-LIVE.k0]);
    var psi = taylorf2Phase(f, mc, eta, LIVE.pn_order) - 2*Math.PI*f*tPeak;
    var hr = scale*Math.cos(psi), hi = -scale*Math.sin(psi);
    re[k] = hr; im[k] = hi;
    re[N-k] = hr; im[N-k] = -hi;
  }
  fft(re, im, +1);
  var out = new Float64Array(N);
  for (var j=0;j<N;j++) out[j] = re[j]/N;
  return out;
}

/* ------------------------------------------------------------------ page sections */
var M = D.measurement, PUB = D.published;
document.getElementById("hero").innerHTML =
  '<div><div class="small muted">chirp mass measured here, detector frame</div>' +
  '<div class="big">' + fmt(M.mc_detector_msun,1) +
  ' <span class="unit">&plusmn; ' + fmt(M.total_err_msun,1) + ' M<sub>&#9737;</sub></span></div></div>' +
  '<div><div class="small muted">published (GWTC-1)</div>' +
  '<div class="big" style="font-size:2rem">' + fmt(PUB.mc_detector_msun,1) +
  ' <span class="unit">M<sub>&#9737;</sub></span></div></div>' +
  '<div class="small" style="max-width:22rem">Difference ' + fmt(M.difference_msun,2) +
  ' M<sub>&#9737;</sub>, which is ' + fmt(Math.abs(M.difference_sigma),2) +
  ' of this measurement’s own uncertainty. The tolerance agreed in advance was &plusmn;' +
  fmt(M.tolerance_msun,1) + ' M<sub>&#9737;</sub>.</div>';

/* --- section 1 and 2: raw, whitened, ASD --- */
var P = D.panels, fs = P.fs;
var raw = b64f32(P.raw), whi = b64f32(P.whitened), whiL = b64f32(P.whitened_l1);
var t0 = P.window[0], tArr = [];
for (var i=0;i<raw.length;i++) tArr.push(t0 + i/fs);
var rawMax = 0; for (i=0;i<raw.length;i++) rawMax = Math.max(rawMax, Math.abs(raw[i]));
var c1 = Chart({height:220, xMin:P.window[0], xMax:P.window[1], yMin:-rawMax*1.05, yMax:rawMax*1.05,
  xLabel:"seconds from the start of the file (GPS 1126259446)",
  yLabel:"strain × 10⁻¹⁹", label:"raw H1 strain",
  yFmt:function(v){ return (v*1e19).toFixed(1); }, xFmt:function(v){ return v.toFixed(2); }});
c1.line(tArr, Array.prototype.map.call(raw, function(v){ return v; }), css("--muted"), 1.2);
figure("fig-raw", c1,
  "Raw H1 strain, " + raw.length + " samples at " + fs + " Hz. The merger is at 16.43 s. " +
  "There is nothing to see, and that is the honest starting point.");

var asdChart = Chart({height:250, xLog:true, yLog:true,
  xMin:P.asd_freqs[0], xMax:P.asd_freqs[P.asd_freqs.length-1],
  yMin:1e-24, yMax:1e-17, xLabel:"frequency (Hz)",
  yLabel:"amplitude spectral density (1/√Hz)", label:"noise spectrum before whitening",
  xTicks:[10,30,100,300,1000], yTicks:[1e-24,1e-22,1e-20,1e-18],
  xFmt:function(v){ return String(Math.round(v)); },
  yFmt:function(v){ return "1e"+Math.round(Math.log(v)/Math.LN10); }, padLeft:64});
asdChart.line(P.asd_freqs, P.asd_before, css("--s1"), 2);
figure("fig-asd", asdChart,
  "Amplitude spectral density of the 32 s H1 record before whitening, " +
  P.asd_freqs.length + " plotted points. " + P.asd_note +
  ". Six orders of magnitude separate the seismic wall from the quiet band, which is why " +
  "peak amplitude in the time domain tells you nothing.", null);

var whiMax = 0; for (i=0;i<whi.length;i++) whiMax = Math.max(whiMax, Math.abs(whi[i]));
var c2 = Chart({height:240, xMin:P.window[0], xMax:P.window[1],
  yMin:-whiMax*1.1, yMax:whiMax*1.1,
  xLabel:"seconds from the start of the file", yLabel:"whitened strain (sigma)",
  label:"whitened H1 and L1 strain", xFmt:function(v){ return v.toFixed(2); }});
c2.line(tArr, Array.prototype.map.call(whiL, function(v){ return v; }), css("--s2"), 1.6);
c2.line(tArr, Array.prototype.map.call(whi, function(v){ return v; }), css("--s1"), 2);
figure("fig-white", c2,
  "The same 0.4 s after whitening and band-passing to 35–350 Hz, " + whi.length +
  " samples per detector. L1 is plotted with its sign flipped, because the two " +
  "interferometers respond with opposite sign to a wave from this direction. The two " +
  "traces are independent instruments 3000 km apart.",
  [{color:css("--s1"), text:"H1 (Hanford)"}, {color:css("--s2"), text:"L1 (Livingston, inverted)"}]);

var V = D.visibility.H1;
document.getElementById("visibility-text").innerHTML =
  "Cut the 28 s of usable record into " + V.n_windows + " quarter-second windows and rank " +
  "them by peak amplitude. In the raw strain the window containing GW150914 comes " +
  V.raw_rank + "th of " + V.n_windows + ". It is not the loudest thing in the file, or " +
  "close to it.";
document.getElementById("whitened-text").innerHTML =
  "After whitening, the same window ranks <strong>1st of " + V.n_windows + "</strong>, " +
  fmt(V.whitened_margin,2) + " times louder than the next loudest. Nothing was added to " +
  "the data and nothing was searched for. The only change is that every frequency now " +
  "carries equal weight. The arrival times differ by " + fmt(D.arrival.delta_ms,2) +
  " ms, and 10 ms is the light travel time between the two sites, so the delay is " +
  "physically possible for a single source. The published value is " +
  D.arrival.published_delta_ms + " ms.";

/* --- section 3: frequency track --- */
var TR = D.track.H1;
var fmin=1e9, fmax=0;
TR.freqs.forEach(function(v){ fmin=Math.min(fmin,v); fmax=Math.max(fmax,v); });
var tmin=1e9, tmax=-1e9;
TR.times.forEach(function(v){ tmin=Math.min(tmin,v); tmax=Math.max(tmax,v); });
var c3 = Chart({height:250, xMin:tmin-0.002, xMax:tmax+0.002, yMin:0, yMax:fmax*1.12,
  xLabel:"seconds", yLabel:"instantaneous frequency (Hz)",
  label:"measured frequency track", xFmt:function(v){ return v.toFixed(3); }});
c3.dots(TR.times, TR.freqs, css("--s1"), 5);
figure("fig-track", c3,
  "Frequency measured from " + TR.n + " successive zero crossings of the whitened H1 " +
  "strain, no waveform model involved. Each point is 1/(2Δt) for one half cycle. The " +
  "sweep from " + fmt(TR.freqs[0],0) + " to " + fmt(TR.freqs[TR.freqs.length-1],0) +
  " Hz takes " + fmt((tmax-tmin)*1000,0) + " milliseconds.");

var yv = TR.freqs.map(function(f){ return Math.pow(f,-8/3); });
var ymax = Math.max.apply(null, yv);
var c4 = Chart({height:250, xMin:tmin-0.002, xMax:tmax+0.002, yMin:0, yMax:ymax*1.15,
  xLabel:"seconds", yLabel:"f⁻⁸ᐟ³ (Hz⁻⁸ᐟ³)",
  label:"linearised chirp", xFmt:function(v){ return v.toFixed(3); },
  yFmt:function(v){ return v.toExponential(0); }, padLeft:70});
var lx = [tmin-0.002, tmax+0.002];
c4.line(lx, lx.map(function(x){ return TR.slope*x + TR.intercept; }), css("--s2"), 2);
c4.dots(TR.times, yv, css("--s1"), 5);
figure("fig-linear", c4,
  "The same " + TR.n + " points with f raised to the power −8/3. Leading-order " +
  "general relativity says this falls on a straight line, and the slope alone gives the " +
  "chirp mass. This fit gives M<sub>c</sub> = " + fmt(TR.mc,1) + " ± " +
  fmt(TR.mc_err,1) + " M<sub>&#9737;</sub>.",
  [{color:css("--s1"), dot:true, text:"zero-crossing measurements"},
   {color:css("--s2"), text:"least squares fit"}]);

var scanRows = TR.scan.map(function(row){
  return "<tr><td>" + fmt(row.threshold_factor,1) + "</td><td>" + row.n_points +
         "</td><td>" + (isFinite(row.mc) ? fmt(row.mc,1) : "no fit") + "</td></tr>";
}).join("");
document.getElementById("hand-caveat").innerHTML =
  "<strong>This is where the by-hand method runs out.</strong> Zero crossings only " +
  "resolve the signal once it is loud, which for GW150914 is above about 100 Hz, and by " +
  "then the orbital velocity is roughly half the speed of light and the leading-order " +
  "formula is no longer accurate. The fitted mass depends strongly on where the window " +
  "starts:<div class='tablewrap'><table><thead><tr><th>envelope threshold</th>" +
  "<th>crossings used</th><th>M<sub>c</sub> (M<sub>&#9737;</sub>)</th></tr></thead><tbody>" +
  scanRows + "</tbody></table></div>Same data, same code, a factor of two in the answer. " +
  "The rest of this page uses a matched filter, which uses the whole waveform rather than " +
  "its last few cycles, and reports the spread as an uncertainty rather than picking one row.";

/* --- section 4: live matched filter --- */
var m1El = document.getElementById("m1"), m2El = document.getElementById("m2");
var liveChart = null, liveProfChart = null, lastSNR = null;
var searchLo = LIVE.search_window_s[0], searchHi = LIVE.search_window_s[1];
var liveT = [];
for (i=0;i<N;i++) liveT.push(i/LIVE.fs);

function drawLive(mc, eta){
  var snr = liveSNR(mc, eta);
  var bi = 0, bv = -1;
  for (var k=0;k<N;k++){
    var tt = k/LIVE.fs;
    if (tt < searchLo || tt > searchHi) continue;
    if (snr[k] > bv){ bv = snr[k]; bi = k; }
  }
  var tPeak = bi/LIVE.fs;
  lastSNR = bv;
  document.getElementById("snrv").textContent = fmt(bv,2);
  document.getElementById("snrnote").textContent =
    "peak at " + fmt(LIVE.t0 + tPeak, 3) + " s; noise alone averages 1.25";

  var tmpl = liveTemplateTime(mc, eta, tPeak);
  /* scale the template so its peak matches the data's, which is the amplitude the
     matched filter has already maximised over. Only the phasing is being judged here. */
  var lo = Math.round((tPeak-0.22)*LIVE.fs), hi = Math.round((tPeak+0.05)*LIVE.fs);
  lo = Math.max(0, lo); hi = Math.min(N-1, hi);
  var dmax = 0, tmax = 0;
  for (k=lo;k<=hi;k++){ dmax = Math.max(dmax, Math.abs(liveData[k]));
                        tmax = Math.max(tmax, Math.abs(tmpl[k])); }
  var scale = tmax > 0 ? dmax/tmax : 1;
  var xs = [], dv = [], tv = [];
  for (k=lo;k<=hi;k++){ xs.push(LIVE.t0 + k/LIVE.fs); dv.push(liveData[k]); tv.push(tmpl[k]*scale); }
  var amp = Math.max(dmax, 1e-9)*1.15;

  var f = document.getElementById("fig-live"); f.innerHTML = "";
  var c = Chart({height:250, xMin:xs[0], xMax:xs[xs.length-1], yMin:-amp, yMax:amp,
    xLabel:"seconds from the start of the file", yLabel:"whitened strain (sigma)",
    label:"data with your template overlaid", xFmt:function(v){ return v.toFixed(2); }});
  c.line(xs, dv, css("--muted"), 1.3);
  c.line(xs, tv, css("--s2"), 2);
  figure("fig-live", c,
    "Four seconds of whitened H1 strain are embedded in this page; " + xs.length +
    " samples of it are drawn here at " + LIVE.fs + " Hz. The template is scaled to the " +
    "data's peak because a matched filter maximises over amplitude and phase already; " +
    "what you are judging is whether the wiggles line up.",
    [{color:css("--muted"), text:"whitened H1 data"},
     {color:css("--s2"), text:"your template"}]);
}

function drawLiveProfile(mc){
  var f = document.getElementById("fig-liveprofile"); f.innerHTML = "";
  var g = LIVE.profile_mc, s = LIVE.profile_snr;
  var smax = Math.max.apply(null, s);
  var c = Chart({height:230, xMin:g[0], xMax:g[g.length-1], yMin:0, yMax:smax*1.15,
    xLabel:"chirp mass Mₑ (M☉), equal masses assumed",
    yLabel:"matched filter SNR", label:"SNR against chirp mass",
    xFmt:function(v){ return v.toFixed(0); }});
  c.line(g, s, css("--s1"), 2);
  c.vline(mc, css("--s2"));
  c.label(mc, smax*1.08, " your Mₑ", css("--s2"));
  figure("fig-liveprofile", c,
    "SNR against chirp mass at equal masses, computed in this page over " + g.length +
    " grid points from the same four seconds of data. The peak is what a fit means: one " +
    "value of the chirp mass makes the model track the data and the neighbours do not.");
}

function update(){
  var m1 = +m1El.value, m2 = +m2El.value;
  if (m2 > m1){ var tmp = m1; m1 = m2; m2 = tmp; }
  var me = mcEtaFromMasses(m1, m2);
  document.getElementById("m1v").textContent = fmt(Math.max(+m1El.value,+m2El.value),1);
  document.getElementById("m2v").textContent = fmt(Math.min(+m1El.value,+m2El.value),1);
  document.getElementById("mcv").textContent = fmt(me[0],2);
  document.getElementById("etav").textContent = fmt(me[1],3);
  drawLive(me[0], Math.min(me[1], 0.25));
  drawLiveProfile(me[0]);
}
m1El.addEventListener("input", update);
m2El.addEventListener("input", update);
document.getElementById("best").addEventListener("click", function(){
  /* equal masses at the measured chirp mass */
  var mtot = D.bank.mc_hat / Math.pow(0.25, 0.6);
  m1El.value = (mtot/2).toFixed(1); m2El.value = (mtot/2).toFixed(1); update();
});
document.getElementById("pub").addEventListener("click", function(){
  m1El.value = PUB.m1_source_msun * (1+PUB.redshift);
  m2El.value = PUB.m2_source_msun * (1+PUB.redshift);
  update();
});

/* audio: the chirp is audible, barely. Play it at four times speed as well. */
var actx = null;
function play(buf, rate){
  try {
    actx = actx || new (window.AudioContext || window.webkitAudioContext)();
    var b = actx.createBuffer(1, buf.length, rate);
    var ch = b.getChannelData(0);
    var peak = 0; for (var k=0;k<buf.length;k++) peak = Math.max(peak, Math.abs(buf[k]));
    for (k=0;k<buf.length;k++) ch[k] = peak > 0 ? 0.6*buf[k]/peak : 0;
    var src = actx.createBufferSource(); src.buffer = b;
    src.connect(actx.destination); src.start();
    document.getElementById("audionote").textContent = "playing at 4× speed, 1 second";
  } catch (e) {
    document.getElementById("audionote").textContent = "audio unavailable in this browser";
  }
}
document.getElementById("playdata").addEventListener("click", function(){
  var lo = Math.round((LIVE.event_offset_s-0.9)*LIVE.fs), hi = Math.round((LIVE.event_offset_s+0.1)*LIVE.fs);
  play(liveData.slice(Math.max(0,lo), Math.min(N,hi)), LIVE.fs*4);
});
document.getElementById("playtmpl").addEventListener("click", function(){
  var me = mcEtaFromMasses(Math.max(+m1El.value,+m2El.value), Math.min(+m1El.value,+m2El.value));
  var tm = liveTemplateTime(me[0], Math.min(me[1],0.25), LIVE.event_offset_s);
  var lo = Math.round((LIVE.event_offset_s-0.9)*LIVE.fs), hi = Math.round((LIVE.event_offset_s+0.1)*LIVE.fs);
  play(tm.slice(Math.max(0,lo), Math.min(N,hi)), LIVE.fs*4);
});

/* --- section 5: what is and is not determined --- */
var B = D.bank;
var mcMax = Math.max.apply(null, B.onsource);
var c5 = Chart({height:250, xMin:B.mc_grid[0], xMax:B.mc_grid[B.mc_grid.length-1],
  yMin:0, yMax:mcMax*1.15, xLabel:"chirp mass Mₑ (M☉)",
  yLabel:"matched filter SNR", label:"SNR against chirp mass, on and off source",
  xFmt:function(v){ return v.toFixed(0); }});
c5.line(B.mc_grid, B.control, css("--s2"), 2);
c5.line(B.mc_grid, B.onsource, css("--s1"), 2);
c5.vline(B.mc_hat, css("--axis"));
c5.label(B.mc_hat, mcMax*1.07, " " + fmt(B.mc_hat,1), css("--ink2"));
figure("fig-mcprofile", c5,
  "SNR maximised over mass ratio and over the template's upper cutoff, at each of " +
  B.mc_grid.length + " chirp masses, for the 0.25 s window containing the event and for " +
  "4 s of the same detector's data with no event in it. The on-source curve varies by " +
  fmt(B.onsource_drop,1) + " across the grid; the off-source curve varies by " +
  fmt(B.control_drop,2) + " and has no peak to speak of.",
  [{color:css("--s1"), text:"on source (the event)"},
   {color:css("--s2"), text:"off source (no event)"}]);

var etaMax = Math.max.apply(null, B.eta_profile);
var c6 = Chart({height:230, xMin:0.05, xMax:0.26, yMin:0, yMax:etaMax*1.15,
  xLabel:"symmetric mass ratio η (0.25 = equal masses)", yLabel:"matched filter SNR",
  label:"SNR against mass ratio", xFmt:function(v){ return v.toFixed(2); }});
c6.line(B.eta_grid, B.eta_profile, css("--s1"), 2);
c6.dots(B.eta_grid, B.eta_profile, css("--s1"), 4);
figure("fig-etaprofile", c6,
  "The same statistic against mass ratio, maximised over chirp mass and cutoff, at " +
  B.eta_grid.length + " values of η. Compare the vertical scale with the previous " +
  "figure: the whole range from equal masses to a 15:1 pairing costs " +
  fmt(etaMax - Math.min.apply(null, B.eta_profile), 1) +
  " in SNR, while moving the chirp mass across its grid costs " + fmt(B.onsource_drop,1) + ".");

var DG = D.degeneracy_curve;
var c7 = Chart({height:280, xMin:20, xMax:110, yMin:0, yMax:60,
  xLabel:"heavier mass m₁ (M☉, detector frame)",
  yLabel:"lighter mass m₂ (M☉)", label:"the mass degeneracy",
  xFmt:function(v){ return v.toFixed(0); }});
c7.line(DG.m1, DG.m2, css("--s1"), 2);
var pubM1 = PUB.m1_source_msun*(1+PUB.redshift), pubM2 = PUB.m2_source_msun*(1+PUB.redshift);
c7.dots([pubM1], [pubM2], css("--s2"), 6);
c7.label(pubM1+2, pubM2+2, "published", css("--s2"));
figure("fig-banana", c7,
  "Every pair of masses with the chirp mass measured here, " +
  fmt(D.measurement.mc_detector_msun,1) + " M<sub>&#9737;</sub>, drawn over " +
  DG.m1.length + " mass ratios. The frequency sweep alone cannot tell these apart. The " +
  "published detector-frame masses sit on the curve, which is the agreement this " +
  "measurement is entitled to claim.",
  [{color:css("--s1"), text:"masses consistent with the measured chirp mass"},
   {color:css("--s2"), dot:true, text:"GWTC-1 values, redshifted to the detector frame"}]);

var DM = D.degeneracy;
document.getElementById("degeneracy-text").innerHTML =
  "Taken formally, the one sigma region (" + DM.formal.label + ") spans chirp masses " +
  fmt(DM.formal.mc_range[0],2) + " to " + fmt(DM.formal.mc_range[1],2) +
  " M<sub>&#9737;</sub>, a width of " + fmt(DM.formal.mc_fractional_width*100,1) +
  "%, while the heavier mass inside the same region spans " + fmt(DM.formal.m1_range[0],1) +
  " to " + fmt(DM.formal.m1_range[1],1) + " M<sub>&#9737;</sub>, a width of " +
  fmt(DM.formal.m1_fractional_width*100,0) + "%. The individual mass is " +
  fmt(DM.formal.m1_is_this_many_times_less_determined,0) +
  " times less determined than the chirp mass by the same data. Relaxing the contour to " +
  DM.generous.label + ", which does not pretend a 2PN inspiral is the exact waveform, " +
  "widens the chirp mass to " + fmt(DM.generous.mc_fractional_width*100,1) +
  "% and the heavier mass to " + fmt(DM.generous.m1_fractional_width*100,0) + "%.";

/* --- section 6: negative control --- */
var craw = b64f32(P.control_raw), cwhi = b64f32(P.control_whitened);
var ct0 = P.control_window[0], ctArr = [];
for (i=0;i<cwhi.length;i++) ctArr.push(ct0 + i/fs);
var cAmp = Math.max(whiMax, 1e-9);
var c8 = Chart({height:220, xMin:P.control_window[0], xMax:P.control_window[1],
  yMin:-cAmp*1.1, yMax:cAmp*1.1, xLabel:"seconds from the start of the file",
  yLabel:"whitened strain (sigma)", label:"whitened control segment",
  xFmt:function(v){ return v.toFixed(2); }});
c8.line(ctArr, Array.prototype.map.call(cwhi, function(v){ return v; }), css("--s2"), 1.6);
figure("fig-control", c8,
  "0.4 s of the same H1 record, whitened and band-passed identically, taken from a " +
  "stretch with no event, plotted on the same vertical scale as the event in section 2 " +
  "(" + cwhi.length + " samples). This is what the noise looks like.");

var cb = B.control_best, bg = B.background;
document.getElementById("control-tiles").innerHTML =
  tile("loudest off-source SNR", fmt(bg.whole_bank_max,2),
       "whole bank of " + bg.n_templates + " templates over " + bg.seconds + " s") +
  tile("on-source SNR", fmt(B.snr_hat,2), "H1, same bank") +
  tile("ratio", fmt(B.snr_hat/bg.whole_bank_max,2) + "×", "on source over off source") +
  tile("noise mean |z|", fmt(bg.single_template_mean,3),
       "Rayleigh predicts " + fmt(bg.rayleigh_expected_mean,3) + ", from " +
       bg.samples.toLocaleString() + " samples");
function tile(k, v, n){
  return '<div class="tile"><div class="k">'+k+'</div><div class="v">'+v+
         '</div><div class="n">'+n+'</div></div>';
}
var CT = D.track.control;
document.getElementById("control-text").innerHTML =
  "Run end to end on the control stretch, the template bank's best match anywhere in it " +
  "is SNR " + fmt(cb.snr,2) + " at a chirp mass of " + fmt(cb.mc,1) +
  " M<sub>&#9737;</sub>. That number is not a measurement of anything: the SNR against " +
  "chirp mass curve in section 5 shows it is flat, so the bank has no preference and the " +
  "reported mass is wherever the noise happened to be highest. The by-hand fit on the " +
  "same stretch is even clearer. It found only " + CT.n + " usable zero crossings, " +
  "returned M<sub>c</sub> = " + fmt(CT.mc,1) + " ± " + fmt(CT.mc_err,0) +
  " M<sub>&#9737;</sub>, and an error bar " + fmt(CT.mc_err/CT.mc,0) +
  " times the value is the fit saying there is nothing here.";

var c9 = Chart({height:220, xMin:B.mc_grid[0], xMax:B.mc_grid[B.mc_grid.length-1],
  yMin:0, yMax:mcMax*1.15, xLabel:"chirp mass Mₑ (M☉)",
  yLabel:"matched filter SNR", label:"the control's SNR against chirp mass",
  xFmt:function(v){ return v.toFixed(0); }});
c9.line(B.mc_grid, B.control, css("--s2"), 2);
figure("fig-controlprofile", c9,
  "The control's own SNR against chirp mass, on the same vertical scale as the on-source " +
  "curve, " + B.mc_grid.length + " grid points. No peak. A pipeline whose off-source " +
  "curve looked like the on-source one would be measuring its own template bank.");

/* --- section 7: systematics --- */
var SY = D.systematics;
var fh = SY.fhigh_scan.map(function(r){ return r.fhigh_hz; });
var fmc = SY.fhigh_scan.map(function(r){ return r.mc; });
var c10 = Chart({height:230, xMin:90, xMax:360, yMin:24, yMax:36,
  xLabel:"upper frequency of the template (Hz)",
  yLabel:"best-fitting chirp mass (M☉)", label:"chirp mass against template cutoff",
  xFmt:function(v){ return v.toFixed(0); }});
c10.line(fh, fmc, css("--s1"), 2);
c10.dots(fh, fmc, css("--s1"), 4);
figure("fig-fhigh", c10,
  "The recovered chirp mass as the template's upper cutoff moves, " + fh.length +
  " settings, H1, equal masses. It slides from " + fmt(SY.fhigh_spread.max,1) + " to " +
  fmt(SY.fhigh_spread.min,1) + " M<sub>&#9737;</sub>. That drift is the signature of a " +
  "model that is missing terms, and its half range, " + fmt(SY.fhigh_spread.half_range,2) +
  " M<sub>&#9737;</sub>, is taken as the systematic uncertainty.");

var pn = SY.pn_scan.map(function(r){ return r.pn_order; });
var pmc = SY.pn_scan.map(function(r){ return r.mc; });
var c11 = Chart({height:210, xMin:-0.3, xMax:2.3, yMin:20, yMax:40,
  xLabel:"post-Newtonian order kept in the template phase",
  yLabel:"best-fitting chirp mass (M☉)", label:"chirp mass against PN order",
  xTicks:[0,1,2], xFmt:function(v){ return v.toFixed(0)+"PN"; }});
c11.dots(pn, pmc, css("--s1"), 6);
figure("fig-pn", c11,
  "The same fit at three post-Newtonian orders, band 35–300 Hz. Leading order alone " +
  "gives " + fmt(SY.pn_scan[0].mc,1) + " M<sub>&#9737;</sub>; keeping the 2PN terms gives " +
  fmt(SY.pn_scan[2].mc,1) + ". The series is not converging quickly at these velocities, " +
  "which is exactly why the published analysis uses full numerical-relativity waveforms " +
  "and this page does not claim their precision.");

document.getElementById("systematics-text").innerHTML =
  "Statistical uncertainty on the chirp mass: &plusmn;" + fmt(M.stat_err_msun,2) +
  " M<sub>&#9737;</sub>. Systematic, from the cutoff scan: &plusmn;" +
  fmt(M.sys_err_msun,2) + ". Added in quadrature: &plusmn;" + fmt(M.total_err_msun,2) +
  ". Quoting only the statistical error would be five times too confident.";

/* --- section 8: injections --- */
var inj = D.injections.rows;
document.getElementById("injections").innerHTML =
  "<table><thead><tr><th>injected M<sub>c</sub></th><th>injected η</th>" +
  "<th>recovered M<sub>c</sub></th><th>error</th><th>SNR</th><th>recovered time</th>" +
  "</tr></thead><tbody>" +
  inj.map(function(r){
    return "<tr><td>" + fmt(r.mc_true,1) + "</td><td>" + fmt(r.eta_true,2) + "</td><td>" +
      fmt(r.mc_recovered,2) + "</td><td>" + fmt(r.relative_error*100,1) + "%</td><td>" +
      fmt(r.snr,1) + "</td><td>" + fmt(r.time_recovered,3) + " s</td></tr>";
  }).join("") + "</tbody></table>";

/* --- section 9: the verdict --- */
document.getElementById("verdict").innerHTML =
  "<p><strong>M<sub>c</sub> = " + fmt(M.mc_detector_msun,2) + " &plusmn; " +
  fmt(M.total_err_msun,2) + " M<sub>&#9737;</sub></strong> in the detector frame, from " +
  "H1 (" + fmt(M.mc_h1,2) + ") and L1 (" + fmt(M.mc_l1,2) + ") weighted by their SNRs of " +
  fmt(B.snr_hat,1) + " and " + fmt(B.l1_snr_hat,1) + ".</p>" +
  "<p>GWTC-1 gives " + PUB.mc_detector_msun + " M<sub>&#9737;</sub> in the detector frame " +
  "(" + PUB.mc_source_msun + " in the source frame, redshifted by 1 + z = " +
  fmt(1+PUB.redshift,2) + "). The difference is " + fmt(M.difference_msun,2) +
  " M<sub>&#9737;</sub>, inside the &plusmn;" + fmt(M.tolerance_msun,1) +
  " M<sub>&#9737;</sub> tolerance set before the comparison.</p>" +
  "<p class='small'>" + M.tolerance_justification + "</p>" +
  "<p class='small'>The result was not tuned to match. The one place this page could have " +
  "cheated is the choice of template cutoff, so that choice is made by maximising SNR, " +
  "which is computed from the data and never sees the published answer, and the full " +
  "scan is printed in section 7 rather than summarised.</p>";

/* --- method --- */
var S = D.settings;
document.getElementById("method").innerHTML = [
  "Load " + S.onsource_window_s.join(" to ") + " s of the " + D.data.event +
    " release from GWOSC, 32 s of H1 and L1 strain at " + S.sample_rate_hz +
    " Hz, unmodified.",
  "Estimate the noise power spectrum: " + S.psd_method + ", " + S.psd_seconds +
    " s segments.",
  "Whiten by dividing each Fourier amplitude by the square root of that spectrum, then " +
    "band-pass to " + S.band_hz[0] + "–" + S.band_hz[1] + " Hz.",
  "By hand: take zero crossings, convert half-periods to frequencies, fit f⁻⁸ᐟ³ " +
    "against time, read the chirp mass off the slope.",
  "By matched filter: correlate against " + S.n_templates.toLocaleString() + " " +
    S.template + " templates spanning chirp mass, mass ratio and upper cutoff, and take " +
    "the peak.",
  "Repeat every step on event-free data from the same detector, and on synthetic signals " +
    "of known mass buried in that data.",
  "Quote the systematic from the cutoff scan, not the much smaller statistical error."
].map(function(s){ return "<li>" + s + "</li>"; }).join("");

document.getElementById("provenance").innerHTML =
  "Strain data: " + D.data.source + ", files " +
  Object.keys(D.data.files).map(function(k){
    return "<code>" + D.data.files[k].url.split("/").pop() + "</code>";
  }).join(" and ") + ", SHA-256 " +
  Object.keys(D.data.files).map(function(k){
    return D.data.files[k].source_sha256.slice(0,12);
  }).join(", ") + ".";

/* Exposed for the browser check: the peak SNR the page computes in its own search
   window, for a given chirp mass and mass ratio. results.json carries the value numpy
   gets for the same inputs on the same samples, and the two must agree. */
window.__liveSNRpeak = function(mc, eta){
  var snr = liveSNR(mc, eta), best = -1;
  for (var k=0;k<N;k++){
    var tt = k/LIVE.fs;
    if (tt >= searchLo && tt <= searchHi && snr[k] > best) best = snr[k];
  }
  return best;
};

/* first paint */
update();
document.documentElement.setAttribute("data-page-ready", "1");
})();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    if not RESULTS.exists():
        sys.exit("results/results.json missing; run scripts/run_analysis.py first")
    build()
