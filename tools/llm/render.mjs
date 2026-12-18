// Render SVG drawings (or an HTML contact sheet) with the Chromium of the e2e Playwright install.
// node render.mjs <spec.json> <result.json>   (cwd = e2e, so `playwright` resolves from e2e/node_modules)
// spec: {items: [{svg, w, h, out, scale?, bg?, samples?: [[x, y]...]} | {html, w, out}]}
import { readFileSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { join } from 'node:path';

const require = createRequire(join(process.cwd(), 'package.json'));
const { chromium } = require('playwright');

const [, , specPath, resPath] = process.argv;
const { items } = JSON.parse(readFileSync(specPath, 'utf8'));
const browser = await chromium.launch();
const page = await browser.newPage({ deviceScaleFactor: 1 });
const results = [];
for (const it of items) {
  try {
    if (it.html) {
      await page.setViewportSize({ width: it.w, height: 800 });
      await page.setContent(it.html, { waitUntil: 'load' });
      await page.screenshot({ path: it.out, fullPage: true });
      results.push({ ok: true });
      continue;
    }
    const scale = it.scale ?? 1;
    const r = await page.evaluate(async ({ svg, w, h, scale, bg, samples }) => {
      const blob = new Blob([svg], { type: 'image/svg+xml' });
      const url = URL.createObjectURL(blob);
      const img = new Image();
      await new Promise((ok, bad) => { img.onload = ok; img.onerror = () => bad(new Error('image did not load')); img.src = url; });
      const c = document.createElement('canvas');
      c.width = Math.round(w * scale); c.height = Math.round(h * scale);
      const g = c.getContext('2d');
      if (bg) { g.fillStyle = bg; g.fillRect(0, 0, c.width, c.height); }
      g.drawImage(img, 0, 0, c.width, c.height);
      URL.revokeObjectURL(url);
      const px = (samples || []).map(([x, y]) => Array.from(g.getImageData(Math.floor(x * scale), Math.floor(y * scale), 1, 1).data));
      return { png: c.toDataURL('image/png'), samples: px };
    }, { svg: it.svg, w: it.w, h: it.h, scale, bg: it.bg ?? null, samples: it.samples ?? [] });
    if (it.out) writeFileSync(it.out, Buffer.from(r.png.split(',')[1], 'base64'));
    results.push({ ok: true, samples: r.samples });
  } catch (e) {
    results.push({ ok: false, error: String(e && e.message || e) });
  }
}
await browser.close();
writeFileSync(resPath, JSON.stringify(results));
