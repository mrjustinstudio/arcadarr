import { useState } from 'react';
import { useFetch } from '../useFetch.js';
import { postJSON } from '../api.js';
import EmptyState, { ErrorState, LoadingShimmer } from '../components/EmptyState.jsx';

const KIND_TONE = {
  missing: '#ef4444',
  size_mismatch: '#f59e0b',
  newly_bad_dump: '#ef4444',
  newly_verifiable: '#22c55e',
};

export default function Audit() {
  const { data, loading, error, refetch } = useFetch('/api/system/audit/issues');
  const [running, setRunning] = useState(false);

  async function runAudit() {
    setRunning(true);
    try {
      await postJSON('/api/system/loops/library_audit/run');
      refetch();
    } finally {
      setRunning(false);
    }
  }

  const issues = data?.issues ?? [];

  return (
    <div>
      <div className="flex items-end justify-between mb-4 gap-3 flex-wrap">
        <div>
          <h1 className="font-display text-2xl tracking-wider">Audit</h1>
          <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
            Library health — files reported missing, size mismatches, newly-verifiable
            ROMs, newly-flagged bad dumps. Re-run any time. The list reflects the most
            recent audit, not historical state.
          </p>
        </div>
        <button
          onClick={runAudit}
          disabled={running}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {running ? 'Running…' : 'Run audit'}
        </button>
      </div>

      {error && <ErrorState error={error} onRetry={refetch} />}
      {!error && loading && !data && <LoadingShimmer />}
      {!error && !loading && issues.length === 0 && (
        <EmptyState
          icon="✓"
          title="Library is clean"
          hint="Run an audit any time. Pickets up missing files, size mismatches, and ROMs that became verifiable after a dat refresh."
        />
      )}

      {issues.length > 0 && (
        <div className="surface rounded-lg overflow-x-auto">
          <table className="w-full text-sm">
            <thead style={{ background: 'var(--color-surface-2)' }}>
              <tr className="font-mono text-[10px] uppercase tracking-wider text-left">
                <th className="px-3 py-2">Kind</th>
                <th className="px-3 py-2">Game</th>
                <th className="px-3 py-2">Detail</th>
                <th className="px-3 py-2">File</th>
              </tr>
            </thead>
            <tbody className="divide-y divider">
              {issues.map((row) => (
                <tr key={row.id}>
                  <td className="px-3 py-2 font-mono text-[10px] uppercase tracking-wider"
                      style={{ color: KIND_TONE[row.kind] ?? 'var(--color-ink-dim)' }}>
                    {row.kind.replace(/_/g, ' ')}
                  </td>
                  <td className="px-3 py-2 truncate max-w-xs">
                    {row.game_title ?? `#${row.game_id}`}
                  </td>
                  <td className="px-3 py-2 text-xs"
                      style={{ color: 'var(--color-ink-dim)' }}>
                    {row.detail}
                  </td>
                  <td className="px-3 py-2 font-mono text-[10px] truncate max-w-xs"
                      style={{ color: 'var(--color-ink-dim)' }}>
                    {row.file_path}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
