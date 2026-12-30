// Settings > Security > Backups: System > Backups sends people here to set
// the passphrase. Saved secrets come back as ***; a refused save says why.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';

import Settings from '../pages/Settings.jsx';

let puts;
let refuse;

beforeEach(() => {
  puts = [];
  refuse = null;
  localStorage.clear();
  vi.stubGlobal('fetch', vi.fn(async (url, init) => {
    const path = String(url).split('?')[0];
    if (init?.method === 'PUT' && path === '/api/settings') {
      puts.push(JSON.parse(init.body).values);
      if (refuse) return new Response(JSON.stringify({ detail: refuse }), { status: 422, headers: { 'Content-Type': 'application/json' } });
      return new Response(JSON.stringify({ ok: true }), { status: 200, headers: { 'Content-Type': 'application/json' } });
    }
    const body = {
      '/api/settings': { values: {
        'security.backup_passphrase': '***',
        'security.backup_webhook_url': 'https://backup.example.test/upload',
        'security.backup_webhook_auth_header': '***',
      } },
      '/api/security/status': { auth_required: false, authenticated: true, has_password: true },
      '/api/security/api-key': { api_key: 'x'.repeat(40) },
    }[path] ?? [];
    return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } });
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function openBackups() {
  render(<MemoryRouter><Settings /></MemoryRouter>);
  fireEvent.click(screen.getByRole('button', { name: /^Security$/ }));
  const heading = await screen.findByRole('heading', { name: 'Backups' });
  return heading.closest('section');
}

describe('Settings > Security > Backups', () => {
  it('shows the saved passphrase as *** and saves all three settings', async () => {
    const box = await openBackups();
    const pass = within(box).getByLabelText(/Passphrase/);
    await waitFor(() => expect(pass.value).toBe('***'));
    expect(pass.getAttribute('type')).toBe('password');
    fireEvent.change(pass, { target: { value: 'a long made-up passphrase' } });
    fireEvent.click(within(box).getByRole('button', { name: 'Save' }));
    await within(box).findByText('Saved.');
    expect(puts).toEqual([{
      'security.backup_passphrase': 'a long made-up passphrase',
      'security.backup_webhook_url': 'https://backup.example.test/upload',
      'security.backup_webhook_auth_header': '***',
    }]);
  });

  it('says why when the server refuses (a new address keeps the saved header)', async () => {
    refuse = 'The address for the backup webhook changed, so type its key or password again.';
    const box = await openBackups();
    const url = within(box).getByLabelText(/Send each backup to/);
    await waitFor(() => expect(url.value).toBe('https://backup.example.test/upload'));
    fireEvent.change(url, { target: { value: 'https://other.example.test/upload' } });
    fireEvent.click(within(box).getByRole('button', { name: 'Save' }));
    expect((await within(box).findByRole('alert')).textContent).toBe(refuse);
  });
});
