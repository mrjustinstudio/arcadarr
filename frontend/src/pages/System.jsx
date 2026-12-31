import { Archive } from 'lucide-react';
import { useRef, useState } from 'react';
import { useSearchParams } from 'react-router';
import { useFetch } from '../useFetch.js';
import { del, errorText, postJSON } from '../api.js';
import EmptyState, { ErrorState, LoadingShimmer } from '../components/EmptyState.jsx';
import { withBase } from '../base.js';
import { confirmDialog } from '../confirm.js';
import SystemUpdates from './SystemUpdates.jsx';
import { N, labels, t, tp } from '../i18n.js';

const TABS = [N('Status'), N('Backups'), N('Updates')];

export default function System() {
  const [params, setParams] = useSearchParams();
  const tab = TABS.includes(params.get('tab')) ? params.get('tab') : TABS[0];

  return (
    <div>
      <div className="mb-4">
        <h1 className="font-display text-2xl tracking-wider">{t('System')}</h1>
      </div>
      {TABS.length > 1 && (
        <div role="tablist" aria-label={t('System')} className="flex gap-1 mb-4">
          {TABS.map((name) => (
            <button
              key={name}
              role="tab"
              aria-selected={tab === name}
              onClick={() => setParams({ tab: name })}
              className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider"
              style={
                tab === name
                  ? { background: 'var(--color-accent)', color: 'var(--color-bg)' }
                  : { background: 'var(--color-surface-2)', color: 'var(--color-ink)' }
              }
            >
              {t(name)}
            </button>
          ))}
        </div>
      )}
      {tab === 'Status' && <Status onBackups={() => setParams({ tab: 'Backups' })} />}
      {tab === 'Backups' && <Backups />}
      {tab === 'Updates' && <SystemUpdates />}
    </div>
  );
}

function formatBytes(n) {
  if (n == null) return '—';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let i = 0;
  let v = n;
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024;
    i += 1;
  }
  return `${v.toFixed(i === 0 ? 0 : 1)} ${units[i]}`;
}

function when(iso) {
  if (!iso) return '—';
  return new Date(iso).toLocaleString();
}

const buttonStyle = { background: 'var(--color-accent)', color: 'var(--color-bg)' };
const quietStyle = { background: 'var(--color-surface-2)', color: 'var(--color-ink)' };
const btn = 'px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50';

const STATUS_TONE = {
  ok: 'var(--color-ok)',
  warn: 'var(--color-warn)',
  fail: 'var(--color-bad)',
  info: 'var(--color-info)',
};
const STATUS_WORD = labels({ ok: N('OK'), warn: N('Check'), fail: N('Failing'), info: N('Note') });

const JOB_NAMES = labels({
  queue_watcher: N('Queue watcher'),
  grab_sweep: N('Grab sweep'),
  discovery: N('Discovery'),
  rescan: N('Metadata rescan'),
  backup: N('Backup'),
  library_audit: N('Library audit'),
  digest: N('Failed-grab digest'),
  dat_fetcher: N('Dat fetcher'),
  import_lists: N('Import lists'),
  update_check: N('Update check'),
  health: N('Health checks'),
});

function fromEpoch(s) {
  return s ? new Date(s * 1000).toLocaleString() : '—';
}

