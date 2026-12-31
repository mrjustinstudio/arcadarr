// Games > Import > Move from another app: ES-DE, LaunchBox or RomM. Read
// its files (a zip, or its folder) or RomM's API, look at the preview, then
// Confirm. Nothing is
// saved before Confirm, and Confirm makes a backup first. It's safe to run
// again: what's already there is left alone.
import { ArrowRightLeft, Download } from 'lucide-react';
import { useEffect, useState } from 'react';
import { errorText, getJSON, postJSON } from '../api.js';
import { withBase } from '../base.js';
import { toast } from '../toast.js';
import { N, t, tp } from '../i18n.js';

const inputClass = 'block w-full mt-1 px-3 py-2 text-sm rounded-sm surface-2 outline-hidden';
const labelClass = 'font-mono text-xs uppercase tracking-wider';

const SOURCES = {
  esde: { label: 'ES-DE', what: N('ES-DE’s folder'), zipHelp: N('Zip the ES-DE folder (its gamelists and collections are enough).'), example: '/esde' },
  launchbox: { label: 'LaunchBox', what: N('LaunchBox’s folder'), zipHelp: N('Zip LaunchBox’s Data folder (its Platforms and Playlists are enough).'), example: '/launchbox' },
  romm: { label: 'RomM' },
};

const STATUS = {
  already: N('Already there'),
  match: N('Matched'),
  choose: N('Choose one'),
  new: N('Will be added'),
  unknown: N('System not known'),
};

