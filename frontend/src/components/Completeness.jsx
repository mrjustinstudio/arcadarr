import { useMemo, useState } from 'react';
import { useFetch } from '../useFetch.js';
import { postJSON } from '../api.js';

// Per-system completeness against the loaded No-Intro / Redump dat
// (backend services/dat_catalog.py): filter by any region the dat uses and
// by kind of release, then add missing games to Wanted.

const SHOW = [
  { key: 'missing', label: 'Missing' },
  { key: 'wanted', label: 'Wanted' },
  { key: 'owned', label: 'Owned' },
  { key: 'all', label: 'All' },
];
const MAX_ROWS = 500;

const STATUS_COLOR = {
  owned: 'var(--color-accent)',
  wanted: '#d97706',
  missing: 'var(--color-ink-dim)',
};

function toggled(set, value) {
  const next = new Set(set);
  if (next.has(value)) next.delete(value);
  else next.add(value);
  return next;
}

export function completenessPath(slug, regions, include, worldCounts) {
  const p = new URLSearchParams();
  if (regions.size) p.set('regions', [...regions].join(','));
  if (include.size) p.set('include', [...include].join(','));
  if (!worldCounts) p.set('world_counts', 'false');
  const qs = p.toString();
  return `/api/platforms/${encodeURIComponent(slug)}/completeness${qs ? `?${qs}` : ''}`;
}

