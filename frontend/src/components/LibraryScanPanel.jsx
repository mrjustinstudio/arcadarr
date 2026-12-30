import { useEffect, useState } from 'react';
import { getJSON, postJSON } from '../api.js';
import { t, tp } from '../i18n.js';

// "Scan my library": records the ROMs already in the library folder where
// they are (nothing is moved, copied or renamed) and creates their games.
export default function LibraryScanPanel() {
  const [st, setSt] = useState(null);
  const [picked, setPicked] = useState(new Set());
  const [monitor, setMonitor] = useState(false);
  const [error, setError] = useState(null);

  async function load() {
    try {
      setSt(await getJSON('/api/import/library-scan'));
    } catch (e) {
      setError(e);
    }
  }

  useEffect(() => {
    load();
  }, []);

  useEffect(() => {
    if (!st?.running) return undefined;
    const id = setInterval(load, 2000);
    return () => clearInterval(id);
  }, [st?.running]);

  async function start() {
    setError(null);
    try {
      await postJSON('/api/import/library-scan', {
        systems: picked.size ? [...picked] : null,
        monitor,
      });
      await load();
    } catch (e) {
      setError(e);
    }
  }

  async function stop() {
    try {
      setSt(await postJSON('/api/import/library-scan/stop'));
    } catch (e) {
      setError(e);
    }
  }

  function toggle(folder) {
    const next = new Set(picked);
    if (next.has(folder)) next.delete(folder);
    else next.add(folder);
    setPicked(next);
  }

  if (!st) return null;
  const dim = { color: 'var(--color-ink-dim)' };
  const done = !st.running && st.finished_at;

  return (
    <div className="surface rounded-lg p-4 max-w-3xl mb-4">
      <h2 className="font-display text-lg">{t('Scan my library')}</h2>
      <p className="font-mono text-xs mb-3 [overflow-wrap:anywhere]" style={dim}>
        {t(
          'Adds the ROMs already in {folder} where they are: nothing is moved, copied or renamed. Files are checked against the No-Intro / Redump lists, then matched by name. Leave every system unticked to scan them all.',
          { folder: st.scan_root || t('the library folder') },
        )}
      </p>
      {st.problem && (
        <div className="text-sm mb-3" style={{ color: 'var(--color-bad)' }}>{st.problem}</div>
      )}
      <div className="flex flex-wrap gap-2 mb-3">
        {(st.available || []).map((a) => (
          <label key={a.folder} className="flex items-center gap-1 text-xs font-mono surface-2 rounded-sm px-2 py-1">
            <input
              type="checkbox"
              checked={picked.has(a.folder)}
              disabled={st.running}
              onChange={() => toggle(a.folder)}
            />
            {a.folder}
            {a.folder !== a.platform && <span style={dim}>→ {a.platform}</span>}
          </label>
        ))}
      </div>
      {st.unrecognised?.length > 0 && (
        <p className="font-mono text-[10px] mb-3" style={dim}>
          {t('Not scanned (no matching system): {list}', { list: st.unrecognised.join(', ') })}
        </p>
      )}
      <label className="flex items-center gap-2 text-sm mb-3">
        <input type="checkbox" checked={monitor} disabled={st.running} onChange={(e) => setMonitor(e.target.checked)} />
        {t('Monitor the games it adds (they can then be searched and upgraded)')}
      </label>
      <div className="flex items-center gap-2">
        {st.running ? (
          <button
            onClick={stop}
            disabled={st.stopping}
            className="px-3 py-2 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50 surface-2"
          >
            {st.stopping ? t('Stopping…') : t('Stop')}
          </button>
        ) : (
          <button
            onClick={start}
            disabled={!st.available?.length}
            className="px-3 py-2 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
            style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
          >
            {picked.size ? tp(picked.size, 'Scan {n} system', 'Scan {n} systems') : t('Scan all')}
          </button>
        )}
        {(st.running || done) && (
          <span className="font-mono text-xs" style={dim}>
            {st.running ? t('Scanning {system}: ', { system: st.system || '…' }) : t('Last scan: ')}
            {t(
              '{added} added ({verified} verified, {by_name} by list name, {by_file_name} by file name), {already_known} already known, {games_created} new games',
              {
                added: st.added,
                verified: st.verified,
                by_name: st.by_name,
                by_file_name: st.by_file_name,
                already_known: st.already_known,
                games_created: st.games_created,
              },
            )}
            {st.errors ? t(', {errors} errors', { errors: st.errors }) : ''}
          </span>
        )}
      </div>
      {error && (
        <div className="text-sm mt-2" style={{ color: 'var(--color-bad)' }}>{String(error.message ?? error)}</div>
      )}
    </div>
  );
}
