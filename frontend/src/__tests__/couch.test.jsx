import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor, cleanup } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router';

import Couch, { CouchLinkPage } from '../pages/Couch.jsx';
import { errorText } from '../api.js';

let routes;
let calls;

function route(method, path, body, status = 200) {
  routes.set(`${method} ${path}`, { body, status });
}

beforeEach(() => {
  routes = new Map();
  calls = [];
  vi.stubGlobal('fetch', vi.fn(async (url, init = {}) => {
    const method = init.method || 'GET';
    const path = String(url).split('?')[0];
    calls.push({ method, path, body: init.body ? JSON.parse(init.body) : undefined });
    const r = routes.get(`${method} ${path}`);
    if (!r) return new Response('null', { status: 404 });
    return new Response(JSON.stringify(r.body), { status: r.status, headers: { 'Content-Type': 'application/json' } });
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const now = new Date().toISOString();

describe('RetroCouch page', () => {
  it('shows waiting TVs, linked TVs and profiles, and approves a waiting TV', async () => {
    route('GET', '/api/couch/link/pending', [
      { code: 'ABC-DEF', device_name: 'Living room TV', platform: 'tvos', created_at: now,
        expires_at: now, expires_in: 540, client_ip: '192.168.1.50' },
    ]);
    route('GET', '/api/couch/devices', [
      { id: 1, name: 'Den TV', platform: 'tvos', linked: true, created_at: now, last_seen_at: now, last_ip: null },
    ]);
    route('GET', '/api/couch/admin/settings', { server_name: 'Living Room' });
    route('GET', '/api/couch/admin/profiles', [
      { id: 3, name: 'Kid', color: '#ff0000', avatar: '', has_pin: true, created_at: now, save_count: 2 },
    ]);
    route('POST', '/api/couch/link/approve', { ok: true, device: { id: 2, name: 'Living room TV' } });

    render(<MemoryRouter><Couch /></MemoryRouter>);
    await waitFor(() => expect(screen.getByText('Living room TV')).toBeDefined());
    expect(screen.getByText('Den TV')).toBeDefined();
    expect(screen.getByText('Kid')).toBeDefined();
    expect(screen.getByText(/PIN set · 2 saves/)).toBeDefined();
    await waitFor(() => expect(screen.getByDisplayValue('Living Room')).toBeDefined());

    fireEvent.click(screen.getByRole('button', { name: 'Approve' }));
    await waitFor(() => expect(screen.getByText(/Linked Living room TV/)).toBeDefined());
    expect(calls.find((c) => c.method === 'POST').body).toEqual({ code: 'ABC-DEF' });
  });

  it('says so when no TV is waiting', async () => {
    route('GET', '/api/couch/link/pending', []);
    route('GET', '/api/couch/devices', []);
    route('GET', '/api/couch/admin/profiles', []);
    render(<MemoryRouter><Couch /></MemoryRouter>);
    await waitFor(() => expect(screen.getByText('No TVs are waiting right now.')).toBeDefined());
    expect(screen.getByText('No TVs linked yet.')).toBeDefined();
  });
});

describe('/couch/link', () => {
  function renderLink(url) {
    return render(
      <MemoryRouter initialEntries={[url]}>
        <Routes><Route path="/couch/link" element={<CouchLinkPage />} /></Routes>
      </MemoryRouter>,
    );
  }

  it('fills in the code from the QR link and links the TV with one button', async () => {
    route('GET', '/api/couch/link/pending', [
      { code: 'ABC-DEF', device_name: 'Living room TV', expires_in: 500 },
    ]);
    route('POST', '/api/couch/link/approve', { ok: true, device: { id: 2, name: 'Living room TV' } });
    renderLink('/couch/link?code=abc-def');
    expect(screen.getByLabelText('Code on the TV').value).toBe('ABC-DEF');
    await waitFor(() => expect(screen.getByText(/wants to play games/)).toBeDefined());
    fireEvent.click(screen.getByRole('button', { name: 'Link this TV' }));
    await waitFor(() => expect(screen.getByText(/is linked/)).toBeDefined());
    expect(screen.getByRole('link', { name: 'Manage RetroCouch' })).toBeDefined();
  });

  it("shows the server's reason when the code is wrong", async () => {
    route('GET', '/api/couch/link/pending', []);
    route('POST', '/api/couch/link/approve', { detail: "That code isn't waiting. Check the TV for a new one." }, 404);
    renderLink('/couch/link?code=ZZZ-ZZZ');
    fireEvent.click(screen.getByRole('button', { name: 'Link this TV' }));
    await waitFor(() => expect(screen.getByRole('alert').textContent).toMatch(/isn't waiting/));
  });
});

describe('errorText', () => {
  it('reads the detail out of an api.js error', () => {
    expect(errorText(new Error('POST /x → 404 {"detail":"nope"}'))).toBe('nope');
    expect(errorText(new Error('POST /x → 429 '))).toMatch(/Too many/);
    expect(errorText(new Error('POST /x → 422 {"detail":[{"msg":"bad"}]}'))).toMatch(/Check/);
  });
});
