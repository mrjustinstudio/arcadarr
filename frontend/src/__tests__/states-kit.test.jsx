// The shared page states (DESIGN-RULES A3) and the confirm dialog (A4).
import { describe, it, expect, vi, afterEach } from 'vitest';
import { act, render, screen, fireEvent, waitFor, cleanup, renderHook } from '@testing-library/react';
import { MemoryRouter } from 'react-router';

import { ErrorState, LoadingShimmer, NotSetUp, STILL_WORKING_MS } from '../components/EmptyState.jsx';
import { ConfirmHost } from '../components/ConfirmDialog.jsx';
import { ToastHost } from '../components/Toasts.jsx';
import ConnectionBanner from '../components/ConnectionBanner.jsx';
import { chooseDialog, confirmDialog, _reset as resetDialogs } from '../confirm.js';
import { toast } from '../toast.js';
import { TOAST_MS } from '../toast.js';
import { _reset as resetConnection, isOffline, reportTrouble } from '../connection.js';
import { describeError, getJSON } from '../api.js';
import { useFetch } from '../useFetch.js';

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  resetDialogs();
  resetConnection();
  toast._clear();
});

describe('loading placeholders', () => {
  it('pulse in shapes, then add "Still working…" after 5 seconds', () => {
    vi.useFakeTimers();
    render(<LoadingShimmer variant="cards" count={3} />);
    expect(screen.getByRole('status').getAttribute('aria-busy')).toBe('true');
    expect(screen.queryByText('Loading…')).toBeNull();
    expect(screen.queryByText('Still working…')).toBeNull();
    act(() => vi.advanceTimersByTime(STILL_WORKING_MS));
    expect(screen.getByText('Still working…')).toBeTruthy();
  });
});

