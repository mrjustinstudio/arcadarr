import {
  ArrowUpDown, Bookmark, BookmarkCheck, CheckSquare, Eye, Filter, FolderPlus, Plus, RefreshCw,
  SlidersHorizontal, Square, SquareCheck, Trash2, X,
} from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router';
import GameCard from '../components/GameCard.jsx';
import GameDrawer from '../components/GameDrawer.jsx';
import GameThumb from '../components/GameThumb.jsx';
import PageToolbar, { MenuCheck, MenuHeading, MenuRadio, ToolbarButton, ToolbarMenu } from '../components/PageToolbar.jsx';
import { useSaved } from '../saved.js';
import AddGameModal from '../components/AddGameModal.jsx';
import EmptyState, { ErrorState, InlinePlaceholder, LoadingShimmer } from '../components/EmptyState.jsx';
import { useFetch } from '../useFetch.js';
import { getPage, patchJSON } from '../api.js';
import { exactMatch } from '../titleMatch.js';
import { chooseDialog, confirmDialog, noticeDialog } from '../confirm.js';
import { toast } from '../toast.js';
import { N, t, tp } from '../i18n.js';

export default function Games() {
  // View choices are kept for next time (DESIGN-RULES B2.2).
  const [savedSort, setSort] = useSaved('games.sort', 'title');
  const [savedView, setView] = useSaved('games.view', 'posters');
  const [posterSize, setPosterSize] = useSaved('games.posterSize', 'medium');
  const [savedColumns, setColumns] = useSaved('games.columns', DEFAULT_COLUMNS);
  // A saved value this version doesn't know falls back to the default.
  const sort = SORTS.some((s) => s.id === savedSort) ? savedSort : 'title';
  const view = VIEWS.some((v) => v.id === savedView) ? savedView : 'posters';
  const columns = Array.isArray(savedColumns) ? savedColumns : DEFAULT_COLUMNS;
  const [activeFilters, setActiveFilters] = useState(new Set());
  // The address carries what can be shared and reloaded: the system
  // (?platform=snes, from the Systems button), the title search (?q=) and
  // the open game (?game=12). Requestarr links to /games?platform=&q=.
  const [searchParams, setSearchParams] = useSearchParams();
  const platformSlug = searchParams.get('platform') || '';
  const q = searchParams.get('q') || '';
  const selectedId = Number(searchParams.get('game')) || null;
  const [statusFilter, setStatusFilter] = useState('');

  function setParam(name, value) {
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (value === null || value === undefined || value === '') next.delete(name);
        else next.set(name, String(value));
        return next;
      },
      { replace: true },
    );
  }
  const setQ = (value) => setParam('q', value);
  const setSelectedId = (id) => setParam('game', id);
  const [addOpen, setAddOpen] = useState(false);
  const [selectMode, setSelectMode] = useState(false);
  const [selected, setSelected] = useState(new Set());

  function toggleSelect(g) {
    setSelected((s) => {
      const next = new Set(s);
      if (next.has(g.id)) next.delete(g.id);
      else next.add(g.id);
      return next;
    });
  }

  function exitSelect() {
    setSelectMode(false);
    setSelected(new Set());
  }

  async function bulkAction(action) {
    const ids = [...selected];
    if (ids.length === 0) return;
    if (
      action === 'delete' &&
      !(await confirmDialog({
        title: tp(ids.length, 'Delete {n} game?', 'Delete {n} games?'),
        body: t('They leave the library. Their files stay on disk.'),
        confirmLabel: t('Delete'),
      }))
    ) {
      return;
    }
    const { postJSON } = await import('../api.js');
    await postJSON('/api/games/bulk', { ids, action });
    exitSelect();
    refetch();
  }

  async function bulkAddToCollection() {
    const ids = [...selected];
    if (ids.length === 0) return;
    const { getJSON, postJSON } = await import('../api.js');
    const collections = await getJSON('/api/collections');
    if (!collections || collections.length === 0) {
      await noticeDialog({
        title: t('No collections yet'),
        body: t('Make one on the Collections page first, then add games to it.'),
      });
      return;
    }
    const id = await chooseDialog({
      title: tp(ids.length, 'Add {n} game to which collection?', 'Add {n} games to which collection?'),
      options: collections.map((c) => ({ value: c.id, label: `${c.name} (${c.game_count})` })),
      confirmLabel: t('Add'),
    });
    if (id == null) return;
    await postJSON(`/api/collections/${id}/games`, { game_ids: ids });
    const name = collections.find((c) => c.id === id)?.name;
    toast.success(t('Added to {name}.', { name }));
    exitSelect();
  }

  const [page, setPage] = useState(0);
  useEffect(() => setPage(0), [platformSlug]);
  const limit = 60;
  const params = new URLSearchParams();
  if (activeFilters.has('monitored')) params.set('monitored', 'true');
  if (activeFilters.has('unmonitored')) params.set('monitored', 'false');
  if (activeFilters.has('multi_disc')) params.set('multi_disc', 'true');
  if (platformSlug) params.set('platform', platformSlug);
  if (statusFilter) params.set('status', statusFilter);
  if (q.trim()) params.set('q', q.trim());
  if (sort !== 'title') params.set('sort', sort);
  params.set('limit', String(limit));
  params.set('offset', String(page * limit));
  const path = `/api/games?${params}`;

  const { data, loading, error, refetch } = useFetch(path, getPage);
  const games = data?.items;
  const total = data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / limit));
  const { data: platforms } = useFetch('/api/platforms');

  const platformBySlug = new Map((platforms ?? []).map((p) => [p.slug, p]));
  const platformById = new Map((platforms ?? []).map((p) => [p.id, p]));

  // A link that arrives with ?q= (Requestarr's platform + title) opens the
  // game when exactly one matches; otherwise the filtered list stays.
  // Only for the search the page was opened with, not while typing.
  const arrivedWith = useRef(q && !selectedId ? `${platformSlug}|${q}` : null);
  useEffect(() => {
    if (!arrivedWith.current || !games) return;
    if (arrivedWith.current !== `${platformSlug}|${q}`) {
      arrivedWith.current = null;
      return;
    }
    arrivedWith.current = null;
    const hit = exactMatch(games, q);
    if (hit) setSelectedId(hit.id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [games, platformSlug, q]);

  function toggleFilter(id) {
    setActiveFilters((prev) => {
      const next = new Set(prev);
      // Monitored filters are mutually exclusive.
      if (id === 'monitored' || id === 'unmonitored') {
        next.delete('monitored');
        next.delete('unmonitored');
      }
      prev.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
    setPage(0);
  }
  const filterCount = activeFilters.size + (statusFilter ? 1 : 0);

  async function toggleMonitor(g) {
    await patchJSON(`/api/games/${g.id}`, { monitored: !g.monitored });
    refetch();
  }

  // The server sorts (so paging follows the order); this only adds names.
  const sorted = (games ?? []).map((g) => {
    const p = platformById.get(g.platform_id);
    return {
      ...g,
      platform: p?.short_name ?? '—',
      platform_name: p?.name,
      platform_slug: p?.slug,
      year: g.release_date?.slice(0, 4) ?? null,
      cover: g.cover_url,
    };
  });

  return (
    <div>
      <div className="flex items-end justify-between mb-4 flex-wrap gap-2">
        <div>
          <h1 className="font-display text-2xl tracking-wider">{t('Games')}</h1>
          <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
            {loading ? <InlinePlaceholder /> : tp(total, '{n} title', '{n} titles')}
            {selectMode && ` · ${tp(selected.size, '{n} selected', '{n} selected')}`}
          </p>
        </div>
      </div>
      <PageToolbar
        label={t('Games')}
        actions={selectMode ? (
          <>
            <ToolbarButton icon={SquareCheck} label={t('Select all')} title={t('Select every game on this page')} onClick={() => setSelected(new Set(sorted.map((g) => g.id)))} />
            <ToolbarButton icon={Square} label={t('Clear')} onClick={() => setSelected(new Set())} disabled={selected.size === 0} />
            <ToolbarButton icon={BookmarkCheck} label={t('Monitor')} onClick={() => bulkAction('monitor')} disabled={selected.size === 0} />
            <ToolbarButton icon={Bookmark} label={t('Unmonitor')} onClick={() => bulkAction('unmonitor')} disabled={selected.size === 0} />
            <ToolbarButton icon={FolderPlus} label={t('Collection')} title={t('Add to collection')} onClick={bulkAddToCollection} disabled={selected.size === 0} />
            <ToolbarButton icon={Trash2} label={t('Delete')} danger onClick={() => bulkAction('delete')} disabled={selected.size === 0} />
            <ToolbarButton icon={X} label={t('Done')} onClick={exitSelect} />
          </>
        ) : (
          <>
            <ToolbarButton adminOnly icon={Plus} label={t('Add game')} onClick={() => setAddOpen(true)} />
            <ToolbarButton icon={RefreshCw} label={t('Refresh')} onClick={refetch} />
            <ToolbarButton adminOnly icon={CheckSquare} label={t('Select')} onClick={() => setSelectMode(true)} />
          </>
        )}
      >
        <ToolbarMenu icon={SlidersHorizontal} label={t('Options')}>
          {view === 'posters' && (
            <>
              <MenuHeading>{t('Poster size')}</MenuHeading>
              {POSTER_SIZES.map((s) => (
                <MenuRadio key={s.id} checked={posterSize === s.id} onSelect={() => setPosterSize(s.id)}>{t(s.label)}</MenuRadio>
              ))}
            </>
          )}
          {view === 'table' && (
            <>
              <MenuHeading>{t('Columns')}</MenuHeading>
              {COLUMNS.map((c) => (
                <MenuCheck key={c.id} checked={columns.includes(c.id)}
                           onToggle={() => setColumns(columns.includes(c.id) ? columns.filter((x) => x !== c.id) : [...columns, c.id])}>
                  {t(c.label)}
                </MenuCheck>
              ))}
            </>
          )}
          {view === 'overview' && <MenuHeading>{t('Nothing to set for this view')}</MenuHeading>}
        </ToolbarMenu>
        <ToolbarMenu icon={Eye} label={t('View')}>
          {VIEWS.map((v) => (
            <MenuRadio key={v.id} checked={view === v.id} onSelect={() => setView(v.id)}>{t(v.label)}</MenuRadio>
          ))}
        </ToolbarMenu>
        <ToolbarMenu icon={ArrowUpDown} label={t('Sort')}>
          {SORTS.map((s) => (
            <MenuRadio key={s.id} checked={sort === s.id} onSelect={() => { setSort(s.id); setPage(0); }}>{t(s.label)}</MenuRadio>
          ))}
        </ToolbarMenu>
        <ToolbarMenu icon={Filter} label={t('Filter')} badge={filterCount || null}>
          <MenuCheck checked={activeFilters.has('monitored')} onToggle={() => toggleFilter('monitored')}>{t('Monitored')}</MenuCheck>
          <MenuCheck checked={activeFilters.has('unmonitored')} onToggle={() => toggleFilter('unmonitored')}>{t('Unmonitored')}</MenuCheck>
          <MenuCheck checked={activeFilters.has('multi_disc')} onToggle={() => toggleFilter('multi_disc')}>{t('Several discs')}</MenuCheck>
          <MenuHeading>{t('Status')}</MenuHeading>
          {STATUSES.map((s) => (
            <MenuRadio key={s.id} checked={statusFilter === s.id} onSelect={() => { setStatusFilter(s.id); setPage(0); }}>{t(s.label)}</MenuRadio>
          ))}
        </ToolbarMenu>
      </PageToolbar>
      <div className="flex items-center gap-2 mb-3 flex-wrap">
        <input
          value={q}
          onChange={(e) => { setQ(e.target.value); setPage(0); }}
          placeholder={t('Filter by title…')}
          className="px-3 text-sm rounded-md surface-2 outline-hidden w-64"
          style={{ color: 'var(--color-ink)', minHeight: 36 }}
          aria-label={t('Filter by title')}
        />
      </div>

      {error && <ErrorState error={error} onRetry={refetch} />}
      {!error && loading && !games && <LoadingShimmer variant={view === 'posters' ? 'cards' : 'rows'} />}
      {!error && !loading && sorted.length === 0 && (
        <EmptyState
          title={t('Library is empty')}
          hint={t('Use the search box at the top right to find games on configured metadata providers, then click a result to add it to your library. You can also drop ROMs into your library folder and use Import to bring them in.')}
        />
      )}

      {sorted.length > 0 && view === 'posters' && (
        <div
          className="grid gap-3"
          style={{ gridTemplateColumns: `repeat(auto-fill, minmax(${(POSTER_SIZES.find((s) => s.id === posterSize) ?? POSTER_SIZES[1]).px}px, 1fr))` }}
        >
          {sorted.map((g) => (
            <GameCard
              key={g.id}
              game={g}
              selectMode={selectMode}
              selected={selected.has(g.id)}
              onToggleSelect={(gg) => toggleSelect(gg)}
              onSelect={() => setSelectedId(g.id)}
              onToggleMonitor={() => toggleMonitor(g)}
            />
          ))}
        </div>
      )}

      {sorted.length > 0 && view === 'overview' && (
        <ul className="space-y-2">
          {sorted.map((g) => (
            <li key={g.id} className="surface rounded-lg p-3 flex gap-3"
                style={{ outline: selected.has(g.id) ? '2px solid var(--color-accent)' : 'none' }}>
              {selectMode && (
                <input type="checkbox" checked={selected.has(g.id)} onChange={() => toggleSelect(g)}
                       aria-label={t('Select {title}', { title: g.title })} className="self-start mt-1" />
              )}
              <button type="button" onClick={() => (selectMode ? toggleSelect(g) : setSelectedId(g.id))}
                      className="shrink-0" aria-label={t('Open {title}', { title: g.title })}>
                <GameThumb game={g} width={72} />
              </button>
              <div className="min-w-0 flex-1">
                <div className="flex items-baseline gap-2 flex-wrap">
                  <button type="button" onClick={() => setSelectedId(g.id)} className="font-display text-base text-left hover:underline">
                    {g.title}
                  </button>
                  <span className="text-sm" style={{ color: 'var(--color-ink-dim)' }}>
                    {[g.platform_name, g.year].filter(Boolean).join(' · ')}
                  </span>
                  <MonitorButton game={g} onToggle={() => toggleMonitor(g)} />
                </div>
                <div className="text-xs mt-0.5 capitalize" style={{ color: 'var(--color-ink-dim)' }}>{g.status}</div>
                <p className="text-sm mt-1 line-clamp-3" style={{ color: 'var(--color-ink-dim)' }}>
                  {g.description || t('No description yet.')}
                </p>
              </div>
            </li>
          ))}
        </ul>
      )}

      {sorted.length > 0 && view === 'table' && (
        <div className="surface rounded-lg overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left" style={{ color: 'var(--color-ink-dim)' }}>
                {selectMode && <th className="px-3 py-2 w-8"><span className="sr-only">{t('Select')}</span></th>}
                <th className="px-3 py-2 font-semibold">{t('Title')}</th>
                {COLUMNS.filter((c) => columns.includes(c.id)).map((c) => (
                  <th key={c.id} className="px-3 py-2 font-semibold">{t(c.label)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {sorted.map((g) => (
                <tr key={g.id} className="border-t divider"
                    style={{ background: selected.has(g.id) ? 'var(--color-surface-2)' : undefined }}>
                  {selectMode && (
                    <td className="px-3 py-2">
                      <input type="checkbox" checked={selected.has(g.id)} onChange={() => toggleSelect(g)} aria-label={t('Select {title}', { title: g.title })} />
                    </td>
                  )}
                  <td className="px-3 py-2">
                    <button type="button" onClick={() => setSelectedId(g.id)} className="text-left hover:underline">{g.title}</button>
                  </td>
                  {columns.includes('system') && <td className="px-3 py-2">{g.platform_name ?? g.platform}</td>}
                  {columns.includes('year') && <td className="px-3 py-2">{g.year ?? '—'}</td>}
                  {columns.includes('status') && <td className="px-3 py-2 capitalize">{g.status}</td>}
                  {columns.includes('monitored') && (
                    <td className="px-3 py-2"><MonitorButton game={g} onToggle={() => toggleMonitor(g)} /></td>
                  )}
                  {columns.includes('rating') && <td className="px-3 py-2">{g.rating != null ? Math.round(g.rating) : '—'}</td>}
                  {columns.includes('added') && <td className="px-3 py-2">{g.added_at?.slice(0, 10)}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <GameDrawer
        key={selectedId} // another game starts with nothing searched
        gameId={selectedId}
        onClose={() => setSelectedId(null)}
        platformBySlug={platformBySlug}
      />

      <AddGameModal
        open={addOpen}
        onClose={() => setAddOpen(false)}
        onAdded={(created) => {
          // Open the newly created game in the drawer + refresh the list.
          if (created?.id) setSelectedId(created.id);
          refetch();
        }}
      />

      {sorted.length > 0 && (
        <div className="flex items-center justify-between mt-4 font-mono text-xs"
             style={{ color: 'var(--color-ink-dim)' }}>
          <span>{t('Page {page} of {pages}', { page: page + 1, pages: pages.toLocaleString('en-US') })}</span>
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
              disabled={page + 1 >= pages}
              className="px-3 py-1 rounded-sm surface-2 disabled:opacity-50"
            >
              {t('Next')}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

const VIEWS = [
  { id: 'posters', label: N('Posters') },
  { id: 'overview', label: N('Overview') },
  { id: 'table', label: N('Table') },
];
const SORTS = [
  { id: 'title', label: N('Title') },
  { id: 'added', label: N('Date added') },
  { id: 'released', label: N('Release date') },
  { id: 'rating', label: N('Rating') },
  { id: 'system', label: N('System') },
];
const POSTER_SIZES = [
  { id: 'small', label: N('Small'), px: 120 },
  { id: 'medium', label: N('Medium'), px: 160 },
  { id: 'large', label: N('Large'), px: 220 },
];
const DEFAULT_COLUMNS = ['system', 'year', 'status', 'monitored'];
const COLUMNS = [
  { id: 'system', label: N('System') },
  { id: 'year', label: N('Year') },
  { id: 'status', label: N('Status') },
  { id: 'monitored', label: N('Monitored') },
  { id: 'rating', label: N('Rating') },
  { id: 'added', label: N('Added') },
];
const STATUSES = [
  { id: '', label: N('Any status') },
  { id: 'wanted', label: N('Wanted') },
  { id: 'grabbing', label: N('Grabbing') },
  { id: 'downloading', label: N('Downloading') },
  { id: 'importing', label: N('Importing') },
  { id: 'owned', label: N('Owned') },
  { id: 'unmonitored', label: N('Unmonitored') },
];

function MonitorButton({ game, onToggle }) {
  return (
    <button
      type="button"
      onClick={onToggle}
      aria-pressed={Boolean(game.monitored)}
      aria-label={game.monitored ? t('Stop monitoring {title}', { title: game.title }) : t('Monitor {title}', { title: game.title })}
      title={game.monitored ? t('Monitored') : t('Not monitored')}
      style={{ color: game.monitored ? 'var(--color-accent)' : 'var(--color-ink-dim)' }}
    >
      {game.monitored
        ? <BookmarkCheck size={16} fill="currentColor" stroke="var(--color-bg)" aria-hidden="true" />
        : <Bookmark size={16} aria-hidden="true" />}
    </button>
  );
}
