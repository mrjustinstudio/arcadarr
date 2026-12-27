import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router';
import GameCard from '../components/GameCard.jsx';
import GameDrawer from '../components/GameDrawer.jsx';
import LibraryToolbar from '../components/LibraryToolbar.jsx';
import AddGameModal from '../components/AddGameModal.jsx';
import EmptyState, { ErrorState, LoadingShimmer } from '../components/EmptyState.jsx';
import { useFetch } from '../useFetch.js';
import { getPage, patchJSON } from '../api.js';

export default function Games() {
  const [selectedId, setSelectedId] = useState(null);
  const [sort, setSort] = useState('title');
  const [view, setView] = useState('grid');
  const [activeFilters, setActiveFilters] = useState(new Set());
  // The system is chosen with the Systems button at the top of every page,
  // which puts it in the address (?platform=snes).
  const [searchParams] = useSearchParams();
  const platformSlug = searchParams.get('platform') || '';
  const [statusFilter, setStatusFilter] = useState('');
  const [q, setQ] = useState('');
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
    if (action === 'delete' &&
        !confirm(`Delete ${ids.length} game(s)? Their editions stay on disk.`)) {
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
      alert('No collections yet. Create one in the Collections page first.');
      return;
    }
    const list = collections.map((c, i) => `${i + 1}. ${c.name} (${c.game_count})`).join('\n');
    const choice = prompt(`Add ${ids.length} game(s) to which collection?\n${list}`);
    const idx = parseInt(choice, 10) - 1;
    if (Number.isNaN(idx) || idx < 0 || idx >= collections.length) return;
    await postJSON(`/api/collections/${collections[idx].id}/games`, { game_ids: ids });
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

  const filters = [
    { id: 'monitored', label: 'Monitored', active: activeFilters.has('monitored') },
    { id: 'unmonitored', label: 'Unmonitored', active: activeFilters.has('unmonitored') },
    { id: 'multi_disc', label: 'Multi-disc', active: activeFilters.has('multi_disc') },
  ];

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

  async function toggleMonitor(g) {
    await patchJSON(`/api/games/${g.id}`, { monitored: !g.monitored });
    refetch();
  }

  let sorted = games ? [...games] : [];
  sorted.sort((a, b) =>
    sort === 'title' ? a.title.localeCompare(b.title) : (b.id ?? 0) - (a.id ?? 0)
  );

  return (
    <div>
      <div className="flex items-end justify-between mb-4 flex-wrap gap-2">
        <div>
          <h1 className="font-display text-2xl tracking-wider">Games</h1>
          <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
            {loading ? 'Loading…' : `${total.toLocaleString('en-US')} ${total === 1 ? 'title' : 'titles'}`}
            {selectMode && ` · ${selected.size} selected`}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {selectMode ? (
            <>
              <button onClick={() => setSelected(new Set(sorted.map((g) => g.id)))}
                      className="px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm surface-2">
                Select all on page
              </button>
              <button onClick={() => setSelected(new Set())}
                      className="px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm surface-2">
                Clear
              </button>
              <span className="mx-1" style={{ borderLeft: '1px solid var(--color-line)', height: 20 }} />
              <button onClick={() => bulkAction('monitor')}
                      disabled={selected.size === 0}
                      className="px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm surface-2 disabled:opacity-50">
                Monitor
              </button>
              <button onClick={() => bulkAction('unmonitor')}
                      disabled={selected.size === 0}
                      className="px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm surface-2 disabled:opacity-50">
                Unmonitor
              </button>
              <button onClick={bulkAddToCollection}
                      disabled={selected.size === 0}
                      className="px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm surface-2 disabled:opacity-50">
                Add to collection
              </button>
              <button onClick={() => bulkAction('delete')}
                      disabled={selected.size === 0}
                      className="px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm disabled:opacity-50"
                      style={{ color: '#ef4444', border: '1px solid var(--color-line)' }}>
                Delete
              </button>
              <button onClick={exitSelect}
                      className="px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm surface">
                Done
              </button>
            </>
          ) : (
            <>
              <button onClick={() => setSelectMode(true)}
                      className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2">
                Select…
              </button>
              <button
                onClick={() => setAddOpen(true)}
                className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider"
                style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
              >
                + Add game
              </button>
            </>
          )}
        </div>
      </div>
      <div className="flex items-center gap-2 mb-3 flex-wrap">
        <input
          value={q}
          onChange={(e) => { setQ(e.target.value); setPage(0); }}
          placeholder="Filter by title…"
          className="px-3 py-1.5 text-sm rounded-sm surface-2 outline-hidden w-56"
          style={{ color: 'var(--color-ink)' }}
          aria-label="Filter by title"
        />
        <select
          value={statusFilter}
          onChange={(e) => { setStatusFilter(e.target.value); setPage(0); }}
          className="px-2 py-1.5 text-xs font-mono rounded-sm surface-2"
          style={{ color: 'var(--color-ink)' }}
          aria-label="Status"
        >
          <option value="">All statuses</option>
          <option value="wanted">Wanted</option>
          <option value="grabbing">Grabbing</option>
          <option value="downloading">Downloading</option>
          <option value="importing">Importing</option>
          <option value="owned">Owned</option>
          <option value="unmonitored">Unmonitored</option>
        </select>
      </div>

      <LibraryToolbar
        sort={sort} onSortChange={setSort}
        view={view} onViewChange={setView}
        filters={filters} onFilterToggle={toggleFilter}
      />

      {error && <ErrorState error={error} onRetry={refetch} />}
      {!error && loading && !games && <LoadingShimmer />}
      {!error && !loading && sorted.length === 0 && (
        <EmptyState
          title="Library is empty"
          hint="Use the search box at the top right to find games on configured metadata providers, then click a result to add it to your library. You can also drop ROMs into your library folder and use Import to bring them in."
        />
      )}

      {sorted.length > 0 && (
        <div
          className="grid gap-3"
          style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(160px, 1fr))' }}
        >
          {sorted.map((g) => (
            <GameCard
              key={g.id}
              game={{
                ...g,
                platform: platformById.get(g.platform_id)?.short_name ?? '—',
                platform_name: platformById.get(g.platform_id)?.name,
                platform_slug: platformById.get(g.platform_id)?.slug,
                year: g.release_date?.slice(0, 4) ?? null,
                cover: g.cover_url,
              }}
              selectMode={selectMode}
              selected={selected.has(g.id)}
              onToggleSelect={(gg) => toggleSelect(gg)}
              onSelect={() => setSelectedId(g.id)}
              onToggleMonitor={() => toggleMonitor(g)}
            />
          ))}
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
          <span>Page {page + 1} of {pages.toLocaleString('en-US')}</span>
          <div className="flex gap-2">
            <button
              onClick={() => setPage((p) => Math.max(0, p - 1))}
              disabled={page === 0}
              className="px-3 py-1 rounded-sm surface-2 disabled:opacity-50"
            >
              Prev
            </button>
            <button
              onClick={() => setPage((p) => p + 1)}
              disabled={page + 1 >= pages}
              className="px-3 py-1 rounded-sm surface-2 disabled:opacity-50"
            >
              Next
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
