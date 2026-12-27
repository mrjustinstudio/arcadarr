import { useCallback, useEffect, useRef, useState } from 'react';
import { del, getJSON } from '../api.js';

// Arcadarr's recent log lines (services/logbuffer.py), newest first.
// Secrets are already replaced with *** on the server.

const LEVEL_OPTIONS = [
  { value: '', label: 'All levels' },
  { value: 'INFO', label: 'Info and up' },
  { value: 'WARNING', label: 'Warnings and errors' },
  { value: 'ERROR', label: 'Errors only' },
];

const LEVEL_COLOR = {
  DEBUG: 'var(--color-ink-dim)',
  INFO: 'var(--color-accent)',
  WARNING: '#d97706',
  ERROR: '#dc2626',
  CRITICAL: '#dc2626',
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
    if (!window.confirm('Empty the list on this page? Log files are kept.')) return;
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
          <h1 className="font-display text-2xl tracking-wider">Logs</h1>
          <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
            {meta
              ? `${meta.kept} of the last ${meta.capacity} lines kept · ${counts.ERROR ?? 0} errors · ${counts.WARNING ?? 0} warnings`
              : 'Loading…'}
          </p>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          <select
            value={level}
            onChange={(e) => setLevel(e.target.value)}
            className="px-2 py-1.5 text-xs rounded-sm surface-2"
            aria-label="Minimum level"
          >
            {LEVEL_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>{o.label}</option>
            ))}
          </select>
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search"
            className="px-2 py-1.5 text-xs rounded-sm surface-2 outline-hidden w-40"
            aria-label="Search the log"
          />
          <label className="flex items-center gap-1 text-xs">
            <input type="checkbox" checked={live} onChange={(e) => setLive(e.target.checked)} />
            Live
          </label>
          <button
            onClick={load}
            className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
          >
            Refresh
          </button>
          <button
            onClick={clear}
            className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
          >
            Clear
          </button>
        </div>
      </div>

      {error && (
        <p className="text-sm mb-3" style={{ color: LEVEL_COLOR.ERROR }}>{error}</p>
      )}
      {!error && meta && rows.length === 0 && (
        <p className="text-sm" style={{ color: 'var(--color-ink-dim)' }}>No log lines match.</p>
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
                  {open.has(r.id) ? 'Hide' : 'Details'}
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
          Load older
        </button>
      )}

      <section className="mt-8">
        <h2 className="font-display text-lg tracking-wider">Log files</h2>
        <p className="font-mono text-xs mt-1 mb-3 [overflow-wrap:anywhere]" style={{ color: 'var(--color-ink-dim)' }}>
          {files?.folder
            ? `Kept across restarts in ${files.folder} (2 MB each, 5 older copies).`
            : 'Log files are off: the data folder is not writable.'}
        </p>
        {(files?.files ?? []).map((f) => (
          <div key={f.name} className="flex items-center gap-3 text-sm py-1">
            <a href={`/api/system/logs/files/${encodeURIComponent(f.name)}`} download={f.name} className="underline">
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
