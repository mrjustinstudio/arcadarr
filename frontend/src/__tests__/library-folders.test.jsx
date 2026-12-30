// Settings > Library Folders (components/LibraryFoldersPane.jsx).
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';

import LibraryFoldersPane from '../components/LibraryFoldersPane.jsx';
import { ConfirmHost } from '../components/ConfirmDialog.jsx';

const LISTING = {
  folders: [
    { id: 1, name: 'Main', path: '/library', read_only: false, writable: true, online: true, free_bytes: 500e9, total_bytes: 1000e9, main: true, default: true, systems: [] },
    { id: 2, name: 'Old NAS', path: '/mnt/old', read_only: true, online: false, offline_reason: 'empty', known_items: 1200, free_bytes: null, total_bytes: null, main: false, default: false, systems: [] },
    { id: 3, name: 'Second', path: '/mnt/roms2', read_only: false, writable: true, online: true, free_bytes: 10e9, total_bytes: 20e9, main: false, default: false, systems: ['snes'] },
    { id: 4, name: 'Mounted ro', path: '/mnt/ro', read_only: false, writable: false, online: true, free_bytes: 1e9, total_bytes: 2e9, main: false, default: false, systems: [] },
  ],
  defaults: { default: 1, systems: { snes: 3 } },
};

function show() {
  const calls = [];
  vi.stubGlobal('fetch', vi.fn(async (url, init) => {
    const path = String(url).split('?')[0];
    calls.push([init?.method ?? 'GET', path, init?.body ? JSON.parse(init.body) : null]);
    const body = path === '/api/platforms'
      ? [{ slug: 'snes', name: 'Super Nintendo' }, { slug: 'n64', name: 'Nintendo 64' }]
      : path === '/api/library-folders' && (init?.method ?? 'GET') === 'GET' ? LISTING : {};
    return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } });
  }));
  render(<><LibraryFoldersPane /><ConfirmHost /></>);
  return calls;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe('library folders page', () => {
  it('lists folders with their state', async () => {
    show();
    expect(await screen.findByText('Old NAS')).toBeDefined();
    expect(screen.getByText('/mnt/roms2')).toBeDefined();
    expect(screen.getByText('Offline')).toBeDefined();
    expect(screen.getByText('Read-only')).toBeDefined();
    expect(screen.getByText(/aren’t counted as missing/)).toBeDefined();
    // Folder 1 can't be removed.
    expect(screen.queryByRole('button', { name: 'Remove Main' })).toBeNull();
  });

  it('says why a folder is offline, and asks before calling it empty', async () => {
    const calls = show();
    expect(await screen.findByText(/This folder is empty, but had 1,200 games/)).toBeDefined();
    fireEvent.click(screen.getByRole('button', { name: 'It really is empty' }));
    const dialog = await screen.findByRole('alertdialog', { name: 'Is “Old NAS” really empty?' });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Yes, it’s empty' }));
    await waitFor(() => expect(calls).toContainEqual(['POST', '/api/library-folders/2/empty', {}]));
  });

  it('says when Arcadarr can’t write to a folder', async () => {
    show();
    expect(await screen.findByText('Arcadarr can’t write here')).toBeDefined();
    expect(screen.getByText(/New games can’t go here/)).toBeDefined();
  });

  it('says Read in place, with no warning, when Arcadarr files nothing', async () => {
    LISTING.organize = false;
    try {
      show();
      expect(await screen.findByText('Read in place')).toBeDefined();
      expect(screen.queryByText('Arcadarr can’t write here')).toBeNull();
      expect(screen.queryByText(/New games can’t/)).toBeNull();
    } finally {
      delete LISTING.organize;
    }
  });

  it('tells folder 1 to mount read-write or turn off File imports, not to tick Read-only', async () => {
    const saved = LISTING.folders[0];
    LISTING.folders[0] = { ...saved, writable: false };
    try {
      show();
      const help = await screen.findByText(/New games can’t be filed here/);
      expect(help.textContent).toMatch(/File imports into the library/);
      expect(help.textContent).not.toMatch(/tick Read-only/);
    } finally {
      LISTING.folders[0] = saved;
    }
  });

  it('shows Checking… while a slow folder is looked at again', async () => {
    const saved = LISTING.folders[2];
    LISTING.folders[2] = { ...saved, online: false, offline_reason: 'checking' };
    try {
      show();
      expect(await screen.findByText('Checking…')).toBeDefined();
      expect(screen.getByText(/perhaps a drive waking up/)).toBeDefined();
    } finally {
      LISTING.folders[2] = saved;
    }
  });

  it('adds a folder', async () => {
    const calls = show();
    fireEvent.click(await screen.findByRole('button', { name: /Add folder/ }));
    fireEvent.change(screen.getByPlaceholderText('Archive NAS'), { target: { value: 'Spare' } });
    fireEvent.change(screen.getByPlaceholderText('/mnt/roms2'), { target: { value: '/mnt/spare' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() =>
      expect(calls).toContainEqual(['POST', '/api/library-folders', { name: 'Spare', path: '/mnt/spare', read_only: false }]),
    );
  });

  it('asks before removing, and says no file is deleted', async () => {
    const calls = show();
    fireEvent.click(await screen.findByRole('button', { name: 'Remove Second' }));
    const dialog = await screen.findByRole('alertdialog', { name: 'Remove the library folder “Second”?' });
    expect(within(dialog).getByText(/No file is moved or deleted/)).toBeDefined();
    fireEvent.click(within(dialog).getByRole('button', { name: 'Remove folder' }));
    await waitFor(() => expect(calls).toContainEqual(['DELETE', '/api/library-folders/3', null]));
  });

  it('picks a folder per system, never a read-only one', async () => {
    const calls = show();
    const pick = await screen.findByRole('combobox', { name: 'Library folder for Nintendo 64' });
    expect(within(pick).queryByText('Old NAS')).toBeNull();
    fireEvent.change(pick, { target: { value: '3' } });
    await waitFor(() =>
      expect(calls).toContainEqual(['PUT', '/api/library-folders/defaults', { systems: { n64: 3 } }]),
    );
  });
});
