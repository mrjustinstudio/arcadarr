// The first visit to a new copy, as a person makes it: the first-run page
// makes the admin account, then the admin adds a User, who signs in.
import { expect, test } from '@playwright/test';
import fs from 'node:fs';
import { ADMIN, FIRST_RUN_AXE, MEMBER, checkA11y, password, savePeople } from './helpers.mjs';

test('the first admin is made on the first-run page, and a User the admin adds signs in', async ({ page, browser }) => {
  fs.rmSync(FIRST_RUN_AXE, { force: true });
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Create your admin account' })).toBeVisible();
  await checkA11y(page, 'the first-run page', { writeDown: true });
  const adminPassword = password();
  // The first-run page asks for a password only; the account is "admin".
  await page.getByLabel('Password', { exact: true }).fill(adminPassword);
  await page.getByRole('button', { name: 'Create account' }).click();
  await expect(page.getByRole('button', { name: 'Account' })).toBeVisible();
  await page.context().storageState({ path: ADMIN });

  // The admin adds a User through the same API the Users page uses.
  const memberPassword = password();
  const made = await page.request.post('/api/users', {
    data: { username: 'ci-member', password: memberPassword, role: 'user' },
  });
  expect(made.status()).toBe(201);

  const context = await browser.newContext();
  const member = await context.newPage();
  await member.goto('/');
  await expect(member.getByRole('button', { name: 'Sign in' })).toBeVisible();
  await checkA11y(member, 'the sign-in page', { writeDown: true });
  await member.getByLabel('Name').fill('ci-member');
  await member.getByLabel('Password', { exact: true }).fill(memberPassword);
  await member.getByRole('button', { name: 'Sign in' }).click();
  await expect(member.getByRole('button', { name: 'Account' })).toBeVisible();
  await context.storageState({ path: MEMBER });
  await context.close();

  savePeople({ member: memberPassword });
});
