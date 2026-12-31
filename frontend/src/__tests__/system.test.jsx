import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor, cleanup } from '@testing-library/react';
import { MemoryRouter } from 'react-router';

import System from '../pages/System.jsx';

const LIST = {
  backups: [
    {
      name: 'arcadarr-20261227T190000Z-v0.11.0.db.gz.enc',
      size_bytes: 2048,
      created_at: '2026-12-27T19:00:00+00:00',
      version: '0.11.0',
      encrypted: true,
    },
    {
      name: 'arcadarr-20261226T190000Z-v0.10.0-before-0.11.0.db.gz',
      size_bytes: 1024,
      created_at: '2026-12-26T19:00:00+00:00',
      version: '0.10.0',
      before_upgrade_to: '0.11.0',
      encrypted: false,
    },
  ],
  keep: 7,
  encrypting: true,
  webhook: false,
  external_database: false,
};

const STATUS = {
  version: '0.11.0',
  python_version: '3.13.1',
  platform: 'Linux x86_64',
  started_at: '2026-12-27T19:00:00+00:00',
  schema_version: 1,
  latest_schema_version: 1,
  database: { kind: 'sqlite', size_bytes: 1048576, path: '/data/arcadarr.db' },
  data_dir: '/data',
  last_backup: LIST.backups[0],
  backup_enabled: false,
  jobs: [{ name: 'grab_sweep', enabled: true, next_run_at: 1798400000, last_run_at: null, last_ok: null, last_message: null }],
  health: 'fail',
  checks: [
    { id: 'database', name: 'Database', status: 'ok', message: 'Readable and writable.' },
    { id: 'prowlarr', name: 'Prowlarr', status: 'fail', message: "Can't reach Prowlarr: refused" },
  ],
  update: { enabled: true, current: '0.11.0', latest: 'v0.12.0', update_available: true, url: 'https://example.test/r' },
};

let calls;

beforeEach(() => {
  calls = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url, init = {}) => {
      calls.push({ url: String(url), init });
      if (String(url).includes('/api/system/status')) {
        return new Response(JSON.stringify(STATUS), { status: 200, headers: { 'Content-Type': 'application/json' } });
      }
      if (String(url).endsWith('/restore')) {
        return new Response(JSON.stringify({ restored: true, safety_backup: 'arcadarr-x.db.gz', ...LIST }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response(JSON.stringify(LIST), { status: 200, headers: { 'Content-Type': 'application/json' } });
    }),
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function renderSystem() {
  return render(
    <MemoryRouter initialEntries={['/system?tab=Backups']}>
      <System />
    </MemoryRouter>,
  );
}

describe('System > Status', () => {
  it('lists failing checks first, the database, last backup, jobs and the new version', async () => {
    render(
      <MemoryRouter initialEntries={['/system']}>
        <System />
      </MemoryRouter>,
    );
    expect(await screen.findByText(/Can't reach Prowlarr/)).toBeTruthy();
    expect(screen.getByText('Failing')).toBeTruthy();
    expect(screen.getByText('1 check OK')).toBeTruthy();
    expect(screen.getByText(/SQLite, 1.0 MB/)).toBeTruthy();
    expect(screen.getByText('Grab sweep')).toBeTruthy();
    expect(screen.getByText(/scheduled backups are off/)).toBeTruthy();
    expect(screen.getByRole('link', { name: '0.12.0 is available' }).getAttribute('href')).toBe('https://example.test/r');
  });

  it('Check again asks for fresh network checks', async () => {
    render(
      <MemoryRouter initialEntries={['/system']}>
        <System />
      </MemoryRouter>,
    );
    fireEvent.click(await screen.findByRole('button', { name: 'Check again' }));
    await waitFor(() => expect(calls.some((c) => c.url.includes('/api/system/status?refresh=true'))).toBe(true));
  });
});

describe('System on Postgres', () => {
  it("never shows a backup Arcadarr didn't make, and offers no restore", async () => {
    const pg = {
      ...STATUS,
      database: { kind: 'postgresql', size_bytes: null, path: null },
      last_backup: null,
    };
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url) => {
        const body = String(url).includes('/api/system/status') ? pg : { ...LIST, external_database: true };
        return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } });
      }),
    );
    const { unmount } = render(
      <MemoryRouter initialEntries={['/system']}>
        <System />
      </MemoryRouter>,
    );
    expect(await screen.findByText(/None: Arcadarr doesn't back up Postgres/)).toBeTruthy();
    unmount();
    renderSystem();
    expect(await screen.findByText(/backs up the built-in SQLite database only/)).toBeTruthy();
    expect(screen.queryByText(/on a schedule/)).toBeNull();
    expect(screen.getByText(/copies of the SQLite database from before the move/)).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Back up now' }).disabled).toBe(true);
    expect(screen.getByRole('button', { name: 'Restore from file…' }).disabled).toBe(true);
    for (const b of screen.getAllByRole('button', { name: /Restore the backup/ })) expect(b.disabled).toBe(true);
  });
});

describe('System > Backups', () => {
  it('lists backups with version and encryption, and warns they hold keys', async () => {
    renderSystem();
    expect(await screen.findByText('0.11.0')).toBeTruthy();
    expect(screen.getByText('Yes')).toBeTruthy();
    expect(screen.getByText(/contains your keys and passwords: keep it private/)).toBeTruthy();
    expect(screen.getByText('Before the upgrade to 0.11.0')).toBeTruthy();
    const link = screen.getAllByRole('link', { name: /Download the backup/ })[0];
    expect(link.getAttribute('href')).toBe(
      '/api/system/backups/arcadarr-20261227T190000Z-v0.11.0.db.gz.enc/download',
    );
  });

  it('restores only after the confirm step, sending the passphrase', async () => {
    renderSystem();
    fireEvent.click((await screen.findAllByRole('button', { name: /Restore the backup/ }))[0]);
    expect(screen.getByRole('alertdialog')).toBeTruthy();
    expect(screen.getByText(/A fresh backup of the current database is taken first/)).toBeTruthy();
    expect(calls.some((c) => c.url.endsWith('/restore'))).toBe(false);

    fireEvent.change(screen.getByLabelText(/Passphrase/), { target: { value: 'correct horse' } });
    fireEvent.click(screen.getByRole('button', { name: 'Restore' }));
    await waitFor(() => expect(screen.getByText(/saved as arcadarr-x.db.gz/)).toBeTruthy());
    const call = calls.find((c) => c.url.endsWith('/restore'));
    expect(JSON.parse(call.init.body)).toEqual({ confirm: true, passphrase: 'correct horse' });
  });
});
