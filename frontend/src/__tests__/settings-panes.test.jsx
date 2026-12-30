import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor, cleanup, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';

import Settings from '../pages/Settings.jsx';

// Per-test fetch stub keyed on path. ANY request hitting an unknown
// path returns 404 — that ensures we notice when a pane starts
// pulling a new endpoint we forgot to mock.

let routes;

function route(path, body, init = {}) {
  routes.set(path, { body, init });
}

function mockFetch() {
  return vi.fn(async (url) => {
    const path = (typeof url === 'string' ? url : url.toString()).split('?')[0];
    const r = routes.get(path);
    if (!r) {
      return new Response('null', { status: 404 });
    }
    return new Response(JSON.stringify(r.body), {
      status: r.init?.status ?? 200,
      headers: { 'Content-Type': 'application/json' },
    });
  });
}

beforeEach(() => {
  routes = new Map();
  // Settings hits these on first mount regardless of pane.
  route('/api/settings', { values: {} });
  route('/api/indexers', []);
  route('/api/indexers/cardigann/errors', []);
  route('/api/quality', []);
  route('/api/quality-presets', []);
  route('/api/metadata/providers', []);
  route('/api/download-clients', []);
  route('/api/system/dats', []);
  route('/api/system/dats/sources', []);
  route('/api/platforms', []);
  route('/api/monitor-rules', []);
  route('/api/webhooks', []);
  vi.stubGlobal('fetch', mockFetch());
  // Theme hook reads localStorage; reset so tests don't drift.
  localStorage.clear();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});


describe('Settings → Indexers (Federated registry section)', () => {
  it('renders the federation section with the registry URL field', async () => {
    route('/api/federation/registry-url', {
      url: 'https://example.com/registry.json',
      default: 'https://example.com/default.json',
    });

    render(
      <MemoryRouter>
        <Settings />
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole('button', { name: /^Indexers$/i }));

    await waitFor(() => {
      expect(screen.getByText(/Federated registry/i)).toBeDefined();
    });
    expect(screen.getByRole('button', { name: /^Browse$/i })).toBeDefined();
  });
});


describe('Settings → Discovery (Monitor Rules)', () => {
  it('renders the Monitor Rules empty state when no rules exist', async () => {
    render(
      <MemoryRouter>
        <Settings />
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole('button', { name: /^Discovery$/i }));

    await waitFor(() => {
      expect(screen.getByText(/Monitor rules/i)).toBeDefined();
    });
    expect(screen.getByText(/No rules yet/i)).toBeDefined();
    // Kind dropdown options.
    expect(screen.getByRole('combobox', { name: 'Rule type' })).toBeDefined();
  });

  it('renders existing rules in a list', async () => {
    route('/api/monitor-rules', [
      { id: 1, kind: 'developer', value: 'Squaresoft' },
      { id: 2, kind: 'genre', value: 'RPG' },
    ]);

    render(
      <MemoryRouter>
        <Settings />
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole('button', { name: /^Discovery$/i }));

    await waitFor(() => {
      expect(screen.getByText(/Squaresoft/i)).toBeDefined();
    });
    expect(screen.getByText(/RPG/i)).toBeDefined();
  });
});


describe('Settings → Integrations (RetroAchievements + Webhooks)', () => {
  it('renders both sub-sections', async () => {
    render(
      <MemoryRouter>
        <Settings />
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole('button', { name: /^Integrations$/i }));

    await waitFor(() => {
      // The h2 inside the RetroAchievements sub-section.
      expect(screen.getByRole('heading', { name: /^RetroAchievements$/ })).toBeDefined();
    });
    expect(screen.getByRole('heading', { name: /^Incoming webhooks$/ })).toBeDefined();
  });

  it('renders configured webhooks', async () => {
    route('/api/webhooks', [
      {
        id: 9, name: 'nightly-grab', action: 'run_grab_sweep',
        enabled: true, token: 'tok-XXXX', call_count: 3,
        last_called_at: '2026-04-01T00:00:00Z',
      },
    ]);

    render(
      <MemoryRouter>
        <Settings />
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole('button', { name: /^Integrations$/i }));

    await waitFor(() => {
      expect(screen.getByText(/nightly-grab/i)).toBeDefined();
    });
    // The action also appears in the create-form dropdown — pick the
    // configured-row instance specifically (the only one with " · 3 calls").
    expect(screen.getByText(/3 calls/i)).toBeDefined();
    // Token is hidden by default; reveal button exists.
    expect(screen.getByRole('button', { name: /^Reveal$/i })).toBeDefined();
  });
});


