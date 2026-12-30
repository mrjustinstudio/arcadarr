import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, cleanup, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router';

import UpdateBanner from '../components/UpdateBanner.jsx';
import { resetAuthForTests } from '../useAuth.js';

function serve(body, status = { auth_required: false }) {
  const asked = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url) => {
      const path = String(url).split('?')[0];
      asked.push(path);
      const answer = path === '/api/security/status' ? status : body;
      return new Response(JSON.stringify(answer), { status: 200, headers: { 'Content-Type': 'application/json' } });
    }),
  );
  return asked;
}

beforeEach(() => {
  localStorage.clear();
  resetAuthForTests();
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const AVAILABLE = {
  enabled: true,
  current: '0.11.0',
  latest: 'v0.12.0',
  update_available: true,
  url: 'https://example.test/releases/tag/v0.12.0',
};

describe('UpdateBanner', () => {
  it("shows the new version with What's new opening System > Updates", async () => {
    serve(AVAILABLE);
    render(<MemoryRouter><UpdateBanner /></MemoryRouter>);
    expect(await screen.findByText('Arcadarr 0.12.0 is out.')).toBeTruthy();
    expect(screen.getByRole('link', { name: "What's new" }).getAttribute('href')).toBe('/system?tab=Updates');
  });

  it('stays hidden for that version once dismissed', async () => {
    serve(AVAILABLE);
    render(<MemoryRouter><UpdateBanner /></MemoryRouter>);
    fireEvent.click(await screen.findByRole('button', { name: /Hide the notice/ }));
    expect(screen.queryByText(/is out/)).toBeNull();
    expect(localStorage.getItem('arcadarr-update-dismissed')).toBe('v0.12.0');
  });

  it("doesn't ask at all for a User (the check is an admin's)", async () => {
    const asked = serve(AVAILABLE, { auth_required: true, authenticated: true, user: { name: 'kim', role: 'user' } });
    const { container } = render(<MemoryRouter><UpdateBanner /></MemoryRouter>);
    await waitFor(() => expect(asked).toContain('/api/security/status'));
    await new Promise((r) => setTimeout(r, 20));
    expect(asked).not.toContain('/api/system/update');
    expect(container.textContent).toBe('');
  });

  it('shows nothing when up to date', async () => {
    serve({ ...AVAILABLE, update_available: false });
    const { container } = render(<MemoryRouter><UpdateBanner /></MemoryRouter>);
    await new Promise((r) => setTimeout(r, 20));
    expect(container.textContent).toBe('');
  });
});
