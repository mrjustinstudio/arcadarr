import { useState } from 'react';
import { postJSON } from '../api.js';
import { t, tp } from '../i18n.js';
import LibraryScanPanel from '../components/LibraryScanPanel.jsx';
import MoveFromAppPanel from '../components/MoveFromAppPanel.jsx';

function formatBytes(n) {
  if (!n) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let i = 0; let v = n;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
  return `${v.toFixed(v < 10 ? 1 : 0)} ${units[i]}`;
}

export default function ImportPage() {
  const [path, setPath] = useState('');
  const [scanResult, setScanResult] = useState(null);
  const [selected, setSelected] = useState(new Set());
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [runResult, setRunResult] = useState(null);

  async function scan() {
    setBusy(true);
    setError(null);
    setRunResult(null);
    try {
      const res = await fetch(`/api/import/scan?path=${encodeURIComponent(path)}`, {
        method: 'POST',
        credentials: 'include',
      });
      if (!res.ok) throw new Error(await res.text());
      const data = await res.json();
      setScanResult(data);
      // Pre-select files that resolved to a known game.
      setSelected(new Set(data.filter((c) => c.proposed_game_id).map((c) => c.file_path)));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  function toggle(p) {
    setSelected((prev) => {
      const next = new Set(prev);
      next.has(p) ? next.delete(p) : next.add(p);
      return next;
    });
  }

  async function run() {
    setBusy(true);
    setError(null);
    try {
      const res = await postJSON('/api/import/run', {
        file_paths: [...selected],
      });
      setRunResult(res);
      // Refresh scan to update proposed_game_id state.
      setScanResult((s) => s);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <div className="mb-4">
        <h1 className="font-display text-2xl tracking-wider">{t('Import')}</h1>
        <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
          {t('Manual scan + run. Path must be inside the configured library or data dir.')}
        </p>
      </div>

      <LibraryScanPanel />

      <MoveFromAppPanel />

      <div className="surface rounded-lg p-4 max-w-3xl flex items-end gap-2 mb-4">
        <label className="block flex-1">
          <span className="font-mono text-[10px] uppercase tracking-wider"
                style={{ color: 'var(--color-ink-dim)' }}>
            {t('Folder to scan')}
          </span>
          <input
            value={path}
            onChange={(e) => setPath(e.target.value)}
            placeholder="/data/incoming"
            className="block w-full mt-1 px-3 py-2 text-sm rounded-sm surface-2 outline-hidden"
            style={{ color: 'var(--color-ink)' }}
          />
        </label>
        <button
          onClick={scan}
          disabled={busy || !path}
          className="px-3 py-2 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {busy ? t('Scanning…') : t('Scan')}
        </button>
      </div>

      {error && (
        <div className="surface rounded-lg p-4 mb-4 text-sm" style={{ color: 'var(--color-bad)' }}>
          {String(error.message ?? error)}
        </div>
      )}

      {runResult && (
        <div className="surface rounded-lg p-4 mb-4">
          <div className="font-display text-sm mb-2">
            {t('Imported {imported} · Skipped {skipped}', { imported: runResult.imported.length, skipped: runResult.skipped.length })}
          </div>
          {runResult.skipped.length > 0 && (
            <details>
              <summary className="font-mono text-xs cursor-pointer"
                       style={{ color: 'var(--color-ink-dim)' }}>
                {t('Show skipped files')}
              </summary>
              <ul className="font-mono text-xs mt-2 space-y-1"
                  style={{ color: 'var(--color-ink-dim)' }}>
                {runResult.skipped.map((s) => <li key={s}>{s}</li>)}
              </ul>
            </details>
          )}
        </div>
      )}

      {scanResult && scanResult.length === 0 && (
        <div className="surface rounded-lg p-4 font-mono text-xs"
             style={{ color: 'var(--color-ink-dim)' }}>
          {t('No files found in that folder.')}
        </div>
      )}

      {scanResult && scanResult.length > 0 && (
        <div className="surface rounded-lg overflow-hidden">
          <div className="px-4 py-2 flex items-center gap-3 border-b divider">
            <span className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
              {tp(selected.size, '{n} of {total} selected', '{n} of {total} selected', { total: scanResult.length })}
            </span>
            <button
              onClick={() => setSelected(new Set(scanResult.map((c) => c.file_path)))}
              className="font-mono text-[10px] uppercase tracking-wider px-2 py-1 rounded-sm surface-2"
            >
              {t('Select all')}
            </button>
            <button
              onClick={() => setSelected(new Set())}
              className="font-mono text-[10px] uppercase tracking-wider px-2 py-1 rounded-sm surface-2"
            >
              {t('Clear')}
            </button>
            <div className="flex-1" />
            <button
              onClick={run}
              disabled={busy || selected.size === 0}
              className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
              style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
            >
              {busy ? t('Importing…') : t('Import {n}', { n: selected.size })}
            </button>
          </div>
          <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead style={{ background: 'var(--color-surface-2)' }}>
              <tr className="font-mono text-[10px] uppercase tracking-wider text-left">
                <th className="px-3 py-2 w-8"></th>
                <th className="px-3 py-2">{t('File')}</th>
                <th className="px-3 py-2">{t('Platform')}</th>
                <th className="px-3 py-2">{t('Match')}</th>
                <th className="px-3 py-2 text-right">{t('Size')}</th>
              </tr>
            </thead>
            <tbody className="divide-y divider">
              {scanResult.map((c) => (
                <tr key={c.file_path}>
                  <td className="px-3 py-2">
                    <label className="tap-area">
                      <input
                        type="checkbox"
                        aria-label={t('Select {name}', { name: c.file_path.split('/').pop() })}
                        checked={selected.has(c.file_path)}
                        onChange={() => toggle(c.file_path)}
                      />
                    </label>
                  </td>
                  <td className="px-3 py-2 font-mono text-xs truncate max-w-md">
                    {c.file_path.split('/').pop()}
                  </td>
                  <td className="px-3 py-2 font-mono text-xs">
                    {c.proposed_platform_slug ?? '—'}
                  </td>
                  <td className="px-3 py-2 text-xs"
                      style={{ color: c.proposed_game_id ? 'var(--color-ok)' : 'var(--color-ink-dim)' }}>
                    {c.proposed_game_id
                      ? t('Matched: {title}', { title: c.proposed_title })
                      : c.proposed_title || t('No match — add the game first')}
                  </td>
                  <td className="px-3 py-2 font-mono text-xs text-right">
                    {formatBytes(c.file_size)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        </div>
      )}
    </div>
  );
}