describe('Settings → Maintenance (Lists + Gamelist export + Post-import hook)', () => {
  it('renders the recycle bin folder from settings', async () => {
    route('/api/settings', { values: { 'library.recycle_bin': '/recycle/arcadarr' } });
    render(
      <MemoryRouter>
        <Settings />
      </MemoryRouter>,
    );
    fireEvent.click(screen.getByRole('button', { name: /^Maintenance$/i }));
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Recycle bin' })).toBeDefined();
      expect(screen.getByDisplayValue('/recycle/arcadarr')).toBeDefined();
    });
  });

  it('renders the gamelist export buttons for populated platforms', async () => {
    route('/api/platforms', [
      { id: 1, slug: 'snes', name: 'SNES', short_name: 'SNES',
        enabled: true, game_count: 12 },
      { id: 2, slug: 'n64', name: 'Nintendo 64', short_name: 'N64',
        enabled: true, game_count: 0 },
    ]);

    render(
      <MemoryRouter>
        <Settings />
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole('button', { name: /^Maintenance$/i }));

    await waitFor(() => {
      expect(screen.getByText(/EmulationStation gamelist export/i)).toBeDefined();
    });

    // SNES button visible, N64 hidden (game_count=0).
    expect(screen.getByText('SNES')).toBeDefined();
    expect(screen.queryByText('N64')).toBeNull();
  });

  it('renders the post-import hook editor', async () => {
    render(
      <MemoryRouter>
        <Settings />
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole('button', { name: /^Maintenance$/i }));

    await waitFor(() => {
      expect(screen.getByText(/Post-import trigger file/i)).toBeDefined();
    });
    expect(screen.getByPlaceholderText(/srm-watch/i)).toBeDefined();
  });

  it('renders the lists import/export panel', async () => {
    render(
      <MemoryRouter>
        <Settings />
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole('button', { name: /^Maintenance$/i }));

    await waitFor(() => {
      expect(screen.getByText(/Lists import \/ export/i)).toBeDefined();
    });
    expect(screen.getByRole('link', { name: /Export JSON$/i })).toBeDefined();
    expect(screen.getByRole('link', { name: /Export CSV/i })).toBeDefined();
  });
});


describe('Settings → Download Clients (Download handling)', () => {
  it('shows the stalled-hours box and the seeding fields only when turned on', async () => {
    route('/api/settings', { values: { 'download_care.stalled_hours': '8' } });
    render(
      <MemoryRouter>
        <Settings />
      </MemoryRouter>,
    );
    fireEvent.click(screen.getByRole('button', { name: /^Download Clients$/i }));
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Download handling' })).toBeDefined();
      expect(screen.getByDisplayValue('8')).toBeDefined();
    });
    expect(screen.queryByText(/Public sites: seed ratio/i)).toBeNull();
    fireEvent.click(screen.getByLabelText(/Set seeding goals per torrent/i));
    expect(screen.getByText(/Public sites: seed ratio/i)).toBeDefined();
  });
});


describe('Settings → Appearance (Reading font)', () => {
  it("starts on the device's own font, like the other apps, and remembers a new choice", async () => {
    document.documentElement.removeAttribute('data-font');
    render(
      <MemoryRouter>
        <Settings />
      </MemoryRouter>,
    );
    const section = screen.getByRole('region', { name: 'Reading font' });
    const standard = within(section).getByRole('button', { name: /^Standard/ });
    expect(standard.getAttribute('aria-pressed')).toBe('true');
    await waitFor(() => expect(document.documentElement.getAttribute('data-font')).toBe('system'));
    expect(within(section).getAllByRole('button')).toHaveLength(6);

    fireEvent.click(within(section).getByRole('button', { name: /^Clean/ }));
    await waitFor(() => expect(document.documentElement.getAttribute('data-font')).toBe('clean'));
    expect(localStorage.getItem('arcadarr-font')).toBe('clean');
    expect(within(section).getByRole('button', { name: /^Clean/ }).getAttribute('aria-pressed')).toBe('true');
    expect(standard.getAttribute('aria-pressed')).toBe('false');
  });

  it('keeps the arcade look for anyone who picks it', async () => {
    localStorage.setItem('arcadarr-font', 'arcade');
    render(
      <MemoryRouter>
        <Settings />
      </MemoryRouter>,
    );
    const section = screen.getByRole('region', { name: 'Reading font' });
    expect(within(section).getByRole('button', { name: /^Arcade/ }).getAttribute('aria-pressed')).toBe('true');
    await waitFor(() => expect(document.documentElement.getAttribute('data-font')).toBe('arcade'));
  });
});

