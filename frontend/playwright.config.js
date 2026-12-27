// Playwright config — boots the FastAPI app on a fresh tmpdir data
// dir, has it serve the built frontend bundle from /static, and
// drives the resulting :6502 with chromium.
//
// Two specs:
//   wizard.spec.js       — happy-path setup wizard run, validates state
//   screenshots.spec.js  — captures docs/images/*.png with a seeded
//                          library so the README has real renders.
//
// We launch a single backend process and let both specs run against
// it. The wizard spec is destructive (it completes the wizard, which
// flips a runtime_config flag), so screenshots.spec.js does its own
// data-dir reset before each capture via /api/system/wizard.

import { defineConfig, devices } from '@playwright/test';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const dataDir = mkdtempSync(join(tmpdir(), 'arcadarr-e2e-'));
const port = process.env.ARCADARR_E2E_PORT || '6599';
const baseURL = `http://127.0.0.1:${port}`;

export default defineConfig({
  testDir: './e2e',
  // Wizard test mutates global state, run specs sequentially.
  workers: 1,
  fullyParallel: false,
  reporter: process.env.CI ? [['github'], ['list']] : 'list',
  use: {
    baseURL,
    trace: 'on-first-retry',
    // Screenshots are 1280×800 — readable in the README without being
    // huge. Override per-test if you want a different aspect.
    viewport: { width: 1280, height: 800 },
  },
  webServer: {
    // Build the frontend before booting; the backend serves from
    // backend/arcadarr/static which is the build output. Skip the
    // build with E2E_SKIP_BUILD=1 when iterating locally.
    // Resolve the arcadarr binary in this order:
    //   1. backend/.venv/bin/arcadarr   — local dev convention
    //   2. arcadarr on PATH             — CI / global pip install
    // We pass the lookup to the shell so either path works without
    // hard-coding which environment we're in.
    command: process.env.E2E_SKIP_BUILD
      ? `cd ../backend && ARCADARR_DATA_DIR=${dataDir} ARCADARR_PORT=${port} ARCADARR_HOST=127.0.0.1 ARCADARR_DISABLE_RATE_LIMIT=1 $([ -x .venv/bin/arcadarr ] && echo .venv/bin/arcadarr || echo arcadarr)`
      : `npm run build && cd ../backend && ARCADARR_DATA_DIR=${dataDir} ARCADARR_PORT=${port} ARCADARR_HOST=127.0.0.1 ARCADARR_DISABLE_RATE_LIMIT=1 $([ -x .venv/bin/arcadarr ] && echo .venv/bin/arcadarr || echo arcadarr)`,
    url: baseURL,
    timeout: 120_000,
    reuseExistingServer: !process.env.CI,
    stdout: 'pipe',
    stderr: 'pipe',
  },
  projects: [
    // PW_CHANNEL=chrome uses the installed Google Chrome (a throwaway
    // profile) instead of Playwright's own download.
    { name: 'chromium', use: { ...devices['Desktop Chrome'], channel: process.env.PW_CHANNEL || undefined } },
  ],
});
