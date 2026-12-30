// The game drawer is a dialog over the page: named after the game, focus
// goes in, and Escape closes it (not while a confirm is open on top).
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router';

import GameDrawer from '../components/GameDrawer.jsx';
import { ConfirmHost } from '../components/ConfirmDialog.jsx';

const GAME = {
  id: 1, title: 'Fixture Quest', platform_id: 1, monitored: true, status: 'owned',
  editions: [], grabs: [], genres: [], field_locks: [],
};

function show() {
  vi.stubGlobal('fetch', vi.fn(async (url) => {
    const path = String(url).split('?')[0];
    const body = {
      '/api/games/1': GAME,
      '/api/games/1/releases': [{ id: 3, name: 'Rev A', edition_count: 1 }],
    }[path] ?? [];
    return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } });
  }));
  const onClose = vi.fn();
  render(
    <MemoryRouter>
      <GameDrawer gameId={1} onClose={onClose} />
      <ConfirmHost />
    </MemoryRouter>,
  );
  return onClose;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe('the game drawer as a dialog', () => {
  it('is a modal dialog named after the game, with focus in it', async () => {
    show();
    const dialog = await screen.findByRole('dialog', { name: 'Fixture Quest' });
    expect(dialog.getAttribute('aria-modal')).toBe('true');
    expect(dialog.contains(document.activeElement)).toBe(true);
  });

  it('closes on Escape', async () => {
    const onClose = show();
    await screen.findByRole('dialog', { name: 'Fixture Quest' });
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('stays open when Escape is for a confirm on top of it', async () => {
    const onClose = show();
    fireEvent.click(await screen.findByRole('button', { name: 'Delete release' }));
    // The key goes where focus is: the confirm's own button.
    fireEvent.keyDown(await screen.findByRole('alertdialog'), { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
    expect(onClose).not.toHaveBeenCalled();
  });
});

describe('game drawer in Ghost', () => {
  it('keeps the frosted background the sidebar has, in light and dark', async () => {
    const { readFileSync } = await import('node:fs');
    const { resolve } = await import('node:path');
    const css = (p) => readFileSync(resolve(process.cwd(), p), 'utf8');
    expect(css('src/themes/ghost.css')).toMatch(/html\[data-theme='ghost'\] \.drawer-panel \{\s*backdrop-filter/);
    expect(css('src/themes/modes.css')).toMatch(/\[data-theme='ghost'\] \.drawer-panel \{\s*background/);
    // The build adds the -webkit- copy itself. A hand-written one after the
    // standard property made it keep only the prefixed one, which Chrome
    // ignores: no blur at all.
    expect(css('src/themes/ghost.css')).not.toMatch(/-webkit-backdrop-filter/);
    show();
    expect((await screen.findByRole('dialog', { name: 'Fixture Quest' })).classList).toContain('drawer-panel');
  });
});
