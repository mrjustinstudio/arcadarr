import { Folder, Globe, RefreshCw } from 'lucide-react';
import PageToolbar, { ToolbarButton } from '../components/PageToolbar.jsx';
import { useState } from 'react';
import { useFetch } from '../useFetch.js';
import { patchJSON } from '../api.js';
import { t, tp } from '../i18n.js';
import EmptyState, { ErrorState, InlinePlaceholder, LoadingShimmer } from '../components/EmptyState.jsx';
import Completeness from '../components/Completeness.jsx';

export default function Platforms() {
  const { data, error, loading, refetch } = useFetch('/api/platforms');
  const [editing, setEditing] = useState(null);
  const [checking, setChecking] = useState(null);
  const list = data ?? [];
  const checked = list.find((p) => p.slug === checking);
  const totalGames = list.reduce((s, p) => s + (p.game_count ?? 0), 0);

  return (
    <div>
      <div className="mb-4">
        <h1 className="font-display text-2xl tracking-wider">{t('Platforms')}</h1>
        <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
          {loading ? <InlinePlaceholder /> : `${tp(list.length, '{n} systems', '{n} systems')} · ${tp(totalGames, '{n} games', '{n} games')}`}
        </p>
      </div>
      <PageToolbar label={t('Platforms')} actions={<ToolbarButton icon={RefreshCw} label={t('Refresh')} onClick={refetch} />} />
      {error && <ErrorState error={error} onRetry={refetch} />}
      {!error && loading && !data && <LoadingShimmer variant="cards" />}
      {checked && <Completeness key={checked.slug} platform={checked} onClose={() => setChecking(null)} />}
      {!error && !loading && list.length === 0 && (
        <EmptyState title={t('No platforms')} hint={t('Restart should seed the platform list.')} />
      )}
      {list.length > 0 && (
        <div className="grid gap-3" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(240px, 1fr))' }}>
          {list.map((p) => (
            <PlatformCard
              key={p.slug}
              platform={p}
              editing={editing === p.slug}
              onEdit={() => setEditing(p.slug)}
              onCheck={() => { setChecking(p.slug); window.scrollTo?.({ top: 0, behavior: 'smooth' }); }}
              onClose={() => setEditing(null)}
              onSaved={() => { setEditing(null); refetch(); }}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function PlatformCard({ platform, editing, onEdit, onCheck, onClose, onSaved }) {
  return (
    <div className="surface rounded-lg p-4 flex flex-col gap-2">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <span className="font-mono text-[10px] uppercase tracking-wider"
                style={{ color: 'var(--color-ink-dim)' }}>
            {platform.manufacturer ?? '—'}
          </span>
          <div className="font-display text-sm leading-tight mt-1">{platform.name}</div>
          <div className="font-mono text-[10px] mt-1" style={{ color: 'var(--color-ink-dim)' }}>
            {platform.short_name} · {platform.slug}
            {platform.year_released ? ` · ${platform.year_released}` : ''}
          </div>
        </div>
        <span className="font-display text-xl shrink-0" style={{ color: 'var(--color-accent)' }}>
          {platform.game_count}
        </span>
      </div>

      <div className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
        <div className="truncate" title={platform.folder_name}>
          <Folder size={12} className="inline mr-1" aria-label={t('Folder')} role="img" />{platform.folder_name}
        </div>
        <div><Globe size={12} className="inline mr-1" aria-label={t('Regions')} role="img" />{(platform.region_priority || []).join(' › ')}</div>
      </div>

      {!editing ? (
        <div className="flex gap-2 mt-1">
          <button
            onClick={onEdit}
            className="admin-only px-2 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface-2"
          >
            {t('Edit')}
          </button>
          <button
            onClick={onCheck}
            className="px-2 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface-2"
          >
            {t('Completeness')}
          </button>
        </div>
      ) : (
        <PlatformEditor
          platform={platform}
          onClose={onClose}
          onSaved={onSaved}
        />
      )}
    </div>
  );
}

function PlatformEditor({ platform, onClose, onSaved }) {
  const [folderName, setFolderName] = useState(platform.folder_name ?? '');
  const [shortName, setShortName] = useState(platform.short_name ?? '');
  const [regionOrder, setRegionOrder] = useState(
    (platform.region_priority ?? []).join(', '),
  );
  const [extensions, setExtensions] = useState(
    (platform.rom_extensions ?? []).join(', '),
  );
  const [launchCommand, setLaunchCommand] = useState(platform.launch_command ?? '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      await patchJSON(`/api/platforms/${platform.slug}`, {
        folder_name: folderName.trim(),
        short_name: shortName.trim() || null,
        region_priority: regionOrder.split(',').map(s => s.trim()).filter(Boolean),
        rom_extensions: extensions.split(',').map(s => s.trim()).filter(Boolean),
        // Empty string clears (sentinel); the backend treats "" → cleared.
        launch_command: launchCommand,
      });
      onSaved();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid gap-2 mt-1">
      <Field label={t('Folder name')} value={folderName} onChange={setFolderName} />
      <Field label={t('Short name')} value={shortName} onChange={setShortName} />
      <Field label={t('Region order (comma)')} value={regionOrder} onChange={setRegionOrder} />
      <Field label={t('ROM extensions (comma)')} value={extensions} onChange={setExtensions} />
      <Field
        label={t('Launch command (template)')}
        value={launchCommand}
        onChange={setLaunchCommand}
      />
      <p className="font-mono text-[9px] -mt-1" style={{ color: 'var(--color-ink-dim)' }}>
        {t('Tokens: {tokens}. Example: {example}. Arcadarr never runs this command — it just renders the template and lets you copy the result.', {
          tokens: (
            <>
              <code>{'{file}'}</code>, <code>{'{file_quoted}'}</code>,{' '}
              <code>{'{filename}'}</code>, <code>{'{file_dir}'}</code>,{' '}
              <code>{'{title}'}</code>, <code>{'{platform_slug}'}</code>,{' '}
              <code>{'{platform_folder}'}</code>
            </>
          ),
          example: <code>retroarch -L cores/snes9x.so {'{file_quoted}'}</code>,
        })}
      </p>
      <div className="flex items-center gap-2 mt-1">
        <button
          onClick={save}
          disabled={busy || !folderName.trim()}
          className="px-2 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider disabled:opacity-50"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {busy ? t('Saving…') : t('Save')}
        </button>
        <button
          onClick={onClose}
          className="px-2 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface-2"
        >
          {t('Cancel')}
        </button>
        {error && (
          <span className="font-mono text-[10px]" style={{ color: 'var(--color-bad)' }}>
            {String(error.message ?? error)}
          </span>
        )}
      </div>
    </div>
  );
}

function Field({ label, value, onChange }) {
  return (
    <label className="block">
      <span className="font-mono text-[9px] uppercase tracking-wider"
            style={{ color: 'var(--color-ink-dim)' }}>
        {label}
      </span>
      <input
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="block w-full mt-0.5 px-2 py-1 text-xs rounded-sm surface-2 outline-hidden font-mono"
        style={{ color: 'var(--color-ink)' }}
      />
    </label>
  );
}
