import { X } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useFetch } from '../useFetch.js';
import { postJSON, patchJSON, del } from '../api.js';
import { confirmDialog } from '../confirm.js';
import { useIsAdmin } from '../useAuth.js';
import { t, tp } from '../i18n.js';

export default function Collections() {
  const { data: collections, refetch } = useFetch('/api/collections');
  const [selected, setSelected] = useState(null);
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);

  async function create(e) {
    e.preventDefault();
    if (!name.trim()) return;
    setBusy(true);
    try {
      const row = await postJSON('/api/collections', { name: name.trim() });
      setName('');
      refetch();
      setSelected(row.id);
    } finally { setBusy(false); }
  }

  async function rename(id, newName) {
    if (!newName.trim()) return;
    await patchJSON(`/api/collections/${id}`, { name: newName.trim() });
    refetch();
  }

  async function remove(id) {
    const ok = await confirmDialog({
      title: t('Delete this collection?'),
      body: t('The games stay in the library; only the collection goes.'),
      confirmLabel: t('Delete'),
    });
    if (!ok) return;
    await del(`/api/collections/${id}`);
    if (selected === id) setSelected(null);
    refetch();
  }

  return (
    <div>
      <div className="mb-4">
        <h1 className="font-display text-2xl tracking-wider">{t('Collections')}</h1>
        <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
          {t('Operator-curated groupings — JRPGs, GOTY 2025, kid-safe, etc.')}
        </p>
      </div>

      <div className="grid md:grid-cols-[280px_1fr] gap-4">
        <aside className="space-y-2">
          <form onSubmit={create} className="admin-only flex items-center gap-2">
            <input
              value={name} onChange={(e) => setName(e.target.value)}
              placeholder={t('New collection name')}
              className="flex-1 px-2 py-1 text-sm rounded-sm surface-2 outline-hidden"
              style={{ color: 'var(--color-ink)' }}
            />
            <button
              type="submit" disabled={busy || !name.trim()}
              className="px-3 py-1 text-xs font-mono uppercase tracking-wider rounded-sm disabled:opacity-50"
              style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
            >
              {busy ? '…' : t('Add')}
            </button>
          </form>

          {(collections ?? []).length === 0 && (
            <div className="surface-2 rounded-sm p-3 text-xs"
                 style={{ color: 'var(--color-ink-dim)' }}>
              {t('No collections yet. Create one to start grouping games.')}
            </div>
          )}

          {(collections ?? []).map((c) => (
            <button
              key={c.id}
              onClick={() => setSelected(c.id)}
              className="w-full text-left p-3 rounded-sm surface-2"
              style={{
                outline: selected === c.id ? '1px solid var(--color-accent)' : 'none',
              }}
            >
              <div className="font-display text-sm">{c.name}</div>
              <div className="font-mono text-[10px]"
                   style={{ color: 'var(--color-ink-dim)' }}>
                {tp(c.game_count, '{n} game', '{n} games')}
              </div>
            </button>
          ))}
        </aside>

        <main>
          {selected ? (
            <CollectionDetail
              cid={selected}
              onRename={rename}
              onDelete={() => remove(selected)}
              onChange={refetch}
            />
          ) : (
            <div className="surface-2 rounded-sm p-6 text-sm"
                 style={{ color: 'var(--color-ink-dim)' }}>
              {t('Pick a collection from the list, or create a new one.')}
            </div>
          )}
        </main>
      </div>
    </div>
  );
}

