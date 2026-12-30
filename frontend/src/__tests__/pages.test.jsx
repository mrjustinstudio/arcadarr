import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor, cleanup } from '@testing-library/react';
import { MemoryRouter } from 'react-router';

import Collections from '../pages/Collections.jsx';
import Franchises from '../pages/Franchises.jsx';
import Wizard from '../pages/Wizard.jsx';
import Logs from '../pages/Logs.jsx';
import Activity from '../pages/Activity.jsx';
import Games from '../pages/Games.jsx';
import Completeness, { completenessPath } from '../components/Completeness.jsx';
import AddGameModal from '../components/AddGameModal.jsx';

// ---------- fetch stub ----------
//
// All three pages drive themselves off `useFetch(path)`, which calls
// the global fetch. Provide a per-path responder that returns fixed
// JSON; tests opt in to specific paths via `route()`.

let routes;

function route(path, body, init = {}) {
  routes.set(path, { body, init });
}

function mockFetch() {
  return vi.fn(async (url) => {
    const u = typeof url === 'string' ? url : url.toString();
    const path = u.split('?')[0];
    const r = routes.get(path);
    if (!r) {
      return new Response('null', { status: 404 });
    }
    return new Response(JSON.stringify(r.body), {
      status: r.init?.status ?? 200,
      headers: { 'Content-Type': 'application/json', ...r.init?.headers },
    });
  });
}

beforeEach(() => {
  routes = new Map();
  vi.stubGlobal('fetch', mockFetch());
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});


// ---------- Collections ----------


describe('Collections page', () => {
  it('shows empty state when no collections exist', async () => {
    route('/api/collections', []);
    render(
      <MemoryRouter>
        <Collections />
      </MemoryRouter>,
    );
    expect(await screen.findByText(/Operator-curated groupings/i)).toBeDefined();
    expect(await screen.findByText(/No collections yet/i)).toBeDefined();
  });

  it('renders collection list when populated', async () => {
    route('/api/collections', [
      { id: 1, slug: 'jrpg', name: 'JRPGs', game_count: 12 },
      { id: 2, slug: 'goty', name: 'GOTY 2025', game_count: 0 },
    ]);
    render(
      <MemoryRouter>
        <Collections />
      </MemoryRouter>,
    );
    expect(await screen.findByText('JRPGs')).toBeDefined();
    expect(await screen.findByText(/12 games/)).toBeDefined();
    expect(await screen.findByText('GOTY 2025')).toBeDefined();
  });
});


// ---------- Franchises ----------


describe('Franchises page', () => {
  it('shows empty state when none exist', async () => {
    route('/api/franchises', []);
    render(
      <MemoryRouter>
        <Franchises />
      </MemoryRouter>,
    );
    expect(await screen.findByText(/auto-populated from IGDB/i)).toBeDefined();
    expect(await screen.findByText(/No franchises yet/i)).toBeDefined();
  });

  it('renders franchises with member counts', async () => {
    route('/api/franchises', [
      { id: 7, slug: 'castlevania', name: 'Castlevania', game_count: 8, igdb_id: 42 },
    ]);
    render(
      <MemoryRouter>
        <Franchises />
      </MemoryRouter>,
    );
    expect(await screen.findByText('Castlevania')).toBeDefined();
    expect(await screen.findByText(/8 games/)).toBeDefined();
    expect(await screen.findByText(/IGDB 42/)).toBeDefined();
  });
});


// ---------- Wizard ----------


