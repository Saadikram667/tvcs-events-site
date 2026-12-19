# Effects performance and parity (stage 1b, effects extraction)

Measured 2026-12-08. Single machine, single run set; treat as indicative, not a benchmark.

## Setup

- Device: Windows 11 Pro desktop, 12 logical cores, NVIDIA Quadro P1000 (ANGLE / Direct3D11, real GPU, not SwiftShader).
- Browser: Playwright-driven Chrome 158 (headless), default settings, no CPU or network throttling.
- Network: localhost only (Django dev server on :8000, static prototype server on :8001). **Transfer sizes below are therefore uncompressed**; gzip figures come from the Vite build report. No real-network load time was measured.
- Page: `#home`, dark theme, mouse moved along a Lissajous path every ~16 ms for 5-6 s after a 5 s warm-up (chip loaded).
- "Before" = prototype on :8001 (script inline, three.js r128 from cdnjs, fonts from Google Fonts). "After" = :8000.

## Bundle sizes (Vite build)

| Asset | Before (stage 1) | After |
|---|---|---|
| Main JS (raw / gzip) | 87.98 kB / 31.40 kB | 81.43 kB / 29.10 kB |
| Main CSS (raw / gzip) | 40.5 kB / 9.65 kB | 52.2 kB / 11.08 kB (adds the `@font-face` rules) |
| three.js + chip scene, lazy chunk `chip3d-scene` (raw / gzip) | not bundled; `three.min.js` r128 from cdnjs, 120.9 kB transferred | 514.5 kB / 130.4 kB (tree-shaken three r128 plus scene code) |
| Fonts | Google Fonts CSS + files, third party | Self-hosted woff2 under `/static/assets/` |

Fonts fetched on `#home` (latin subset only, from the browser's resource timing): Geist 400, 500, 600 (about 13 kB each), Geist Mono 400, 500 (about 10 kB each), Playfair Display italic 500 (23 kB). Other subsets (latin-ext, cyrillic, vietnamese, symbols) are separate files fetched only when a page needs those characters (`unicode-range`). Fonts are not inlined into the CSS (`assetsInlineLimit` set for fonts in `vite.config.ts`); inlining had added about 60 kB of base64 to the CSS.

## Is the main chunk usable before three.js loads?

Yes. On the measured run: `main-*.js` requested at 72 ms, DOMContentLoaded 571 ms, load event 648 ms, and the `chip3d-scene` chunk (three.js) was requested at 2361 ms, after load plus an idle callback. Until then the flat chip SVG and the HTML typed code card show, the circuit board background runs, and all page scripts work. Prototype for comparison: three.js requested at 1541 ms. The chunk is not requested at all when `navigator.connection.saveData` is on or when a WebGL probe fails (verified: with `getContext('webgl*')` forced to `null`, no `chip3d` request, no console error, flat chip and typing card visible).

First contentful paint: 220 ms (after) vs 1204 ms (before). The difference is dominated by the prototype waiting on the Google Fonts stylesheet; not a like-for-like server comparison.

## Frame times (rAF deltas, 6 s, mouse moving)

| Page | Viewport | Frames | Mean | Median | p95 | p99 | Max | >20 ms |
|---|---|---|---|---|---|---|---|---|
| Prototype :8001 | 1440x900 | 360 | 16.66 ms | 16.7 | 16.8 | 16.8 | 16.8 | 0% |
| Rebuild :8000 | 1440x900 | 359 | 16.66 ms | 16.7 | 16.8 | 16.8 | 17.1 | 0% |
| Prototype :8001 | 375x812 | 361 | 16.66 ms | 16.7 | 16.8 | 16.9 | 17.3 | 0% |
| Rebuild :8000 | 375x812 | 361 | 16.66 ms | 16.7 | 16.8 | 16.8 | 16.9 | 0% |

Every sampled frame landed on the 60 Hz display interval for both versions. This shows no dropped frames on this hardware; it does not show headroom, and says nothing about low-end devices.

Main-thread cost over a 5 s window with the mouse moving (CDP `Performance.getMetrics`, 3 runs each, ms of task time per second, script time in brackets):

- Prototype: 334 (248), 360 (268), 393 (282)
- Rebuild: 284 (208), 313 (237), 363 (269)

The rebuild is not slower; the difference is within run-to-run noise but leans lower. A first, separate run had the rebuild higher (417 vs 353), so the spread between runs is as large as the difference.

Long tasks (>50 ms) in the first seconds after load: rebuild 369, 60, 65, 497, 60, 115 ms; prototype 341, 67, 134 ms. The 497 ms task is most likely parsing the 515 kB three chunk plus first shader compile in one go. It happens after the load event and idle callback, but it is a visible jank risk on slow CPUs that was not investigated further (the prototype had a comparable 341 ms task for the same step).

## Pixel parity of the board background

Reduced motion on (single deterministic frame), `performance.now` pinned, 90 px block checksums of `#net` compared prototype vs rebuild, and prototype vs a second prototype load:

| Viewport / theme | Prototype vs prototype (sum of block deltas, % of total) | Prototype vs rebuild |
|---|---|---|
| 1440 dark | 0.0004% | 0.0005% |
| 1440 light | 0.0007% | 0.0006% |
| 375 dark | 0.0014% | 0.0014% |
| 375 light | 0.0025% | 0.0019% |

The rebuild differs from the prototype exactly as much as the prototype differs from itself (low-bit raster noise). A change in the order of seeded random calls would have shown up as a large difference.

## Behaviour checks (all passed, no console errors or warnings)

- 1440x900 and 375x812, dark and light, `#home`: chip renders (`gl-on`), turns and leans with the mouse at far left, far right and over the chip; screenshots side by side with :8001 show the same pose. Theme toggle rebuilds the board and persists.
- WebGL forced off: flat SVG chip and typing HTML card shown; no three chunk requested.
- WebGL context lost at run time (`WEBGL_lose_context`): `gl-on` removed, canvas removed, flat hero back, no errors.
- Tab hidden (visibility override + `visibilitychange`): 0 `requestAnimationFrame` calls in 600 ms; shown again: both loops resume (about 72 calls per 600 ms for two 60 Hz loops). Chip scrolled off screen: the chip loop stops, the board continues.
- Reduced motion: 0 rAF calls while still; switching it off at run time restarts the loops.
- Certificate font: `document.fonts.load("italic 500 96px 'Playfair Display'")` resolves with a loaded `Playfair Display italic 500` face served from `/static/assets/`.

## Not done / caveats

- No font preload: hashed font URLs are only known to the manifest reader in `society/templatetags/vite.py`, outside this task's files. Add `<link rel="preload" as="font" type="font/woff2" crossorigin>` for the Geist 400/600 latin files there if first-paint font swap matters.
- Geist is now served as static 400/500/600 files rather than Google's variable font; Geist Mono 700 is not shipped (never was; bold on canvas/SVG is synthesized as before).
- Real-network and low-end-device timings were not measured.
