import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import App from '../App.jsx';
import GameDrawer from '../components/GameDrawer.jsx';
import UsersPane from '../components/UsersPane.jsx';
import { refreshAuth } from '../useAuth.js';
import { resetAuthForTests } from '../useAuth.js';

// Roles in the app shell: what a User sees, the sign-in Name box, and
// Settings > Users. A fake server answers like Arcadarr's backend.

let sockets = 0;
let calls = [];

class QuietSocket {
  constructor() {
    sockets += 1;
  }
  close() {}
  addEventListener() {}
  removeEventListener() {}
}

function json(body, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

function fakeServer({ status, users } = {}) {
  vi.stubGlobal('WebSocket', QuietSocket);
  vi.stubGlobal('fetch', vi.fn(async (url, init = {}) => {
    const path = String(url).split('?')[0];
    calls.push([init.method ?? 'GET', path, init.body]);
    if (path === '/api/security/status') return json(status);
    if (path === '/api/security/login') return json({ ok: true, username: 'kid' });
    if (path === '/api/system/wizard/state') return json({ completed: true });
    if (path === '/api/users') return json(users);
    if (path === '/api/users/events') return json({ events: [] });
    if (path === '/api/games/7') return json(GAME);
    return json([]);
  }));
}

const GAME = {
  id: 7, title: 'Made-Up Quest', platform: 'snes', monitored: true, field_locks: [], grabs: [],
  editions: [{ id: 1, file_name: 'Made-Up Quest (USA).sfc', file_size: 1024, region: 'USA', verification_status: 'unverified' }],
};

const asUser = {
  auth_required: true, authenticated: true, has_password: true, setup_required: false,
  local_bypass: false, user: { id: 2, username: 'kid', role: 'user' }, name_required: true,
  reset_for: null, bypass_warning: false,
};

function openApp(path) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  resetAuthForTests();
  sockets = 0;
  calls = [];
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  sessionStorage.clear();
});

describe('a User', () => {
  it('sees no admin pages in the menu', async () => {
    fakeServer({ status: asUser });
    openApp('/games');
    const nav = await screen.findByRole('navigation', { name: /main/i }).catch(() => document.body);
    await waitFor(() => expect(within(nav).getAllByRole('link', { name: 'Wanted' }).length).toBeGreaterThan(0));
    for (const name of ['Settings', 'System', 'RetroCouch', 'Queue', 'Import']) {
      expect(within(nav).queryByRole('link', { name })).toBeNull();
    }
    // Activity opens History for a User (the queue is an admin's).
    expect(within(nav).getAllByRole('link', { name: 'Activity' })[0].getAttribute('href')).toBe('/history');
  });

  it('is told "Only admins" on an admin page, and nothing asks the server for it', async () => {
    fakeServer({ status: asUser });
    openApp('/settings');
    expect(await screen.findByText('Only admins can open Settings.')).toBeDefined();
    expect(calls.some(([, p]) => p === '/api/settings')).toBe(false);
  });

  it('sees no System health on the Dashboard, and nothing asks for it', async () => {
    fakeServer({ status: asUser });
    openApp('/');
    await screen.findAllByRole('link', { name: 'Wanted' });
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByText('System health')).toBeNull();
    expect(calls.some(([, p]) => p === '/api/system/health' || p === '/api/system/status')).toBe(false);
  });

  it('gets a "no page here" page at an address that doesn’t exist', async () => {
    fakeServer({ status: asUser });
    openApp('/settings/users');
    expect(await screen.findByText('There’s no page here')).toBeDefined();
  });

  it('opens no live events and never asks for the queue', async () => {
    fakeServer({ status: asUser });
    openApp('/wanted');
    await screen.findAllByRole('link', { name: 'Wanted' });
    await new Promise((r) => setTimeout(r, 20));
    expect(sockets).toBe(0);
    expect(calls.some(([, p]) => p === '/api/queue')).toBe(false);
  });

  it('has My account and no Restart in the account menu', async () => {
    fakeServer({ status: asUser });
    openApp('/games');
    fireEvent.click(await screen.findByRole('button', { name: 'Account' }));
    expect(await screen.findByRole('menuitem', { name: /My account \(kid\)/ })).toBeDefined();
    expect(screen.queryByRole('menuitem', { name: 'Restart' })).toBeNull();
  });
});

describe('the sign-in page', () => {
  it('asks for a name once two people sign in', async () => {
    fakeServer({ status: { ...asUser, authenticated: false, user: null } });
    openApp('/login');
    fireEvent.change(await screen.findByLabelText('Name'), { target: { value: 'kid' } });
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'kid-password' } });
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));
    await waitFor(() => expect(calls.some(([m, p]) => m === 'POST' && p === '/api/security/login')).toBe(true));
    const body = JSON.parse(calls.find(([, p]) => p === '/api/security/login')[2]);
    expect(body).toEqual({ username: 'kid', password: 'kid-password' });
  });

  it('asks for no name while there is one person', async () => {
    fakeServer({ status: { ...asUser, authenticated: false, user: null, name_required: false } });
    openApp('/login');
    await screen.findByLabelText('Password');
    expect(screen.queryByLabelText('Name')).toBeNull();
  });

  it('after reset-auth, sets that admin’s password and lets others sign in', async () => {
    fakeServer({ status: { ...asUser, authenticated: false, user: null, reset_for: 'admin' } });
    openApp('/login');
    expect(await screen.findByText('New password for admin')).toBeDefined();
    fireEvent.click(screen.getByRole('button', { name: 'Sign in as someone else' }));
    expect(await screen.findByLabelText('Name')).toBeDefined();
  });
});

describe('Settings > Users', () => {
  function pane(users) {
    fakeServer({ status: { ...asUser, user: { id: 1, username: 'admin', role: 'admin' } }, users });
    return render(<MemoryRouter><UsersPane /></MemoryRouter>);
  }

  it('tells the only admin their name before they add someone', async () => {
    pane({ users: [{ id: 1, username: 'admin', role: 'admin', has_password: true }], me: 1, my_name: 'admin', bypass_warning: false });
    expect(await screen.findByText(/You sign in as/)).toBeDefined();
    expect(screen.getByRole('combobox', { name: 'Role for admin' }).disabled).toBe(true); // the last admin
    expect(screen.queryByRole('button', { name: /Remove/ })).toBeNull();
  });

  it('warns when "No sign-in on this network" is on, with a button to turn it off', async () => {
    pane({
      users: [
        { id: 1, username: 'admin', role: 'admin', has_password: true },
        { id: 2, username: 'kid', role: 'user', has_password: true },
      ],
      me: 1, my_name: 'admin', bypass_warning: true,
    });
    fireEvent.click(await screen.findByRole('button', { name: 'Turn it off' }));
    await waitFor(() => expect(calls.some(([m, p]) => m === 'PUT' && p === '/api/security/local-bypass')).toBe(true));
  });
});

describe('the game drawer for a User', () => {
  it('shows the file’s name, and no admin panels or buttons', async () => {
    fakeServer({ status: asUser });
    await refreshAuth();
    render(<MemoryRouter><GameDrawer gameId={7} onClose={() => {}} /></MemoryRouter>);
    expect(await screen.findByText('Made-Up Quest (USA).sfc')).toBeDefined();
    expect(screen.queryByRole('button', { name: /Launch/ })).toBeNull();
    expect(screen.queryByText('Locks')).toBeNull();
    expect(calls.some(([, p]) => p.endsWith('/releases') || p.endsWith('/companions'))).toBe(false);
  });
});
