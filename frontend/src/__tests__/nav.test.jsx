import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor, cleanup, within } from '@testing-library/react';
import { useState } from 'react';
import { MemoryRouter, Link } from 'react-router';

import App from '../App.jsx';
import NavDrawer, { useSidebarCollapsed } from '../components/NavDrawer.jsx';
import { resetAppVersionForTests } from '../useAppVersion.js';

// ---------- the phone menu on its own ----------

function Harness() {
  const [open, setOpen] = useState(false);
  return (
    <MemoryRouter>
      <button type="button" data-menu-opener aria-expanded={open} onClick={() => setOpen(true)}>Open menu</button>
      <NavDrawer open={open} onClose={() => setOpen(false)} label="Menu">
        <button type="button" onClick={() => setOpen(false)}>Close menu</button>
        <Link to="/games">Games</Link>
        <Link to="/wanted">Wanted</Link>
      </NavDrawer>
    </MemoryRouter>
  );
}

function openMenu() {
  const opener = screen.getByRole('button', { name: 'Open menu' });
  opener.focus();
  fireEvent.click(opener);
  return { opener, menu: screen.getByRole('dialog', { name: 'Menu' }) };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  document.body.style.overflow = '';
  localStorage.clear();
});

describe('phone menu', () => {
  it('opens with focus inside and stops the page scrolling', () => {
    render(<Harness />);
    expect(screen.queryByRole('dialog')).toBeNull();
    const { menu } = openMenu();
    expect(menu.getAttribute('aria-modal')).toBe('true');
    expect(document.activeElement).toBe(within(menu).getByRole('button', { name: 'Close menu' }));
    expect(document.body.style.overflow).toBe('hidden');
  });

  it('closes on Esc and gives focus back to the menu button', () => {
    render(<Harness />);
    const { opener } = openMenu();
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(document.activeElement).toBe(opener);
    expect(document.body.style.overflow).toBe('');
  });

  it('gives focus back to the menu button even when a tap never focused it', () => {
    // Safari doesn't focus a button on a tap, so the menu can't count on
    // what had focus when it opened.
    render(<Harness />);
    const opener = screen.getByRole('button', { name: 'Open menu' });
    document.body.focus();
    fireEvent.click(opener);
    expect(screen.getByRole('dialog', { name: 'Menu' })).toBeDefined();
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(document.activeElement).toBe(opener);
  });

  it('closes on a backdrop tap', () => {
    render(<Harness />);
    openMenu();
    fireEvent.click(screen.getByTestId('menu-backdrop'));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('closes when a link is chosen', () => {
    render(<Harness />);
    const { menu } = openMenu();
    fireEvent.click(within(menu).getByRole('link', { name: 'Wanted' }));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('keeps Tab inside the menu', () => {
    render(<Harness />);
    const { menu } = openMenu();
    const close = within(menu).getByRole('button', { name: 'Close menu' });
    const last = within(menu).getByRole('link', { name: 'Wanted' });
    last.focus();
    fireEvent.keyDown(document, { key: 'Tab' });
    expect(document.activeElement).toBe(close);
    fireEvent.keyDown(document, { key: 'Tab', shiftKey: true });
    expect(document.activeElement).toBe(last);
  });
});

describe('folded sidebar', () => {
  function Fold() {
    const [folded, setFolded] = useSidebarCollapsed('test-fold');
    return <button type="button" onClick={() => setFolded((f) => !f)}>{folded ? 'folded' : 'open'}</button>;
  }

  it('is remembered in this browser', () => {
    render(<Fold />);
    fireEvent.click(screen.getByRole('button', { name: 'open' }));
    expect(localStorage.getItem('test-fold')).toBe('1');
    cleanup();
    render(<Fold />);
    expect(screen.getByRole('button', { name: 'folded' })).toBeDefined();
  });
});

// ---------- the whole app ----------

const ROUTES = {
  '/api/security/status': { auth_required: false, authenticated: true },
  '/api/system/wizard/state': { completed: true },
  '/api/queue': { items: [] },
  '/api/settings': { values: {} },
  '/api/indexers': [],
  '/api/indexers/cardigann/errors': [],
  '/api/quality': [],
  '/api/quality-presets': [],
  '/api/metadata/providers': [],
  '/api/download-clients': [],
  '/api/system/dats': [],
  '/api/system/dats/sources': [],
  '/api/platforms': [],
  '/api/monitor-rules': [],
  '/api/webhooks': [],
  '/api/system/version': { version: '9.8.7' },
};

class QuietSocket {
  close() {}
  addEventListener() {}
  removeEventListener() {}
}

function renderApp() {
  vi.stubGlobal('WebSocket', QuietSocket);
  vi.stubGlobal('fetch', vi.fn(async (url) => {
    const path = String(url).split('?')[0];
    const body = ROUTES[path];
    return body === undefined
      ? new Response('null', { status: 404 })
      : new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } });
  }));
  return render(
    <MemoryRouter initialEntries={['/settings']}>
      <App />
    </MemoryRouter>,
  );
}

describe('app shell', () => {
  beforeEach(() => localStorage.clear());

  it('has a menu button that opens every page link', async () => {
    renderApp();
    const opener = await screen.findByRole('button', { name: 'Open menu' });
    expect(opener.getAttribute('aria-expanded')).toBe('false');
    fireEvent.click(opener);
    expect(opener.getAttribute('aria-expanded')).toBe('true');
    const menu = screen.getByRole('dialog', { name: 'Menu' });
    for (const name of ['Games', 'Wanted', 'Collections', 'Audit', 'Logs']) {
      expect(within(menu).getByRole('link', { name })).toBeDefined();
    }
    fireEvent.click(within(menu).getByRole('link', { name: 'Logs' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  });

  it('folds the sidebar to icons and remembers it', async () => {
    renderApp();
    const fold = await screen.findByRole('button', { name: 'Collapse sidebar' });
    expect(fold.getAttribute('aria-expanded')).toBe('true');
    fireEvent.click(fold);
    const unfold = screen.getByRole('button', { name: 'Expand sidebar' });
    expect(unfold.getAttribute('aria-expanded')).toBe('false');
    expect(localStorage.getItem('arcadarr-sidebar-collapsed')).toBe('1');
    // Folded links keep their names for screen readers and as tooltips.
    const games = screen.getByRole('link', { name: 'Games' });
    expect(games.getAttribute('title')).toBe('Games');
  });

  it('shows the server\'s version, not a written-in one', async () => {
    resetAppVersionForTests();
    renderApp();
    expect((await screen.findAllByText('v9.8.7')).length).toBeGreaterThan(0);
    expect(screen.queryByText('v0.0.1')).toBeNull();
  });

  it('has no bottom tab bar any more', async () => {
    renderApp();
    await screen.findByRole('button', { name: 'Open menu' });
    expect(screen.queryByRole('link', { name: /More/ })).toBeNull();
  });
});
