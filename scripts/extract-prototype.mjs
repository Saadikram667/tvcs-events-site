// One-off, repeatable split of the approved prototype into the project layout.
// Source of truth stays docs/reference/prototype/index.html (never edited).
// Usage: node scripts/extract-prototype.mjs
import fs from 'node:fs';
import path from 'node:path';

const root = path.resolve(import.meta.dirname, '..');
const src = fs.readFileSync(path.join(root, 'docs/reference/prototype/index.html'), 'utf8').split('\n');
const L = (a, b) => src.slice(a - 1, b).join('\n'); // 1-indexed, inclusive
const out = (rel, text) => {
  const p = path.join(root, rel);
  fs.mkdirSync(path.dirname(p), { recursive: true });
  fs.writeFileSync(p, text.endsWith('\n') ? text : text + '\n');
  console.log(`${rel.padEnd(46)} ${(text.length / 1024).toFixed(1)} KB`);
};

// ---- images: the prototype embeds the logo (webp) and favicon (png) as base64 ----
const logoM = /src="data:image\/webp;base64,([^"]+)"/.exec(L(606, 606));
const favM = /href="data:image\/png;base64,([^"]+)"/.exec(L(7, 7));
fs.mkdirSync(path.join(root, 'static/img'), { recursive: true });
fs.writeFileSync(path.join(root, 'static/img/logo.webp'), Buffer.from(logoM[1], 'base64'));
fs.writeFileSync(path.join(root, 'static/img/favicon.png'), Buffer.from(favM[1], 'base64'));
console.log('static/img/logo.webp, favicon.png');

// ---- CSS: verbatim, same rule order ----
out('frontend/styles/wrapper.css', L(1, 1).match(/<style>([\s\S]*?)<\/style>/)[1]);
out('frontend/styles/main.css', L(10, 590)); // between <style> at line 9 and </style> at line 591

// ---- body, cut by the line ranges verified in the prototype ----
const fixLogo = (s) => s.replace(/src="data:image\/webp;base64,[^"]+"/, 'src="{% static \'img/logo.webp\' %}"');
const partial = (name, a, b, transform = (s) => s) =>
  out(`templates/partials/${name}.html`, '{% load static %}\n' + transform(L(a, b)));

partial('chrome', 593, 602);                 // progress bar, canvas, skip link, rail, "guide" strip
partial('header', 604, 622, fixLogo);        // header + scrim
partial('home', 625, 650);                   // hero + marquee   (data-view="home")
partial('events', 652, 670);                 // upcoming carousel (data-view="home")
partial('register', 672, 717);
partial('society', 719, 823);
partial('past_events', 825, 834);
partial('memories', 836, 858);
partial('event_page', 859, 865);             // event page shell + lightbox
partial('reviews', 867, 872);                // "What members say" strip (to be disconnected from feedback)
partial('how_it_works', 874, 885);
partial('more', 887, 895);
partial('feedback', 897, 924);
partial('certificates', 926, 969);
partial('privacy', 970, 983);
partial('footer', 987, 1000);
partial('admin', 1002, 1022);
partial('floating', 1023, 1024);             // mobile register bar + toast

// ---- JS: the whole prototype script, unchanged, for the stage-1 fidelity milestone ----
const js = L(1027, 2554);
out('frontend/legacy/prototype.js', '/* Prototype script, extracted unchanged. Being replaced module by module (see docs/MIGRATION.md). */\n' + js);
