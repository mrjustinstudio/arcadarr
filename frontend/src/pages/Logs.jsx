import { Filter, Radio, RefreshCw, Trash2 } from 'lucide-react';
import PageToolbar, { MenuHeading, MenuRadio, ToolbarButton, ToolbarMenu } from '../components/PageToolbar.jsx';
import { InlinePlaceholder } from '../components/EmptyState.jsx';
import { useCallback, useEffect, useRef, useState } from 'react';
import { del, getJSON } from '../api.js';
import { withBase } from '../base.js';
import { confirmDialog } from '../confirm.js';
import { N, t, tp } from '../i18n.js';

// Arcadarr's recent log lines (services/logbuffer.py), newest first.
// Secrets are already replaced with *** on the server.

const LEVEL_OPTIONS = [
  { value: '', label: N('All levels') },
  { value: 'INFO', label: N('Info and up') },
  { value: 'WARNING', label: N('Warnings and errors') },
  { value: 'ERROR', label: N('Errors only') },
];

const LEVEL_COLOR = {
  DEBUG: 'var(--color-ink-dim)',
  INFO: 'var(--color-accent)',
  WARNING: 'var(--color-warn)',
  ERROR: 'var(--color-bad)',
  CRITICAL: 'var(--color-bad)',
};

const PAGE = 200;
const REFRESH_MS = 5000;

function query({ level, q, beforeId }) {
  const p = new URLSearchParams();
  if (level) p.set('level', level);
  if (q && q.trim()) p.set('q', q.trim());
  if (beforeId) p.set('before_id', String(beforeId));
  p.set('limit', String(PAGE));
  return `/api/system/logs?${p.toString()}`;
}

// "arcadarr.services.grab_sweep" -> "grab_sweep"
function shortLogger(name) {
  if (!name) return '';
  if (name.startsWith('arcadarr.')) return name.split('.').pop();
  return name;
}

function formatTime(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const time = d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  return d.toDateString() === new Date().toDateString()
    ? time
    : `${d.toLocaleDateString([], { month: 'short', day: 'numeric' })} ${time}`;
}

function formatBytes(n) {
  if (!n) return '0 B';
  const u = ['B', 'KB', 'MB', 'GB'];
  let i = 0;
  while (n >= 1024 && i < u.length - 1) {
    n /= 1024;
    i += 1;
  }
  return `${n.toFixed(i ? 1 : 0)} ${u[i]}`;
}

