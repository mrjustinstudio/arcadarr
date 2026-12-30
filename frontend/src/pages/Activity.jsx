import { ArrowDownToLine, RefreshCw } from 'lucide-react';
import PageToolbar, { ToolbarButton } from '../components/PageToolbar.jsx';
import { useState } from 'react';
import { useFetch } from '../useFetch.js';
import EmptyState, { ErrorState, InlinePlaceholder, LoadingShimmer } from '../components/EmptyState.jsx';
import { del } from '../api.js';
import { N, labels, t, tp } from '../i18n.js';

function formatBytes(n) {
  if (!n) return '—';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let i = 0; let v = n;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
  return `${v.toFixed(v < 10 ? 1 : 0)} ${units[i]}`;
}

// Plain names for the states download clients report (lower-cased by the
// backend). Anything not listed is shown as the client reported it.
const STATE_LABELS = labels({
  downloading: N('Downloading'),
  forceddl: N('Downloading (forced)'),
  metadl: N('Getting metadata'),
  stalleddl: N('Stalled'),
  queueddl: N('Queued'),
  checkingdl: N('Checking'),
  pauseddl: N('Paused'),
  stoppeddl: N('Stopped'),
  uploading: N('Complete (seeding)'),
  stalledup: N('Complete (seeding)'),
  queuedup: N('Complete (queued)'),
  forcedup: N('Complete (seeding)'),
  checkingup: N('Complete (checking)'),
  pausedup: N('Complete (paused)'),
  stoppedup: N('Complete (stopped)'),
  missingfiles: N('Files missing'),
  error: N('Error'),
});

function stateLabel(state) {
  return STATE_LABELS[String(state ?? '').toLowerCase()] ?? state;
}

function formatEta(seconds) {
  if (seconds == null || seconds < 0) return '—';
  if (seconds === 0) return t('done');
  if (seconds < 60) return `${seconds}s`;
  if (seconds < 3600) return `${Math.round(seconds / 60)}m`;
  return `${Math.round(seconds / 3600)}h`;
}

export default function Activity() {
  const { data, loading, error, refetch } = useFetch('/api/queue');
  const [removing, setRemoving] = useState(null);

  async function cancel(infoHash) {
    if (!infoHash) return;
    setRemoving(infoHash);
    try {
      await del(`/api/queue/${infoHash}`);
      refetch();
    } finally {
      setRemoving(null);
    }
  }

  const items = data?.items ?? [];
  const clientName = data?.client;

  return (
    <div>
      <div className="flex items-end justify-between mb-4">
        <div>
          <h1 className="font-display text-2xl tracking-wider">{t('Activity')}</h1>
          <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
            {loading
              ? <InlinePlaceholder />
              : clientName
                ? tp(items.length, '{n} active on {client}', '{n} active on {client}', { client: clientName })
                : t('No download client configured')}
          </p>
        </div>
      </div>
      <PageToolbar label={t('Activity')} actions={<ToolbarButton icon={RefreshCw} label={t('Refresh')} onClick={refetch} />} />

      {error && <ErrorState error={error} onRetry={refetch} />}
      {!error && loading && !data && <LoadingShimmer />}

      {!error && !loading && !clientName && (
        <EmptyState
          icon={<ArrowDownToLine size={32} />}
          title={t('No download client configured')}
          hint={t('Configure a client in Settings → Download Clients (qBittorrent / Deluge / Transmission / SABnzbd) to see live downloads here.')}
        />
      )}

      {!error && !loading && clientName && items.length === 0 && (
        <EmptyState
          icon={<ArrowDownToLine size={32} />}
          title={t('Queue is empty')}
          hint={t('Auto-grab fires every 30 minutes when enabled. You can also manually trigger a sweep from Settings → Schedules.')}
        />
      )}

      {items.length > 0 && (
        <div className="surface rounded-lg p-4 space-y-4">
          {items.map((q) => (
            <div key={q.info_hash ?? q.name} className="flex items-start gap-3">
              <div className="flex-1 min-w-0">
                <div className="flex items-center justify-between text-sm gap-2">
                  <span className="truncate">
                    {q.game_title ?? q.name}
                    {q.game_title && q.game_title !== q.name && (
                      <span className="font-mono text-[10px] ml-2"
                            style={{ color: 'var(--color-ink-dim)' }}>
                        {q.name}
                      </span>
                    )}
                  </span>
                  <span className="font-mono text-xs whitespace-nowrap"
                        style={{ color: 'var(--color-ink-dim)' }}>
                    {q.client} · {formatBytes(q.size_bytes)} · {stateLabel(q.state)}
                  </span>
                </div>
                <div className="h-1.5 rounded-sm mt-1.5 overflow-hidden"
                     style={{ background: 'var(--color-surface-2)' }}>
                  <div
                    className="h-full"
                    style={{
                      width: `${Math.round(q.progress * 100)}%`,
                      background: 'var(--color-accent)',
                    }}
                  />
                </div>
                <div className="flex items-center justify-between mt-1 font-mono text-[10px]"
                     style={{ color: 'var(--color-ink-dim)' }}>
                  <span>{Math.round(q.progress * 100)}%</span>
                  <span>{t('ETA {eta}', { eta: formatEta(q.eta_seconds) })}</span>
                </div>
              </div>
              <button
                onClick={() => cancel(q.info_hash)}
                disabled={!q.info_hash || removing === q.info_hash}
                className="px-2 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface-2 disabled:opacity-50"
              >
                {removing === q.info_hash ? '…' : t('Cancel')}
              </button>
            </div>
          ))}
        </div>
      )}

      <Blocklist />
    </div>
  );
}

// Releases the grab sweep won't pick again: refused by the indexer or client,
// or their download stalled, errored or vanished. Removing one allows it again.
function Blocklist() {
  const { data, error, refetch } = useFetch('/api/blocklist');
  const [busy, setBusy] = useState(null);
  const rows = data ?? [];

  async function allow(id) {
    setBusy(id);
    try {
      await del(`/api/blocklist/${id}`);
      refetch();
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="mt-8">
      <h2 className="font-display text-lg tracking-wider">{t('Blocklist')}</h2>
      <p className="font-mono text-xs mt-1 mb-3" style={{ color: 'var(--color-ink-dim)' }}>
        {t("Releases Arcadarr won't grab again. Remove one to allow it.")}
      </p>
      {error && <ErrorState error={error} onRetry={refetch} />}
      {!error && rows.length === 0 && (
        <p className="text-sm" style={{ color: 'var(--color-ink-dim)' }}>{t('Nothing blocklisted.')}</p>
      )}
      {rows.length > 0 && (
        <div className="space-y-2">
          {rows.map((b) => (
            <div key={b.id} className="surface rounded-sm p-3 flex items-start gap-3">
              <div className="flex-1 min-w-0">
                <div className="text-sm truncate">
                  {b.game_title ?? t('Unknown game')}
                  <span className="font-mono text-[10px] ml-2" style={{ color: 'var(--color-ink-dim)' }}>
                    {b.release_title}
                  </span>
                </div>
                <div className="font-mono text-[10px] mt-1" style={{ color: 'var(--color-ink-dim)' }}>
                  {b.indexer_name ? `${b.indexer_name} · ` : ''}
                  {new Date(b.created_at + 'Z').toLocaleString()}
                  {b.reason ? ` · ${b.reason}` : ''}
                </div>
              </div>
              <button
                onClick={() => allow(b.id)}
                disabled={busy === b.id}
                className="px-2 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface-2 disabled:opacity-50"
              >
                {busy === b.id ? '…' : t('Remove')}
              </button>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
