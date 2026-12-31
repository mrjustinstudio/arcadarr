import { Lock, Play, Trash2, X } from 'lucide-react';
import { InlinePlaceholder, LoadingShimmer } from './EmptyState.jsx';
import { useEffect, useRef, useState } from 'react';
import { useFetch } from '../useFetch.js';
import { describeError, getJSON, patchJSON, postJSON, del } from '../api.js';
import CoverPlaceholder from './CoverPlaceholder.jsx';
import DiscBadge from './DiscBadge.jsx';
import PlatformBadge from './PlatformBadge.jsx';
import { onceShown } from '../searching.js';
import { GreyRows, SearchSays, Working } from './Searching.jsx';
import VerificationBadge from './VerificationBadge.jsx';
import { withBase } from '../base.js';
import { useIsAdmin } from '../useAuth.js';
import { toast } from '../toast.js';
import { confirmDialog } from '../confirm.js';
import { t, tp } from '../i18n.js';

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
  // A User browses: no change buttons, and no panels that are an admin's
  // (releases, companions, artwork files, folders, launch commands).
  const admin = useIsAdmin();
  const panel = useRef(null);
  const close = useRef(onClose);
  useEffect(() => {
    close.current = onClose;
  });

  // A dialog over the page: focus goes in when it opens and back when it
  // closes, and Escape closes it (not while a dialog of its own is open on
  // top, such as the launch command, which Escape closes first).
  useEffect(() => {
    if (!gameId) return undefined;
    const opener = document.activeElement;
    panel.current?.focus();
    function onKey(e) {
      if (e.key !== 'Escape' || e.defaultPrevented) return;
      if (document.querySelectorAll('[aria-modal="true"]').length > 1) return;
      close.current();
    }
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('keydown', onKey);
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus();
    };
  }, [gameId]);

  if (!gameId) return null;
  const resultCount = searchResults?.results?.length ?? 0;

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
      <div className="fixed inset-0 z-40 bg-black/40" onClick={onClose} aria-hidden="true" />
      <div
        ref={panel}
        role="dialog"
        aria-modal="true"
        aria-label={game?.title ?? t('Game')}
        tabIndex={-1}
        className="drawer-panel fixed top-0 right-0 z-50 h-full w-full max-w-md surface overflow-y-auto outline-hidden"
        style={{ borderLeft: '1px solid var(--color-line)' }}
      >
        {loading && (
          <div className="p-6">
            <LoadingShimmer variant="block" count={5} />
          </div>
        )}
        {error && (
          <div className="p-6 text-sm">
            <div className="font-display text-lg mb-1">{t("Couldn't load game")}</div>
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
                disabled={!admin}
                className="w-24 aspect-[3/4] rounded-sm overflow-hidden surface-2 shrink-0 relative group"
                style={{ color: 'var(--color-ink-dim)' }}
                title={admin ? t('Click to upload a cover') : undefined}
              >
                {game.cover_url || game.has_cover ? (
                  <img
                    src={withBase(`/api/games/${game.id}/cover`)}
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
                    shot={game.has_screenshot && !shotBroken ? withBase(`/api/games/${game.id}/screenshot`) : null}
                    onShotError={() => setShotBroken(true)}
                  />
                )}
                <span className="absolute inset-0 flex items-center justify-center
                                 opacity-0 group-hover:opacity-100 transition
                                 font-mono text-[10px] uppercase tracking-wider"
                      style={{ background: 'rgba(0,0,0,0.6)', color: '#fff' }}>
                  {busy === 'upload' ? t('Uploading…') : t('Upload')}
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
                  {(game.release_date ?? '—').slice(0, 4)} · {game.publisher ?? t('Unknown')}
                </div>
              </div>
              <button onClick={onClose} className="text-xl leading-none w-11 h-11 -mr-2 shrink-0 flex items-center justify-center"
                      aria-label={t('Close drawer')}><X size={20} aria-hidden="true" /></button>
            </div>

            <div className="px-4 py-3 border-b divider flex items-center gap-2 flex-wrap admin-only">
              <button
                onClick={refresh}
                disabled={busy === 'refresh'}
                className="px-2 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface-2 disabled:opacity-50"
              >
                {busy === 'refresh' ? t('Refreshing…') : t('Refresh metadata')}
              </button>
              <button
                onClick={searchIndexers}
                disabled={busy === 'search'}
                className="px-2 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface-2 disabled:opacity-50"
              >
                {busy === 'search' ? <Working /> : t('Search indexers')}
              </button>
            </div>

            <div className="p-4 space-y-4">
              {/* Right under its button, so it's on screen when pressed. */}
              <div className={busy === 'search' || searchResults ? undefined : 'sr-only'}>
                <SearchSays searching={busy === 'search' ? game.id : null} className="mb-2" />
                {busy === 'search' && <Section label={t('Indexer search')}><GreyRows /></Section>}
                {searchResults && (
                  <Section label={tp(resultCount, 'Indexer search · {n} results', 'Indexer search · {n} results')}>
                    {searchResults.error && (
                      <Empty hint={searchResults.error} />
                    )}
                    {!searchResults.error && (searchResults.results ?? []).length === 0 && (
                      <Empty hint={t('No releases found across configured indexers.')} />
                    )}
                    {(searchResults.results ?? []).slice(0, 10).map((r, i) => (
                      <Row
                        key={`${r.indexer}-${i}`}
                        main={r.title}
                        sub={r.seeders != null
                          ? tp(r.seeders, '{indexer} · {size} · {n} seeders', '{indexer} · {size} · {n} seeders', { indexer: r.indexer, size: formatBytes(r.size_bytes) })
                          : `${r.indexer} · ${formatBytes(r.size_bytes)}`}
                      />
                    ))}
                  </Section>
                )}
              </div>
              {admin && <Section label={t('Locks')}>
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
                          ? t("Locked — rescan won't overwrite this field")
                          : t('Unlocked — rescan may overwrite this field')}
                      >
                        {locked && <Lock size={12} className="inline mr-1" aria-label={t('Locked')} role="img" />}{f}
                      </button>
                    );
                  })}
                </div>
              </Section>}

              {game.description && (
                <p className="text-sm leading-relaxed" style={{ color: 'var(--color-ink-dim)' }}>
                  {game.description}
                </p>
              )}

              <Section label={t('Editions')}>
                {game.editions.length === 0 && (
                  <Empty hint={t('No ROM files yet. Use Import or auto-grab when an indexer is configured.')} />
                )}
                {game.editions.map((e) => (
                  <div key={e.id}
                       className="p-3 flex items-center justify-between gap-3">
                    <div className="min-w-0">
                      <div className="text-sm truncate">{(e.file_path ?? e.file_name ?? '').split(/[\\/]/).pop()}</div>
                      <div className="font-mono text-[10px]"
                           style={{ color: 'var(--color-ink-dim)' }}>
                        {e.region}{e.revision ? ` · ${e.revision}` : ''} · {formatBytes(e.file_size)}
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <VerificationBadge status={e.verification_status} />
                      {admin && <button
                        onClick={() => setLaunchEditionId(e.id)}
                        className="px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm surface-2"
                        title={t("Resolve the platform's launch-command template")}
                      >
                        <Play size={14} className="inline mr-1" aria-hidden="true" />{t('Launch')}
                      </button>}
                    </div>
                  </div>
                ))}
              </Section>

              <Section label={t('Recent grabs')}>
                {game.grabs.length === 0 && <Empty hint={t('No grabs recorded.')} />}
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

              {admin && (
                <>
                  <LibraryFolderPanel game={game} refetch={refetch} />
                  <ReleasesPanel game={game} editions={game.editions} />
                  <CompanionsPanel game={game} editions={game.editions} />
                  <ArtworkPanel game={game} />
                </>
              )}
              <RetroAchievementsPanel game={game} refetch={refetch} />
            </div>
          </>
        )}
      </div>

      {launchEditionId !== null && (
        <LaunchModal
          editionId={launchEditionId}
          onClose={() => setLaunchEditionId(null)}
        />
      )}
    </>
  );
}

