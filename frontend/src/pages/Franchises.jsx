import { useState } from 'react';
import { useFetch } from '../useFetch.js';
import { postJSON, del } from '../api.js';

export default function Franchises() {
  const { data: franchises, refetch } = useFetch('/api/franchises');
  const [selected, setSelected] = useState(null);
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);

  async function create(e) {
    e.preventDefault();
    if (!name.trim()) return;
    setBusy(true);
    try {
      const row = await postJSON('/api/franchises', { name: name.trim() });
      setName('');
      refetch();
      setSelected(row.id);
    } finally { setBusy(false); }
  }

  async function remove(id) {
    if (!confirm('Delete this franchise? Member games are kept; their franchise_id is cleared.')) return;
    await del(`/api/franchises/${id}`);
    if (selected === id) setSelected(null);
    refetch();
  }

  return (
    <div>
      <div className="mb-4">
        <h1 className="font-display text-2xl tracking-wider">Franchises</h1>
        <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
          Series of related games — Castlevania, Final Fantasy, Mario. Auto-populated from
          IGDB during metadata refresh; create extras here if needed.
        </p>
      </div>

      <div className="grid md:grid-cols-[280px_1fr] gap-4">
        <aside className="space-y-2">
          <form onSubmit={create} className="flex items-center gap-2">
            <input
              value={name} onChange={(e) => setName(e.target.value)}
              placeholder="New franchise name"
              className="flex-1 px-2 py-1 text-sm rounded-sm surface-2 outline-hidden"
              style={{ color: 'var(--color-ink)' }}
            />
            <button
              type="submit" disabled={busy || !name.trim()}
              className="px-3 py-1 text-xs font-mono uppercase tracking-wider rounded-sm disabled:opacity-50"
              style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
            >
              {busy ? '…' : 'Add'}
            </button>
          </form>

          {(franchises ?? []).length === 0 && (
            <div className="surface-2 rounded-sm p-3 text-xs"
                 style={{ color: 'var(--color-ink-dim)' }}>
              No franchises yet. They auto-populate as IGDB metadata flows in.
            </div>
          )}

          {(franchises ?? []).map((f) => (
            <button
              key={f.id}
              onClick={() => setSelected(f.id)}
              className="w-full text-left p-3 rounded-sm surface-2"
              style={{
                outline: selected === f.id ? '1px solid var(--color-accent)' : 'none',
              }}
            >
              <div className="font-display text-sm">{f.name}</div>
              <div className="font-mono text-[10px]"
                   style={{ color: 'var(--color-ink-dim)' }}>
                {f.game_count} game{f.game_count === 1 ? '' : 's'}
                {f.igdb_id ? ` · IGDB ${f.igdb_id}` : ''}
              </div>
            </button>
          ))}
        </aside>

        <main>
          {selected ? (
            <FranchiseDetail
              fid={selected}
              onDelete={() => remove(selected)}
            />
          ) : (
            <div className="surface-2 rounded-sm p-6 text-sm"
                 style={{ color: 'var(--color-ink-dim)' }}>
              Pick a franchise to see its member games.
            </div>
          )}
        </main>
      </div>
    </div>
  );
}

function FranchiseDetail({ fid, onDelete }) {
  const { data } = useFetch(`/api/franchises/${fid}/games`);
  const games = data?.games ?? [];
  const meta = data?.franchise;

  return (
    <div>
      <div className="flex items-center gap-2 mb-3 flex-wrap">
        <h2 className="font-display text-xl">{meta?.name ?? '—'}</h2>
        <span className="font-mono text-[10px]"
              style={{ color: 'var(--color-ink-dim)' }}>
          {games.length} game{games.length === 1 ? '' : 's'}
        </span>
        <button
          onClick={onDelete}
          className="ml-auto px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm"
          style={{ color: '#ef4444', border: '1px solid var(--color-line)' }}
        >
          Delete
        </button>
      </div>

      {games.length === 0 ? (
        <div className="surface-2 rounded-sm p-6 text-sm"
             style={{ color: 'var(--color-ink-dim)' }}>
          No games yet. Members are linked from the metadata pipeline when IGDB returns a
          franchise relationship.
        </div>
      ) : (
        <div className="surface-2 rounded-sm divide-y divider">
          {games.map((g) => (
            <div key={g.id} className="px-3 py-2 flex items-center justify-between">
              <span className="text-sm">{g.title}</span>
              <span className="font-mono text-[10px]"
                    style={{ color: 'var(--color-ink-dim)' }}>
                {g.monitored ? 'monitored' : 'unmonitored'}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
