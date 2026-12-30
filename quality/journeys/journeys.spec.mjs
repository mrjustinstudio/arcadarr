// The main journeys, run once per project (light, dark, phone size). Each
// project opens its own game, so the three runs don't meet on one change.
import { expect, test } from '@playwright/test';
import { ADMIN, MEMBER, checkA11y, noDialogs, people } from './helpers.mjs';

const GAME = { light: 0, dark: 1, phone: 2 };
const TITLES = ['Star Lancer', 'Moss Knight', 'Copper Comet'];

test.describe('a User', () => {
  test.use({ storageState: MEMBER });

  test('opens the games, then a game, and reads the other pages', async ({ page }, info) => {
    const title = TITLES[GAME[info.project.name]];
    await page.goto('/games');
    await expect(page.getByRole('heading', { level: 1, name: 'Games' })).toBeVisible();
    await checkA11y(page, 'Games');

    await page.getByRole('button', { name: new RegExp(title) }).first().click();
    const drawer = page.getByRole('dialog');
    await expect(drawer.getByRole('heading', { name: title })).toBeVisible();
    await checkA11y(page, "a game's drawer");
    await page.keyboard.press('Escape');
    await expect(drawer).toHaveCount(0);

    for (const [path, name] of [
      ['/', 'Dashboard'],
      ['/wanted', 'Wanted'],
      ['/calendar', 'Calendar'],
      ['/platforms', 'Platforms'],
    ]) {
      await page.goto(path);
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
      await checkA11y(page, name);
    }
  });

  test('a game whose name is HTML shows the name as text', async ({ page }) => {
    const dialogs = noDialogs(page);
    await page.goto('/games');
    await expect(page.getByText('Script Kitty').first()).toBeVisible();
    await expect(page.locator('img[src="x"]')).toHaveCount(0);
    expect(dialogs).toEqual([]);
  });
});

test('a User signs in and out', async ({ page }) => {
  await page.goto('/');
  await page.getByLabel('Name').fill('ci-member');
  await page.getByLabel('Password', { exact: true }).fill(people().member);
  await page.getByRole('button', { name: 'Sign in' }).click();
  const menu = page.getByRole('button', { name: 'Account' });
  await expect(menu).toBeVisible();
  await checkA11y(page, 'the home page');
  await menu.click();
  await page.getByRole('menuitem', { name: 'Sign out' }).click();
  await expect(page.getByRole('button', { name: 'Sign in' })).toBeVisible();
});

test.describe('the admin', () => {
  test.use({ storageState: ADMIN });

  test('opens System, Settings and the logs', async ({ page }) => {
    for (const [path, name] of [
      ['/system', 'System'],
      ['/settings', 'Settings'],
      ['/logs', 'Logs'],
    ]) {
      await page.goto(path);
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
      await checkA11y(page, name);
    }
  });
});