// Where this game's new files go. Shown when there's more than one
// library folder (Settings > Library Folders). Changing it moves nothing.
function LibraryFolderPanel({ game, refetch }) {
  const { data } = useFetch('/api/library-folders');
  const folders = (data?.folders ?? []).filter((f) => !f.read_only && f.writable !== false);
  if (folders.length < 2) return null;
  async function choose(value) {
    try {
      await patchJSON(`/api/games/${game.id}`, { library_folder_id: value === '' ? null : Number(value) });
      refetch();
    } catch (e) {
      toast.error(describeError(e).sentence);
    }
  }
  return (
    <Section label={t('Library folder')}>
      <div className="p-3 text-sm">
        <select
          aria-label={t('Library folder for new files')}
          value={game.library_folder_id ?? ''}
          onChange={(e) => choose(e.target.value)}
          className="min-h-[36px] px-2 rounded-sm surface"
          style={{ color: 'var(--color-ink)' }}
        >
          <option value="">{game.library_folder && game.library_folder_id == null ? t('Same as its system ({name})', { name: game.library_folder.name }) : t('Same as its system')}</option>
          {folders.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
        </select>
        <p className="text-xs mt-2" style={{ color: 'var(--color-ink-dim)' }}>
          {t('New downloads and imports go here. Files already in the library stay where they are.')}
        </p>
      </div>
    </Section>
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

  async function remove(r) {
    const ok = await confirmDialog({
      title: t('Delete the release “{name}”?', { name: r.name }),
      body: t('Its files stay in the library; they just aren’t grouped under this release any more.'),
      confirmLabel: t('Delete release'),
    });
    if (!ok) return;
    await del(`/api/releases/${r.id}`);
    refetch();
  }

  async function assign(editionId, releaseId) {
    await postJSON(`/api/editions/${editionId}/assign-release`, {
      release_id: releaseId || null,
    });
    refetch();
  }

  return (
    <Section label={releases ? t('Releases · {n}', { n: releases.length }) : t('Releases')}>
      {(releases ?? []).length === 0 && (
        <Empty hint={t('No releases. Add one for regional variants, revisions, or remasters.')} />
      )}
      {(releases ?? []).map((r) => (
        <Row
          key={r.id}
          main={r.name}
          sub={[r.region, r.revision, r.release_date]
            .filter(Boolean).join(' · ') || tp(r.edition_count, '{n} edition', '{n} editions')}
          aside={
            <button
              onClick={() => remove(r)}
              className="text-[10px] font-mono uppercase tracking-wider"
              style={{ color: 'var(--color-ink-dim)' }}
              title={t('Delete release (editions are kept and detached)')}
              aria-label={t('Delete release')}
            >
              <Trash2 size={14} aria-hidden="true" />
            </button>
          }
        />
      ))}
      <form onSubmit={add} className="p-3 grid grid-cols-3 gap-1">
        <input
          value={name} onChange={(e) => setName(e.target.value)}
          placeholder={t('Name')} required
          className="col-span-3 px-2 py-1 text-xs rounded-sm surface outline-hidden"
          style={{ color: 'var(--color-ink)' }}
        />
        <input
          value={region} onChange={(e) => setRegion(e.target.value)}
          placeholder={t('Region (USA)')}
          className="px-2 py-1 text-xs rounded-sm surface outline-hidden"
          style={{ color: 'var(--color-ink)' }}
        />
        <input
          value={revision} onChange={(e) => setRevision(e.target.value)}
          placeholder={t('Rev (Rev A)')}
          className="px-2 py-1 text-xs rounded-sm surface outline-hidden"
          style={{ color: 'var(--color-ink)' }}
        />
        <button
          type="submit" disabled={busy || !name.trim()}
          className="px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm disabled:opacity-50"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {busy ? '…' : t('Add')}
        </button>
      </form>
      {(editions ?? []).length > 0 && (releases ?? []).length > 0 && (
        <div className="p-3 space-y-1">
          <div className="font-mono text-[10px] uppercase tracking-wider"
               style={{ color: 'var(--color-ink-dim)' }}>
            {t('Assign editions to a release')}
          </div>
          {editions.map((e) => (
            <div key={e.id} className="flex items-center gap-2 text-xs">
              <span className="truncate flex-1">{e.file_path.split('/').pop()}</span>
              <select
                aria-label={t('Assign editions to a release')}
                value={e.release_id ?? ''}
                onChange={(ev) => assign(e.id, ev.target.value ? Number(ev.target.value) : null)}
                className="px-1 py-0.5 text-[10px] rounded-sm surface outline-hidden"
              >
                <option value="">{t('— none —')}</option>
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

  async function remove(c) {
    const ok = await confirmDialog({
      title: c.name != null ? t('Remove {name}?', { name: c.name }) : t('Remove this file?'),
      body: /\.(cue|m3u|gdi)$/i.test(c.name ?? '')
        ? t('The file goes to the recycle bin when one is set (Settings > Maintenance), otherwise it’s deleted from disk. Only this file: the discs it lists stay where they are.')
        : t('The file goes to the recycle bin when one is set (Settings > Maintenance), otherwise it’s deleted from disk.'),
      confirmLabel: t('Remove file'),
    });
    if (!ok) return;
    try {
      await del(`/api/companions/${c.id}`);
    } catch (e) {
      toast.error(describeError(e).sentence);
    }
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
      toast.success(
        t('Patched ({format}): {path} · {size}', {
          format: res.format.toUpperCase(),
          path: res.output_path,
          size: formatBytes(res.output_size),
        }),
      );
    } catch (e) {
      toast.error(t("The patch didn't apply. {reason}", { reason: describeError(e).sentence }));
    } finally { setBusy(false); }
  }

  return (
    <Section label={companions ? t('Companion files · {n}', { n: companions.length }) : t('Companion files')}>
      {(companions ?? []).length === 0 && (
        <Empty hint={t('No companion files. Upload saves, savestates, cheats, manuals, or ROM patches.')} />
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
                href={withBase(`/api/companions/${c.id}/download`)}
                className="text-[10px] font-mono uppercase tracking-wider"
                style={{ color: 'var(--color-ink-dim)' }}
              >
                {t('Download')}
              </a>
              <button
                onClick={() => remove(c)}
                className="text-[10px] font-mono uppercase tracking-wider"
                style={{ color: 'var(--color-ink-dim)' }}
                aria-label={c.name != null ? t('Remove {name}', { name: c.name }) : t('Remove this file')}
                title={t('Remove')}
              >
                <Trash2 size={14} aria-hidden="true" />
              </button>
            </div>
          </div>
          {c.kind === 'patch' && (editions ?? []).length > 0 && (
            <div className="flex items-center gap-2 text-xs">
              <select
                aria-label={t('Apply to edition…')}
                value={applyTarget[c.id] ?? ''}
                onChange={(e) => setApplyTarget({ ...applyTarget, [c.id]: Number(e.target.value) })}
                className="flex-1 px-1 py-0.5 text-[10px] rounded-sm surface outline-hidden"
              >
                <option value="">{t('Apply to edition…')}</option>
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
                {t('Apply')}
              </button>
            </div>
          )}
        </div>
      ))}
      <form onSubmit={upload} className="p-3 flex items-center gap-2">
        <select
          aria-label={t('Kind')}
          value={kind} onChange={(e) => setKind(e.target.value)}
          className="px-2 py-1 text-[10px] font-mono rounded-sm surface outline-hidden"
        >
          {COMPANION_KINDS.map((k) => <option key={k} value={k}>{k}</option>)}
        </select>
        <input
          ref={fileRef} type="file"
          className="text-xs flex-1 min-w-0"
          style={{ color: 'var(--color-ink-dim)' }}
        />
        <button
          type="submit" disabled={busy}
          className="px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm disabled:opacity-50"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {busy ? '…' : t('Upload')}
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

  // A picture confirms in place (DESIGN-RULES A4.3).
  const [asking, setAsking] = useState(null);
  async function remove(id) {
    setAsking(null);
    await del(`/api/artwork/${id}`);
    refetch();
  }

  return (
    <Section label={artwork ? t('Artwork · {n}', { n: artwork.length }) : t('Artwork')}>
      {(artwork ?? []).length === 0 && (
        <Empty hint={t('No extra artwork. Add screenshots, marquees, fanart, etc.')} />
      )}
      {(artwork ?? []).length > 0 && (
        <div className="p-3 grid grid-cols-3 gap-2">
          {artwork.map((a) => (
            <div key={a.id} className="relative group aspect-square overflow-hidden rounded-sm surface">
              <img
                src={withBase(`/api/artwork/${a.id}`)}
                alt={a.kind}
                className="w-full h-full object-cover"
              />
              {asking === a.id && (
                <div className="absolute inset-0 z-10 flex flex-col items-center justify-center gap-1 p-1 text-xs"
                     style={{ background: 'var(--color-bg)' }} role="group" aria-label={t('Remove this {kind} picture?', { kind: a.kind })}>
                  <span>{t('Remove?')}</span>
                  <button type="button" className="btn btn--danger min-h-[32px] px-2" onClick={() => remove(a.id)}>{t('Yes, remove')}</button>
                  <button type="button" className="btn min-h-[32px] px-2" onClick={() => setAsking(null)}>{t('Keep it')}</button>
                </div>
              )}
              <button
                onClick={() => setAsking(a.id)}
                className="absolute top-1 right-1 px-1 text-[10px] font-mono rounded
                           opacity-0 group-hover:opacity-100 focus:opacity-100 transition-opacity"
                style={{ background: 'var(--color-bg)', color: 'var(--color-ink)' }}
                aria-label={t('Remove this {kind} picture', { kind: a.kind })}
                title={t('Remove')}
              >
                <Trash2 size={14} aria-hidden="true" />
              </button>
              <span className="absolute bottom-0 left-0 right-0 px-1 py-0.5 text-[9px] font-mono uppercase
                               opacity-0 group-hover:opacity-100 transition-opacity"
                    style={{ background: 'rgba(0,0,0,0.6)', color: '#fff' }}>
                {a.kind}
              </span>
            </div>
          ))}
        </div>
      )}
      <form onSubmit={upload} className="p-3 flex items-center gap-2">
        <select
          aria-label={t('Kind')}
          value={kind} onChange={(e) => setKind(e.target.value)}
          className="px-2 py-1 text-[10px] font-mono rounded-sm surface outline-hidden"
        >
          {ARTWORK_KINDS.map((k) => <option key={k} value={k}>{k}</option>)}
        </select>
        <input
          ref={fileRef} type="file" accept="image/*"
          className="text-xs flex-1 min-w-0"
          style={{ color: 'var(--color-ink-dim)' }}
        />
        <button
          type="submit" disabled={busy}
          className="px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm disabled:opacity-50"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {busy ? '…' : t('Upload')}
        </button>
      </form>
    </Section>
  );
}


// ---------- RetroAchievements ----------


function RetroAchievementsPanel({ game, refetch }) {
  const admin = useIsAdmin();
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
        <Empty hint={t('Configure your RA API key + username in Settings → Integrations to enable progress tracking.')} />
      </Section>
    );
  }

  return (
    <Section label="RetroAchievements">
      <div className="p-3 space-y-2">
        <div className="flex items-center justify-between gap-3">
          <div className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
            {t('RA game id')}
          </div>
          {editing ? (
            <div className="flex items-center gap-1">
              <input
                value={draftId}
                onChange={(e) => setDraftId(e.target.value)}
                placeholder={t('e.g. 1234')}
                inputMode="numeric"
                className="w-24 px-1 py-0.5 text-xs rounded-sm surface outline-hidden"
                style={{ color: 'var(--color-ink)' }}
              />
              <button onClick={saveLink}
                      className="px-2 py-0.5 text-[10px] font-mono uppercase tracking-wider rounded-sm"
                      style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}>
                {t('Save')}
              </button>
              <button onClick={() => setEditing(false)}
                      className="px-2 py-0.5 text-[10px] font-mono uppercase tracking-wider"
                      style={{ color: 'var(--color-ink-dim)' }}>
                {t('Cancel')}
              </button>
            </div>
          ) : (
            <button
              disabled={!admin}
              onClick={() => { setDraftId(game.retroachievements_id ?? ''); setEditing(true); }}
              className="text-xs font-mono"
              style={{ color: linked ? 'var(--color-accent)' : 'var(--color-ink-dim)' }}
            >
              {linked ? game.retroachievements_id : t('Link…')}
            </button>
          )}
        </div>

        {linked && err && (
          <div className="text-[10px] font-mono" style={{ color: 'var(--color-bad)' }}>{err}</div>
        )}

        {linked && loading && (
          <InlinePlaceholder width="10rem" />
        )}

        {linked && progress && (
          <div className="grid grid-cols-2 gap-2 text-xs">
            <Stat label={t('Achievements')}
                  value={`${progress.earned} / ${progress.total_achievements}`} />
            <Stat label={t('Hardcore')}
                  value={`${progress.earned_hardcore} / ${progress.total_achievements}`} />
            <Stat label={t('Points')}
                  value={`${progress.points_earned} / ${progress.points_total}`} />
            {progress.title && (
              <Stat label={t('RA title')} value={progress.title} />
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
      setError(t('Clipboard write failed — copy manually.'));
    }
  }

  return (
    <>
      <div className="fixed inset-0 z-50 bg-black/50" onClick={onClose} />
      <div
        role="dialog"
        aria-modal="true"
        aria-label={t('Launch command')}
        className="fixed top-1/2 left-1/2 z-50 w-[calc(100%-1.5rem)] max-w-lg max-h-[calc(100vh-2rem)] overflow-y-auto
                   -translate-x-1/2 -translate-y-1/2 rounded-lg surface p-4"
        style={{ border: '1px solid var(--color-line)' }}
      >
        <div className="flex items-center justify-between mb-2">
          <h3 className="font-display text-lg">{t('Launch command')}</h3>
          <button onClick={onClose} className="text-2xl leading-none w-11 h-11 -mr-2 shrink-0 flex items-center justify-center"
                  aria-label={t('Close')}><X size={20} aria-hidden="true" /></button>
        </div>

        {!data && !error && (
          <p className="font-mono text-xs"
             style={{ color: 'var(--color-ink-dim)' }}>
            {t('Resolving template…')}
          </p>
        )}

        {error && (
          <div className="text-xs space-y-2">
            <p style={{ color: 'var(--color-bad)' }}>{error}</p>
            <p style={{ color: 'var(--color-ink-dim)' }}>
              {t('Set a template in {where}. Use tokens like {first}, {second}, {third}.', {
                where: <strong>{t('Platforms → Edit → Launch command')}</strong>,
                first: <code>{'{file_quoted}'}</code>,
                second: <code>{'{title}'}</code>,
                third: <code>{'{platform_folder}'}</code>,
              })}
            </p>
          </div>
        )}

        {data && (
          <div className="space-y-3">
            <div>
              <div className="font-mono text-[10px] uppercase tracking-wider mb-1"
                   style={{ color: 'var(--color-ink-dim)' }}>
                {t('Template')}
              </div>
              <code className="block text-xs font-mono p-2 rounded-sm surface-2 break-all"
                    style={{ color: 'var(--color-ink-dim)' }}>
                {data.template}
              </code>
            </div>
            <div>
              <div className="font-mono text-[10px] uppercase tracking-wider mb-1"
                   style={{ color: 'var(--color-accent)' }}>
                {t('Resolved')}
              </div>
              <code className="block text-xs font-mono p-2 rounded-sm surface-2 break-all">
                {data.command}
              </code>
            </div>
            <p className="font-mono text-[10px]"
               style={{ color: 'var(--color-ink-dim)' }}>
              {t("Arcadarr never executes this — it's yours to run on the host that has the emulator + the file.")}
            </p>
            <div className="flex justify-end gap-2">
              <button onClick={onClose}
                      className="px-3 py-1.5 text-xs font-mono uppercase tracking-wider rounded-sm surface-2">
                {t('Close')}
              </button>
              <button
                onClick={copy}
                className="px-3 py-1.5 text-xs font-mono uppercase tracking-wider rounded-sm"
                style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
              >
                {copied ? t('Copied!') : t('Copy command')}
              </button>
            </div>
          </div>
        )}
      </div>
    </>
  );
}