function Field({ label, help, children }) {
  return (
    <label className="block">
      <span className={labelClass} style={{ color: 'var(--color-ink-dim)' }}>{label}</span>
      {children}
      {help && <span className="block text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>{help}</span>}
    </label>
  );
}

export default function MoveFromAppPanel() {
  const [job, setJob] = useState(null);
  const [source, setSource] = useState('esde');
  const [address, setAddress] = useState('');
  const [token, setToken] = useState('');
  const [launchboxDir, setLaunchboxDir] = useState('');
  const [file, setFile] = useState(null);
  const [folder, setFolder] = useState('');
  const [romDir, setRomDir] = useState('');
  const [theirRomDir, setTheirRomDir] = useState('');
  const [monitor, setMonitor] = useState(false);
  const [choices, setChoices] = useState({});
  const [players, setPlayers] = useState([]);
  const [player, setPlayer] = useState('');
  const [busy, setBusy] = useState(false);

  const running = job && ['reading', 'saving'].includes(job.phase);

  useEffect(() => {
    getJSON('/api/moving-over').then((d) => setJob(d.job)).catch(() => {});
    getJSON('/api/moving-over/players').then((d) => setPlayers(d.players ?? [])).catch(() => {});
  }, []);

  useEffect(() => {
    if (!running) return undefined;
    const t = setInterval(() => {
      getJSON('/api/moving-over').then((d) => setJob(d.job)).catch(() => {});
    }, 1000);
    return () => clearInterval(t);
  }, [running]);

  async function read(e) {
    e.preventDefault();
    setBusy(true);
    try {
      let body;
      if (source === 'romm') {
        // The token is sent once for this read; Arcadarr doesn't keep it.
        body = await postJSON('/api/moving-over/romm', { address: address.trim(), token, rom_dir: romDir.trim() || null });
        setToken('');
      } else {
        const form = new FormData();
        if (file) form.append('file', file);
        else form.append('folder', folder.trim());
        if (romDir.trim()) form.append('rom_dir', romDir.trim());
        if (theirRomDir.trim()) form.append('their_rom_dir', theirRomDir.trim());
        if (source === 'launchbox' && launchboxDir.trim()) form.append('launchbox_dir', launchboxDir.trim());
        const res = await fetch(withBase(`/api/moving-over/${source}`), { method: 'POST', body: form, credentials: 'include' });
        body = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(body.detail || t('Arcadarr couldn’t read those files.'));
      }
      setJob(body);
      setChoices({});
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  async function confirm() {
    setBusy(true);
    try {
      const who = player === '' ? null : player.startsWith('new:') ? { name: player.slice(4) } : { id: Number(player) };
      const d = await postJSON('/api/moving-over/confirm', { monitor, choices, player: who });
      setJob(d.job);
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  async function cancel() {
    const d = await postJSON('/api/moving-over/cancel').catch(() => ({ job: null }));
    setJob(d.job);
  }

  const rows = job?.rows ?? [];
  const sum = job?.summary;
  const plays = rows.length > 0;
  // The preview's counts, one phrase each, in STATUS's order.
  const counts = sum && {
    already: tp(sum.already, '{n} already there', '{n} already there'),
    match: tp(sum.match, '{n} matched', '{n} matched'),
    choose: tp(sum.choose, '{n} choose one', '{n} choose one'),
    new: tp(sum.new, '{n} will be added', '{n} will be added'),
    unknown: tp(sum.unknown, '{n} system not known', '{n} system not known'),
  };

  return (
    <section className="surface rounded-lg p-4 max-w-3xl mb-4 space-y-3" aria-labelledby="move-h">
      <h2 id="move-h" className="font-body font-semibold text-lg flex items-center gap-2">
        <ArrowRightLeft size={18} aria-hidden="true" /> {t('Move from another app')}
      </h2>
      <p className="text-sm" style={{ color: 'var(--color-ink-dim)' }}>
        {t('Bring your games, favourites, collections and play counts from {esde}, {launchbox} or {romm}. Nothing is moved or renamed, and nothing is saved until you click Confirm.', {
          esde: <strong>ES-DE</strong>,
          launchbox: <strong>LaunchBox</strong>,
          romm: <strong>RomM</strong>,
        })}
      </p>

      {(!job || ['failed', 'done', 'cancelled'].includes(job.phase)) && (
        <form onSubmit={read} className="grid grid-cols-1 gap-3">
          <fieldset className="min-w-0">
            <legend className={labelClass} style={{ color: 'var(--color-ink-dim)' }}>{t('Move from')}</legend>
            <div className="flex flex-wrap gap-x-4 gap-y-1 mt-1">
              {Object.entries(SOURCES).map(([id, s]) => (
                <label key={id} className="flex items-center gap-1 text-sm">
                  <input type="radio" name="source" value={id} checked={source === id} onChange={() => setSource(id)} />
                  {s.label}
                </label>
              ))}
            </div>
          </fieldset>
          {source === 'romm' ? (
            <>
              <Field label={t('RomM’s address')} help={t('For example {example}.', { example: 'http://romm:8080' })}>
                <input value={address} onChange={(e) => setAddress(e.target.value)} className={inputClass}
                       style={{ color: 'var(--color-ink)' }} placeholder="http://romm:8080" />
              </Field>
              <Field label={t('RomM client token')} help={t('In RomM: your profile > Client tokens, with read access to ROMs, platforms and collections. Used once, never saved.')}>
                <input type="password" value={token} onChange={(e) => setToken(e.target.value)} className={inputClass}
                       style={{ color: 'var(--color-ink)' }} autoComplete="off" />
              </Field>
              <Field label={t('RomM’s library folder, as Arcadarr sees it')} help={t('Leave empty for the main library folder.')}>
                <input value={romDir} onChange={(e) => setRomDir(e.target.value)} className={inputClass}
                       style={{ color: 'var(--color-ink)' }} placeholder="/romm/library" />
              </Field>
            </>
          ) : (
            <>
              <Field label={t('A zip of {what}', { what: t(SOURCES[source].what) })} help={t(SOURCES[source].zipHelp)}>
                <input type="file" accept=".zip,application/zip" onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                       className="block w-full max-w-full mt-1 text-sm" />
              </Field>
              {!file && (
                <Field label={t('Or {what}, as Arcadarr sees it', { what: t(SOURCES[source].what) })} help={t('Read only. For example {example} when it’s mounted there.', { example: SOURCES[source].example })}>
                  <input value={folder} onChange={(e) => setFolder(e.target.value)} className={inputClass}
                         style={{ color: 'var(--color-ink)' }} placeholder={SOURCES[source].example} />
                </Field>
              )}
              {source === 'launchbox' && file && (
                <Field label={t('LaunchBox’s folder, as Arcadarr sees it')} help={t('For games with paths like {path}, so Arcadarr can find their files.', { path: 'Games\\\\NES\\\\…' })}>
                  <input value={launchboxDir} onChange={(e) => setLaunchboxDir(e.target.value)} className={inputClass}
                         style={{ color: 'var(--color-ink)' }} placeholder="/launchbox" />
                </Field>
              )}
              <Field label={t('Your ROM folder, as Arcadarr sees it')} help={t('Leave empty for the main library folder.')}>
                <input value={romDir} onChange={(e) => setRomDir(e.target.value)} className={inputClass}
                       style={{ color: 'var(--color-ink)' }} placeholder="/roms" />
              </Field>
              <Field label={t('Your ROM folder, as {app} saw it (optional)', { app: SOURCES[source].label })} help={t('Only needed for full paths, like {windows} or {unix}.', { windows: 'D:\\\\ROMs', unix: '/home/you/ROMs' })}>
                <input value={theirRomDir} onChange={(e) => setTheirRomDir(e.target.value)} className={inputClass}
                       style={{ color: 'var(--color-ink)' }} placeholder={source === 'launchbox' ? 'D:\\ROMs' : '/home/you/ROMs'} />
              </Field>
            </>
          )}
          {job?.phase === 'failed' && (
            <p className="text-sm" role="alert" style={{ color: 'var(--color-bad)' }}>{job.message}</p>
          )}
          <button type="submit" className="btn btn--primary w-fit"
                  disabled={busy || (source === 'romm' ? !address.trim() || !token : !file && !folder.trim())}>
            {busy ? t('Reading…') : t('Read and preview')}
          </button>
        </form>
      )}

      {running && (
        <div role="status" className="text-sm flex items-center gap-3">
          <span>
            {job.phase === 'reading' ? t('Reading and matching') : t('Saving')}
            {job.total ? ` · ${t('{done} of {total}', { done: job.done.toLocaleString(), total: job.total.toLocaleString() })}` : '…'}
          </span>
          <button type="button" className="btn" onClick={cancel}>{t('Cancel')}</button>
        </div>
      )}

      {job?.phase === 'preview' && sum && (
        <div className="space-y-3">
          <p className="text-sm">
            {Object.keys(STATUS).map((k) => counts[k]).join(' · ')}
            {` · ${tp(sum.with_file, '{n} with a file Arcadarr can see', '{n} with a file Arcadarr can see')}`}
          </p>
          <div className="max-h-80 overflow-auto surface-2 rounded-sm">
            <table className="w-full text-sm">
              <thead>
                <tr className="font-mono text-xs uppercase tracking-wider text-left">
                  <th className="px-2 py-1">{t('Game')}</th><th className="px-2 py-1">{t('System')}</th><th className="px-2 py-1">{t('What happens')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divider">
                {rows.slice(0, 1000).map((r) => (
                  <tr key={r.key}>
                    <td className="px-2 py-1">{r.title}</td>
                    <td className="px-2 py-1">{r.system ?? r.system_label}</td>
                    <td className="px-2 py-1">
                      {r.status === 'choose' ? (
                        <select
                          aria-label={t('Which game is {title}?', { title: r.title })}
                          value={choices[r.key] ?? 'skip'}
                          onChange={(e) => setChoices({ ...choices, [r.key]: e.target.value === 'skip' || e.target.value === 'new' ? e.target.value : Number(e.target.value) })}
                          className="surface rounded-sm px-1"
                          style={{ color: 'var(--color-ink)' }}
                        >
                          <option value="skip">{t('Skip it')}</option>
                          <option value="new">{t('Add as a new game')}</option>
                          {r.candidates.map((c) => <option key={c.id} value={c.id}>{c.title} (#{c.id})</option>)}
                        </select>
                      ) : (
                        <>{t(STATUS[r.status])}{r.path && !r.visible ? ` · ${t('file not found')}` : ''}</>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {rows.length > 1000 && <p className="text-xs p-2">{tp(rows.length - 1000, '…and {n} more.', '…and {n} more.')}</p>}
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={monitor} onChange={(e) => setMonitor(e.target.checked)} />
            {t('Monitor what’s added (otherwise added games aren’t searched for)')}
          </label>
          {plays && (
            <Field label={t('Play counts go to this RetroCouch player')} help={t('Leave it on None to skip play counts.')}>
              <select value={player} onChange={(e) => setPlayer(e.target.value)} className={inputClass}
                      style={{ color: 'var(--color-ink)' }}>
                <option value="">{t('None')}</option>
                {players.map((p) => <option key={p.id} value={String(p.id)}>{p.name}</option>)}
                <option value="new:Me">{t('A new player called “Me”')}</option>
              </select>
            </Field>
          )}
          <div className="flex gap-2">
            <button type="button" className="btn btn--primary" onClick={confirm} disabled={busy}>{t('Confirm')}</button>
            <button type="button" className="btn" onClick={cancel}>{t('Cancel')}</button>
          </div>
        </div>
      )}

      {job?.phase === 'done' && job.result && (
        <div className="space-y-2 text-sm" role="status">
          <p>
            {t('Done: {games} games added, {matched} matched, {files} files recorded, {collections} added to collections, {plays} play counts.', {
              games: job.result.games_added,
              matched: job.result.matched,
              files: job.result.files_added,
              collections: job.result.collections,
              plays: job.result.plays,
            })}
          </p>
        </div>
      )}

      {(job?.leftovers?.length ?? 0) > 0 && ['preview', 'done', 'cancelled'].includes(job.phase) && (
        <p className="text-sm">
          {tp(job.leftovers.length, '{n} things didn’t come across (ratings, hidden games, files Arcadarr can’t see…).', '{n} things didn’t come across (ratings, hidden games, files Arcadarr can’t see…).')}{' '}
          <a className="underline inline-flex items-center gap-1" href={withBase('/api/moving-over/leftovers.csv')}>
            <Download size={14} aria-hidden="true" /> {t('Save the list (CSV)')}
          </a>
        </p>
      )}

      <p className="text-xs" style={{ color: 'var(--color-ink-dim)' }}>
        {t('Leaving Arcadarr? Save your games, files, collections and play counts:')}{' '}
        <a className="underline" href={withBase('/api/moving-over/export.json')}>JSON</a> ·{' '}
        <a className="underline" href={withBase('/api/moving-over/export.csv')}>CSV</a>
      </p>
    </section>
  );
}
