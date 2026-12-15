// Load docs/index.html in a real Chromium and assert on what the browser actually did.
//
// The page's script is the second implementation of the matched filter. It must agree
// with the numpy reference in results.json, which is the whole point of the check: a page
// whose script failed to parse renders as static HTML with empty panels, and every unit
// test in the repository would still pass, because none of them load the page.
//
// Traps this avoids, all of them recorded in AGENTS.md:
//  - the shared Playwright browser can be navigated away by a concurrent agent, so this
//    launches its own Chromium and re-asserts document.title inside every evaluation
//  - a stale server on a fixed port silently serves a different project, so this binds to
//    port 0 and asserts on served CONTENT rather than a status code
//  - body{overflow-x:hidden} makes an overflow probe vacuous, so the overflow test walks
//    elements and compares rects, ignoring anything inside an overflow-x:auto ancestor

import { createServer } from 'node:http';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import { createRequire } from 'node:module';
import { homedir } from 'node:os';

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, '..');
const pageFile = join(root, 'docs', 'index.html');
const TITLE = 'Fit a gravitational-wave chirp by hand';

const results = JSON.parse(readFileSync(join(root, 'results', 'results.json'), 'utf8'));
const html = readFileSync(pageFile, 'utf8');

// These fields happen to carry the same SNR in the committed report. Render a
// temporary copy with different values so wiring either display to the wrong
// field fails the browser check without changing any published science data.
const offSourceSNR = 3.25;
const controlSNR = 8.75;
const distinctSNRHtml = execFileSync('python3', ['-c', `
import contextlib, io, json, pathlib, runpy, sys, tempfile

builder = runpy.run_path("scripts/build_docs.py")["build"]
report = json.loads(pathlib.Path("results/results.json").read_text())
report["detectors"]["H1"]["background"]["whole_bank_max"] = float(sys.argv[1])
report["negative_control"]["matched_filter"]["best"]["snr"] = float(sys.argv[2])
with tempfile.TemporaryDirectory() as tmp:
    root = pathlib.Path(tmp)
    results = root / "results.json"
    html = root / "index.html"
    results.write_text(json.dumps(report))
    builder.__globals__.update(ROOT=root, RESULTS=results, OUT=html)
    with contextlib.redirect_stdout(io.StringIO()):
        builder()
    sys.stdout.buffer.write(html.read_bytes())
`, String(offSourceSNR), String(controlSNR)], { cwd: root });

const require = createRequire(join(root, 'package.json'));
const candidates = [
  process.env.PLAYWRIGHT_CORE,
  join(root, 'node_modules', 'playwright-core'),
  'playwright-core',
  join(root, '..', 'a11y-sweep', 'node_modules', 'playwright-core'),
].filter(Boolean);

// A candidate counts only if it actually LAUNCHES.
//
// Two ways this went wrong before, both the same mistake: accepting a candidate on weaker
// evidence than "it works".
//
//   1. playwright-core is CommonJS, so depending on the copy its exports arrive either as named
//      bindings or under `.default`. Destructuring only the named form yields undefined, and the
//      loop then treated that as success and stopped looking.
//   2. A copy can import perfectly and still be unusable, because its pinned browser build is not
//      the one in the local cache. That is the common case on a machine where several projects
//      installed playwright at different times.
//
// So each candidate is imported AND launched, and only a browser that starts ends the search.
let chromium = null, browser = null, resolvedFrom = null;
const attempts = [];
for (const c of candidates) {
  let mod;
  try {
    mod = await import(c.startsWith('/') ? `file://${require.resolve(c)}` : c);
  } catch (e) {
    attempts.push(`${c}: not importable`);
    continue;
  }
  const found = mod.chromium ?? mod.default?.chromium ?? null;
  if (!found) { attempts.push(`${c}: imported but exports no chromium`); continue; }
  try {
    browser = await found.launch();
  } catch (e) {
    attempts.push(`${c}: ${String(e).split('\n')[0].slice(0, 100)}`);
    continue;
  }
  chromium = found;
  resolvedFrom = c;
  break;
}
if (!browser) {
  console.error('no usable playwright-core with a matching browser build. Tried:');
  for (const a of attempts) console.error(`    ${a.replace(homedir(), '~')}`);
  console.error('Install one with:');
  console.error('    npm install --no-save playwright-core && npx playwright install chromium');
  console.error('or point PLAYWRIGHT_CORE at a copy whose browser is already downloaded.');
  console.error('Without it the page script is never executed, and the rest of the suite');
  console.error('only covers the Python pipeline, not whether the page runs at all.');
  process.exit(2);
}

