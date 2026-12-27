import { useEffect, useRef, useState } from 'react';
import { useFetch } from '../useFetch.js';
import { getJSON, patchJSON, postJSON, del } from '../api.js';
import CoverPlaceholder from './CoverPlaceholder.jsx';
import DiscBadge from './DiscBadge.jsx';
import PlatformBadge from './PlatformBadge.jsx';
import { onceShown } from '../searching.js';
import { GreyRows, SearchSays, Working } from './Searching.jsx';
import VerificationBadge from './VerificationBadge.jsx';

const COMPANION_KINDS = ['save', 'savestate', 'cheat', 'patch', 'manual', 'other'];
const ARTWORK_KINDS = [
  'cover_front', 'cover_back', 'screenshot', 'marquee',
  'fanart', 'title_screen', 'logo', 'other',
];

function formatBytes(n) {
  if (!n) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB'];
  let i = 0;
  let v = n;
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024;
    i++;
  }
  return `${v.toFixed(v < 10 ? 1 : 0)} ${units[i]}`;
}

const LOCKABLE_FIELDS = ['title', 'publisher', 'developer', 'cover_url', 'description'];

export default function GameDrawer({ gameId, onClose }) {
  const path = gameId ? `/api/games/${gameId}` : null;
  const { data: game, loading, error, refetch } = useFetch(path);
  const [busy, setBusy] = useState(null);
  const [searchResults, setSearchResults] = useState(null);
  const [launchEditionId, setLaunchEditionId] = useState(null);
  const [shotBroken, setShotBroken] = useState(false);
  const fileInputRef = useRef(null);

  if (!gameId) return null;

  async function toggleLock(field) {
    const current = new Set(game.field_locks || []);
    if (current.has(field)) current.delete(field);
    else current.add(field);
    await patchJSON(`/api/games/${game.id}`, { field_locks: [...current] });
    refetch();
  }

  async function refresh() {
    setBusy('refresh');
    try {
      await postJSON(`/api/games/${game.id}/refresh`);
      refetch();
    } finally { setBusy(null); }
  }

  async function searchIndexers() {
    setBusy('search');
    setSearchResults(null);
    const began = Date.now();
    const found = await getJSON(`/api/games/${game.id}/search-indexers`).catch((e) => ({ error: String(e.message ?? e) }));
    onceShown(began, () => {
      setSearchResults(found);
      setBusy(null);
    });
  }

  async function uploadCover(file) {
    if (!file) return;
    setBusy('upload');
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await fetch(`/api/games/${game.id}/cover`, {
        method: 'POST',
        body: fd,
        credentials: 'include',
      });
      if (!res.ok) throw new Error(await res.text());
      refetch();
    } finally { setBusy(null); }
  }

  return (
    <>
      <div className="fixed inset-0 z-40 bg-black/40" onClick={onClose} />
      <aside
        className="fixed top-0 right-0 z-50 h-full w-full max-w-md surface overflow-y-auto"
        style={{ borderLeft: '1px solid var(--color-line)' }}
      >
        {loading && (
          <div className="p-6 font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
            Loading…
          </div>
        )}
        {error && (
          <div className="p-6 text-sm">
            <div className="font-display text-lg mb-1">Couldn't load game</div>
            <div className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
              {String(error?.message ?? error)}
            </div>
          </div>
        )}
        {game && (
          <>
            <div className="p-4 flex items-start gap-4 border-b divider">
              <button
                onClick={() => fileInputRef.current?.click()}
                className="w-24 aspect-[3/4] rounded-sm overflow-hidden surface-2 shrink-0 relative group"
                style={{ color: 'var(--color-ink-dim)' }}
                title="Click to upload a cover"
              >
                {game.cover_url || game.has_cover ? (
                  <img
                    src={`/api/games/${game.id}/cover`}
                    alt={game.title}
                    onError={(e) => {
                      if (game.cover_url && e.currentTarget.src !== game.cover_url) {
                        e.currentTarget.src = game.cover_url;
                      } else {
                        e.currentTarget.style.display = 'none';
                      }
                    }}
                    className="w-full h-full object-cover"
                  />
                ) : (
                  <CoverPlaceholder
                    title={game.title}
                    system={game.platform?.short_name}
                    platformSlug={game.platform?.slug}
                    shot={game.has_screenshot && !shotBroken ? `/api/games/${game.id}/screenshot` : null}
                    onShotError={() => setShotBroken(true)}
                  />
                )}
                <span className="absolute inset-0 flex items-center justify-center
                                 opacity-0 group-hover:opacity-100 transition
                                 font-mono text-[10px] uppercase tracking-wider"
                      style={{ background: 'rgba(0,0,0,0.6)', color: '#fff' }}>
                  {busy === 'upload' ? 'Uploading…' : 'Upload'}
                </span>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept="image/png,image/jpeg,image/webp,image/gif"
                  className="hidden"
                  onChange={(e) => uploadCover(e.target.files?.[0])}
                />
              </button>
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2 mb-1 flex-wrap">
                  <PlatformBadge platform={game.platform?.short_name ?? game.platform?.slug} />
                  <DiscBadge count={game.disc_count} />
                  <span
                    className="inline-block px-1.5 py-0.5 text-[10px] font-mono uppercase tracking-wider rounded-sm"
                    style={{
                      background: 'var(--color-surface-2)',
                      color: 'var(--color-ink-dim)',
                      border: '1px solid var(--color-line)',
                    }}
                  >
                    {game.status}
                  </span>
                </div>
                <h2 className="font-display text-xl leading-tight">{game.title}</h2>
                <div className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
                  {(game.release_date ?? '—').slice(0, 4)} · {game.publisher ?? 'Unknown'}
                </div>
              </div>
              <button onClick={onClose} className="text-xl leading-none w-11 h-11 -mr-2 shrink-0 flex items-center justify-center"
                      aria-label="Close drawer">×</button>
            </div>

            <div className="px-4 py-3 border-b divider flex items-center gap-2 flex-wrap">
              <button
                onClick={refresh}
                disabled={busy === 'refresh'}
                className="px-2 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface-2 disabled:opacity-50"
              >
                {busy === 'refresh' ? 'Refreshing…' : 'Refresh metadata'}
              </button>
              <button
                onClick={searchIndexers}
                disabled={busy === 'search'}
                className="px-2 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface-2 disabled:opacity-50"
              >
                {busy === 'search' ? <Working /> : 'Search indexers'}
              </button>
            </div>

            <div className="p-4 space-y-4">
              {/* Right under its button, so it's on screen when pressed. */}
              <div className={busy === 'search' || searchResults ? undefined : 'sr-only'}>
                <SearchSays searching={busy === 'search' ? game.id : null} className="mb-2" />
                {busy === 'search' && <Section label="Indexer search"><GreyRows /></Section>}
                {searchResults && (
                  <Section label={`Indexer search · ${searchResults.results?.length ?? 0} results`}>
                    {searchResults.error && (
                      <Empty hint={searchResults.error} />
                    )}
                    {!searchResults.error && (searchResults.results ?? []).length === 0 && (
                      <Empty hint="No releases found across configured indexers." />
                    )}
                    {(searchResults.results ?? []).slice(0, 10).map((r, i) => (
                      <Row
                        key={`${r.indexer}-${i}`}
                        main={r.title}
                        sub={`${r.indexer} · ${formatBytes(r.size_bytes)}${r.seeders != null ? ` · ${r.seeders} seeders` : ''}`}
                      />
                    ))}
                  </Section>
                )}
              </div>
              <Section label="Locks">
                <div className="p-3 flex flex-wrap gap-2">
                  {LOCKABLE_FIELDS.map((f) => {
                    const locked = (game.field_locks || []).includes(f);
                    return (
                      <button
                        key={f}
                        onClick={() => toggleLock(f)}
                        className="px-2 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider"
                        style={{
                          background: locked ? 'var(--color-accent)' : 'transparent',
                          color: locked ? 'var(--color-bg)' : 'var(--color-ink-dim)',
                          border: '1px solid var(--color-line)',
                        }}
                        title={locked
                          ? 'Locked — rescan won\'t overwrite this field'
                          : 'Unlocked — rescan may overwrite this field'}
                      >
                        {locked ? '🔒 ' : ''}{f}
                      </button>
                    );
                  })}
                </div>
              </Section>

              {game.description && (
                <p className="text-sm leading-relaxed" style={{ color: 'var(--color-ink-dim)' }}>
                  {game.description}
                </p>
              )}

              <Section label="Editions">
                {game.editions.length === 0 && (
                  <Empty hint="No ROM files yet. Use Import or auto-grab when an indexer is configured." />
                )}
                {game.editions.map((e) => (
                  <div key={e.id}
                       className="p-3 flex items-center justify-between gap-3">
                    <div className="min-w-0">
                      <div className="text-sm truncate">{e.file_path.split('/').pop()}</div>
                      <div className="font-mono text-[10px]"
                           style={{ color: 'var(--color-ink-dim)' }}>
                        {e.region}{e.revision ? ` · ${e.revision}` : ''} · {formatBytes(e.file_size)}
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <VerificationBadge status={e.verification_status} />
                      <button
                        onClick={() => setLaunchEditionId(e.id)}
                        className="px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm surface-2"
                        title="Resolve the platform's launch-command template"
                      >
                        ▶ Launch
                      </button>
                    </div>
                  </div>
                ))}
              </Section>

              <Section label="Recent grabs">
                {game.grabs.length === 0 && <Empty hint="No grabs recorded." />}
                {game.grabs.map((g) => (
                  <Row
                    key={g.id}
                    main={g.release_title}
                    sub={`${g.indexer_name} · ${formatBytes(g.size_bytes)}`}
                    aside={
                      <span className="font-mono text-[10px]"
                            style={{ color: 'var(--color-ink-dim)' }}>
                        {g.status}
                      </span>
                    }
                  />
                ))}
              </Section>

              <ReleasesPanel game={game} editions={game.editions} />
              <CompanionsPanel game={game} editions={game.editions} />
              <ArtworkPanel game={game} />
              <RetroAchievementsPanel game={game} refetch={refetch} />
            </div>
          </>
        )}
      </aside>

      {launchEditionId !== null && (
        <LaunchModal
          editionId={launchEditionId}
          onClose={() => setLaunchEditionId(null)}
        />
      )}
    </>
  );
}