describe('AddGameModal', () => {
  it('does not render when closed', () => {
const { container } = render(
      <MemoryRouter>
        <AddGameModal open={false} onClose={() => {}} />
      </MemoryRouter>,
    );
    // Closed → returns null → no dialog in the document.
    expect(container.querySelector('[role="dialog"]')).toBeNull();
  });

  it('renders both tabs and shows search by default', async () => {
    route('/api/platforms', [
      { id: 1, slug: 'snes', name: 'Super Nintendo', short_name: 'SNES' },
    ]);

render(
      <MemoryRouter>
        <AddGameModal open={true} onClose={() => {}} />
      </MemoryRouter>,
    );
    expect(screen.getByRole('dialog', { name: /add game/i })).toBeDefined();
    expect(screen.getByRole('button', { name: /^From metadata$/i })).toBeDefined();
    expect(screen.getByRole('button', { name: /^Manual$/i })).toBeDefined();
    expect(screen.getByPlaceholderText(/title…/i)).toBeDefined();
  });

  it('switches to manual tab and surfaces the platform select', async () => {
    route('/api/platforms', [
      { id: 1, slug: 'snes', name: 'Super Nintendo', short_name: 'SNES' },
    ]);

render(
      <MemoryRouter>
        <AddGameModal open={true} onClose={() => {}} />
      </MemoryRouter>,
    );
    fireEvent.click(screen.getByRole('button', { name: /^Manual$/i }));
    await waitFor(() => {
      expect(screen.getByText(/no provider returns/i)).toBeDefined();
    });
    expect(screen.getByText(/Choose a platform/i)).toBeDefined();
  });
});


describe('Setup wizard', () => {
  it('renders the welcome step and advances on Next', async () => {
    route('/api/system/wizard/presets', [
      { id: 'no-intro', name: 'No-Intro standard', description: 'desc',
        template: '{platform_folder}/{title}' },
    ]);
    route('/api/metadata/providers', []);
    route('/api/indexers', []);
    route('/api/download-clients', []);
    route('/api/quality', []);
    route('/api/system/dats', []);

    render(
      <MemoryRouter>
        <Wizard />
      </MemoryRouter>,
    );

    expect(await screen.findByText(/Welcome to Arcadarr/i)).toBeDefined();

    fireEvent.click(screen.getByRole('button', { name: /^Next$/i }));

    // Step 2 is Device profile — its blurb is unique to that step.
    await waitFor(() => {
      expect(screen.getByText(/Pick a folder layout/i)).toBeDefined();
    });

    // Preset radio rendered.
    expect(screen.getByText(/No-Intro standard/i)).toBeDefined();
  });
});


// ---------- Logs ----------

describe('Logs', () => {
  it('lists log lines with their level and short component name', async () => {
    route('/api/system/logs', {
      entries: [
        { id: 2, time: '2026-12-10T22:00:00.000+00:00', level: 'ERROR',
          logger: 'arcadarr.services.grab_sweep', message: 'grab failed apikey=***',
          exception: 'Traceback: boom' },
        { id: 1, time: '2026-12-10T21:59:00.000+00:00', level: 'INFO',
          logger: 'arcadarr.services.queue_watcher', message: 'imported Mario', exception: null },
      ],
      has_more: false, kept: 2, capacity: 5000,
      counts: { DEBUG: 0, INFO: 1, WARNING: 0, ERROR: 1, CRITICAL: 0 }, files_on: true,
    });
    route('/api/system/logs/files', { folder: '/data/logs', files: [
      { name: 'arcadarr.log', size: 2048, modified: '2026-12-10T22:00:00+00:00' },
    ] });
    render(<MemoryRouter><Logs /></MemoryRouter>);
    await waitFor(() => expect(screen.getByText('grab failed apikey=***')).toBeDefined());
    expect(screen.getByText('imported Mario')).toBeDefined();
    expect(screen.getByText('grab_sweep')).toBeDefined();
    fireEvent.click(screen.getByRole('button', { name: 'Details' }));
    expect(screen.getByText('Traceback: boom')).toBeDefined();
    await waitFor(() => expect(screen.getByText('arcadarr.log')).toBeDefined());
  });
});


// ---------- Activity blocklist ----------