describe('Settings → Metadata (Box art from IGDB)', () => {
  it('shows how many games lack art and starts the lookup', async () => {
    route('/api/metadata/box-art', {
      ready: true, running: false, missing: 22164, screenshots: 7414, unchecked: 22164,
      checked: 0, total: 0, found: 0, started_at: null, finished_at: null, error: null,
    });
    render(
      <MemoryRouter>
        <Settings />
      </MemoryRouter>,
    );
    fireEvent.click(screen.getByRole('button', { name: /^Metadata$/i }));

    const panel = await screen.findByRole('region', { name: 'Box art from IGDB' });
    expect(within(panel).getByText(/22,164 games have no box art/)).toBeDefined();
    expect(within(panel).getByText(/7,414 of them show a screenshot/)).toBeDefined();
    const find = within(panel).getByRole('button', { name: /Find box art \(22,164 to check\)/ });

    route('/api/metadata/box-art', {
      ready: true, running: true, missing: 22164, unchecked: 22164,
      stage: 'Commodore 64, 1 of 34',
      checked: 40, total: 22164, found: 12, started_at: 'now', finished_at: null, error: null,
    });
    fireEvent.click(find);
    await waitFor(() => {
      expect(within(panel).getByRole('status').textContent).toBe(
        'Looking up Commodore 64, 1 of 34. 40 of 22,164 games checked, 12 covers found.',
      );
    });
    const posted = fetch.mock.calls.find(([url, init]) => url === '/api/metadata/box-art' && init?.method === 'POST');
    expect(JSON.parse(posted[1].body)).toEqual({ retry: false });
    expect(find.disabled).toBe(true);
    expect(within(panel).getByRole('progressbar', { name: 'Games checked' }).value).toBe(40);
  });

  it('says so when a run found nothing at all', async () => {
    route('/api/metadata/box-art', {
      ready: true, running: false, missing: 20082, unchecked: 20082,
      checked: 20082, total: 20082, found: 0, started_at: 'a', finished_at: 'b', error: null,
      warning: 'No covers found for any of 20,082 games. Something is wrong: see the log.',
    });
    render(
      <MemoryRouter>
        <Settings />
      </MemoryRouter>,
    );
    fireEvent.click(screen.getByRole('button', { name: /^Metadata$/i }));
    const panel = await screen.findByRole('region', { name: 'Box art from IGDB' });
    expect(within(panel).getByRole('alert').textContent).toMatch(/No covers found for any of 20,082 games/);
  });

  it('asks for the IGDB key before it can run', async () => {
    route('/api/metadata/box-art', {
      ready: false, running: false, missing: 5, unchecked: 5,
      checked: 0, total: 0, found: 0, started_at: null, finished_at: null, error: null,
    });
    render(
      <MemoryRouter>
        <Settings />
      </MemoryRouter>,
    );
    fireEvent.click(screen.getByRole('button', { name: /^Metadata$/i }));
    const panel = await screen.findByRole('region', { name: 'Box art from IGDB' });
    expect(within(panel).getByText(/Add the IGDB Client ID and Client secret above/)).toBeDefined();
    expect(within(panel).getByRole('button', { name: /Find box art/ }).disabled).toBe(true);
  });
});


describe('Settings → Indexers (Test checks what is typed)', () => {
  it('sends the typed URL with the test, without saving first', async () => {
    route('/api/federation/registry-url', { url: '', default: '' });
    route('/api/indexers/test/prowlarr', { ok: true, message: 'Connected' });
    render(
      <MemoryRouter>
        <Settings />
      </MemoryRouter>,
    );
    fireEvent.click(screen.getByRole('button', { name: /^Indexers$/i }));
    await screen.findByText(/Federated registry/i);
    await new Promise((r) => setTimeout(r, 50)); // let the saved settings fill the form first
    fireEvent.change(screen.getByPlaceholderText('http://prowlarr.local:9696'), {
      target: { value: 'http://typed.example:9696' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Test connection' }));
    expect(await screen.findByText('Connected')).toBeDefined();

    const calls = fetch.mock.calls.map(([url, init]) => ({ url: String(url), init }));
    const test = calls.find((c) => c.url.includes('/api/indexers/test/prowlarr'));
    expect(JSON.parse(test.init.body).values['indexers.prowlarr.url']).toBe('http://typed.example:9696');
    expect(calls.some((c) => c.url.startsWith('/api/settings') && c.init?.method === 'PUT')).toBe(false);
  });
});
