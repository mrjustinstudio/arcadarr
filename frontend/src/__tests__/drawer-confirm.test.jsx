// The drawer's remove buttons ask first (DESIGN-RULES A4): releases and
// companion files with the confirm dialog, pictures in place.
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';

import GameDrawer from '../components/GameDrawer.jsx';
import { ConfirmHost } from '../components/ConfirmDialog.jsx';

const GAME = {
  id: 1, title: 'Fixture Quest', platform_id: 1, monitored: true, status: 'owned',
  editions: [], grabs: [], genres: [], field_locks: [],
};

function show(companions = [{ id: 4, name: 'manual.pdf', kind: 'manual', file_size: 1000 }]) {
  const deletes = [];
  vi.stubGlobal('fetch', vi.fn(async (url, init) => {
    const path = String(url).split('?')[0];
    if (init?.method === 'DELETE') {
      deletes.push(path);
      return new Response(null, { status: 204 });
    }
    const body = {
      '/api/games/1': GAME,
      '/api/games/1/releases': [{ id: 3, name: 'Rev A', edition_count: 1 }],
      '/api/games/1/companions': companions,
      '/api/games/1/artwork': [{ id: 5, kind: 'screenshot' }],
    }[path] ?? [];
    return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } });
  }));
  render(
    <MemoryRouter>
      <GameDrawer gameId={1} onClose={() => {}} />
      <ConfirmHost />
    </MemoryRouter>,
  );
  return deletes;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe('drawer removes', () => {
  it('a release asks first and says the files stay', async () => {
    const deletes = show();
    fireEvent.click(await screen.findByRole('button', { name: 'Delete release' }));
    const dialog = await screen.findByRole('alertdialog', { name: 'Delete the release “Rev A”?' });
    expect(within(dialog).getByText(/files stay in the library/)).toBeDefined();
    fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
    expect(deletes).toEqual([]);
    fireEvent.click(screen.getByRole('button', { name: 'Delete release' }));
    fireEvent.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Delete release' }));
    await waitFor(() => expect(deletes).toEqual(['/api/releases/3']));
  });

  it('a companion file says where it goes', async () => {
    const deletes = show();
    fireEvent.click(await screen.findByRole('button', { name: 'Remove manual.pdf' }));
    const dialog = await screen.findByRole('alertdialog', { name: 'Remove manual.pdf?' });
    expect(within(dialog).getByText(/recycle bin when one is set/)).toBeDefined();
    fireEvent.click(within(dialog).getByRole('button', { name: 'Remove file' }));
    await waitFor(() => expect(deletes).toEqual(['/api/companions/4']));
  });

  it('a .m3u companion says the discs it lists stay', async () => {
    show([{ id: 6, name: 'game.m3u', kind: 'other', file_size: 20 }]);
    fireEvent.click(await screen.findByRole('button', { name: 'Remove game.m3u' }));
    const dialog = await screen.findByRole('alertdialog', { name: 'Remove game.m3u?' });
    expect(within(dialog).getByText(/discs it lists stay/)).toBeDefined();
  });

  it('a picture confirms in place', async () => {
    const deletes = show();
    fireEvent.click(await screen.findByRole('button', { name: 'Remove this screenshot picture' }));
    const ask = screen.getByRole('group', { name: 'Remove this screenshot picture?' });
    fireEvent.click(within(ask).getByRole('button', { name: 'Keep it' }));
    expect(screen.queryByRole('group', { name: 'Remove this screenshot picture?' })).toBeNull();
    expect(deletes).toEqual([]);
    fireEvent.click(screen.getByRole('button', { name: 'Remove this screenshot picture' }));
    fireEvent.click(screen.getByRole('button', { name: 'Yes, remove' }));
    await waitFor(() => expect(deletes).toEqual(['/api/artwork/5']));
  });
});
