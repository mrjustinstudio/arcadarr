// Settings > Library folders: the folders that hold ROMs (Radarr's root
// folders). Folder 1 follows ARCADARR_LIBRARY_DIR; others are added here.
// Nothing on this page moves, renames or deletes a file.
import { FolderPlus, HardDrive, Pencil, ScanLine, Trash2 } from 'lucide-react';
import { useState } from 'react';
import { del, errorText, patchJSON, postJSON, putJSON } from '../api.js';
import { confirmDialog } from '../confirm.js';
import { toast } from '../toast.js';
import { useFetch } from '../useFetch.js';
import { ErrorState, LoadingShimmer } from './EmptyState.jsx';
import { t, tp } from '../i18n.js';

function formatBytes(n) {
  if (n == null) return '—';
  const units = ['B', 'KB', 'MB', 'GB', 'TB', 'PB'];
  let i = 0;
  let v = n;
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024;
    i += 1;
  }
  return `${v.toFixed(v >= 100 || i === 0 ? 0 : 1)} ${units[i]}`;
}

function FolderForm({ initial, onSave, onCancel, saving, isMain }) {
  const [name, setName] = useState(initial?.name ?? '');
  const [path, setPath] = useState(initial?.path ?? '');
  const [readOnly, setReadOnly] = useState(initial?.read_only ?? false);
  return (
    <form
      className="surface-2 rounded-sm p-3 grid gap-3 max-w-xl"
      onSubmit={(e) => {
        e.preventDefault();
        onSave({ name: name.trim(), path: path.trim(), read_only: readOnly });
      }}
    >
      <label className="block">
        <span className="text-xs" style={{ color: 'var(--color-ink-dim)' }}>{t('Name')}</span>
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder={t('Archive NAS')}
          className="block w-full mt-1 px-3 py-2 text-sm rounded-sm surface outline-hidden"
          style={{ color: 'var(--color-ink)' }}
        />
      </label>
      {!isMain && (
        <label className="block">
          <span className="text-xs" style={{ color: 'var(--color-ink-dim)' }}>{t('Folder')}</span>
          <input
            value={path}
            onChange={(e) => setPath(e.target.value)}
            placeholder="/mnt/roms2"
            className="block w-full mt-1 px-3 py-2 text-sm rounded-sm surface outline-hidden font-mono"
            style={{ color: 'var(--color-ink)' }}
          />
          <span className="block mt-1 text-xs" style={{ color: 'var(--color-ink-dim)' }}>
            {t("The whole path, as Arcadarr sees it. It can't be inside another library folder.")}
          </span>
        </label>
      )}
      {!isMain && (
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" checked={readOnly} onChange={(e) => setReadOnly(e.target.checked)} className="mt-1" />
          <span>
            {t('Read-only')}
            <span className="block text-xs" style={{ color: 'var(--color-ink-dim)' }}>
              {t("Arcadarr reads and plays what's here, and never writes, renames or deletes anything in it. New games can't go here.")}
            </span>
          </span>
        </label>
      )}
      <div className="flex gap-2">
        <button type="submit" className="btn btn--primary" disabled={saving || !name.trim() || (!isMain && !path.trim())}>
          {saving ? t('Saving…') : t('Save')}
        </button>
        <button type="button" className="btn" onClick={onCancel}>{t('Cancel')}</button>
      </div>
    </form>
  );
}

function Tag({ children, color }) {
  return (
    <span
      className="inline-block px-1.5 rounded-sm text-xs border"
      style={{ color: color ?? 'var(--color-ink-dim)', borderColor: 'currentColor' }}
    >
      {children}
    </span>
  );
}

function SpaceBar({ free, total }) {
  if (free == null || !total) return <span>{t('Free space unknown')}</span>;
  const used = Math.max(0, Math.min(1, 1 - free / total));
  return (
    <span className="inline-flex items-center gap-2">
      <span
        className="inline-block w-24 h-1.5 rounded-full overflow-hidden"
        style={{ background: 'var(--color-surface-2)' }}
        aria-hidden="true"
      >
        <span className="block h-full" style={{ width: `${used * 100}%`, background: 'var(--color-accent)' }} />
      </span>
      {t('{free} free of {total}', { free: formatBytes(free), total: formatBytes(total) })}
    </span>
  );
}

