import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor, cleanup, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';

import App from '../App.jsx';
import { waitForRestart } from '../restart.js';
import { resetAppVersionForTests } from '../useAppVersion.js';

class QuietSocket {
  close() {}
  addEventListener() {}
  removeEventListener() {}
}

function json(body, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

function renderApp(at, { lifecycle = { can_shut_down: true, in_container: false, stopping: false, busy: [] } } = {}) {
  const posts = [];
  const routes = {
    '/api/security/status': { auth_required: false, authenticated: true },
    '/api/system/wizard/state': { completed: true },
    '/api/queue': { items: [] },
    '/api/platforms': [],
    '/api/system/version': { version: '9.8.7' },
    '/api/system/lifecycle': lifecycle,
  };
  vi.stubGlobal('WebSocket', QuietSocket);
  vi.stubGlobal('fetch', vi.fn(async (url, init) => {
    const path = String(url).split('?')[0];
    if (init?.method === 'POST') {
      posts.push(path);
      return json({ status: 'restarting', waiting_for: [] });
    }
    const body = routes[path];
    return body === undefined ? json(null, 404) : json(body);
  }));
  resetAppVersionForTests?.();
  render(
    <MemoryRouter initialEntries={[at]}>
      <App />
    </MemoryRouter>,
  );
  return posts;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe('sidebar groups', () => {
  it('opens a group’s pages under it while you are on one of them', async () => {
    renderApp('/history');
    const nav = (await screen.findAllByRole('navigation', { name: 'Main' }))[0];
    const history = within(nav).getByRole('link', { name: 'History' });
    expect(history.getAttribute('aria-current')).toBe('page');
    expect(within(nav).getByRole('link', { name: 'Queue' }).getAttribute('aria-current')).toBeNull();
    // Other groups stay closed.
    expect(within(nav).queryByRole('link', { name: 'Collections' })).toBeNull();
    expect(within(nav).queryByRole('link', { name: 'Logs' })).toBeNull();
  });

  it('marks the open System tab, and System comes last', async () => {
    renderApp('/system?tab=Backups');
    const nav = (await screen.findAllByRole('navigation', { name: 'Main' }))[0];
    expect(within(nav).getByRole('link', { name: 'Backups' }).getAttribute('aria-current')).toBe('page');
    expect(within(nav).getByRole('link', { name: 'Status' }).getAttribute('aria-current')).toBeNull();
    const tops = within(nav).getAllByRole('link').map((a) => a.textContent);
    expect(tops.indexOf('Settings')).toBeLessThan(tops.indexOf('System'));
    expect(tops.slice(tops.indexOf('System') + 1)).toEqual(['Status', 'Backups', 'Updates', 'Audit', 'Logs']);
  });
});

describe('account menu', () => {
  it('replaces the loose Sign out and theme buttons', async () => {
    renderApp('/');
    await screen.findByRole('button', { name: 'Account' });
    expect(screen.queryByRole('button', { name: 'Sign out' })).toBeNull();
    expect(screen.queryByTitle('Switch theme')).toBeNull();
  });

  it('picks a theme and closes, giving focus back to the icon', async () => {
    renderApp('/');
    const icon = await screen.findByRole('button', { name: 'Account' });
    fireEvent.click(icon);
    fireEvent.click(screen.getByRole('menuitemradio', { name: 'Vapor' }));
    expect(screen.queryByRole('menu')).toBeNull();
    expect(document.documentElement.getAttribute('data-theme')).toBe('vapor');
    expect(document.activeElement).toBe(icon);
  });

  it('Esc closes it', async () => {
    renderApp('/');
    const icon = await screen.findByRole('button', { name: 'Account' });
    fireEvent.click(icon);
    fireEvent.keyDown(screen.getByRole('menu', { name: 'Account' }), { key: 'Escape' });
    expect(screen.queryByRole('menu')).toBeNull();
    expect(document.activeElement).toBe(icon);
  });

  it('Restart asks first, then shows Restarting…', async () => {
    const posts = renderApp('/');
    fireEvent.click(await screen.findByRole('button', { name: 'Account' }));
    fireEvent.click(await screen.findByRole('menuitem', { name: 'Restart' }));
    const dialog = await screen.findByRole('alertdialog', { name: 'Restart Arcadarr?' });
    expect(posts).toEqual([]);
    fireEvent.click(within(dialog).getByRole('button', { name: 'Restart' }));
    expect(await screen.findByText('Restarting…')).toBeDefined();
    expect(posts).toEqual(['/api/system/restart']);
  });

  it('offers no Shut down in a container', async () => {
    renderApp('/', { lifecycle: { can_shut_down: false, in_container: true, stopping: false, busy: [] } });
    fireEvent.click(await screen.findByRole('button', { name: 'Account' }));
    expect(await screen.findByRole('menuitem', { name: 'Restart' })).toBeDefined();
    expect(screen.queryByRole('menuitem', { name: 'Shut down' })).toBeNull();
  });

  it('Shut down asks first outside a container', async () => {
    const posts = renderApp('/');
    fireEvent.click(await screen.findByRole('button', { name: 'Account' }));
    fireEvent.click(await screen.findByRole('menuitem', { name: 'Shut down' }));
    const dialog = await screen.findByRole('alertdialog', { name: 'Shut down Arcadarr?' });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Shut down' }));
    await waitFor(() => expect(posts).toEqual(['/api/system/shutdown']));
    expect(await screen.findByText('Arcadarr is shutting down')).toBeDefined();
  });
});

describe('waitForRestart', () => {
  it('waits while it is stopping or down, then reloads', async () => {
    const answers = [
      () => json({ stopping: true }),
      () => Promise.reject(new TypeError('Failed to fetch')),
      () => json(null, 502),
      () => json({ stopping: false }),
    ];
    vi.stubGlobal('fetch', vi.fn(() => answers.shift()()));
    const reload = vi.fn();
    await waitForRestart({ reload, sleep: async () => {} });
    expect(reload).toHaveBeenCalledTimes(1);
    expect(fetch).toHaveBeenCalledTimes(4);
  });
});