describe('Activity blocklist', () => {
  it('lists blocklisted releases', async () => {
    route('/api/queue', { client: 'qbittorrent', items: [] });
    route('/api/blocklist', [
      { id: 7, game_id: 1, game_title: 'Mario', release_title: 'Mario (USA) [b1]',
        indexer_name: 'pubix', reason: 'No download progress for 6 hours',
        created_at: '2026-12-10T22:00:00' },
    ]);
    render(<MemoryRouter><Activity /></MemoryRouter>);
    await waitFor(() => expect(screen.getByText('Mario (USA) [b1]')).toBeDefined());
    expect(screen.getByRole('button', { name: 'Remove' })).toBeDefined();
  });
});


// ---------- Completeness ----------

describe('Completeness', () => {
  it('builds the query from regions and kinds', () => {
    expect(completenessPath('n64', new Set(), new Set(), true)).toBe('/api/platforms/n64/completeness');
    expect(completenessPath('n64', new Set(['Japan', 'Korea']), new Set(['beta']), false)).toBe(
      '/api/platforms/n64/completeness?regions=Japan%2CKorea&include=beta&world_counts=false',
    );
  });

  it('shows region chips, kind toggles and the missing list', async () => {
    route('/api/platforms/n64/completeness', {
      platform: 'n64', dats: ['Nintendo - Nintendo 64 (BigEndian)'],
      regions: [{ region: 'USA', total: 2 }, { region: 'Japan', total: 3 }, { region: 'Korea', total: 1 }],
      kinds: [{ kind: 'beta', label: 'Betas and prototypes', total: 1 }],
      selected_regions: [], included: [], world_counts: true,
      total: 3, owned: 1, wanted: 1, missing: 1,
      items: [
        { title: 'Super Mario 64', regions: ['USA'], names: ['Super Mario 64 (USA)'], kinds: [], status: 'owned', game_id: 1 },
        { title: 'Sin and Punishment', regions: ['Japan'], names: ['Sin and Punishment (Japan)'], kinds: [], status: 'missing', game_id: null },
        { title: 'Wave Race 64', regions: ['Korea'], names: ['Wave Race 64 (Korea)'], kinds: [], status: 'wanted', game_id: 2 },
      ],
    });
    render(<MemoryRouter><Completeness platform={{ slug: 'n64', name: 'Nintendo 64' }} onClose={() => {}} /></MemoryRouter>);
    await waitFor(() => expect(screen.getByText('Sin and Punishment')).toBeDefined());
    expect(screen.getByRole('button', { name: /Korea/ })).toBeDefined();
    expect(screen.getByLabelText(/Betas and prototypes/)).toBeDefined();
    // Missing is the default view.
    expect(screen.queryByText('Super Mario 64')).toBeNull();
    expect(screen.getByRole('button', { name: /Want all missing shown \(1\)/ })).toBeDefined();
    fireEvent.click(screen.getByRole('button', { name: 'All' }));
    expect(screen.getByText('Super Mario 64')).toBeDefined();
  });
});


// ---------- Games: how many ----------


describe('Games page count', () => {
  const some = Array.from({ length: 60 }, (_, i) => ({ id: i + 1, title: `Game ${i}`, platform_id: 1, status: 'owned' }));

  it('says how many there are in all, not how many are on this page', async () => {
    route('/api/platforms', [{ id: 1, slug: 'amiga', short_name: 'Amiga', name: 'Amiga' }]);
    route('/api/games', some, { headers: { 'X-Total-Count': '1031' } });
    render(
      <MemoryRouter initialEntries={['/games?platform=amiga']}>
        <Games />
      </MemoryRouter>,
    );
    expect(await screen.findByText('1,031 titles')).toBeDefined();
    expect(screen.getByText('Page 1 of 18')).toBeDefined();
    expect(fetch.mock.calls.some(([u]) => String(u).includes('platform=amiga'))).toBe(true);
    // The system is chosen with the Systems button, at the top of the page.
    expect(screen.queryByLabelText('Platform')).toBeNull();
  });

  it('has no next page after the last one', async () => {
    route('/api/platforms', []);
    route('/api/games', some, { headers: { 'X-Total-Count': '60' } });
    render(<MemoryRouter><Games /></MemoryRouter>);
    expect(await screen.findByText('60 titles')).toBeDefined();
    expect(screen.getByText('Page 1 of 1')).toBeDefined();
    expect(screen.getByRole('button', { name: 'Next' }).disabled).toBe(true);
  });
});