let pass = 0, fail = 0;
const ok = (m) => { console.log(`  ok    ${m}`); pass++; };
const bad = (m) => { console.log(`  FAIL  ${m}`); fail++; };

const server = createServer((req, res) => {
  res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
  res.end(req.url === '/distinct-snr' ? distinctSNRHtml : html);
});
await new Promise((r) => server.listen(0, '127.0.0.1', r));
const port = server.address().port;
const url = `http://127.0.0.1:${port}/`;
console.log(`  playwright-core from ${resolvedFrom === process.env.PLAYWRIGHT_CORE ? '$PLAYWRIGHT_CORE' : resolvedFrom.replace(homedir(), '~')}`);

const errors = [];
try {
  const page = await browser.newPage({ viewport: { width: 390, height: 900 } });
  page.on('pageerror', (e) => errors.push(String(e)));
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
  await page.goto(url, { waitUntil: 'load' });
  await page.waitForFunction(() => document.documentElement.dataset.pageReady === '1',
                             null, { timeout: 20000 }).catch(() => {});

  const identity = await page.evaluate(() => ({
    title: document.title,
    ready: document.documentElement.dataset.pageReady === '1',
  }));
  if (identity.title !== TITLE) {
    bad(`served page is "${identity.title}", not this project's page`);
    throw new Error('wrong page');
  }
  ok(`the served page is this project's ("${identity.title}")`);

  if (errors.length === 0) ok('no uncaught errors while the script ran');
  else bad(`page errors: ${errors.slice(0, 3).join(' | ')}`);

  if (identity.ready) ok('the inline script parsed and ran to completion');
  else bad('the script never set data-page-ready, so it did not finish');

  // The script must have produced numbers, not left the placeholders empty.
  const filled = await page.evaluate(() => {
    if (document.title !== 'Fit a gravitational-wave chirp by hand') return null;
    const g = (id) => (document.getElementById(id) || {}).textContent || '';
    return {
      hero: document.getElementById('hero').textContent.trim().length,
      mc: g('mcv'), eta: g('etav'), snr: g('snrv'),
      svgs: document.querySelectorAll('svg').length,
      paths: document.querySelectorAll('svg path').length,
      rows: document.querySelectorAll('#injections tbody tr').length,
      method: document.querySelectorAll('#method li').length,
    };
  });
  if (!filled) { bad('page identity changed mid-check'); throw new Error('navigated away'); }
  if (filled.hero > 60) ok(`the hero block was rendered by script (${filled.hero} chars)`);
  else bad('the hero block is empty, so the script did not run');
  if (filled.svgs >= 12 && filled.paths >= 12)
    ok(`${filled.svgs} charts drawn, ${filled.paths} plotted paths`);
  else bad(`only ${filled.svgs} charts and ${filled.paths} paths were drawn`);
  if (filled.rows === results.injections.rows.length)
    ok(`${filled.rows} injection rows rendered`);
  else bad(`expected ${results.injections.rows.length} injection rows, found ${filled.rows}`);
  if (filled.method >= 6) ok(`${filled.method} method steps rendered`);
  else bad(`only ${filled.method} method steps`);

  // ---- the real check: the page's own matched filter must agree with numpy ----
  const refs = results.page.live.reference_snr;
  const got = await page.evaluate((cases) => {
    if (document.title !== 'Fit a gravitational-wave chirp by hand') return null;
    return cases.map((c) => window.__liveSNRpeak(c.mc, c.eta));
  }, refs.map((r) => ({ mc: r.mc, eta: r.eta })));
  if (!got) { bad('page identity changed mid-check'); throw new Error('navigated away'); }
  let worst = 0;
  refs.forEach((r, i) => { worst = Math.max(worst, Math.abs(got[i] - r.snr) / r.snr); });
  if (worst < 1e-4) {
    ok(`the browser's matched filter matches numpy at ${refs.length} points, ` +
       `worst relative difference ${worst.toExponential(1)}`);
    refs.forEach((r, i) => {
      console.log(`        Mc=${r.mc} eta=${r.eta}: page ${got[i].toFixed(4)}, ` +
                  `numpy ${r.snr.toFixed(4)}`);
    });
  } else {
    bad(`the browser's matched filter disagrees with numpy, worst ${(worst * 100).toFixed(2)}%`);
    refs.forEach((r, i) => console.log(`        Mc=${r.mc} eta=${r.eta}: page ${got[i]}, numpy ${r.snr}`));
  }

  // dragging must change the answer, otherwise the sliders are decorative
  const drag = await page.evaluate(() => {
    if (document.title !== 'Fit a gravitational-wave chirp by hand') return null;
    const set = (id, v) => {
      const el = document.getElementById(id);
      el.value = String(v);
      el.dispatchEvent(new Event('input', { bubbles: true }));
    };
    set('m1', 36); set('m2', 29);
    const near = document.getElementById('snrv').textContent;
    set('m1', 12); set('m2', 10);
    const far = document.getElementById('snrv').textContent;
    set('m1', 12); set('m2', 38);
    const crossed = ['m1v', 'm2v'].map((id) => document.getElementById(id).textContent);
    const crossedFit = ['mcv', 'etav', 'snrv'].map((id) => document.getElementById(id).textContent);
    set('m1', 38); set('m2', 12);
    const reversedFit = ['mcv', 'etav', 'snrv'].map((id) => document.getElementById(id).textContent);
    return { near: parseFloat(near), far: parseFloat(far), crossed, crossedFit, reversedFit };
  });
  if (!drag) { bad('page identity changed mid-check'); throw new Error('navigated away'); }
  if (drag.near > drag.far + 2)
    ok(`dragging changes the SNR the way it must: ${drag.near.toFixed(2)} near the ` +
       `published masses, ${drag.far.toFixed(2)} at 12 + 10 solar masses`);
  else
    bad(`dragging did not change the SNR meaningfully (${drag.near} vs ${drag.far})`);

  if (drag.crossed.join(',') === '12.0,38.0')
    ok('crossing the sliders keeps each displayed value with its own control');
  else
    bad(`crossed sliders displayed ${drag.crossed.join(', ')} rather than 12.0, 38.0`);
  if (drag.crossedFit.every((value, i) => value === drag.reversedFit[i]))
    ok('reversing the two input masses leaves the physical fit unchanged');
  else
    bad('reversing the two input masses changed the physical fit');

  // ---- no horizontal overflow at 390px ----
  const overflow = await page.evaluate(() => {
    if (document.title !== 'Fit a gravitational-wave chirp by hand') return null;
    const style = getComputedStyle(document.body);
    const hidden = style.overflowX === 'hidden' || style.overflowX === 'clip';
    const limit = document.documentElement.clientWidth;
    const offenders = [];
    const scrollable = (node) => {
      for (let p = node.parentElement; p; p = p.parentElement) {
        const ox = getComputedStyle(p).overflowX;
        if (ox === 'auto' || ox === 'scroll') return true;
      }
      return false;
    };
    document.querySelectorAll('*').forEach((n) => {
      const r = n.getBoundingClientRect();
      if (r.width === 0 && r.height === 0) return;
      if (r.right > limit + 0.5 && !scrollable(n)) {
        offenders.push(`${n.tagName.toLowerCase()}${n.id ? '#' + n.id : ''} right=${r.right.toFixed(1)}`);
      }
    });
    return { hidden, limit, docScroll: document.documentElement.scrollWidth, offenders };
  });
  if (!overflow) { bad('page identity changed mid-check'); throw new Error('navigated away'); }
  if (overflow.hidden) bad('body has overflow-x hidden, which would mask real overflow');
  else ok('no overflow-x hedge on body, so the probe below means something');
  if (overflow.offenders.length === 0 && overflow.docScroll <= overflow.limit + 0.5)
    ok(`nothing overflows at ${overflow.limit}px (scrollWidth ${overflow.docScroll})`);
  else
    bad(`overflow at 390px: scrollWidth ${overflow.docScroll} vs ${overflow.limit}; ` +
        `${overflow.offenders.slice(0, 4).join(', ')}`);

  // ---- dark mode, both mechanisms ----
  const themes = await page.evaluate(() => {
    if (document.title !== 'Fit a gravitational-wave chirp by hand') return null;
    const read = () => getComputedStyle(document.documentElement)
      .getPropertyValue('--surface').trim();
    const before = read();
    document.documentElement.setAttribute('data-theme', 'dark');
    const dark = read();
    document.documentElement.setAttribute('data-theme', 'light');
    const light = read();
    document.documentElement.removeAttribute('data-theme');
    return { before, dark, light };
  });
  if (!themes) { bad('page identity changed mid-check'); throw new Error('navigated away'); }
  if (themes.dark !== themes.light && themes.dark !== '')
    ok(`data-theme switches the palette (dark ${themes.dark}, light ${themes.light})`);
  else bad(`data-theme did not switch the palette (${JSON.stringify(themes)})`);

  const media = await browser.newContext({ colorScheme: 'dark',
                                           viewport: { width: 390, height: 900 } });
  const dpage = await media.newPage();
  await dpage.goto(url, { waitUntil: 'load' });
  const osDark = await dpage.evaluate(() => ({
    title: document.title,
    surface: getComputedStyle(document.documentElement).getPropertyValue('--surface').trim(),
  }));
  await media.close();
  if (osDark.title !== TITLE) bad('the dark-mode context served a different page');
  else if (osDark.surface === themes.dark)
    ok(`prefers-color-scheme: dark gives the same dark surface (${osDark.surface})`);
  else bad(`prefers-color-scheme: dark gave ${osDark.surface}, expected ${themes.dark}`);

  // ---- distinct sources must remain distinct all the way to the DOM ----
  const evidencePage = await browser.newPage();
  await evidencePage.goto(new URL('distinct-snr', url).href, { waitUntil: 'load' });
  const evidence = await evidencePage.evaluate(() => {
    if (document.title !== 'Fit a gravitational-wave chirp by hand') return null;
    const tile = (name) => [...document.querySelectorAll('#control-tiles .tile')]
      .find((node) => node.querySelector('.k')?.textContent === name)
      ?.querySelector('.v')?.textContent;
    return {
      offSource: tile('loudest off-source SNR'),
      ratio: tile('ratio'),
      control: document.querySelector('#control-text')?.textContent.match(/is SNR (\d+\.\d+) at a chirp mass/)?.[1],
    };
  });
  await evidencePage.close();
  const expectedRatio = (results.detectors.H1.matched_filter.snr_hat / offSourceSNR).toFixed(2) + '×';
  for (const [key, expected] of [
    ['offSource', offSourceSNR.toFixed(2)], ['ratio', expectedRatio], ['control', controlSNR.toFixed(2)],
  ]) {
    if (evidence?.[key] === expected) ok(`distinct-SNR fixture: ${key} renders ${expected}`);
    else bad(`distinct-SNR fixture: ${key} renders ${evidence?.[key]}, expected ${expected}`);
  }

  // ---- self contained: no request left the page ----
  const external = [];
  const p2 = await browser.newPage({ viewport: { width: 390, height: 900 } });
  p2.on('request', (r) => { if (!r.url().startsWith(url)) external.push(r.url()); });
  await p2.goto(url, { waitUntil: 'networkidle' });
  if (external.length === 0) ok('the page made no external requests');
  else bad(`the page requested ${external.length} external resources: ${external.slice(0, 3)}`);
} finally {
  await browser.close();
  server.close();
}

console.log(`  ${pass} browser checks passed, ${fail} failed`);
process.exit(fail === 0 ? 0 : 1);