// Why a folder is offline, in words.
function offlineWhy(f) {
  if (f.offline_reason === 'checking') {
    return t('This folder is slow to answer, perhaps a drive waking up. Nothing downloads for it and nothing is marked missing while Arcadarr checks again.');
  }
  if (f.offline_reason === 'empty') {
    const n = f.known_items ?? 0;
    return n > 0
      ? tp(n, 'This folder is empty, but had {n} game. A drive or share that isn’t connected often looks like this.', 'This folder is empty, but had {n} games. A drive or share that isn’t connected often looks like this.')
      : t('It’s empty, but games were recorded here. A drive or share that isn’t connected often looks like this.');
  }
  if (f.offline_reason === 'hung') return t('This folder doesn’t answer. A network share may be stuck.');
  return t('This folder can’t be found. Check the drive or share is connected, and the path.');
}

export default function LibraryFoldersPane() {
  const { data, loading, error, refetch } = useFetch('/api/library-folders');
  const { data: platforms } = useFetch('/api/platforms');
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState(null);
  const [saving, setSaving] = useState(false);

  if (loading && !data) return <LoadingShimmer />;
  if (error) return <ErrorState error={error} onRetry={refetch} />;

  const folders = data?.folders ?? [];
  // false: Arcadarr reads the library in place and files nothing there.
  const organize = data?.organize !== false;
  const defaults = data?.defaults ?? { default: 1, systems: {} };
  const writable = folders.filter((f) => !f.read_only && f.writable !== false);
  const systems = (platforms ?? []).filter((p) => p.enabled !== false);

  async function save(run, done) {
    setSaving(true);
    try {
      await run();
      done();
      refetch();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setSaving(false);
    }
  }

  async function remove(f) {
    const ok = await confirmDialog({
      title: t('Remove the library folder “{name}”?', { name: f.name }),
      body: t('Arcadarr stops using it. No file is moved or deleted. A folder that still has games recorded in it can’t be removed.'),
      confirmLabel: t('Remove folder'),
    });
    if (!ok) return;
    try {
      await del(`/api/library-folders/${f.id}`);
      refetch();
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  async function scan(f) {
    try {
      await postJSON(`/api/library-folders/${f.id}/scan`, {});
      toast.success(t('Scanning “{name}”. Progress is on Games > Import.', { name: f.name }));
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  async function markEmpty(f) {
    const ok = await confirmDialog({
      title: t('Is “{name}” really empty?', { name: f.name }),
      body: t('Say yes only if you cleared it on purpose. It then counts as online, and the games recorded there show as missing. If the drive or share just isn’t connected, say no and connect it.'),
      confirmLabel: t('Yes, it’s empty'),
    });
    if (!ok) return;
    try {
      await postJSON(`/api/library-folders/${f.id}/empty`, {});
      refetch();
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  async function setDefaults(body) {
    try {
      await putJSON('/api/library-folders/defaults', body);
      refetch();
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  return (
    <div className="grid gap-4">
      <section className="surface rounded-lg p-4">
        <div className="flex items-start justify-between gap-3 mb-3 flex-wrap">
          <div>
            <h2 className="font-display text-lg">{t('Library folders')}</h2>
            <p className="text-sm mt-1 max-w-2xl" style={{ color: 'var(--color-ink-dim)' }}>
              {t('The folders your ROMs are kept in, like a second drive or another NAS. One system can be spread over several. Adding or changing a folder never moves a file.')}
            </p>
          </div>
          {!adding && (
            <button className="btn btn--primary inline-flex items-center gap-1.5" onClick={() => setAdding(true)}>
              <FolderPlus size={16} aria-hidden="true" /> {t('Add folder')}
            </button>
          )}
        </div>

        {adding && (
          <div className="mb-4">
            <FolderForm
              saving={saving}
              onCancel={() => setAdding(false)}
              onSave={(body) => save(() => postJSON('/api/library-folders', body), () => setAdding(false))}
            />
          </div>
        )}

        <ul className="grid gap-2">
          {folders.map((f) => (
            <li key={f.id} className="surface-2 rounded-sm p-3">
              {editing === f.id ? (
                <FolderForm
                  initial={f}
                  isMain={f.main}
                  saving={saving}
                  onCancel={() => setEditing(null)}
                  onSave={(body) =>
                    save(
                      () => patchJSON(`/api/library-folders/${f.id}`, f.main ? { name: body.name } : body),
                      () => setEditing(null),
                    )
                  }
                />
              ) : (
                <div className="flex items-start gap-3 flex-wrap">
                  <HardDrive size={20} aria-hidden="true" className="mt-0.5 shrink-0" />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-body font-semibold">{f.name}</span>
                      {f.default && <Tag>{t('Default')}</Tag>}
                      {f.read_only && <Tag>{t('Read-only')}</Tag>}
                      {f.writable === false && !organize && <Tag>{t('Read in place')}</Tag>}
                      {f.writable === false && organize && (
                        <Tag color="var(--color-warning, #d29922)">{t('Arcadarr can’t write here')}</Tag>
                      )}
                      {f.offline_reason === 'checking' ? (
                        <Tag color="var(--color-warning, #d29922)">{t('Checking…')}</Tag>
                      ) : (
                        <Tag color={f.online ? 'var(--color-success, #3fb950)' : 'var(--color-danger, #f85149)'}>
                          {f.online ? t('Online') : t('Offline')}
                        </Tag>
                      )}
                    </div>
                    <div className="font-mono text-xs mt-1 break-all" style={{ color: 'var(--color-ink-dim)' }}>
                      {f.path ?? t('Not set yet (ARCADARR_LIBRARY_DIR or the setup wizard)')}
                    </div>
                    <div className="text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
                      <SpaceBar free={f.free_bytes} total={f.total_bytes} />
                      {f.main && ` · ${t('Set by ARCADARR_LIBRARY_DIR')}`}
                      {!f.online && f.offline_reason !== 'checking' && ` · ${t('Its games aren’t counted as missing, and nothing downloads for them until it’s back.')}`}
                    </div>
                    {f.writable === false && organize && (
                      <div className="text-xs mt-1" role="status">
                        {f.main
                          ? t('New games can’t be filed here. Mount it read-write (in Docker, without {ro}), or turn off File imports into the library under Settings > Maintenance.', { ro: <code>:ro</code> })
                          : t('New games can’t go here. If it’s mounted read-only (Docker {ro}), mount it read-write, or edit the folder and tick Read-only.', { ro: <code>:ro</code> })}
                      </div>
                    )}
                    {!f.online && (
                      <div className="text-xs mt-1" role="status">
                        {offlineWhy(f)}
                        {f.offline_reason === 'empty' && (
                          <>
                            {' '}
                            <button className="btn" onClick={() => markEmpty(f)}>{t('It really is empty')}</button>
                          </>
                        )}
                      </div>
                    )}
                    {f.systems.length > 0 && (
                      <div className="text-xs mt-1">{t('For: {systems}', { systems: f.systems.join(', ') })}</div>
                    )}
                  </div>
                  <div className="flex gap-1">
                    <button className="btn inline-flex items-center gap-1" onClick={() => scan(f)} disabled={!f.online || !f.path}>
                      <ScanLine size={16} aria-hidden="true" /> {t('Scan')}
                    </button>
                    <button className="btn" onClick={() => setEditing(f.id)} aria-label={t('Edit {name}', { name: f.name })}>
                      <Pencil size={16} aria-hidden="true" />
                    </button>
                    {!f.main && (
                      <button className="btn btn--danger" onClick={() => remove(f)} aria-label={t('Remove {name}', { name: f.name })}>
                        <Trash2 size={16} aria-hidden="true" />
                      </button>
                    )}
                  </div>
                </div>
              )}
            </li>
          ))}
        </ul>
      </section>

      <section className="surface rounded-lg p-4">
        <h2 className="font-display text-lg">{t('Where new games go')}</h2>
        <p className="text-sm mt-1 mb-3 max-w-2xl" style={{ color: 'var(--color-ink-dim)' }}>
          {t("A game's own choice (in its details) comes first, then its system's, then the default. This only affects new downloads and imports.")}
        </p>
        <label className="block max-w-sm mb-4">
          <span className="text-xs" style={{ color: 'var(--color-ink-dim)' }}>{t('Default folder')}</span>
          <select
            value={defaults.default}
            onChange={(e) => setDefaults({ default: Number(e.target.value) })}
            className="block w-full mt-1 min-h-[40px] px-3 rounded-sm surface-2"
            style={{ color: 'var(--color-ink)' }}
          >
            {writable.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
          </select>
        </label>
        {writable.length > 1 && systems.length > 0 && (
          <table className="text-sm w-full max-w-xl">
            <thead>
              <tr className="text-left text-xs" style={{ color: 'var(--color-ink-dim)' }}>
                <th className="py-1 font-normal">{t('System')}</th>
                <th className="py-1 font-normal">{t('Folder')}</th>
              </tr>
            </thead>
            <tbody>
              {systems.map((p) => (
                <tr key={p.slug}>
                  <td className="py-1 pr-3">{p.name}</td>
                  <td className="py-1">
                    <select
                      aria-label={t('Library folder for {name}', { name: p.name })}
                      value={defaults.systems[p.slug] ?? ''}
                      onChange={(e) =>
                        setDefaults({ systems: { [p.slug]: e.target.value === '' ? null : Number(e.target.value) } })
                      }
                      className="min-h-[36px] px-2 rounded-sm surface-2"
                      style={{ color: 'var(--color-ink)' }}
                    >
                      <option value="">{t('Default')}</option>
                      {writable.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
                    </select>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