function Section({ label, children }) {
  return (
    <section>
      <h3 className="font-mono text-[11px] uppercase tracking-wider mb-2"
          style={{ color: 'var(--color-ink-dim)' }}>
        {label}
      </h3>
      <div className="rounded-sm surface-2 divide-y divider">{children}</div>
    </section>
  );
}

function Row({ main, sub, aside }) {
  return (
    <div className="p-3 flex items-center justify-between gap-3">
      <div className="min-w-0">
        <div className="text-sm truncate">{main}</div>
        <div className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
          {sub}
        </div>
      </div>
      {aside}
    </div>
  );
}

function Empty({ hint }) {
  return (
    <div className="p-3 text-xs" style={{ color: 'var(--color-ink-dim)' }}>
      {hint}
    </div>
  );
}


// ---------- Releases ----------


function ReleasesPanel({ game, editions }) {
  const { data: releases, refetch } = useFetch(`/api/games/${game.id}/releases`);
  const [name, setName] = useState('');
  const [region, setRegion] = useState('');
  const [revision, setRevision] = useState('');
  const [busy, setBusy] = useState(false);

  async function add(e) {
    e.preventDefault();
    if (!name.trim()) return;
    setBusy(true);
    try {
      await postJSON(`/api/games/${game.id}/releases`, {
        name: name.trim(),
        region: region.trim() || null,
        revision: revision.trim() || null,
      });
      setName(''); setRegion(''); setRevision('');
      refetch();
    } finally { setBusy(false); }
  }

  async function remove(id) {
    await del(`/api/releases/${id}`);
    refetch();
  }

  async function assign(editionId, releaseId) {
    await postJSON(`/api/editions/${editionId}/assign-release`, {
      release_id: releaseId || null,
    });
    refetch();
  }

  return (
    <Section label={`Releases${releases ? ` · ${releases.length}` : ''}`}>
      {(releases ?? []).length === 0 && (
        <Empty hint="No releases. Add one for regional variants, revisions, or remasters." />
      )}
      {(releases ?? []).map((r) => (
        <Row
          key={r.id}
          main={r.name}
          sub={[r.region, r.revision, r.release_date]
            .filter(Boolean).join(' · ') || `${r.edition_count} edition${r.edition_count === 1 ? '' : 's'}`}
          aside={
            <button
              onClick={() => remove(r.id)}
              className="text-[10px] font-mono uppercase tracking-wider"
              style={{ color: 'var(--color-ink-dim)' }}
              title="Delete release (editions are kept and detached)"
            >
              ✕
            </button>
          }
        />
      ))}
      <form onSubmit={add} className="p-3 grid grid-cols-3 gap-1">
        <input
          value={name} onChange={(e) => setName(e.target.value)}
          placeholder="Name" required
          className="col-span-3 px-2 py-1 text-xs rounded-sm surface outline-hidden"
          style={{ color: 'var(--color-ink)' }}
        />
        <input
          value={region} onChange={(e) => setRegion(e.target.value)}
          placeholder="Region (USA)"
          className="px-2 py-1 text-xs rounded-sm surface outline-hidden"
          style={{ color: 'var(--color-ink)' }}
        />
        <input
          value={revision} onChange={(e) => setRevision(e.target.value)}
          placeholder="Rev (Rev A)"
          className="px-2 py-1 text-xs rounded-sm surface outline-hidden"
          style={{ color: 'var(--color-ink)' }}
        />
        <button
          type="submit" disabled={busy || !name.trim()}
          className="px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm disabled:opacity-50"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {busy ? '…' : 'Add'}
        </button>
      </form>
      {(editions ?? []).length > 0 && (releases ?? []).length > 0 && (
        <div className="p-3 space-y-1">
          <div className="font-mono text-[10px] uppercase tracking-wider"
               style={{ color: 'var(--color-ink-dim)' }}>
            Assign editions to a release
          </div>
          {editions.map((e) => (
            <div key={e.id} className="flex items-center gap-2 text-xs">
              <span className="truncate flex-1">{e.file_path.split('/').pop()}</span>
              <select
                value={e.release_id ?? ''}
                onChange={(ev) => assign(e.id, ev.target.value ? Number(ev.target.value) : null)}
                className="px-1 py-0.5 text-[10px] rounded-sm surface outline-hidden"
              >
                <option value="">— none —</option>
                {(releases ?? []).map((r) => (
                  <option key={r.id} value={r.id}>{r.name}</option>
                ))}
              </select>
            </div>
          ))}
        </div>
      )}
    </Section>
  );
}


