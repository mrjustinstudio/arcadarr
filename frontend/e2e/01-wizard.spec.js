// End-to-end run through the setup wizard.
//
// The backend boots on a fresh tmpdir, so the first visit asks for the
// admin account. After that the first-run redirect bounces us to /setup;
// from there we walk all 10 steps and confirm the wizard.state.completed
// flag flips to true.

import { test, expect } from '@playwright/test';
import { E2E_PASSWORD, ensureAccount, signIn } from './auth.js';

test.describe.serial('Setup wizard', () => {
  test('first-time visitor creates the admin account, then lands on /setup', async ({ page, request }) => {
    const status = await (await request.get('/api/security/status')).json();
    test.skip(status.has_password, 'the account already exists on this server');
    await page.goto('/');
    await expect(page.getByText('Create your admin account')).toBeVisible();
    await page.getByLabel('Password').fill(E2E_PASSWORD);
    await page.getByRole('button', { name: 'Create account' }).click();
    await expect(page).toHaveURL(/\/setup$/);
    await expect(page.getByRole('heading', { name: /Setup wizard/i })).toBeVisible();
  });

  test('walks every step and marks setup complete', async ({ page, request }) => {
    await ensureAccount(request);
    await signIn(page);
    await page.goto('/setup');
    await expect(page.getByText(/Welcome to Arcadarr/i)).toBeVisible();

    // Step 1 → Welcome
    await page.getByRole('button', { name: /^Next$/ }).click();

    // Step 2 → Device profile (default no-intro stays selected)
    await expect(page.getByText(/Pick a folder layout/i)).toBeVisible();
    await page.getByRole('button', { name: /^Next$/ }).click();

    // Step 3 → Library root (default /library is fine for the test)
    await expect(page.getByText(/Where Arcadarr should organize ROMs/i)).toBeVisible();
    await page.getByRole('button', { name: /^Next$/ }).click();

    // Step 4 → Dat files (no-op, just informational on a fresh install)
    await expect(page.getByText(/Verification dat files/i)).toBeVisible();
    await page.getByRole('button', { name: /^Next$/ }).click();

    // Step 5 → Metadata (no providers configured, just verify form renders)
    await expect(page.getByText(/^Metadata providers$/)).toBeVisible();
    await page.getByRole('button', { name: /^Next$/ }).click();

    // Step 6 → Indexers
    await expect(page.getByText(/Prowlarr is the primary indexer/i)).toBeVisible();
    await page.getByRole('button', { name: /^Next$/ }).click();

    // Step 7 → Download client
    await expect(page.getByText(/Auto-grab routes through whichever client/i)).toBeVisible();
    await page.getByRole('button', { name: /^Next$/ }).click();

    // Step 8 → Platforms (45 are seeded by lifespan)
    await expect(page.getByText(/Platforms you own/i)).toBeVisible();
    // Skip any toggling here — default is all enabled.
    await page.getByRole('button', { name: /^Next$/ }).click();

    // Step 9 → Quality profiles
    await expect(page.getByText(/applies to any platform/i)).toBeVisible();
    await page.getByRole('button', { name: /^Next$/ }).click();

    // Step 10 → Done
    await expect(page.getByText(/^All set$/)).toBeVisible();
    await page.getByRole('button', { name: /^Finish$/ }).click();

    // Finish should navigate back to the dashboard.
    await expect(page).toHaveURL(/\/$/);

    // Confirm the wizard state via the API.
    const r = await request.get('/api/system/wizard/state');
    expect(r.ok()).toBeTruthy();
    const body = await r.json();
    expect(body.completed).toBe(true);
    expect(body.completed_at).toBeTruthy();
  });
});
