import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor, cleanup } from '@testing-library/react';
import { MemoryRouter } from 'react-router';

import Wanted from '../pages/Wanted.jsx';
import { ConfirmHost } from '../components/ConfirmDialog.jsx';
import { _reset as resetDialogs } from '../confirm.js';

const MISSING = [{ id: 1, title: 'Wanted Thing', platform_id: 1, release_date: '1994-01-01', status: 'wanted' }];
const CUTOFF = [
  { id: 2, title: 'Fixture Quest', platform_id: 1, release_date: '1991-01-01', status: 'owned', best_score: 40, cutoff: 80 },
];

let calls;

function json(body) {
  return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } });
}

beforeEach(() => {
  calls = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url, init = {}) => {
      const u = String(url);
      calls.push({ url: u, init });
      if (u.includes('/api/wanted/search-all')) return json({ queued: 1 });
      if (u.includes('/api/wanted/cutoff')) return json(CUTOFF);
      if (u.includes('/api/wanted')) return json(MISSING);
      if (u.includes('/api/platforms')) return json([{ id: 1, slug: 'snes', short_name: 'SNES' }]);
      return json({});
    }),
  );
});

afterEach(() => {
  cleanup();
  resetDialogs();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function renderAt(path) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Wanted />
      <ConfirmHost />
    </MemoryRouter>,
  );
}

describe('Wanted', () => {
  it('shows Missing by default and Cutoff Unmet with score and cutoff', async () => {
    renderAt('/wanted');
    expect(await screen.findByText('Wanted Thing')).toBeTruthy();
    fireEvent.click(screen.getByRole('tab', { name: 'Cutoff Unmet' }));
    expect(await screen.findByText('Fixture Quest')).toBeTruthy();
    expect(screen.getByText('40 / 80')).toBeTruthy();
  });

  it('Search all asks first, then queues every game in the tab', async () => {
    renderAt('/wanted?tab=cutoff');
    fireEvent.click(await screen.findByRole('button', { name: 'Search all' }));
    // Asks in the app's own dialog first; nothing is sent until it's answered.
    const dialog = await screen.findByRole('alertdialog');
    expect(dialog.textContent).toMatch(/Search for every game/);
    expect(calls.some((c) => c.url.includes('/api/wanted/search-all'))).toBe(false);
    fireEvent.click(screen.getByRole('button', { name: 'Search' }));
    await waitFor(() => expect(screen.getByRole('status').textContent).toMatch(/Searching 1 game/));
    const post = calls.find((c) => c.url.includes('/api/wanted/search-all'));
    expect(JSON.parse(post.init.body)).toEqual({ kind: 'cutoff', ids: null });
  });

  it('Search selected sends only the chosen ids', async () => {
    renderAt('/wanted');
    fireEvent.click(await screen.findByLabelText('Select Wanted Thing'));
    fireEvent.click(screen.getByRole('button', { name: 'Search (1)' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Search' }));
    await waitFor(() => expect(calls.some((c) => c.url.includes('/api/wanted/search-all'))).toBe(true));
    const post = calls.find((c) => c.url.includes('/api/wanted/search-all'));
    expect(JSON.parse(post.init.body)).toEqual({ kind: 'missing', ids: [1] });
  });
});