// ---------- Companion files ----------


function CompanionsPanel({ game, editions }) {
  const { data: companions, refetch } = useFetch(`/api/games/${game.id}/companions`);
  const [kind, setKind] = useState('save');
  const [busy, setBusy] = useState(false);
  const fileRef = useRef(null);
  const [applyTarget, setApplyTarget] = useState({});  // companion_id → edition_id

  async function upload(e) {
    e.preventDefault();
    const file = fileRef.current?.files?.[0];
    if (!file) return;
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await fetch(
        `/api/games/${game.id}/companions?kind=${encodeURIComponent(kind)}`,
        { method: 'POST', body: fd, credentials: 'include' },
      );
      if (!res.ok) throw new Error(await res.text());
      fileRef.current.value = '';
      refetch();
    } finally { setBusy(false); }
  }

  async function remove(id) {
    await del(`/api/companions/${id}`);
    refetch();
  }

  async function applyPatch(companion) {
    const editionId = applyTarget[companion.id];
    if (!editionId) return;
    setBusy(true);
    try {
      const res = await postJSON(
        `/api/editions/${editionId}/apply-patch`,
        { companion_id: companion.id },
      );
      alert(
        `Patched ${res.format.toUpperCase()} → ${res.output_path}\n` +
        `${formatBytes(res.output_size)} · sha1=${res.output_sha1.slice(0, 12)}…`,
      );
    } catch (e) {
      alert(`Patch failed: ${e.message ?? e}`);
    } finally { setBusy(false); }
  }

  return (
    <Section label={`Companion files${companions ? ` · ${companions.length}` : ''}`}>
      {(companions ?? []).length === 0 && (
        <Empty hint="No companion files. Upload saves, savestates, cheats, manuals, or ROM patches." />
      )}
      {(companions ?? []).map((c) => (
        <div key={c.id} className="p-3 space-y-1">
          <div className="flex items-center justify-between gap-3">
            <div className="min-w-0">
              <div className="text-sm truncate">{c.name}</div>
              <div className="font-mono text-[10px]"
                   style={{ color: 'var(--color-ink-dim)' }}>
                {c.kind} · {formatBytes(c.file_size)}
              </div>
            </div>
            <div className="flex items-center gap-2">
              <a
                href={`/api/companions/${c.id}/download`}
                className="text-[10px] font-mono uppercase tracking-wider"
                style={{ color: 'var(--color-ink-dim)' }}
              >
                Download
              </a>
              <button
                onClick={() => remove(c.id)}
                className="text-[10px] font-mono uppercase tracking-wider"
                style={{ color: 'var(--color-ink-dim)' }}
              >
                ✕
              </button>
            </div>
          </div>
          {c.kind === 'patch' && (editions ?? []).length > 0 && (
            <div className="flex items-center gap-2 text-xs">
              <select
                value={applyTarget[c.id] ?? ''}
                onChange={(e) => setApplyTarget({ ...applyTarget, [c.id]: Number(e.target.value) })}
                className="flex-1 px-1 py-0.5 text-[10px] rounded-sm surface outline-hidden"
              >
                <option value="">Apply to edition…</option>
                {editions.map((ed) => (
                  <option key={ed.id} value={ed.id}>
                    {ed.file_path.split('/').pop()}
                  </option>
                ))}
              </select>
              <button
                onClick={() => applyPatch(c)}
                disabled={busy || !applyTarget[c.id]}
                className="px-2 py-0.5 text-[10px] font-mono uppercase tracking-wider rounded-sm disabled:opacity-50"
                style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
              >
                Apply
              </button>
            </div>
          )}
        </div>
      ))}
      <form onSubmit={upload} className="p-3 flex items-center gap-2">
        <select
          value={kind} onChange={(e) => setKind(e.target.value)}
          className="px-2 py-1 text-[10px] font-mono rounded-sm surface outline-hidden"
        >
          {COMPANION_KINDS.map((k) => <option key={k} value={k}>{k}</option>)}
        </select>
        <input
          ref={fileRef} type="file"
          className="text-xs flex-1"
          style={{ color: 'var(--color-ink-dim)' }}
        />
        <button
          type="submit" disabled={busy}
          className="px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm disabled:opacity-50"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {busy ? '…' : 'Upload'}
        </button>
      </form>
    </Section>
  );
}