function Status({ onBackups }) {
  const [refresh, setRefresh] = useState(0);
  const { data, loading, error, refetch } = useFetch(
    `/api/system/status${refresh ? `?refresh=true&n=${refresh}` : ''}`,
  );

  if (error) return <ErrorState error={error} onRetry={refetch} />;
  if (loading && !data) return <LoadingShimmer variant="block" count={6} />;
  if (!data) return null;

  const problems = data.checks.filter((c) => c.status !== 'ok');
  const fine = data.checks.filter((c) => c.status === 'ok');
  const upd = data.update;

  return (
    <div className="space-y-4">
      <section className="surface rounded-lg p-4">
        <div className="flex items-start justify-between gap-3 flex-wrap">
          <div>
            <h2 className="font-display text-lg">{t('Health')}</h2>
            <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
              {t('Checks of the database, folders, indexers, download clients and import lists. Arcadarr runs them every 30 minutes and can notify you when one starts failing.')}
            </p>
          </div>
          <button
            onClick={() => setRefresh((n) => n + 1)}
            disabled={loading}
            className={btn}
            style={quietStyle}
          >
            {loading ? t('Checking…') : t('Check again')}
          </button>
        </div>
        {problems.length === 0 ? (
          <p className="text-sm mt-3" role="status" style={{ color: 'var(--color-ok)' }}>
            {t('Everything looks fine.')}
          </p>
        ) : (
          <ul className="mt-3 space-y-2" aria-label={t('Problems')}>
            {problems.map((c) => (
              <CheckRow key={c.id} check={c} />
            ))}
          </ul>
        )}
        {fine.length > 0 && (
          <details className="mt-3">
            <summary className="font-mono text-xs cursor-pointer" style={{ color: 'var(--color-ink-dim)' }}>
              {tp(fine.length, '{n} check OK', '{n} checks OK')}
            </summary>
            <ul className="mt-2 space-y-2">
              {fine.map((c) => (
                <CheckRow key={c.id} check={c} />
              ))}
            </ul>
          </details>
        )}
      </section>

      <section className="surface rounded-lg p-4">
        <h2 className="font-display text-lg mb-2">{t('About this install')}</h2>
        <dl className="grid grid-cols-1 sm:grid-cols-[180px_1fr] gap-y-1 text-sm">
          <Term label={t('Version')}>
            {data.version}
            {upd?.update_available && (
              <>
                {' '}
                ·{' '}
                <a href={upd.url} target="_blank" rel="noopener noreferrer" style={{ color: 'var(--color-accent)' }}>
                  {t('{version} is available', { version: String(upd.latest).replace(/^v/, '') })}
                </a>
              </>
            )}
            {upd && !upd.update_available && upd.enabled && upd.checked_at && (
              <span style={{ color: 'var(--color-ink-dim)' }}> · {t('up to date')}</span>
            )}
          </Term>
          <Term label={t('Database')}>
            {data.database.kind === 'sqlite' ? 'SQLite' : data.database.kind}
            {data.database.size_bytes != null && `, ${formatBytes(data.database.size_bytes)}`}
            <span style={{ color: 'var(--color-ink-dim)' }}>
              {' '}· {t('schema {version}', { version: data.schema_version })}
            </span>
          </Term>
          <Term label={t('Last backup')}>
            {data.last_backup
              ? when(data.last_backup.created_at)
              : data.database?.kind && data.database.kind !== 'sqlite'
                ? t('None: Arcadarr doesn\'t back up Postgres (use pg_dump)')
                : t('None yet')}{' '}
            <button onClick={onBackups} className="underline" style={{ color: 'var(--color-accent)' }}>
              {t('Backups')}
            </button>
            {!data.backup_enabled && (
              <span style={{ color: 'var(--color-warn)' }}> · {t('scheduled backups are off (Settings > Schedules)')}</span>
            )}
          </Term>
          <Term label={t('Data folder')}>
            <code className="font-mono text-xs">{data.data_dir}</code>
          </Term>
          <Term label="Python">{data.python_version}</Term>
          <Term label={t('Platform')}>{data.platform}</Term>
          <Term label={t('Started')}>{when(data.started_at)}</Term>
        </dl>
      </section>

      <section className="surface rounded-lg overflow-x-auto">
        <h2 className="font-display text-lg px-4 pt-4 pb-2">{t('Scheduled jobs')}</h2>
        <table className="w-full text-sm">
          <thead style={{ background: 'var(--color-surface-2)' }}>
            <tr className="font-mono text-[10px] uppercase tracking-wider text-left">
              <th className="px-3 py-2">{t('Job')}</th>
              <th className="px-3 py-2">{t('Next run')}</th>
              <th className="px-3 py-2">{t('Last run')}</th>
              <th className="px-3 py-2">{t('Result')}</th>
            </tr>
          </thead>
          <tbody className="divide-y divider">
            {data.jobs.map((j) => (
              <tr key={j.name}>
                <td className="px-3 py-2">{JOB_NAMES[j.name] ?? j.name}</td>
                <td className="px-3 py-2 font-mono text-xs">{j.enabled ? fromEpoch(j.next_run_at) : t('Off')}</td>
                <td className="px-3 py-2 font-mono text-xs">{fromEpoch(j.last_run_at)}</td>
                <td
                  className="px-3 py-2 font-mono text-xs"
                  style={{
                    color: j.last_ok == null ? 'var(--color-ink-dim)' : j.last_ok ? 'var(--color-ok)' : 'var(--color-bad)',
                  }}
                >
                  {j.last_message ?? '—'}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}

function CheckRow({ check }) {
  return (
    <li className="flex gap-3 items-baseline text-sm">
      <span
        className="font-mono text-[10px] uppercase tracking-wider shrink-0 w-14"
        style={{ color: STATUS_TONE[check.status] }}
      >
        {STATUS_WORD[check.status] ?? check.status}
      </span>
      <span>
        <span className="font-display tracking-wide">{check.name}</span>
        <span style={{ color: 'var(--color-ink-dim)' }}> · {check.message}</span>
      </span>
    </li>
  );
}

function Term({ label, children }) {
  return (
    <>
      <dt className="font-mono text-[10px] uppercase tracking-wider pt-1" style={{ color: 'var(--color-ink-dim)' }}>
        {label}
      </dt>
      <dd>{children}</dd>
    </>
  );
}

function Backups() {
  const { data, loading, error, refetch } = useFetch('/api/system/backups');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);
  const [restoring, setRestoring] = useState(null); // { name, encrypted } | { file }

  const backups = data?.backups ?? [];

  async function backUpNow() {
    setBusy(true);
    setMessage(null);
    try {
      await postJSON('/api/system/backups');
      setMessage({ ok: true, text: t('Backed up.') });
      refetch();
    } catch (e) {
      setMessage({ ok: false, text: errorText(e) });
    } finally {
      setBusy(false);
    }
  }

  async function remove(name) {
    const ok = await confirmDialog({
      title: t('Delete this backup?'),
      body: t('{name} is deleted for good.', { name }),
      confirmLabel: t('Delete'),
    });
    if (!ok) return;
    try {
      await del(`/api/system/backups/${encodeURIComponent(name)}`);
      refetch();
    } catch (e) {
      setMessage({ ok: false, text: errorText(e) });
    }
  }

  return (
    <div className="space-y-4">
      <section className="surface rounded-lg p-4">
        <div className="flex items-start justify-between gap-3 flex-wrap">
          <div className="max-w-2xl">
            <h2 className="font-display text-lg">{t('Backups')}</h2>
            <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
              {data?.external_database ? t('Arcadarr backs up the built-in SQLite database only.') : tp(
                data?.keep ?? 7,
                "Arcadarr backs up its database on a schedule (Settings > Schedules) and keeps the last {n}. Your ROMs aren't in it.",
                "Arcadarr backs up its database on a schedule (Settings > Schedules) and keeps the last {n}. Your ROMs aren't in it.",
              )}{' '}
              <strong style={{ color: 'var(--color-ink)' }}>
                {t('A backup contains your keys and passwords: keep it private.')}
              </strong>{' '}
              {data?.encrypting
                ? t('New backups are encrypted with your passphrase.')
                : t('Set a passphrase in Settings > Security to encrypt new backups.')}
              {data?.webhook ? ` ${t('Each one is also sent to your backup webhook.')}` : ''}
            </p>
          </div>
          <div className="flex gap-2">
            <UploadRestore onPick={(file) => setRestoring({ file })} disabled={busy || data?.external_database} />
            <button onClick={backUpNow} disabled={busy || data?.external_database} className={btn} style={buttonStyle}>
              {busy ? t('Backing up…') : t('Back up now')}
            </button>
          </div>
        </div>
        {data?.external_database && (
          <p className="font-mono text-xs mt-3" style={{ color: 'var(--color-warn)' }}>
            {t("This install uses an external database. Back it up with that database's own tools (pg_dump / pg_restore).")}
            {backups.length > 0 &&
              ` ${t('The files below are copies of the SQLite database from before the move, not of this one.')}`}
          </p>
        )}
        {message && (
          <p
            className="font-mono text-xs mt-3"
            role={message.ok ? 'status' : 'alert'}
            style={{ color: message.ok ? 'var(--color-ok)' : 'var(--color-bad)' }}
          >
            {message.text}
          </p>
        )}
      </section>

      {restoring && (
        <RestoreConfirm
          target={restoring}
          onCancel={() => setRestoring(null)}
          onDone={(result) => {
            setRestoring(null);
            setMessage({
              ok: true,
              text: t('Restored. The database from before is saved as {file}. Reloading…', { file: result.safety_backup }),
            });
            // Settings and sign-in come from the restored database.
            setTimeout(() => window.location.reload(), 1500);
          }}
        />
      )}

      {error && <ErrorState error={error} onRetry={refetch} />}
      {!error && loading && !data && <LoadingShimmer />}
      {!error && data && backups.length === 0 && (
        <EmptyState icon={<Archive size={32} />} title={t('No backups yet')} hint={t('Back up now, or wait for the scheduled backup.')} />
      )}
      {backups.length > 0 && (
        <div className="surface rounded-lg overflow-x-auto">
          <table className="w-full text-sm">
            <thead style={{ background: 'var(--color-surface-2)' }}>
              <tr className="font-mono text-[10px] uppercase tracking-wider text-left">
                <th className="px-3 py-2">{t('Date')}</th>
                <th className="px-3 py-2">{t('Size')}</th>
                <th className="px-3 py-2">{t('Version')}</th>
                <th className="px-3 py-2">{t('Encrypted')}</th>
                <th className="px-3 py-2"><span className="sr-only">{t('Actions')}</span></th>
              </tr>
            </thead>
            <tbody className="divide-y divider">
              {backups.map((b) => (
                <tr key={b.name}>
                  <td className="px-3 py-2" title={b.name}>
                    {when(b.created_at)}
                    {b.before_upgrade_to && (
                      <div className="text-xs" style={{ color: 'var(--color-ink-dim)' }}>
                        {t('Before the upgrade to {version}', { version: b.before_upgrade_to })}
                      </div>
                    )}
                  </td>
                  <td className="px-3 py-2 font-mono text-xs">{formatBytes(b.size_bytes)}</td>
                  <td className="px-3 py-2 font-mono text-xs">{b.version ?? '—'}</td>
                  <td className="px-3 py-2 font-mono text-xs">{b.encrypted ? t('Yes') : t('No')}</td>
                  <td className="px-3 py-2">
                    <div className="flex gap-2 justify-end">
                      <a
                        href={withBase(`/api/system/backups/${encodeURIComponent(b.name)}/download`)}
                        className={btn}
                        style={quietStyle}
                        aria-label={t('Download the backup from {date}', { date: when(b.created_at) })}
                      >
                        {t('Download')}
                      </a>
                      <button
                        onClick={() => setRestoring({ name: b.name, encrypted: b.encrypted, label: when(b.created_at) })}
                        disabled={data?.external_database}
                        className={btn}
                        style={quietStyle}
                        aria-label={t('Restore the backup from {date}', { date: when(b.created_at) })}
                      >
                        {t('Restore')}
                      </button>
                      <button
                        onClick={() => remove(b.name)}
                        className={btn}
                        style={{ ...quietStyle, color: 'var(--color-bad)' }}
                        aria-label={t('Delete the backup from {date}', { date: when(b.created_at) })}
                      >
                        {t('Delete')}
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function UploadRestore({ onPick, disabled }) {
  const input = useRef(null);
  return (
    <>
      <input
        ref={input}
        type="file"
        accept=".gz,.enc,.db"
        className="sr-only"
        aria-label={t('Backup file to restore')}
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = '';
          if (file) onPick(file);
        }}
      />
      <button onClick={() => input.current?.click()} disabled={disabled} className={btn} style={quietStyle}>
        {t('Restore from file…')}
      </button>
    </>
  );
}

function RestoreConfirm({ target, onCancel, onDone }) {
  const [passphrase, setPassphrase] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const label = target.file ? target.file.name : target.label;
  // An uploaded file may be encrypted; a listed one says so.
  const askPassphrase = target.file ? true : target.encrypted;

  async function go() {
    setBusy(true);
    setErr(null);
    try {
      let res;
      if (target.file) {
        const form = new FormData();
        form.append('file', target.file);
        form.append('confirm', 'true');
        if (passphrase) form.append('passphrase', passphrase);
        res = await fetch('/api/system/backups/restore-upload', {
          method: 'POST',
          body: form,
          credentials: 'include',
        });
      } else {
        res = await fetch(`/api/system/backups/${encodeURIComponent(target.name)}/restore`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ confirm: true, passphrase: passphrase || null }),
          credentials: 'include',
        });
      }
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        setErr(typeof body.detail === 'string' ? body.detail : t('Restore failed. Try again.'));
        return;
      }
      onDone(body);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section
      className="surface rounded-lg p-4"
      role="alertdialog"
      aria-labelledby="restore-title"
      style={{ borderLeft: '3px solid var(--color-warn)' }}
    >
      <h2 id="restore-title" className="font-display text-lg">{t('Restore {name}?', { name: label })}</h2>
      <p className="font-mono text-xs mt-1 max-w-2xl" style={{ color: 'var(--color-ink-dim)' }}>
        {t("This replaces everything in Arcadarr (games, history, settings, keys and the sign-in password) with what's in the backup. A fresh backup of the current database is taken first, so you can go back.")}
      </p>
      {askPassphrase && (
        <label className="block mt-3 max-w-sm">
          <span className="font-mono text-[10px] uppercase tracking-wider" style={{ color: 'var(--color-ink-dim)' }}>
            {t('Passphrase')} {target.file ? t('(if the backup is encrypted)') : ''}
          </span>
          <input
            type="password"
            autoComplete="off"
            value={passphrase}
            onChange={(e) => setPassphrase(e.target.value)}
            placeholder={target.file ? '' : t('Leave empty to use the one in Settings')}
            className="mt-1 w-full px-2 py-1.5 rounded-sm text-sm"
            style={{ background: 'var(--color-surface-2)', color: 'var(--color-ink)' }}
          />
        </label>
      )}
      {err && (
        <p className="font-mono text-xs mt-3" role="alert" style={{ color: 'var(--color-bad)' }}>
          {err}
        </p>
      )}
      <div className="flex gap-2 mt-3">
        <button onClick={go} disabled={busy} className={btn} style={buttonStyle}>
          {busy ? t('Restoring…') : t('Restore')}
        </button>
        <button onClick={onCancel} disabled={busy} className={btn} style={quietStyle}>
          {t('Cancel')}
        </button>
      </div>
    </section>
  );
}
