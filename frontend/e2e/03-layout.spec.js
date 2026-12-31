// Phone, tablet and desktop layout: no page scrolls sideways, the phone
// menu opens and closes every way it should, and the sidebar folds.
//
// Runs after 01-wizard in CI (it marks the wizard done itself too, so it
// also runs alone): npx playwright test e2e/03-layout.spec.js

import { test, expect } from '@playwright/test';
import { ensureAccount, signIn } from './auth.js';

const PAGES = [
  '/', '/games', '/wanted', '/discover', '/collections', '/franchises',
  '/calendar', '/history', '/activity', '/import', '/platforms', '/audit',
  '/logs', '/settings', '/setup',
];

const PHONE = { width: 375, height: 812 };
const TABLET = { width: 768, height: 1024 };
const DESKTOP = { width: 1280, height: 800 };

// Returns null when nothing sticks out past the right edge, or the
// first few things that do (outside any box that scrolls on its own).
function sticksOut(page) {
  return page.evaluate(() => {
    const vw = document.documentElement.clientWidth;
    const wide = document.documentElement.scrollWidth;
    if (wide <= vw) return null;
    const culprits = [];
    for (const el of document.body.querySelectorAll('*')) {
      const r = el.getBoundingClientRect();
      if (!r.width || r.right <= vw + 1) continue;
      let p = el.parentElement;
      let boxed = false;
      while (p && p !== document.body) {
        if (/(auto|scroll|hidden|clip)/.test(getComputedStyle(p).overflowX)) {
          boxed = true;
          break;
        }
        p = p.parentElement;
      }
      if (boxed) continue;
      const cls = String(el.className || '').split(/\s+/).slice(0, 5).join('.');
      culprits.push(`${el.tagName.toLowerCase()}.${cls} right=${Math.round(r.right)}`);
      if (culprits.length >= 8) break;
    }
    return { viewport: vw, page: wide, culprits };
  });
}

async function open(page, path) {
  await signIn(page);
  await page.goto(path);
  await expect(page.locator('#main-content')).toBeVisible();
  // Let the page's first fetches land and re-render.
  await page.waitForTimeout(400);
}