// ---------- Artwork ----------


function ArtworkPanel({ game }) {
  const { data: artwork, refetch } = useFetch(`/api/games/${game.id}/artwork`);
  const [kind, setKind] = useState('screenshot');
  const [busy, setBusy] = useState(false);
  const fileRef = useRef(null);

  async function upload(e) {
    e.preventDefault();
    const file = fileRef.current?.files?.[0];
    if (!file) return;
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await fetch(
        `/api/games/${game.id}/artwork?kind=${encodeURIComponent(kind)}`,
        { method: 'POST', body: fd, credentials: 'include' },
      );
      if (!res.ok) throw new Error(await res.text());
      fileRef.current.value = '';
      refetch();
    } finally { setBusy(false); }
  }

  async function remove(id) {
    await del(`/api/artwork/${id}`);
    refetch();
  }

  return (
    <Section label={`Artwork${artwork ? ` · ${artwork.length}` : ''}`}>
      {(artwork ?? []).length === 0 && (
        <Empty hint="No extra artwork. Add screenshots, marquees, fanart, etc." />
      )}
      {(artwork ?? []).length > 0 && (
        <div className="p-3 grid grid-cols-3 gap-2">
          {artwork.map((a) => (
            <div key={a.id} className="relative group aspect-square overflow-hidden rounded-sm surface">
              <img
                src={`/api/artwork/${a.id}`}
                alt={a.kind}
                className="w-full h-full object-cover"
              />
              <button
                onClick={() => remove(a.id)}
                className="absolute top-1 right-1 px-1 text-[10px] font-mono rounded
                           opacity-0 group-hover:opacity-100 transition-opacity"
                style={{ background: 'var(--color-bg)', color: 'var(--color-ink)' }}
              >
                ✕
              </button>
              <span className="absolute bottom-0 left-0 right-0 px-1 py-0.5 text-[9px] font-mono uppercase
                               opacity-0 group-hover:opacity-100 transition-opacity"
                    style={{ background: 'rgba(0,0,0,0.6)', color: 'var(--color-ink)' }}>
                {a.kind}
              </span>
            </div>
          ))}
        </div>
      )}
      <form onSubmit={upload} className="p-3 flex items-center gap-2">
        <select
          value={kind} onChange={(e) => setKind(e.target.value)}
          className="px-2 py-1 text-[10px] font-mono rounded-sm surface outline-hidden"
        >
          {ARTWORK_KINDS.map((k) => <option key={k} value={k}>{k}</option>)}
        </select>
        <input
          ref={fileRef} type="file" accept="image/*"
          className="text-xs flex-1"
          style={{ color: 'var(--color-ink-dim)' }}
        />
        <button
          type="submit" disabled={busy}
          className="px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm disabled:opacity-50"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {busy ? '…' : 'Upload'}
        </button>
      </form>
    </Section>
  );
}