export default function Logs() {
  const [level, setLevel] = useState('INFO');
  const [q, setQ] = useState('');
  const [search, setSearch] = useState('');
  const [rows, setRows] = useState([]);
  const [meta, setMeta] = useState(null);
  const [hasMore, setHasMore] = useState(false);
  const [error, setError] = useState(null);
  const [live, setLive] = useState(true);
  const [open, setOpen] = useState(() => new Set());
  const [files, setFiles] = useState(null);
  const req = useRef(0);

  useEffect(() => {
    const t = setTimeout(() => setSearch(q), 300);
    return () => clearTimeout(t);
  }, [q]);

  const load = useCallback(async () => {
    const mine = ++req.current;
    try {
      const body = await getJSON(query({ level, q: search }));
      if (mine !== req.current) return;
      setRows(body.entries);
      setHasMore(body.has_more);
      setMeta(body);
      setError(null);
    } catch (e) {
      if (mine === req.current) setError(e.message);
    }
  }, [level, search]);

  useEffect(() => {
    load();
  }, [load]);

  // Live refresh pauses once older pages are open, so the list doesn't jump.
  const pagedBack = rows.length > PAGE;
  useEffect(() => {
    if (!live || pagedBack) return undefined;
    const t = setInterval(() => {
      if (document.visibilityState === 'visible') load();
    }, REFRESH_MS);
    return () => clearInterval(t);
  }, [live, pagedBack, load]);

  useEffect(() => {
    getJSON('/api/system/logs/files')
      .then(setFiles)
      .catch(() => setFiles({ folder: null, files: [] }));
  }, []);

  async function loadOlder() {
    if (!rows.length) return;
    const body = await getJSON(query({ level, q: search, beforeId: rows[rows.length - 1].id }));
    setRows((r) => [...r, ...body.entries]);
    setHasMore(body.has_more);
  }

  async function clear() {
    const ok = await confirmDialog({
      title: t('Empty the list on this page?'),
      body: t('The log files are kept.'),
      confirmLabel: t('Empty the list'),
    });
    if (!ok) return;
    await del('/api/system/logs');
    setOpen(new Set());
    load();
  }

  function toggle(id) {
    setOpen((s) => {
      const n = new Set(s);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
  }

  const counts = meta?.counts ?? {};

  return (
    <div>
      <div className="flex items-end justify-between mb-4 gap-3 flex-wrap">
        <div>
          <h1 className="font-display text-2xl tracking-wider">{t('Logs')}</h1>
          <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
            {meta
              ? [
                  tp(meta.capacity ?? 0, '{kept} of the last {n} lines kept', '{kept} of the last {n} lines kept', { kept: meta.kept }),
                  tp(counts.ERROR ?? 0, '{n} errors', '{n} errors'),
                  tp(counts.WARNING ?? 0, '{n} warnings', '{n} warnings'),
                ].join(' · ')
              : <InlinePlaceholder width="16rem" />}
          </p>
        </div>
      </div>
      <PageToolbar
        label={t('Logs')}
        actions={
          <>
            <ToolbarButton icon={RefreshCw} label={t('Refresh')} onClick={load} />
            <ToolbarButton icon={Radio} label={t('Live')} active={live} onClick={() => setLive((v) => !v)}
                           title={t("Show new lines as they're written")} />
            <ToolbarButton icon={Trash2} label={t('Clear')} onClick={clear} />
          </>
        }
      >
        <ToolbarMenu icon={Filter} label={t('Filter')} badge={level !== 'INFO' ? 1 : null}>
          <MenuHeading>{t('Show')}</MenuHeading>
          {LEVEL_OPTIONS.map((o) => (
            <MenuRadio key={o.value} checked={level === o.value} onSelect={() => setLevel(o.value)}>{t(o.label)}</MenuRadio>
          ))}
        </ToolbarMenu>
      </PageToolbar>
      <div className="mb-3">
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder={t('Search the log')}
          className="px-3 text-sm rounded-md surface-2 outline-hidden w-64"
          style={{ minHeight: 36 }}
          aria-label={t('Search the log')}
        />
      </div>

      {error && (
        <p className="text-sm mb-3" style={{ color: LEVEL_COLOR.ERROR }}>{error}</p>
      )}
      {!error && meta && rows.length === 0 && (
        <p className="text-sm" style={{ color: 'var(--color-ink-dim)' }}>{t('No log lines match.')}</p>
      )}

      <div className="surface rounded-sm font-mono text-xs divide-y" style={{ borderColor: 'var(--color-line, transparent)' }}>
        {rows.map((r) => (
          <div key={r.id} className="px-3 py-1.5">
            <div className="flex items-start gap-3">
              <span className="shrink-0" style={{ color: 'var(--color-ink-dim)' }}>{formatTime(r.time)}</span>
              <span className="shrink-0 w-16" style={{ color: LEVEL_COLOR[r.level] || LEVEL_COLOR.DEBUG }}>
                {r.level}
              </span>
              <span className="shrink-0 w-28 truncate" style={{ color: 'var(--color-ink-dim)' }} title={r.logger}>
                {shortLogger(r.logger)}
              </span>
              <span className="flex-1 min-w-0 break-words whitespace-pre-wrap">{r.message}</span>
              {r.exception && (
                <button onClick={() => toggle(r.id)} className="shrink-0 underline">
                  {open.has(r.id) ? t('Hide') : t('Details')}
                </button>
              )}
            </div>
            {r.exception && open.has(r.id) && (
              <pre className="mt-1 p-2 rounded-sm surface-2 overflow-x-auto whitespace-pre">{r.exception}</pre>
            )}
          </div>
        ))}
      </div>

      {hasMore && (
        <button
          onClick={loadOlder}
          className="mt-3 px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
        >
          {t('Load older')}
        </button>
      )}

      <section className="mt-8">
        <h2 className="font-display text-lg tracking-wider">{t('Log files')}</h2>
        <p className="font-mono text-xs mt-1 mb-3 [overflow-wrap:anywhere]" style={{ color: 'var(--color-ink-dim)' }}>
          {files?.folder
            ? t('Kept across restarts in {folder} (2 MB each, 5 older copies).', { folder: files.folder })
            : t('Log files are off: the data folder is not writable.')}
        </p>
        {(files?.files ?? []).map((f) => (
          <div key={f.name} className="flex items-center gap-3 text-sm py-1">
            <a href={withBase(`/api/system/logs/files/${encodeURIComponent(f.name)}`)} download={f.name} className="underline">
              {f.name}
            </a>
            <span className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
              {formatBytes(f.size)} · {new Date(f.modified).toLocaleString()}
            </span>
          </div>
        ))}
      </section>
    </div>
  );
}