export default function Completeness({ platform, onClose }) {
  const [regions, setRegions] = useState(() => new Set());
  const [include, setInclude] = useState(() => new Set());
  const [worldCounts, setWorldCounts] = useState(true);
  const [show, setShow] = useState('missing');
  const [q, setQ] = useState('');
  const [selected, setSelected] = useState(() => new Set());
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);

  const { data, error, loading, refetch } = useFetch(
    completenessPath(platform.slug, regions, include, worldCounts),
  );

  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return (data?.items ?? []).filter(
      (i) => (show === 'all' || i.status === show) && (!needle || i.title.toLowerCase().includes(needle)),
    );
  }, [data, show, q]);
  const missingShown = rows.filter((i) => i.status === 'missing');

  async function want(titles) {
    if (!titles.length) return;
    if (titles.length > 50 && !window.confirm(`Add ${titles.length} games to Wanted? Arcadarr will start searching for them.`)) {
      return;
    }
    setBusy(true);
    setMessage(null);
    try {
      const r = await postJSON(`/api/platforms/${encodeURIComponent(platform.slug)}/completeness/want`, { titles });
      setMessage(`Added ${r.added} game${r.added === 1 ? '' : 's'} to Wanted.`);
      setSelected(new Set());
      refetch();
    } catch (e) {
      setMessage(String(e.message ?? e));
    } finally {
      setBusy(false);
    }
  }

  const total = data?.total ?? 0;
  const pct = total ? Math.round(((data?.owned ?? 0) / total) * 100) : 0;

  return (
    <section className="surface rounded-lg p-4 mb-4" aria-label={`${platform.name} completeness`}>
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="font-display text-lg">{platform.name}: completeness</h2>
          <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
            {data?.dats?.length ? `Against ${data.dats.join(', ')}` : loading ? 'Loading…' : ''}
          </p>
        </div>
        <button
          onClick={onClose}
          className="px-2 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface-2"
        >
          Close
        </button>
      </div>

      {error && <p className="text-sm mt-3" style={{ color: '#dc2626' }}>{String(error.message ?? error)}</p>}

      {data && data.dats.length === 0 && (
        <p className="text-sm mt-3" style={{ color: 'var(--color-ink-dim)' }}>
          No dat file is loaded for this system. Add its No-Intro or Redump dat under Settings → Maintenance →
          Verification dats.
        </p>
      )}

      {data && data.dats.length > 0 && (
        <>
          <div className="mt-4">
            <div className="font-mono text-[10px] uppercase tracking-wider mb-1" style={{ color: 'var(--color-ink-dim)' }}>
              Regions
            </div>
            <div className="flex flex-wrap gap-1">
              <button
                onClick={() => setRegions(new Set())}
                aria-pressed={regions.size === 0}
                className="px-2 py-1 rounded-sm text-xs surface-2"
                style={regions.size === 0 ? { background: 'var(--color-accent)', color: 'var(--color-bg)' } : undefined}
              >
                All regions
              </button>
              {data.regions.map((r) => (
                <button
                  key={r.region}
                  onClick={() => setRegions((s) => toggled(s, r.region))}
                  aria-pressed={regions.has(r.region)}
                  className="px-2 py-1 rounded-sm text-xs surface-2"
                  style={regions.has(r.region) ? { background: 'var(--color-accent)', color: 'var(--color-bg)' } : undefined}
                >
                  {r.region} <span className="font-mono opacity-70">{r.total}</span>
                </button>
              ))}
            </div>
            <label className="flex items-center gap-2 mt-2 text-xs">
              <input type="checkbox" checked={worldCounts} onChange={(e) => setWorldCounts(e.target.checked)} />
              World releases count for every region
            </label>
          </div>

          <div className="mt-4">
            <div className="font-mono text-[10px] uppercase tracking-wider mb-1" style={{ color: 'var(--color-ink-dim)' }}>
              Also include
            </div>
            <div className="flex flex-wrap gap-x-4 gap-y-1">
              {data.kinds.map((k) => (
                <label key={k.kind} className="flex items-center gap-1 text-xs">
                  <input
                    type="checkbox"
                    checked={include.has(k.kind)}
                    onChange={() => setInclude((s) => toggled(s, k.kind))}
                  />
                  {k.label} <span className="font-mono opacity-70">{k.total}</span>
                </label>
              ))}
            </div>
          </div>

          <div className="mt-4">
            <div className="flex items-center justify-between text-xs font-mono">
              <span>
                {data.owned} owned · {data.wanted} wanted · {data.missing} missing · {total} games
              </span>
              <span>{pct}%</span>
            </div>
            <div className="h-2 rounded-sm mt-1 surface-2 overflow-hidden">
              <div className="h-full" style={{ width: `${pct}%`, background: 'var(--color-accent)' }} />
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 mt-4">
            {SHOW.map((s) => (
              <button
                key={s.key}
                onClick={() => setShow(s.key)}
                aria-pressed={show === s.key}
                className="px-2 py-1 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
                style={show === s.key ? { background: 'var(--color-accent)', color: 'var(--color-bg)' } : undefined}
              >
                {s.label}
              </button>
            ))}
            <input
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Search titles"
              aria-label="Search titles"
              className="px-2 py-1 text-xs rounded-sm surface-2 outline-hidden w-44"
            />
            <div className="flex-1" />
            <button
              onClick={() => want([...selected])}
              disabled={busy || selected.size === 0}
              className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2 disabled:opacity-50"
            >
              Want selected ({selected.size})
            </button>
            <button
              onClick={() => want(missingShown.map((i) => i.title))}
              disabled={busy || missingShown.length === 0}
              className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
              style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
            >
              Want all missing shown ({missingShown.length})
            </button>
          </div>
          {message && <p className="text-xs mt-2">{message}</p>}

          <div className="mt-3 space-y-1">
            {rows.slice(0, MAX_ROWS).map((i) => (
              <div key={i.title} className="flex items-center gap-2 text-sm py-0.5">
                <label className="tap-area">
                  <input
                    type="checkbox"
                    aria-label={`Select ${i.title}`}
                    disabled={i.status !== 'missing'}
                    checked={selected.has(i.title)}
                    onChange={() => setSelected((s) => toggled(s, i.title))}
                  />
                </label>
                <span className="flex-1 min-w-0 truncate" title={i.names.join('\n')}>{i.title}</span>
                {i.kinds.map((k) => (
                  <span key={k} className="font-mono text-[10px] px-1 rounded-sm surface-2">{k}</span>
                ))}
                <span className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
                  {i.regions.join(', ')}
                </span>
                <span className="font-mono text-[10px] w-14 text-right" style={{ color: STATUS_COLOR[i.status] }}>
                  {i.status}
                </span>
              </div>
            ))}
            {rows.length > MAX_ROWS && (
              <p className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
                Showing the first {MAX_ROWS} of {rows.length}. Narrow it with regions or search.
              </p>
            )}
            {rows.length === 0 && !loading && (
              <p className="text-sm" style={{ color: 'var(--color-ink-dim)' }}>Nothing here with these filters.</p>
            )}
          </div>
        </>
      )}
    </section>
  );
}
