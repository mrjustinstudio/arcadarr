// Capture README screenshots.
//
// Runs after wizard.spec.js (alphabetical order ensures it), or alone
// against a fresh server. Seeds a handful of made-up games via the API so
// the Library page has something to render, then captures the key
// surfaces. Never point this at a real install: the titles are invented
// on purpose, so no real library ends up in the README.
//
// Output goes to ../docs/images/ relative to this file.

import { test, expect } from '@playwright/test';
import { ensureAccount, signIn } from './auth.js';
import { mkdirSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const IMAGES_DIR = resolve(HERE, '../../docs/images');

mkdirSync(IMAGES_DIR, { recursive: true });

// Made-up titles and publishers.
const SAMPLE_GAMES = [
  { title: 'Astral Knights', platform_slug: 'snes', publisher: 'Pixel Forge' },
  { title: 'Castle of Echoes', platform_slug: 'snes', publisher: 'Moonbit' },
  { title: 'Comet Racer', platform_slug: 'snes', publisher: 'Pixel Forge' },
  { title: 'Dungeon Delve II', platform_slug: 'nes', publisher: 'Eightfold' },
  { title: 'Lunar Outpost 64', platform_slug: 'n64', publisher: 'Polygon Bay' },
  { title: 'Neon Drift', platform_slug: 'n64', publisher: 'Polygon Bay' },
  { title: 'Starfall Saga', platform_slug: 'ps1', publisher: 'Moonbit' },
  { title: 'Turbo Kart Rally', platform_slug: 'md', publisher: 'Eightfold' },
];

test.describe.serial('Screenshots', () => {
  test.beforeAll(async ({ request }) => {
    await ensureAccount(request);
    // Mark wizard complete so the first-run redirect doesn't bounce
    // every screenshot to /setup.
    await request.post('/api/system/wizard/complete', {
      data: { profile_id: 'no-intro', library_root: '/library' },
    });

    // Seed sample games. These will fail soft if the platform doesn't
    // exist in the seed (it does), so we just iterate.
    for (const game of SAMPLE_GAMES) {
      await request.post('/api/games', { data: game });
    }
  });

  test.beforeEach(async ({ page }) => {
    await signIn(page);
  });

  test('dashboard', async ({ page }) => {
    await page.goto('/');
    // Dashboard renders cards / counts / activity. Wait for the title
    // to settle before snapping.
    await expect(page.getByText(/Dashboard/i).first()).toBeVisible();
    // Tiny breath so any animated numbers settle.
    await page.waitForTimeout(300);
    await page.screenshot({
      path: `${IMAGES_DIR}/dashboard.png`,
      fullPage: false,
    });
  });

  test('library', async ({ page }) => {
    await page.goto('/games');
    await expect(page.getByText(/Astral Knights/i).first()).toBeVisible();
    await page.screenshot({ path: `${IMAGES_DIR}/library.png` });
  });

  test('game-drawer', async ({ page }) => {
    await page.goto('/games');
    await expect(page.getByText(/Astral Knights/i).first()).toBeVisible();
    // Open the first game card. The cover wrapper is a button.
    await page.locator('.game-card button').first().click();
    // Drawer slides in — the title appears as h2 inside.
    await expect(
      page.locator('aside').getByText(/Astral Knights/i).first(),
    ).toBeVisible();
    await page.waitForTimeout(300);
    await page.screenshot({ path: `${IMAGES_DIR}/game-drawer.png` });
  });

  test('settings-quality', async ({ page }) => {
    await page.goto('/settings');
    // Click into the Quality Profiles pane to show the preset picker.
    await page.getByRole('button', { name: /^Quality Profiles$/ }).click();
    await expect(page.getByText(/Trash Guides-style presets/i)).toBeVisible();
    await page.waitForTimeout(200);
    await page.screenshot({ path: `${IMAGES_DIR}/settings-quality.png` });
  });

  test('wizard', async ({ page }) => {
    // Reset the wizard so its state is "fresh" for the screenshot.
    // The reset endpoint isn't public; flip the runtime_config key
    // by hitting the wizard endpoint with completion=False is not a
    // thing — instead drive to /setup directly. The wizard renders
    // regardless of completion state when navigated to explicitly.
    await page.goto('/setup');
    await expect(page.getByRole('heading',
      { name: /Setup wizard/i })).toBeVisible();
    // Land on the device-profile step for a more interesting capture.
    await page.getByRole('button', { name: /^Next$/ }).click();
    await expect(page.getByText(/Pick a folder layout/i)).toBeVisible();
    await page.waitForTimeout(200);
    await page.screenshot({ path: `${IMAGES_DIR}/wizard.png` });
  });
});
