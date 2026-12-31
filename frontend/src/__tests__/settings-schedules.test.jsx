import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor, cleanup, act } from '@testing-library/react';
import { MemoryRouter } from 'react-router';

import Settings from '../pages/Settings.jsx';

// Settings > Schedules saves on a tick or when the interval box loses focus.
// A tick made while that save runs isn't lost, and a refused save says why.

const LOOPS = [
  { name: 'queue_watcher', enabled: false, interval_seconds: 30, next_run_at: null, last_run: null },
];

let puts;
let answerPut;

function respond(body, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

beforeEach(() => {
  puts = [];
  answerPut = () => Promise.resolve(respond({ values: {} }));
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url, init) => {
      const path = String(url).split('?')[0];
      if (path === '/api/settings' && init?.method === 'PUT') {
        puts.push(JSON.parse(init.body).values);
        return answerPut();
      }
      if (path === '/api/system/loops') return respond(LOOPS);
      if (path === '/api/settings') return respond({ values: {} });
      return respond(path.endsWith('s') ? [] : null);
    }),
  );
  localStorage.clear();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function openSchedules() {
  render(
    <MemoryRouter>
      <Settings />
    </MemoryRouter>,
  );
  fireEvent.click(screen.getByRole('button', { name: /^Schedules$/i }));
  return screen.findByRole('checkbox');
}

describe('Settings → Schedules', () => {
  it('sends a tick made while the interval is still saving', async () => {
    const box = await openSchedules();
    let finishFirst;
    answerPut = () =>
      new Promise((resolve) => {
        finishFirst = () => resolve(respond({ values: {} }));
      });
    const interval = screen.getByRole('spinbutton');
    fireEvent.change(interval, { target: { value: '90' } });
    fireEvent.blur(interval); // the first save starts and waits
    expect(box.disabled).toBe(false);
    fireEvent.click(box); // the tick lands while it runs
    expect(puts).toHaveLength(1);
    answerPut = () => Promise.resolve(respond({ values: {} }));
    await act(async () => finishFirst());
    await waitFor(() => expect(puts).toHaveLength(2));
    expect(puts[1]['schedules.queue_watcher']).toBe('90');
    expect(puts[1]['loops.queue_watcher.enabled']).toBe('true');
  });

  it('shows why a save was refused', async () => {
    const box = await openSchedules();
    answerPut = () =>
      Promise.resolve(respond({ detail: 'This was changed at the same moment. Try again.' }, 409));
    fireEvent.click(box);
    expect(await screen.findByRole('alert')).toHaveProperty(
      'textContent',
      'This was changed at the same moment. Try again.',
    );
  });
});
