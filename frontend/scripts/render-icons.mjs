// Renders the PNG icons from the SVGs in public/icons with Playwright's
// Chromium (a dev dependency): run `node scripts/render-icons.mjs` after
// changing an icon SVG, and commit the PNGs.
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { chromium } from '@playwright/test';

const dir = resolve(import.meta.dirname, '../public/icons');
const JOBS = [
  ['icon-light.svg', 'icon-light-192.png', 192],
  ['icon-light.svg', 'icon-light-512.png', 512],
  ['icon-dark.svg', 'icon-dark-192.png', 192],
  ['icon-dark.svg', 'icon-dark-512.png', 512],
  ['maskable.svg', 'maskable-512.png', 512],
  ['maskable.svg', 'apple-touch-icon.png', 180],
];

// BROWSER=msedge or chrome uses an installed browser instead of Playwright's.
const browser = await chromium.launch({ channel: process.env.BROWSER || undefined });
const page = await browser.newPage();
for (const [src, out, size] of JOBS) {
  const svg = readFileSync(resolve(dir, src), 'utf8');
  await page.setViewportSize({ width: size, height: size });
  await page.setContent(
    `<html><body style="margin:0;background:transparent">` +
    `<img style="display:block;width:${size}px;height:${size}px" ` +
    `src="data:image/svg+xml;base64,${Buffer.from(svg).toString('base64')}"></body></html>`,
  );
  await page.screenshot({ path: resolve(dir, out), omitBackground: true });
  console.log(out);
}
await browser.close();
