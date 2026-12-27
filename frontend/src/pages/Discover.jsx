import { useState } from 'react';
import { useFetch } from '../useFetch.js';
import { useEvents } from '../useEvents.js';
import { useAuthStatus } from '../useAuth.js';
import { postJSON } from '../api.js';
import EmptyState, { ErrorState, LoadingShimmer } from '../components/EmptyState.jsx';
import PlatformBadge from '../components/PlatformBadge.jsx';

export default function Discover() {
  const auth = useAuthStatus();
  const [includeDismissed, setIncludeDismissed] = useState(false);
  const params = includeDismissed ? '?include_dismissed=true' : '';
  const { data, loading, error, refetch } = useFetch(`/api/discover${params}`);
  const [busy, setBusy] = useState(null);

  // Live-refresh when the discovery loop fires.
  useEvents(
    (frame) => {
      if (frame.event === 'discovered') refetch();
    },
    { enabled: !auth.loading && (!auth.auth_required || auth.authenticated) },
  );

  async function dismiss(id) {
    setBusy(id);
    try { await postJSON(`/api/discover/${id}/dismiss`); refetch(); }
    finally { setBusy(null); }
  }

  async function restore(id) {
    setBusy(id);
    try { await postJSON(`/api/discover/${id}/restore`); refetch(); }
    finally { setBusy(null); }
  }

  async function add(id) {
    setBusy(id);
    try { await postJSON(`/api/discover/${id}/add`); refetch(); }
    finally { setBusy(null); }
  }

  const items = data ?? [];

  return (
    <div>
      <div className="flex items-end justify-between mb-4 gap-3 flex-wrap">
        <div>
          <h1 className="font-display text-2xl tracking-wider">Discover</h1>
          <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
            Candidates from configured metadata providers that aren't in your library yet.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <label className="flex items-center gap-2 font-mono text-[10px] uppercase tracking-wider"
                 style={{ color: 'var(--color-ink-dim)' }}>
            <input
              type="checkbox"
              checked={includeDismissed}
              onChange={(e) => setIncludeDismissed(e.target.checked)}
            />
            Show dismissed
          </label>
          <button
            onClick={refetch}
            className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
          >
            Refresh
          </button>
        </div>
      </div>

      {error && <ErrorState error={error} onRetry={refetch} />}
      {!error && loading && !data && <LoadingShimmer />}
      {!error && !loading && items.length === 0 && (
        <EmptyState
          icon="✨"
          title="Nothing new yet"
          hint="Discovery polls each platform with a monitored game roughly every 6 hours. Configure a metadata provider in Settings → Metadata, then enable the discovery loop in Settings → Schedules."
        />
      )}

      {items.length > 0 && (
        <div className="grid gap-3"
             style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))' }}>
          {items.map((c) => (
            <article key={c.id} className="surface rounded-lg overflow-hidden flex">
              <div className="w-20 shrink-0"
                   style={{ background: 'var(--color-surface-2)' }}>
                {c.cover_url ? (
                  <img
                    src={c.cover_url}
                    alt={c.title}
                    className="w-full h-full object-cover"
                    onError={(e) => (e.currentTarget.style.display = 'none')}
                  />
                ) : (
                  <div className="h-full flex items-center justify-center font-display text-2xl"
                       style={{ color: 'var(--color-ink-dim)' }}>◈</div>
                )}
              </div>
              <div className="flex-1 p-3 min-w-0 flex flex-col">
                <div className="flex items-center gap-2 mb-1 flex-wrap">
                  <PlatformBadge platform={c.platform_slug} />
                  <span className="font-mono text-[9px] uppercase tracking-wider"
                        style={{ color: 'var(--color-ink-dim)' }}>
                    {c.provider}
                  </span>
                  {c.dismissed && (
                    <span className="font-mono text-[9px] uppercase tracking-wider"
                          style={{ color: 'var(--color-ink-dim)' }}>
                      Dismissed
                    </span>
                  )}
                </div>
                <div className="font-display text-sm leading-tight">{c.title}</div>
                {c.description && (
                  <p className="font-mono text-[10px] mt-1 line-clamp-2"
                     style={{ color: 'var(--color-ink-dim)' }}>
                    {c.description}
                  </p>
                )}
                <div className="mt-auto flex gap-2 pt-2">
                  {c.added_game_id ? (
                    <span className="font-mono text-[10px] uppercase tracking-wider"
                          style={{ color: '#22c55e' }}>
                      Added
                    </span>
                  ) : c.dismissed ? (
                    <button
                      onClick={() => restore(c.id)}
                      disabled={busy === c.id}
                      className="px-2 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface-2 disabled:opacity-50"
                    >
                      Restore
                    </button>
                  ) : (
                    <>
                      <button
                        onClick={() => add(c.id)}
                        disabled={busy === c.id}
                        className="px-2 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider disabled:opacity-50"
                        style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
                      >
                        {busy === c.id ? '…' : 'Add'}
                      </button>
                      <button
                        onClick={() => dismiss(c.id)}
                        disabled={busy === c.id}
                        className="px-2 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface-2 disabled:opacity-50"
                      >
                        Dismiss
                      </button>
                    </>
                  )}
                </div>
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
