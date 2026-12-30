import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, cleanup } from '@testing-library/react';
import { MemoryRouter } from 'react-router';

import { LibraryOrganizeSection } from '../pages/Settings.jsx';

function json(body) {
  return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } });
}

beforeEach(() => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url) => {
      const u = String(url);
      if (u.endsWith('/api/settings')) {
        return json({
          values: { 'library.organize': 'false' },
          env_controlled: { 'library.organize': 'ARCADARR_LIBRARY_ORGANIZE' },
        });
      }
      return json({});
    }),
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe('Settings > Maintenance > Library', () => {
  it('shows when ARCADARR_LIBRARY_ORGANIZE controls the checkbox, and locks it', async () => {
    render(
      <MemoryRouter>
        <LibraryOrganizeSection />
      </MemoryRouter>,
    );
    const note = await screen.findByText(/Set by the environment \(ARCADARR_LIBRARY_ORGANIZE=false\)/);
    expect(note).toBeTruthy();
    const box = screen.getByRole('checkbox', { name: 'File imports into the library' });
    expect(box.checked).toBe(false);
    expect(box.disabled).toBe(true);
  });
});
