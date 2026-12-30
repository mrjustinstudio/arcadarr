import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, cleanup } from '@testing-library/react';
import { MemoryRouter } from 'react-router';

import App from '../App.jsx';
import { resetAuthForTests } from '../useAuth.js';

// An admin's page is drawn once the setup and update answers are in, so a
// banner never arrives after the page and pushes it down (Lighthouse's
// layout shift on a phone, System and Settings).

class QuietSocket {
  close() {}
  addEventListener() {}
  removeEventListener() {}
}

function json(body, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  localStorage.clear();
  resetAuthForTests();
});

describe('the admin banners', () => {
  it('come in the same drawing as the page, not after it', async () => {
    let answerWizard;
    const wizard = new Promise((resolve) => { answerWizard = resolve; });
    vi.stubGlobal('WebSocket', QuietSocket);
    vi.stubGlobal('fetch', vi.fn(async (url) => {
      const path = String(url).split('?')[0];
      if (path === '/api/security/status') return json({ auth_required: false, authenticated: true });
      if (path === '/api/system/wizard/state') return wizard;
      if (path === '/api/system/update') return json({ update_available: false });
      return json(null, 404);
    }));
    resetAuthForTests();
    render(<MemoryRouter initialEntries={['/history']}><App /></MemoryRouter>);
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByRole('main')).toBeNull();
    answerWizard(json({ completed: false }));
    expect(await screen.findByRole('main')).toBeTruthy();
    expect(screen.getByRole('region', { name: 'Setup not complete' })).toBeTruthy();
  });
});
