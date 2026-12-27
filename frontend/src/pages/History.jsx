import { useFetch } from '../useFetch.js';
import EmptyState, { ErrorState, LoadingShimmer } from '../components/EmptyState.jsx';

const STATUS_TONE = {
  imported:    { color: '#22c55e', label: 'imported' },
  grabbed:     { color: 'var(--color-accent)', label: 'grabbed' },
  downloading: { color: '#3b82f6', label: 'downloading' },
  importing:   { color: '#a855f7', label: 'importing' },
  failed:      { color: '#ef4444', label: 'failed' },
};

function formatBytes(n) {
  if (!n) return '—';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let i = 0; let v = n;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
  return `${v.toFixed(v < 10 ? 1 : 0)} ${units[i]}`;
}

export default function History() {
  const { data, loading, error, refetch } = useFetch('/api/history');
  const list = data ?? [];

  return (
    <div>
      <div className="flex items-end justify-between mb-4">
        <div>
          <h1 className="font-display text-2xl tracking-wider">History</h1>
          <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
            {loading ? 'Loading…' : `${list.length} events`}
          </p>
        </div>
        <button
          onClick={refetch}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
        >
          Refresh
        </button>
      </div>

      {error && <ErrorState error={error} onRetry={refetch} />}
      {!error && loading && !data && <LoadingShimmer />}
      {!error && !loading && list.length === 0 && (
        <EmptyState
          title="Nothing yet"
          hint="Grab events from auto-grab and manual imports show up here. Once a download client is configured and games are monitored, the queue watcher will start filling this in."
        />
      )}

      {list.length > 0 && (
        <div className="surface rounded-lg overflow-x-auto">
          <table className="w-full text-sm">
            <thead style={{ background: 'var(--color-surface-2)' }}>
              <tr className="font-mono text-[10px] uppercase tracking-wider text-left">
                <th className="px-3 py-2">Time</th>
                <th className="px-3 py-2">Game</th>
                <th className="px-3 py-2">Status</th>
                <th className="px-3 py-2">Indexer</th>
                <th className="px-3 py-2">Detail</th>
                <th className="px-3 py-2 text-right">Size</th>
              </tr>
            </thead>
            <tbody className="divide-y divider">
              {list.map((h) => {
                const tone = STATUS_TONE[h.status] ?? { color: 'var(--color-ink-dim)', label: h.status };
                return (
                  <tr key={h.id}>
                    <td className="px-3 py-2 font-mono text-xs whitespace-nowrap"
                        style={{ color: 'var(--color-ink-dim)' }}>
                      {(h.created_at ?? '').slice(0, 19).replace('T', ' ')}
                    </td>
                    <td className="px-3 py-2 truncate max-w-xs">{h.game_title ?? `#${h.game_id}`}</td>
                    <td className="px-3 py-2 font-mono text-[10px] uppercase tracking-wider"
                        style={{ color: tone.color }}>
                      {tone.label}
                    </td>
                    <td className="px-3 py-2 font-mono text-[10px]"
                        style={{ color: 'var(--color-ink-dim)' }}>
                      {h.indexer_name}
                    </td>
                    <td className="px-3 py-2 text-xs truncate max-w-md"
                        style={{ color: 'var(--color-ink-dim)' }}>
                      {h.failure_reason ?? h.release_title}
                    </td>
                    <td className="px-3 py-2 font-mono text-xs text-right whitespace-nowrap">
                      {formatBytes(h.size_bytes)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
