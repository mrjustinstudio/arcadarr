// System > Updates: every version with its notes and "You're on this one".
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, cleanup } from '@testing-library/react';
import { MemoryRouter } from 'react-router';

import SystemUpdates from '../pages/SystemUpdates.jsx';
import ReleaseNotes from '../components/ReleaseNotes.jsx';

function serve(body) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })),
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const BODY = {
  enabled: true,
  current: '0.11.0',
  error: false,
  releases_url: 'https://example.test/releases',
  releases: [
    { version: '0.12.0', tag: 'v0.12.0', newer: true, notes: '## Fixed\n- Faster **imports**', url: 'https://example.test/v0.12.0', published_at: '2026-12-20T00:00:00Z' },
    { version: '0.11.0', tag: 'v0.11.0', notes: '- First public release', url: 'https://example.test/v0.11.0', published_at: '2026-12-01T00:00:00Z' },
  ],
};

function show() {
  return render(<MemoryRouter><SystemUpdates /></MemoryRouter>);
}

describe('System > Updates', () => {
  it('lists versions with notes, marks the installed one and says how to update', async () => {
    serve(BODY);
    show();
    expect(await screen.findByText('Arcadarr 0.12.0 is out')).toBeTruthy();
    expect(screen.getByText("You're on this one").closest('article').getAttribute('aria-label')).toBe('Arcadarr 0.11.0');
    expect(screen.getByText('New')).toBeTruthy();
    expect(screen.getByText('imports').tagName).toBe('STRONG');
    expect(screen.getByText(/docker compose pull arcadarr/)).toBeTruthy();
    expect(screen.getByText(/never updates itself/)).toBeTruthy();
  });

  it('says up to date when on the newest', async () => {
    serve({ ...BODY, current: '0.12.0', releases: BODY.releases.map((r) => ({ ...r, newer: false })) });
    show();
    expect(await screen.findByText("You're up to date")).toBeTruthy();
    expect(screen.queryByText('New')).toBeNull();
  });

  it('with the check off, offers to turn it on (grey, not an error)', async () => {
    serve({ ...BODY, enabled: false, releases: [] });
    show();
    expect(await screen.findByText('The update check is off')).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Turn it on' }).getAttribute('href')).toBe('/settings?section=about');
  });
});

describe('release notes', () => {
  it('never turns notes into HTML, and links only to http(s)', () => {
    render(<ReleaseNotes text={'<img src=x onerror=alert(1)> [ok](https://example.test) [bad](javascript:alert(1))'} />);
    expect(document.querySelector('img')).toBeNull();
    expect(screen.getByRole('link', { name: 'ok' }).getAttribute('href')).toBe('https://example.test');
    expect(screen.queryByRole('link', { name: 'bad' })).toBeNull();
  });
});
