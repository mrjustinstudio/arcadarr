import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor, cleanup } from '@testing-library/react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router';

import Games from '../pages/Games.jsx';
import { exactMatch, titleKey } from '../titleMatch.js';

let games;
let calls;

function json(body, headers = {}) {
  return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json', ...headers } });
}

beforeEach(() => {
  calls = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url) => {
      const u = String(url);
      calls.push(u);
      const m = u.match(/\/api\/games\/(\d+)(?:$|\?)/);
      if (m) {
        const g = games.find((x) => x.id === Number(m[1]));
        return json({ ...g, editions: [], grabs: [], genres: [] });
      }
      if (u.includes('/api/games?')) return json(games, { 'X-Total-Count': String(games.length) });
      if (u.includes('/api/platforms')) return json([{ id: 1, slug: 'snes', name: 'Super Nintendo', short_name: 'SNES' }]);
      return json([]);
    }),
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

// Shows the address's query string, so tests can read it from the page.
function Spy() {
  return <output data-testid="search">{useLocation().search}</output>;
}
const search = () => new URLSearchParams(screen.getByTestId('search').textContent);

function open(url) {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <Routes>
        <Route
          path="/games"
          element={
            <>
              <Games />
              <Spy />
            </>
          }
        />
      </Routes>
    </MemoryRouter>,
  );
}

const game = (id, title) => ({ id, title, platform_id: 1, monitored: true, status: 'wanted', release_date: null });

describe('title matching', () => {
  it('ignores case, punctuation and a leading or trailing "The"', () => {
    expect(titleKey('The Legend of Zelda: A Link to the Past')).toBe(titleKey('legend of zelda - a link to the past'));
    expect(titleKey('Legend of Zelda, The')).toBe(titleKey('The Legend of Zelda'));
    expect(titleKey('Pokémon Red')).toBe(titleKey('Pokemon Red'));
    expect(titleKey('Super Mario Bros.')).not.toBe(titleKey('Super Mario Bros. 2'));
  });

  it('finds the single exact match only', () => {
    const list = [game(1, 'Super Metroid'), game(2, 'Super Metroid (Rev 1)')];
    expect(exactMatch(list, 'super metroid').id).toBe(1);
    expect(exactMatch([game(1, 'Tetris'), game(2, 'TETRIS')], 'Tetris')).toBe(null);
    expect(exactMatch(list, 'Metroid')).toBe(null);
  });
});

describe('/games links', () => {
  it('a Requestarr link that matches one game opens it', async () => {
    games = [game(5, 'The Legend of Zelda: A Link to the Past'), game(6, 'Zelda Something Else')];
    open('/games?platform=snes&q=Legend%20of%20Zelda%20A%20Link%20to%20the%20Past');
    await waitFor(() => expect(search().get('game')).toBe('5'));
    expect(calls.some((u) => u.includes('/api/games?') && u.includes('platform=snes') && u.includes('q=Legend'))).toBe(true);
  });

  it('several matches keep the filtered list', async () => {
    games = [game(1, 'Tetris'), game(2, 'Tetris Attack')];
    open('/games?platform=snes&q=Tetris%20A');
    expect((await screen.findAllByText('Tetris Attack')).length).toBeGreaterThan(0);
    expect(screen.getByLabelText('Filter by title').value).toBe('Tetris A');
    expect(search().get('game')).toBe(null);
  });

  it('typing keeps ?q= in the address with the platform', async () => {
    games = [game(1, 'Super Metroid')];
    open('/games?platform=snes');
    const box = await screen.findByLabelText('Filter by title');
    fireEvent.change(box, { target: { value: 'Super Metroid' } });
    const params = search();
    expect(params.get('q')).toBe('Super Metroid');
    expect(params.get('platform')).toBe('snes');
    // Typing an exact title doesn't pop the game open.
    await screen.findAllByText('Super Metroid');
    expect(params.get('game')).toBe(null);
  });
});
