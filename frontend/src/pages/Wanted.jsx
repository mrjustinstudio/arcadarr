import { useState } from 'react';
import { useFetch } from '../useFetch.js';
import { postJSON } from '../api.js';
import PlatformBadge from '../components/PlatformBadge.jsx';
import EmptyState, { ErrorState, LoadingShimmer } from '../components/EmptyState.jsx';

export default function Wanted() {
  const [page, setPage] = useState(0);
  const limit = 50;
  const path = `/api/wanted?limit=${limit}&offset=${page * limit}`;
  const { data: wanted, error, loading, refetch } = useFetch(path);
  const { data: platforms } = useFetch('/api/platforms');
  const platformById = new Map((platforms ?? []).map((p) => [p.id, p]));
  const list = wanted ?? [];
  const [selected, setSelected] = useState(new Set());
  const [busy, setBusy] = useState(false);

  function toggle(id) {
    setSelected((prev) => {
      const next = new Set(prev);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
  }

  function selectAll(checked) {
    setSelected(checked ? new Set(list.map((g) => g.id)) : new Set());
  }

  async function bulk(action) {
    if (selected.size === 0) return;
    setBusy(true);
    try {
      await postJSON('/api/games/bulk', { ids: [...selected], action });
      setSelected(new Set());
      refetch();
    } finally { setBusy(false); }
  }

  return (
    <div>
      <div className="flex items-end justify-between mb-4">
        <div>
          <h1 className="font-display text-2xl tracking-wider">Wanted</h1>
          <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
            {loading ? 'Loading…' : `${list.length} on this page`}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => bulk('unmonitor')}
            disabled={selected.size === 0 || busy}
            className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2 disabled:opacity-50"
          >
            Unmonitor ({selected.size})
          </button>
          <button
            onClick={() => bulk('delete')}
            disabled={selected.size === 0 || busy}
            className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2 disabled:opacity-50"
          >
            Delete ({selected.size})
          </button>
        </div>
      </div>

      {error && <ErrorState error={error} onRetry={refetch} />}
      {!error && loading && !wanted && <LoadingShimmer />}
      {!error && !loading && list.length === 0 && (
        <EmptyState
          title="Nothing wanted"
          hint="Monitored games without an Edition will appear here. Add games via the search bar — they'll show up until a ROM is imported or grabbed."
        />
      )}

      {list.length > 0 && (
        <>
          <div className="surface rounded-lg overflow-x-auto">
            <table className="w-full text-sm">
              <thead style={{ background: 'var(--color-surface-2)' }}>
                <tr className="font-mono text-[10px] uppercase tracking-wider text-left">
                  <th className="px-3 py-2 w-8">
                    <label className="tap-area">
                      <input
                        type="checkbox"
                        onChange={(e) => selectAll(e.target.checked)}
                        checked={selected.size > 0 && selected.size === list.length}
                        aria-label="Select all"
                      />
                    </label>
                  </th>
                  <th className="px-3 py-2">Title</th>
                  <th className="px-3 py-2">Platform</th>
                  <th className="px-3 py-2">Year</th>
                  <th className="px-3 py-2 text-right">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divider">
                {list.map((g) => {
                  const p = platformById.get(g.platform_id);
                  return (
                    <tr key={g.id}>
                      <td className="px-3 py-2">
                        <label className="tap-area">
                          <input
                            type="checkbox"
                            checked={selected.has(g.id)}
                            onChange={() => toggle(g.id)}
                            aria-label={`Select ${g.title}`}
                          />
                        </label>
                      </td>
                      <td className="px-3 py-2">{g.title}</td>
                      <td className="px-3 py-2"><PlatformBadge platform={p?.short_name ?? p?.slug} /></td>
                      <td className="px-3 py-2 font-mono text-xs">
                        {g.release_date?.slice(0, 4) ?? '—'}
                      </td>
                      <td className="px-3 py-2 text-right font-mono text-[10px] uppercase tracking-wider"
                          style={{ color: 'var(--color-ink-dim)' }}>
                        {g.status}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div className="flex items-center justify-between mt-3 font-mono text-xs"
               style={{ color: 'var(--color-ink-dim)' }}>
            <span>Page {page + 1}</span>
            <div className="flex gap-2">
              <button
                onClick={() => setPage((p) => Math.max(0, p - 1))}
                disabled={page === 0}
                className="px-3 py-1 rounded-sm surface-2 disabled:opacity-50"
              >
                Prev
              </button>
              <button
                onClick={() => setPage((p) => p + 1)}
                disabled={list.length < limit}
                className="px-3 py-1 rounded-sm surface-2 disabled:opacity-50"
              >
                Next
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
