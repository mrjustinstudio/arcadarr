import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import MoveFromAppPanel from '../components/MoveFromAppPanel.jsx';

// The move panel with a fake server: a preview with one "choose one" row,
// then Confirm sends the pick and the player.

function json(body, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

const PREVIEW = {
  id: 'j1', source: 'ES-DE', phase: 'preview', done: 3, total: 3, message: '',
  summary: { already: 0, match: 1, choose: 1, new: 1, unknown: 0, with_file: 2 },
  rows: [
    { key: 'snes:./a.sfc', title: 'Made-Up Quest', system: 'snes', status: 'new', visible: true, candidates: [] },
    { key: 'snes:./b.sfc', title: 'Pretend Racer', system: 'snes', status: 'match', visible: true, candidates: [] },
    { key: 'snes:./c.sfc', title: 'Twin Name', system: 'snes', status: 'choose', visible: false,
      candidates: [{ id: 11, title: 'Twin Name' }, { id: 12, title: 'Twin Name' }] },
  ],
  leftovers: [{ title: 'Made-Up Quest', system: 'snes', what: 'rating', value: '0.8', why: 'Arcadarr has nowhere for it' }],
};

let sent = [];

function server(job) {
  sent = [];
  vi.stubGlobal('fetch', vi.fn(async (url, init = {}) => {
    const path = String(url).split('?')[0];
    if (init.method === 'POST') sent.push([path, init.body]);
    if (path === '/api/moving-over') return json({ job });
    if (path === '/api/moving-over/players') return json({ players: [{ id: 3, name: 'Sam' }] });
    if (path === '/api/moving-over/confirm') return json({ job: { ...job, phase: 'saving' } });
    return json({});
  }));
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe('Move from another app', () => {
  it('asks for a zip or a folder first', async () => {
    server(null);
    render(<MoveFromAppPanel />);
    const go = await screen.findByRole('button', { name: 'Read and preview' });
    expect(go.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText(/Or ES-DE’s folder/), { target: { value: '/esde' } });
    expect(go.disabled).toBe(false);
  });

  it('shows the preview, and Confirm sends the pick and the player', async () => {
    server(PREVIEW);
    render(<MoveFromAppPanel />);
    expect(await screen.findByText(/1 will be added/)).toBeDefined();
    expect(screen.getByText(/didn’t come across/)).toBeDefined();
    fireEvent.change(screen.getByLabelText('Which game is Twin Name?'), { target: { value: '12' } });
    await screen.findByRole('option', { name: 'Sam' });
    fireEvent.change(screen.getByLabelText(/Play counts go to/), { target: { value: '3' } });
    fireEvent.click(screen.getByRole('button', { name: 'Confirm' }));
    await waitFor(() => expect(sent.some(([p]) => p === '/api/moving-over/confirm')).toBe(true));
    const body = JSON.parse(sent.find(([p]) => p === '/api/moving-over/confirm')[1]);
    expect(body).toEqual({ monitor: false, choices: { 'snes:./c.sfc': 12 }, player: { id: 3 } });
  });

  it('RomM asks for its address and a token, and sends them once', async () => {
    server(null);
    render(<MoveFromAppPanel />);
    fireEvent.click(await screen.findByLabelText('RomM'));
    const go = screen.getByRole('button', { name: 'Read and preview' });
    expect(go.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText(/RomM’s address/), { target: { value: 'http://romm.test' } });
    const token = screen.getByLabelText(/RomM client token/);
    expect(token.type).toBe('password');
    fireEvent.change(token, { target: { value: 'made-up-token' } });
    fireEvent.click(go);
    await waitFor(() => expect(sent.some(([p]) => p === '/api/moving-over/romm')).toBe(true));
    const body = JSON.parse(sent.find(([p]) => p === '/api/moving-over/romm')[1]);
    expect(body).toEqual({ address: 'http://romm.test', token: 'made-up-token', rom_dir: null });
  });
});