function CollectionDetail({ cid, onRename, onDelete, onChange }) {
  const admin = useIsAdmin();
  const { data: games, refetch } = useFetch(`/api/collections/${cid}/games`);
  const { data: collection } = useFetch(`/api/collections`);
  const meta = (collection ?? []).find((c) => c.id === cid);
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState('');
  const [pickerOpen, setPickerOpen] = useState(false);

  useEffect(() => { setEditing(false); setName(meta?.name ?? ''); }, [meta?.name, cid]);

  async function bulkMonitor(value) {
    await postJSON(`/api/collections/${cid}/monitor`, { monitored: value });
    onChange();
  }

  async function removeGame(gid) {
    await del(`/api/collections/${cid}/games/${gid}`);
    refetch();
    onChange();
  }

  return (
    <div>
      <div className="flex items-center gap-2 mb-3 flex-wrap">
        {editing ? (
          <input
            value={name} onChange={(e) => setName(e.target.value)}
            onBlur={async () => { await onRename(cid, name); setEditing(false); }}
            onKeyDown={async (e) => {
              if (e.key === 'Enter') { await onRename(cid, name); setEditing(false); }
              if (e.key === 'Escape') setEditing(false);
            }}
            autoFocus
            className="font-display text-xl px-2 py-1 rounded-sm surface-2 outline-hidden"
            style={{ color: 'var(--color-ink)' }}
          />
        ) : (
          <h2 onClick={() => { if (!admin) return; setName(meta?.name ?? ''); setEditing(true); }}
              className={`font-display text-xl${admin ? ' cursor-pointer' : ''}`}>
            {meta?.name ?? '—'}
          </h2>
        )}
        <span className="font-mono text-[10px]"
              style={{ color: 'var(--color-ink-dim)' }}>
          {tp((games ?? []).length, '{n} games', '{n} games')}
        </span>

        <div className="ml-auto flex items-center gap-1">
          <button onClick={() => setPickerOpen(true)}
                  className="admin-only px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm surface-2">
            {t('Add games')}
          </button>
          <button onClick={() => bulkMonitor(true)}
                  className="admin-only px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm surface-2">
            {t('Monitor all')}
          </button>
          <button onClick={() => bulkMonitor(false)}
                  className="admin-only px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm surface-2">
            {t('Unmonitor all')}
          </button>
          <button onClick={onDelete}
                  className="admin-only px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm"
                  style={{ color: 'var(--color-bad)', border: '1px solid var(--color-line)' }}>
            {t('Delete')}
          </button>
        </div>
      </div>

      {(games ?? []).length === 0 ? (
        <div className="surface-2 rounded-sm p-6 text-sm"
             style={{ color: 'var(--color-ink-dim)' }}>
          {t('No games in this collection yet. Click {add} to populate.', { add: <strong>{t('Add games')}</strong> })}
        </div>
      ) : (
        <div className="surface-2 rounded-sm divide-y divider">
          {games.map((g) => (
            <div key={g.id} className="px-3 py-2 flex items-center justify-between gap-3">
              <div>
                <div className="text-sm">{g.title}</div>
                <div className="font-mono text-[10px]"
                     style={{ color: 'var(--color-ink-dim)' }}>
                  {g.platform_slug ?? ''}{g.monitored === false ? ` · ${t('unmonitored')}` : ''}
                </div>
              </div>
              <button onClick={() => removeGame(g.id)}
                      className="admin-only text-[10px] font-mono uppercase tracking-wider"
                      style={{ color: 'var(--color-ink-dim)' }}>
                {t('Remove')}
              </button>
            </div>
          ))}
        </div>
      )}

      {pickerOpen && (
        <GamePicker
          cid={cid}
          existingIds={new Set((games ?? []).map((g) => g.id))}
          onClose={() => setPickerOpen(false)}
          onAdded={() => { refetch(); onChange(); }}
        />
      )}
    </div>
  );
}

function GamePicker({ cid, existingIds, onClose, onAdded }) {
  const [q, setQ] = useState('');
  const { data } = useFetch(`/api/games?q=${encodeURIComponent(q)}&limit=50`);
  const [picked, setPicked] = useState(new Set());
  const [busy, setBusy] = useState(false);

  async function commit() {
    if (picked.size === 0) return onClose();
    setBusy(true);
    try {
      await postJSON(`/api/collections/${cid}/games`, {
        game_ids: [...picked],
      });
      onAdded();
      onClose();
    } finally { setBusy(false); }
  }

  function toggle(id) {
    const next = new Set(picked);
    if (next.has(id)) next.delete(id); else next.add(id);
    setPicked(next);
  }

  const games = (data?.games ?? data ?? []).filter((g) => !existingIds.has(g.id));

  return (
    <>
      <div className="fixed inset-0 z-40 bg-black/40" onClick={onClose} />
      <aside
        className="fixed top-0 right-0 z-50 h-full w-full max-w-md surface overflow-y-auto p-4"
        style={{ borderLeft: '1px solid var(--color-line)' }}
      >
        <div className="flex items-center justify-between mb-3">
          <h3 className="font-display text-lg">{t('Add games')}</h3>
          <button onClick={onClose} className="text-xl leading-none w-11 h-11 -mr-2 shrink-0 flex items-center justify-center" aria-label={t('Close')}><X size={20} aria-hidden="true" /></button>
        </div>
        <input
          value={q} onChange={(e) => setQ(e.target.value)}
          placeholder={t('Search by title…')}
          autoFocus
          className="w-full px-3 py-2 mb-3 text-sm rounded-sm surface-2 outline-hidden"
          style={{ color: 'var(--color-ink)' }}
        />

        <div className="space-y-1 mb-4 max-h-[60vh] overflow-y-auto">
          {games.length === 0 && (
            <div className="text-xs p-3 surface-2 rounded-sm"
                 style={{ color: 'var(--color-ink-dim)' }}>
              {t('No matches.')}
            </div>
          )}
          {games.map((g) => (
            <label key={g.id}
                   className="flex items-center gap-2 px-2 py-1 rounded-sm surface-2 cursor-pointer">
              <input
                type="checkbox"
                checked={picked.has(g.id)}
                onChange={() => toggle(g.id)}
              />
              <span className="text-sm flex-1 truncate">{g.title}</span>
              <span className="font-mono text-[10px]"
                    style={{ color: 'var(--color-ink-dim)' }}>
                {g.platform_slug}
              </span>
            </label>
          ))}
        </div>

        <div className="flex items-center justify-between">
          <span className="text-xs" style={{ color: 'var(--color-ink-dim)' }}>
            {tp(picked.size, '{n} selected', '{n} selected')}
          </span>
          <button
            onClick={commit}
            disabled={busy || picked.size === 0}
            className="px-3 py-1.5 text-xs font-mono uppercase tracking-wider rounded-sm disabled:opacity-50"
            style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
          >
            {busy ? t('Adding…') : tp(picked.size, 'Add {n}', 'Add {n}')}
          </button>
        </div>
      </aside>
    </>
  );
}
