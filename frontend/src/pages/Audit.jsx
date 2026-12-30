import { CircleCheck, ShieldCheck } from 'lucide-react';
import PageToolbar, { ToolbarButton } from '../components/PageToolbar.jsx';
import { useState } from 'react';
import { useFetch } from '../useFetch.js';
import { postJSON } from '../api.js';
import { N, t } from '../i18n.js';
import EmptyState, { ErrorState, LoadingShimmer } from '../components/EmptyState.jsx';

const KIND_TONE = {
  missing: 'var(--color-bad)',
  size_mismatch: 'var(--color-warn)',
  newly_bad_dump: 'var(--color-bad)',
  newly_verifiable: 'var(--color-ok)',
};

// How each kind reads (the same as its key with spaces).
const KIND_LABEL = {
  missing: N('missing'),
  size_mismatch: N('size mismatch'),
  newly_bad_dump: N('newly bad dump'),
  newly_verifiable: N('newly verifiable'),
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
          <h1 className="font-display text-2xl tracking-wider">{t('Audit')}</h1>
          <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
            {t(
              'Library health — files reported missing, size mismatches, newly-verifiable ROMs, newly-flagged bad dumps. Re-run any time. The list reflects the most recent audit, not historical state.',
            )}
          </p>
        </div>
      </div>
      <PageToolbar
        label={t('Audit')}
        actions={<ToolbarButton icon={ShieldCheck} label={running ? t('Running…') : t('Run audit')} onClick={runAudit} disabled={running} />}
      />

      {error && <ErrorState error={error} onRetry={refetch} />}
      {!error && loading && !data && <LoadingShimmer />}
      {!error && !loading && issues.length === 0 && (
        <EmptyState
          icon={<CircleCheck size={32} />}
          title={t('Library is clean')}
          hint={t('Run an audit any time. Pickets up missing files, size mismatches, and ROMs that became verifiable after a dat refresh.')}
        />
      )}

      {issues.length > 0 && (
        <div className="surface rounded-lg overflow-x-auto">
          <table className="w-full text-sm">
            <thead style={{ background: 'var(--color-surface-2)' }}>
              <tr className="font-mono text-[10px] uppercase tracking-wider text-left">
                <th className="px-3 py-2">{t('Kind')}</th>
                <th className="px-3 py-2">{t('Game')}</th>
                <th className="px-3 py-2">{t('Detail')}</th>
                <th className="px-3 py-2">{t('File')}</th>
              </tr>
            </thead>
            <tbody className="divide-y divider">
              {issues.map((row) => (
                <tr key={row.id}>
                  <td className="px-3 py-2 font-mono text-[10px] uppercase tracking-wider"
                      style={{ color: KIND_TONE[row.kind] ?? 'var(--color-ink-dim)' }}>
                    {KIND_LABEL[row.kind] ? t(KIND_LABEL[row.kind]) : row.kind.replace(/_/g, ' ')}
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