// ---------- RetroAchievements ----------


function RetroAchievementsPanel({ game, refetch }) {
  const { data: status } = useFetch('/api/retroachievements/status');
  const [editing, setEditing] = useState(false);
  const [draftId, setDraftId] = useState(game.retroachievements_id ?? '');
  const [progress, setProgress] = useState(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState(null);

  const linked = !!game.retroachievements_id;
  const configured = status?.configured;

  async function loadProgress() {
    if (!linked || !configured) return;
    setLoading(true); setErr(null);
    try {
      const r = await getJSON(`/api/retroachievements/games/${game.retroachievements_id}`);
      setProgress(r);
    } catch (e) {
      setErr(String(e.message ?? e));
    } finally { setLoading(false); }
  }

  // Auto-load once when both conditions become true.
  if (linked && configured && progress === null && !loading && !err) {
    loadProgress();
  }

  async function saveLink() {
    const id = draftId === '' ? null : Number(draftId);
    if (id !== null && !Number.isFinite(id)) return;
    await patchJSON(`/api/games/${game.id}`, { retroachievements_id: id });
    setEditing(false);
    setProgress(null);
    refetch();
  }

  if (!configured) {
    return (
      <Section label="RetroAchievements">
        <Empty hint="Configure your RA API key + username in Settings → Integrations to enable progress tracking." />
      </Section>
    );
  }

  return (
    <Section label="RetroAchievements">
      <div className="p-3 space-y-2">
        <div className="flex items-center justify-between gap-3">
          <div className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
            RA game id
          </div>
          {editing ? (
            <div className="flex items-center gap-1">
              <input
                value={draftId}
                onChange={(e) => setDraftId(e.target.value)}
                placeholder="e.g. 1234"
                inputMode="numeric"
                className="w-24 px-1 py-0.5 text-xs rounded-sm surface outline-hidden"
                style={{ color: 'var(--color-ink)' }}
              />
              <button onClick={saveLink}
                      className="px-2 py-0.5 text-[10px] font-mono uppercase tracking-wider rounded-sm"
                      style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}>
                Save
              </button>
              <button onClick={() => setEditing(false)}
                      className="px-2 py-0.5 text-[10px] font-mono uppercase tracking-wider"
                      style={{ color: 'var(--color-ink-dim)' }}>
                Cancel
              </button>
            </div>
          ) : (
            <button
              onClick={() => { setDraftId(game.retroachievements_id ?? ''); setEditing(true); }}
              className="text-xs font-mono"
              style={{ color: linked ? 'var(--color-accent)' : 'var(--color-ink-dim)' }}
            >
              {linked ? game.retroachievements_id : 'Link…'}
            </button>
          )}
        </div>

        {linked && err && (
          <div className="text-[10px] font-mono" style={{ color: '#ef4444' }}>{err}</div>
        )}

        {linked && loading && (
          <div className="text-[10px] font-mono" style={{ color: 'var(--color-ink-dim)' }}>
            Loading…
          </div>
        )}

        {linked && progress && (
          <div className="grid grid-cols-2 gap-2 text-xs">
            <Stat label="Achievements"
                  value={`${progress.earned} / ${progress.total_achievements}`} />
            <Stat label="Hardcore"
                  value={`${progress.earned_hardcore} / ${progress.total_achievements}`} />
            <Stat label="Points"
                  value={`${progress.points_earned} / ${progress.points_total}`} />
            {progress.title && (
              <Stat label="RA title" value={progress.title} />
            )}
          </div>
        )}
      </div>
    </Section>
  );
}

