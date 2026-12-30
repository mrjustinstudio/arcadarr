import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, useLocation } from 'react-router';
import App from '../App.jsx';
import { resetAuthForTests, safeNext } from '../useAuth.js';

// Signing in through the real app shell, with a fake server that keeps
// a session the way Arcadarr's backend does.

const PASSWORD = 'right password 1';
let sockets = 0;

class QuietSocket {
  constructor() {
    sockets += 1;
  }
  close() {}
  addEventListener() {}
  removeEventListener() {}
}

function json(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function fakeServer() {
  let signedIn = false;
  vi.stubGlobal('WebSocket', QuietSocket);
  vi.stubGlobal('fetch', vi.fn(async (url, init = {}) => {
    const path = String(url).split('?')[0];
    if (path === '/api/security/status') {
      return json({ auth_required: true, authenticated: signedIn, has_password: true });
    }
    if (path === '/api/security/login') {
      if (JSON.parse(init.body).password !== PASSWORD) return json({ detail: 'Wrong password.' }, 401);
      signedIn = true;
      return json({ ok: true });
    }
    if (path === '/api/security/logout') {
      signedIn = false;
      return json({ ok: true });
    }
    if (!signedIn) return json({ detail: 'Not signed in.' }, 401);
    if (path === '/api/system/wizard/state') return json({ completed: true });
    if (path === '/api/queue') return json({ items: [] });
    return json([]);
  }));
}

function Where() {
  return <output data-testid="where">{useLocation().pathname}</output>;
}

function where() {
  return screen.getByTestId('where').textContent;
}

function openApp(path) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
      <Where />
    </MemoryRouter>,
  );
}

async function signIn(password) {
  fireEvent.change(await screen.findByLabelText('Password'), { target: { value: password } });
  fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));
}

describe('signing in', () => {
  beforeEach(() => {
    resetAuthForTests();
    sockets = 0;
    localStorage.clear();
    sessionStorage.clear();
    fakeServer();
  });
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it('opens the page you asked for and stays there', async () => {
    openApp('/games');
    await waitFor(() => expect(where()).toBe('/login'));
    expect(sockets).toBe(0);

    await signIn(PASSWORD);
    await waitFor(() => expect(where()).toBe('/games'));
    // Before the fix the shell still thought we were signed out and went
    // straight back to /login.
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(where()).toBe('/games');
    expect(screen.getByRole('link', { name: 'Games' })).toBeDefined();
    expect(sockets).toBeGreaterThan(0);
  });

  it('keeps you on the sign-in page after a wrong password', async () => {
    openApp('/');
    await signIn('wrong password');
    expect(await screen.findByText('Wrong password.')).toBeDefined();
    expect(where()).toBe('/login');
  });

  it('signing out goes back to the sign-in page and stays there', async () => {
    openApp('/games');
    await signIn(PASSWORD);
    await waitFor(() => expect(where()).toBe('/games'));
    fireEvent.click(screen.getByRole('button', { name: 'Account' }));
    fireEvent.click(await screen.findByRole('menuitem', { name: 'Sign out' }));
    await waitFor(() => expect(where()).toBe('/login'));
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(where()).toBe('/login');
  });
});

describe('a fresh install', () => {
  let hasPassword;
  let signedIn;
  beforeEach(() => {
    resetAuthForTests();
    localStorage.clear();
    sessionStorage.clear();
    hasPassword = false;
    signedIn = false;
    vi.stubGlobal('WebSocket', QuietSocket);
    vi.stubGlobal('fetch', vi.fn(async (url, init = {}) => {
      const path = String(url).split('?')[0];
      if (path === '/api/security/status') {
        return json({
          auth_required: true,
          authenticated: signedIn,
          has_password: hasPassword,
          setup_required: !hasPassword,
        });
      }
      if (path === '/api/security/password' && !hasPassword) {
        expect(JSON.parse(init.body).new_password).toBe(PASSWORD);
        hasPassword = true;
        signedIn = true;
        return json({ ok: true });
      }
      if (!signedIn) return json({ detail: 'Create the admin account first.', setup_required: true }, 401);
      if (path === '/api/system/wizard/state') return json({ completed: true });
      if (path === '/api/queue') return json({ items: [] });
      return json([]);
    }));
  });
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it('asks for the admin account before anything else, then opens the app', async () => {
    openApp('/games');
    await waitFor(() => expect(where()).toBe('/login'));
    expect(await screen.findByText('Create your admin account')).toBeDefined();
    expect(screen.queryByRole('link', { name: 'Games' })).toBeNull();
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: PASSWORD } });
    fireEvent.click(screen.getByRole('button', { name: 'Create account' }));
    await waitFor(() => expect(where()).toBe('/games'));
    expect(screen.getByRole('link', { name: 'Games' })).toBeDefined();
  });
});

describe('where /login may send you', () => {
  it('only to a page on this site', () => {
    expect(safeNext('/games?platform=3')).toBe('/games?platform=3');
    expect(safeNext('//evil.example')).toBe('/');
    expect(safeNext('/\\evil.example')).toBe('/');
    expect(safeNext('https://evil.example')).toBe('/');
    expect(safeNext(null)).toBe('/');
  });
});