describe('error card', () => {
  it('shows a plain sentence, Try again, and the raw text only under Show details', () => {
    const onRetry = vi.fn();
    const err = new Error('GET /api/queue → 502 {"detail":"Can\'t reach qBittorrent at http://qb:8080."}');
    render(<ErrorState error={err} onRetry={onRetry} />);
    expect(screen.getByText("Can't reach qBittorrent at http://qb:8080.")).toBeTruthy();
    expect(screen.getByText('Show details')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(onRetry).toHaveBeenCalled();
  });

  it('never shows "Failed to fetch" as the sentence', () => {
    const err = new Error('GET /api/games → no answer (Failed to fetch)');
    err.network = true;
    expect(describeError(err).sentence).toBe("Can't reach Arcadarr. Check that it's running, then try again.");
    expect(describeError(new Error('GET /x → 500 boom')).sentence).toMatch(/Arcadarr hit a problem/);
    // A page's own words, and a server body it passed on, are kept.
    expect(describeError(new Error('Login failed.')).sentence).toBe('Login failed.');
    expect(describeError(new Error('{"detail":"No such edition."}')).sentence).toBe('No such edition.');
    expect(describeError(new TypeError('Failed to fetch')).sentence).toMatch(/Can't reach Arcadarr/);
  });
});

describe('not set up', () => {
  it('is grey info with a button straight to the settings card', () => {
    render(
      <MemoryRouter>
        <NotSetUp title="Downloads need a client" hint="Connect qBittorrent." to="/settings?section=download-clients" />
      </MemoryRouter>,
    );
    expect(screen.getByRole('link', { name: 'Set up' }).getAttribute('href')).toBe('/settings?section=download-clients');
  });
});

describe('confirm dialog', () => {
  it('names the action, starts on Cancel, and Esc means no', async () => {
    render(<ConfirmHost />);
    let answer;
    act(() => {
      confirmDialog({ title: 'Delete this backup?', body: 'Gone for good.', confirmLabel: 'Delete' }).then((a) => (answer = a));
    });
    const dialog = await screen.findByRole('alertdialog');
    expect(dialog.getAttribute('aria-modal')).toBe('true');
    expect(screen.getByRole('button', { name: 'Delete' })).toBeTruthy();
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Cancel' }));
    fireEvent.keyDown(dialog, { key: 'Escape' });
    await waitFor(() => expect(answer).toBe(false));
    expect(screen.queryByRole('alertdialog')).toBeNull();
  });

  it('keeps focus inside with Tab', async () => {
    render(<ConfirmHost />);
    act(() => {
      confirmDialog({ title: 'Delete?', confirmLabel: 'Delete' });
    });
    const dialog = await screen.findByRole('alertdialog');
    const del = screen.getByRole('button', { name: 'Delete' });
    del.focus();
    fireEvent.keyDown(dialog, { key: 'Tab' });
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Cancel' }));
  });

  it('resolves true on the action button, and a choice to its value', async () => {
    render(<ConfirmHost />);
    let yes;
    act(() => {
      confirmDialog({ title: 'Search?', confirmLabel: 'Search', danger: false }).then((a) => (yes = a));
    });
    fireEvent.click(await screen.findByRole('button', { name: 'Search' }));
    await waitFor(() => expect(yes).toBe(true));

    let picked;
    act(() => {
      chooseDialog({
        title: 'Add to which collection?',
        options: [{ value: 1, label: 'Favourites' }, { value: 2, label: 'RPGs' }],
        confirmLabel: 'Add',
      }).then((v) => (picked = v));
    });
    fireEvent.change(await screen.findByRole('combobox'), { target: { value: '2' } });
    fireEvent.click(screen.getByRole('button', { name: 'Add' }));
    await waitFor(() => expect(picked).toBe(2));
  });
});

describe('toasts', () => {
  it('go after 5 seconds; errors stay until closed; Undo runs', () => {
    vi.useFakeTimers();
    render(<ToastHost />);
    const undo = vi.fn();
    act(() => {
      toast.success('Saved', { undo });
      toast.error("Couldn't save");
    });
    expect(screen.getByText('Saved')).toBeTruthy();
    act(() => vi.advanceTimersByTime(TOAST_MS));
    expect(screen.queryByText('Saved')).toBeNull();
    expect(screen.getByText("Couldn't save")).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Close' }));
    expect(screen.queryByText("Couldn't save")).toBeNull();

    act(() => {
      toast.success('Removed', { undo });
    });
    fireEvent.click(screen.getByRole('button', { name: 'Undo' }));
    expect(undo).toHaveBeenCalled();
  });
});

describe('connection lost', () => {
  it('shows the banner only when the health check fails too, and keeps page data', async () => {
    let up = true;
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url) => {
        if (!up) throw new TypeError('Failed to fetch');
        if (String(url).includes('/api/system/health')) return new Response('{"status":"ok"}', { status: 200 });
        return new Response('[1,2,3]', { status: 200, headers: { 'Content-Type': 'application/json' } });
      }),
    );
    render(<ConnectionBanner />);
    const { result } = renderHook(() => useFetch('/api/games'));
    await waitFor(() => expect(result.current.data).toEqual([1, 2, 3]));

    // A 502 from Arcadarr itself (a download client down) isn't "offline".
    reportTrouble();
    await waitFor(() => expect(isOffline()).toBe(false));
    expect(screen.queryByRole('alert')).toBeNull();

    up = false;
    await act(async () => {
      await result.current.refetch();
    });
    await screen.findByText("Can't reach Arcadarr.");
    expect(result.current.data).toEqual([1, 2, 3]);
    expect(result.current.error).toBeNull();

    up = true;
    fireEvent.click(screen.getByRole('button', { name: 'Try now' }));
    await waitFor(() => expect(screen.queryByText("Can't reach Arcadarr.")).toBeNull());
  });

  it('a first load with no answer is an error the page can show', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('Failed to fetch'); }));
    await expect(getJSON('/api/games')).rejects.toMatchObject({ network: true });
  });
});
