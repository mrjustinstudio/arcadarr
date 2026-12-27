import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import AddGameModal from '../components/AddGameModal.jsx';
import GameDrawer from '../components/GameDrawer.jsx';
import GlobalSearch from '../components/GlobalSearch.jsx';

// What a search shows while it runs: a spinner with "Searching…", grey rows
// and a line after 8 seconds.

// Holds every answer back until the test gives it; `quick` answers at once.
function holdFetch(quick = {}) {
  const held = {};
  vi.stubGlobal('fetch', vi.fn((url) => {
    const reply = (body, status = 200) =>
      new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
    if (url in quick) return Promise.resolve(reply(quick[url]));
    return new Promise((done) => {
      held[url] = (body, status) => act(async () => done(reply(body, status)));
    });
  }));
  return held;
}

const wait = (ms) => act(async () => { vi.advanceTimersByTime(ms); });
const game = (title) => ({ provider: 'igdb', provider_id: title, title, platform_slug: 'n64' });
const show = (ui) => render(<MemoryRouter>{ui}</MemoryRouter>);
const SLOW = 'Still looking. Some searches take a little longer.';

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('the search box at the top', () => {
  it('shows at once that it is working, and says so when it takes long', async () => {
    const held = holdFetch();
    show(<GlobalSearch />);
    const box = screen.getByPlaceholderText(/Search library/);
    fireEvent.change(box, { target: { value: 'zelda' } });
    const words = screen.getByText('Searching…');
    expect(words.querySelector('svg').getAttribute('class')).toContain('motion-safe:animate-spin');
    const rows = screen.getByTestId('searching');
    expect(rows.className).toContain('motion-safe:animate-pulse');
    expect(rows.children.length).toBe(4);
    await wait(7900);
    expect(screen.queryByText(SLOW)).toBeNull();
    await wait(200);
    expect(screen.getByText(SLOW)).toBeDefined();
    await held['/api/search?q=zelda']({ library: [], candidates: [game('Ocarina of Time')] });
    expect(screen.getByText('Ocarina of Time')).toBeDefined();
    expect(screen.queryByTestId('searching')).toBeNull();
    expect(screen.queryByText('Searching…')).toBeNull();
    expect(screen.queryByText(SLOW)).toBeNull();
  });

  it("never shows an older search's answer", async () => {
    const held = holdFetch();
    show(<GlobalSearch />);
    const box = screen.getByPlaceholderText(/Search library/);
    fireEvent.change(box, { target: { value: 'mar' } });
    await wait(400);
    fireEvent.change(box, { target: { value: 'mario' } });
    await wait(400);
    await held['/api/search?q=mario']({ library: [], candidates: [game('Super Mario 64')] });
    await held['/api/search?q=mar']({ library: [], candidates: [game('Old answer')] });
    expect(screen.getByText('Super Mario 64')).toBeDefined();
    expect(screen.queryByText('Old answer')).toBeNull();
  });
});

describe('one search after another', () => {
  it('clears the old answer at once and names the search, even an instant one', async () => {
    const two = '/api/search?q=Harbor%20of%20Glass';
    const held = holdFetch({ '/api/search?q=The%20Clockwork%20Orchard': { library: [], candidates: [] } });
    show(<GlobalSearch />);
    const box = screen.getByPlaceholderText(/Search library/);
    fireEvent.change(box, { target: { value: 'The Clockwork Orchard' } });
    expect(screen.getByText('Searching for “The Clockwork Orchard”…')).toBeDefined();
    await wait(300);
    await wait(50);
    expect(screen.getByTestId('searching')).toBeDefined();
    await wait(100);
    expect(screen.queryByTestId('searching')).toBeNull();
    expect(screen.getByText('Nothing found for “The Clockwork Orchard”')).toBeDefined();

    fireEvent.change(box, { target: { value: 'Harbor of Glass' } });
    expect(screen.queryByText(/Nothing found/)).toBeNull();
    expect(screen.getByText('Searching for “Harbor of Glass”…')).toBeDefined();
    expect(screen.getByTestId('searching')).toBeDefined();
    await wait(400);
    await held[two]({ library: [], candidates: [] });
    expect(screen.getByText('Nothing found for “Harbor of Glass”')).toBeDefined();
  });
});

describe('Add game', () => {
  it('shows it is working, keeps to the newest search, and shows an error in its place', async () => {
    const held = holdFetch({ '/api/platforms': [{ id: 1, slug: 'n64', short_name: 'N64' }] });
    show(<AddGameModal open onClose={() => {}} />);
    await wait(0);
    fireEvent.change(screen.getByLabelText('Search title'), { target: { value: 'mario' } });
    expect(screen.getByText('Searching…')).toBeDefined();
    expect(screen.getByTestId('searching').children.length).toBe(5);
    await wait(400);
    fireEvent.change(screen.getByLabelText('Platform'), { target: { value: 'n64' } });
    await held['/api/search?q=mario&limit=20']({ candidates: [game('Old answer')], library: [] });
    expect(screen.queryByText('Old answer')).toBeNull();
    expect(screen.getByTestId('searching')).toBeDefined();
    await wait(400);
    await held['/api/search?q=mario&limit=20&platform=n64']({ detail: 'IGDB is down' }, 502);
    expect(screen.queryByTestId('searching')).toBeNull();
    expect(screen.getByText(/IGDB is down|502/)).toBeDefined();
  });
});

describe('Search indexers on a game', () => {
  it('shows it is working right under the button, then what was found', async () => {
    const held = holdFetch({
      '/api/games/5': { id: 5, title: 'F-Zero X', platform: { slug: 'n64' }, editions: [], grabs: [], status: 'wanted' },
    });
    show(<GameDrawer gameId={5} onClose={() => {}} />);
    await wait(0);
    fireEvent.click(screen.getByRole('button', { name: 'Search indexers' }));
    expect(screen.getByRole('button', { name: 'Searching…' }).disabled).toBe(true);
    expect(screen.getByTestId('searching')).toBeDefined();
    // Before the rest of the drawer, so it's on screen.
    expect(screen.getByTestId('searching').compareDocumentPosition(screen.getByText('Locks')))
      .toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    await wait(8100);
    expect(screen.getByText(SLOW)).toBeDefined();
    await held['/api/games/5/search-indexers']({ results: [{ indexer: 'Made up', title: 'F-Zero X (USA)', size_bytes: 1 }] });
    expect(screen.getByText('F-Zero X (USA)')).toBeDefined();
    expect(screen.queryByTestId('searching')).toBeNull();
    expect(screen.getByRole('button', { name: 'Search indexers' }).disabled).toBe(false);
  });
});