// ---------- Games: Multi-disc filter ----------


describe('Games page multi-disc filter', () => {
  it('asks the server for multi-disc games only and shows their disc count', async () => {
    route('/api/platforms', [{ id: 1, slug: 'c64', short_name: 'C64' }]);
    route('/api/games', [
      { id: 5, title: '0 Grad Nord', slug: '0-grad-nord', platform_id: 1, monitored: false, status: 'owned', disc_count: 5 },
    ]);
    render(
      <MemoryRouter>
        <Games />
      </MemoryRouter>,
    );
    expect(await screen.findByText('5 discs')).toBeDefined();
    fireEvent.click(screen.getByRole('button', { name: 'Filter' }));
    fireEvent.click(screen.getByRole('menuitemcheckbox', { name: 'Several discs' }));
    await waitFor(() => {
      const urls = fetch.mock.calls.map((c) => String(c[0]));
      expect(urls.some((u) => u.startsWith('/api/games?') && u.includes('multi_disc=true'))).toBe(true);
    });
  });
});

describe('Games page toolbar', () => {
  function showGames() {
    route('/api/platforms', [{ id: 1, slug: 'snes', short_name: 'SNES', name: 'Super Nintendo' }]);
    route('/api/games', [
      { id: 7, title: 'Fixture Quest', slug: 'fixture-quest', platform_id: 1, monitored: true, status: 'owned',
        release_date: '1994-03-01', description: 'A made-up adventure.' },
    ]);
    render(
      <MemoryRouter>
        <Games />
      </MemoryRouter>,
    );
  }

  it('switches to Overview and Table, and keeps the choice for next time', async () => {
    localStorage.removeItem('arcadarr.games.view');
    showGames();
    await screen.findAllByText('Fixture Quest');
    fireEvent.click(screen.getByRole('button', { name: 'View' }));
    fireEvent.click(screen.getByRole('menuitemradio', { name: 'Overview' }));
    expect(await screen.findByText('A made-up adventure.')).toBeDefined();
    fireEvent.click(screen.getByRole('button', { name: 'View' }));
    fireEvent.click(screen.getByRole('menuitemradio', { name: 'Table' }));
    expect(await screen.findByRole('columnheader', { name: 'System' })).toBeDefined();
    expect(screen.getByRole('cell', { name: 'Super Nintendo' })).toBeDefined();
    expect(JSON.parse(localStorage.getItem('arcadarr.games.view'))).toBe('table');
    localStorage.removeItem('arcadarr.games.view');
  });

  it('asks the server to sort, so paging follows the order', async () => {
    localStorage.removeItem('arcadarr.games.sort');
    showGames();
    await screen.findAllByText('Fixture Quest');
    fireEvent.click(screen.getByRole('button', { name: 'Sort' }));
    fireEvent.click(screen.getByRole('menuitemradio', { name: 'Date added' }));
    await waitFor(() => {
      const urls = fetch.mock.calls.map((c) => String(c[0]));
      expect(urls.some((u) => u.startsWith('/api/games?') && u.includes('sort=added'))).toBe(true);
    });
    localStorage.removeItem('arcadarr.games.sort');
  });

  it('Esc closes a menu and gives focus back to its button', async () => {
    showGames();
    await screen.findAllByText('Fixture Quest');
    const view = screen.getByRole('button', { name: 'View' });
    fireEvent.click(view);
    const menu = screen.getByRole('menu', { name: 'View' });
    fireEvent.keyDown(menu, { key: 'Escape' });
    expect(screen.queryByRole('menu')).toBeNull();
    expect(document.activeElement).toBe(view);
  });
});