test.describe.serial('Layout', () => {
  test.beforeAll(async ({ request }) => {
    await ensureAccount(request);
    await request.post('/api/system/wizard/complete', {
      data: { profile_id: 'no-intro', library_root: '/library' },
    });
  });

  for (const width of [360, 375, 768, 1280]) {
    test(`no page scrolls sideways at ${width} px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 800 });
      const problems = {};
      for (const path of PAGES) {
        await open(page, path);
        const found = await sticksOut(page);
        if (found) problems[path] = found;
      }
      expect(problems, JSON.stringify(problems, null, 2)).toEqual({});
    });
  }

  // A file input is as wide as its button and "No file chosen" in the
  // system's font, which is wider on Linux than here: /import scrolled
  // sideways in CI only. With a much bigger font the page must still fit.
  test('a file input shrinks to fit a 360 px screen, whatever the font', async ({ page }) => {
    await page.setViewportSize({ width: 360, height: 800 });
    await open(page, '/import');
    await page.evaluate(() => document.querySelectorAll('input[type=file]').forEach((i) => {
      i.style.fontSize = '30px';
      i.style.fontFamily = 'serif';
    }));
    await page.waitForTimeout(100);
    expect(await sticksOut(page)).toBeNull();
  });

  test('phone: the menu button opens the menu, and it closes every way', async ({ page }) => {
    await page.setViewportSize(PHONE);
    await open(page, '/settings');

    const opener = page.getByRole('button', { name: 'Open menu' });
    await expect(opener).toBeVisible();
    await expect(page.getByRole('button', { name: 'Collapse sidebar' })).toBeHidden();
    const box = await opener.boundingBox();
    expect(box.width).toBeGreaterThanOrEqual(44);
    expect(box.height).toBeGreaterThanOrEqual(44);
    await expect(opener).toHaveAttribute('aria-expanded', 'false');

    // Opens with focus inside; the page behind can't scroll.
    await opener.click();
    const menu = page.getByRole('dialog', { name: 'Menu' });
    await expect(menu).toBeVisible();
    await expect(opener).toHaveAttribute('aria-expanded', 'true');
    await expect(menu.getByRole('button', { name: 'Close menu' })).toBeFocused();
    expect(await page.evaluate(() => document.body.style.overflow)).toBe('hidden');

    // Every link and button in it is easy to tap.
    for (const item of await menu.locator('a, button').all()) {
      const b = await item.boundingBox();
      expect(b.height, await item.innerText()).toBeGreaterThanOrEqual(44);
    }

    // Tab and Shift+Tab never leave it.
    for (let i = 0; i < 25; i += 1) await page.keyboard.press('Tab');
    expect(await menu.evaluate((m) => m.contains(document.activeElement))).toBe(true);
    for (let i = 0; i < 25; i += 1) await page.keyboard.press('Shift+Tab');
    expect(await menu.evaluate((m) => m.contains(document.activeElement))).toBe(true);

    // Esc closes it and focus goes back to the menu button.
    await page.keyboard.press('Escape');
    await expect(menu).toBeHidden();
    await expect(opener).toBeFocused();
    expect(await page.evaluate(() => document.body.style.overflow)).toBe('');

    // A tap on the dimmed backdrop closes it.
    await opener.click();
    await expect(menu).toBeVisible();
    await page.mouse.click(PHONE.width - 10, PHONE.height / 2);
    await expect(menu).toBeHidden();

    // So does the close button.
    await opener.click();
    await menu.getByRole('button', { name: 'Close menu' }).click();
    await expect(menu).toBeHidden();

    // And choosing a page.
    await opener.click();
    await menu.getByRole('link', { name: 'Games' }).click();
    await expect(page).toHaveURL(/\/games$/);
    await expect(menu).toBeHidden();
  });

  test('phone: buttons, menus and text boxes are easy to tap', async ({ page }) => {
    await page.setViewportSize(PHONE);
    const small = [];
    for (const path of ['/settings', '/import', '/games', '/setup']) {
      await open(page, path);
      const sizes = await page.evaluate(() => [...document.querySelectorAll(
        'button, select, textarea, input:not([type=checkbox]):not([type=radio]):not([type=hidden]):not([type=range])',
      )].filter((el) => el.offsetParent !== null).map((el) => {
        const r = el.getBoundingClientRect();
        return { what: el.getAttribute('aria-label') || el.textContent.trim().slice(0, 30) || el.tagName, h: r.height };
      }));
      for (const s of sizes) if (s.h < 43.5) small.push(`${path}: ${s.what} (${Math.round(s.h)} px)`);
    }
    expect(small, small.join('\n')).toEqual([]);
  });

  test('tablet: the sidebar folds to icons and stays folded', async ({ page }) => {
    await page.setViewportSize(TABLET);
    await open(page, '/games');
    await expect(page.getByRole('button', { name: 'Open menu' })).toBeHidden();
    const fold = page.getByRole('button', { name: 'Collapse sidebar' });
    await expect(fold).toBeVisible();
    await fold.click();
    const unfold = page.getByRole('button', { name: 'Expand sidebar' });
    await expect(unfold).toBeVisible();
    const sidebar = page.locator('aside').filter({ has: unfold });
    expect((await sidebar.boundingBox()).width).toBeLessThanOrEqual(64);
    // Folded links keep their names.
    await expect(sidebar.getByRole('link', { name: 'Wanted' })).toHaveAttribute('title', 'Wanted');

    await page.reload();
    await expect(page.getByRole('button', { name: 'Expand sidebar' })).toBeVisible();
    await page.getByRole('button', { name: 'Expand sidebar' }).click();
    await expect(page.getByRole('button', { name: 'Collapse sidebar' })).toBeVisible();
  });

  test('desktop: full sidebar, no menu button', async ({ page }) => {
    await page.setViewportSize(DESKTOP);
    await open(page, '/');
    await expect(page.getByRole('button', { name: 'Open menu' })).toBeHidden();
    const fold = page.getByRole('button', { name: 'Collapse sidebar' });
    await expect(fold).toBeVisible();
    const sidebar = page.locator('aside').filter({ has: fold });
    expect((await sidebar.boundingBox()).width).toBeGreaterThanOrEqual(150);
    await expect(sidebar.getByRole('link', { name: 'Settings' })).toBeVisible();
  });
});