function Stat({ label, value }) {
  return (
    <div className="rounded-sm surface px-2 py-1.5">
      <div className="font-mono text-[9px] uppercase tracking-wider"
           style={{ color: 'var(--color-ink-dim)' }}>
        {label}
      </div>
      <div className="text-sm truncate">{value}</div>
    </div>
  );
}


// ---------- Launch modal ----------


function LaunchModal({ editionId, onClose }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getJSON(`/api/editions/${editionId}/launch-command`)
      .then((d) => { if (!cancelled) setData(d); })
      .catch((e) => { if (!cancelled) setError(String(e.message ?? e)); });
    function onKey(ev) { if (ev.key === 'Escape') onClose(); }
    document.addEventListener('keydown', onKey);
    return () => {
      cancelled = true;
      document.removeEventListener('keydown', onKey);
    };
  }, [editionId, onClose]);

  async function copy() {
    if (!data?.command) return;
    try {
      await navigator.clipboard.writeText(data.command);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // clipboard.writeText fails over insecure contexts; surface a hint.
      setError('Clipboard write failed — copy manually.');
    }
  }

  return (
    <>
      <div className="fixed inset-0 z-50 bg-black/50" onClick={onClose} />
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Launch command"
        className="fixed top-1/2 left-1/2 z-50 w-[calc(100%-1.5rem)] max-w-lg max-h-[calc(100vh-2rem)] overflow-y-auto
                   -translate-x-1/2 -translate-y-1/2 rounded-lg surface p-4"
        style={{ border: '1px solid var(--color-line)' }}
      >
        <div className="flex items-center justify-between mb-2">
          <h3 className="font-display text-lg">Launch command</h3>
          <button onClick={onClose} className="text-2xl leading-none w-11 h-11 -mr-2 shrink-0 flex items-center justify-center"
                  aria-label="Close">×</button>
        </div>

        {!data && !error && (
          <p className="font-mono text-xs"
             style={{ color: 'var(--color-ink-dim)' }}>
            Resolving template…
          </p>
        )}

        {error && (
          <div className="text-xs space-y-2">
            <p style={{ color: '#ef4444' }}>{error}</p>
            <p style={{ color: 'var(--color-ink-dim)' }}>
              Set a template in <strong>Platforms → Edit → Launch command</strong>.
              Use tokens like <code>{'{file_quoted}'}</code>,{' '}
              <code>{'{title}'}</code>, <code>{'{platform_folder}'}</code>.
            </p>
          </div>
        )}

        {data && (
          <div className="space-y-3">
            <div>
              <div className="font-mono text-[10px] uppercase tracking-wider mb-1"
                   style={{ color: 'var(--color-ink-dim)' }}>
                Template
              </div>
              <code className="block text-xs font-mono p-2 rounded-sm surface-2 break-all"
                    style={{ color: 'var(--color-ink-dim)' }}>
                {data.template}
              </code>
            </div>
            <div>
              <div className="font-mono text-[10px] uppercase tracking-wider mb-1"
                   style={{ color: 'var(--color-accent)' }}>
                Resolved
              </div>
              <code className="block text-xs font-mono p-2 rounded-sm surface-2 break-all">
                {data.command}
              </code>
            </div>
            <p className="font-mono text-[10px]"
               style={{ color: 'var(--color-ink-dim)' }}>
              Arcadarr never executes this — it's yours to run on the host
              that has the emulator + the file.
            </p>
            <div className="flex justify-end gap-2">
              <button onClick={onClose}
                      className="px-3 py-1.5 text-xs font-mono uppercase tracking-wider rounded-sm surface-2">
                Close
              </button>
              <button
                onClick={copy}
                className="px-3 py-1.5 text-xs font-mono uppercase tracking-wider rounded-sm"
                style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
              >
                {copied ? 'Copied!' : 'Copy command'}
              </button>
            </div>
          </div>
        )}
      </div>
    </>
  );
}
