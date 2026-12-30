import { Bookmark, CircleCheck, Search, SearchCheck, Trash2 } from 'lucide-react';
import PageToolbar, { ToolbarButton } from '../components/PageToolbar.jsx';
import { useState } from 'react';
import { useSearchParams } from 'react-router';
import { useFetch } from '../useFetch.js';
import { errorText, postJSON } from '../api.js';
import PlatformBadge from '../components/PlatformBadge.jsx';
import EmptyState, { ErrorState, InlinePlaceholder, LoadingShimmer } from '../components/EmptyState.jsx';
import { confirmDialog } from '../confirm.js';
import { N, t, tp } from '../i18n.js';

const TABS = [
  { id: 'missing', label: N('Missing'), path: '/api/wanted' },
  { id: 'cutoff', label: N('Cutoff Unmet'), path: '/api/wanted/cutoff' },
];

export default function Wanted() {
  const [params, setParams] = useSearchParams();
  const tab = TABS.find((x) => x.id === params.get('tab')) ?? TABS[0];
  const [page, setPage] = useState(0);
  const [message, setMessage] = useState(null);
  const limit = 50;
  const path = `${tab.path}?limit=${limit}&offset=${page * limit}`;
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

  function switchTab(id) {
    setParams(id === 'missing' ? {} : { tab: id });
    setPage(0);
    setSelected(new Set());
    setMessage(null);
  }

  async function search(ids) {
    const ok = await confirmDialog({
      title: ids
        ? tp(ids.length, 'Search for the {n} selected game?', 'Search for the {n} selected games?')
        : t('Search for every game in {tab}?', { tab: t(tab.label) }),
      body: t('Arcadarr searches one game a second and grabs the best release for each.'),
      confirmLabel: t('Search'),
      danger: false,
    });
    if (!ok) return;
    setBusy(true);
    setMessage(null);
    try {
      const res = await postJSON('/api/wanted/search-all', { kind: tab.id, ids: ids ?? null });
      setMessage({
        ok: true,
        text: res.queued
          ? tp(res.queued, 'Searching {n} game, one a second. Grabs show up in Activity.', 'Searching {n} games, one a second. Grabs show up in Activity.')
          : t('Nothing to search.'),
      });
      setSelected(new Set());
    } catch (e) {
      setMessage({ ok: false, text: errorText(e) });
    } finally {
      setBusy(false);
    }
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
      <div className="flex items-end justify-between mb-4 gap-3 flex-wrap">
        <div>
          <h1 className="font-display text-2xl tracking-wider">{t('Wanted')}</h1>
          <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
            {loading ? <InlinePlaceholder /> : tp(list.length, '{n} on this page', '{n} on this page')}
          </p>
        </div>
      </div>
      <PageToolbar
        label={t('Wanted')}
        actions={
          <>
            <ToolbarButton adminOnly icon={Search} label={t('Search all')} onClick={() => search(null)} disabled={busy || list.length === 0} />
            <ToolbarButton adminOnly icon={SearchCheck} label={t('Search ({n})', { n: selected.size })} title={t('Search the selected games')}
                           onClick={() => search([...selected])} disabled={selected.size === 0 || busy} />
            <ToolbarButton adminOnly icon={Bookmark} label={t('Unmonitor ({n})', { n: selected.size })}
                           onClick={() => bulk('unmonitor')} disabled={selected.size === 0 || busy} />
            <ToolbarButton adminOnly icon={Trash2} label={t('Delete ({n})', { n: selected.size })} danger
                           onClick={() => bulk('delete')} disabled={selected.size === 0 || busy} />
          </>
        }
      />

      <div role="tablist" aria-label={t('Wanted')} className="flex gap-1 mb-4">
        {TABS.map((x) => (
          <button
            key={x.id}
            role="tab"
            aria-selected={tab.id === x.id}
            onClick={() => switchTab(x.id)}
            className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider"
            style={
              tab.id === x.id
                ? { background: 'var(--color-accent)', color: 'var(--color-bg)' }
                : { background: 'var(--color-surface-2)', color: 'var(--color-ink)' }
            }
          >
            {t(x.label)}
          </button>
        ))}
      </div>

      {message && (
        <p
          className="font-mono text-xs mb-3"
          role={message.ok ? 'status' : 'alert'}
          style={{ color: message.ok ? 'var(--color-ok)' : 'var(--color-bad)' }}
        >
          {message.text}
        </p>
      )}

      {error && <ErrorState error={error} onRetry={refetch} />}
      {!error && loading && !wanted && <LoadingShimmer />}
      {!error && !loading && list.length === 0 && tab.id === 'missing' && (
        <EmptyState
          title={t('Nothing wanted')}
          hint={t("Monitored games without an Edition will appear here. Add games via the search bar — they'll show up until a ROM is imported or grabbed.")}
        />
      )}
      {!error && !loading && list.length === 0 && tab.id === 'cutoff' && (
        <EmptyState
          icon={<CircleCheck size={32} />}
          title={t('Every copy meets its cutoff')}
          hint={t("Monitored games whose best copy scores below their quality profile's cutoff show here, so Arcadarr can look for a better one.")}
        />
      )}

      {list.length > 0 && (
        <>
          <div className="surface rounded-lg overflow-x-auto">
            <table className="w-full text-sm">
              <thead style={{ background: 'var(--color-surface-2)' }}>
                <tr className="font-mono text-[10px] uppercase tracking-wider text-left">
                  <th className="px-3 py-2 w-8 admin-only">
                    <label className="tap-area">
                      <input
                        type="checkbox"
                        onChange={(e) => selectAll(e.target.checked)}
                        checked={selected.size > 0 && selected.size === list.length}
                        aria-label={t('Select all')}
                      />
                    </label>
                  </th>
                  <th className="px-3 py-2">{t('Title')}</th>
                  <th className="px-3 py-2">{t('Platform')}</th>
                  <th className="px-3 py-2">{t('Year')}</th>
                  {tab.id === 'cutoff' && <th className="px-3 py-2">{t('Score / cutoff')}</th>}
                  <th className="px-3 py-2 text-right">{t('Status')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divider">
                {list.map((g) => {
                  const p = platformById.get(g.platform_id);
                  return (
                    <tr key={g.id}>
                      <td className="px-3 py-2 admin-only">
                        <label className="tap-area">
                          <input
                            type="checkbox"
                            checked={selected.has(g.id)}
                            onChange={() => toggle(g.id)}
                            aria-label={t('Select {name}', { name: g.title })}
                          />
                        </label>
                      </td>
                      <td className="px-3 py-2">{g.title}</td>
                      <td className="px-3 py-2"><PlatformBadge platform={p?.short_name ?? p?.slug} reserve={!platforms} /></td>
                      <td className="px-3 py-2 font-mono text-xs">
                        {g.release_date?.slice(0, 4) ?? '—'}
                      </td>
                      {tab.id === 'cutoff' && (
                        <td className="px-3 py-2 font-mono text-xs">
                          {g.best_score ?? '—'} / {g.cutoff ?? '—'}
                        </td>
                      )}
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
            <span>{t('Page {n}', { n: page + 1 })}</span>
            <div className="flex gap-2">
              <button
                onClick={() => setPage((p) => Math.max(0, p - 1))}
                disabled={page === 0}
                className="px-3 py-1 rounded-sm surface-2 disabled:opacity-50"
              >
                {t('Prev')}
              </button>
              <button
                onClick={() => setPage((p) => p + 1)}
                disabled={list.length < limit}
                className="px-3 py-1 rounded-sm surface-2 disabled:opacity-50"
              >
                {t('Next')}
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
