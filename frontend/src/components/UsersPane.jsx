// Settings > Users: the people who sign in, and what each may do.
//   Admin - everything.
//   User  - browses the library, Wanted, History and the calendar; changes
//           nothing, and sees no file paths or download links.
// The last admin can't be removed or made a User. Changes are recorded
// with who made them (the list at the bottom).
import { KeyRound, Pencil, Trash2, UserPlus } from 'lucide-react';
import { useState } from 'react';
import { del, errorText, patchJSON, postJSON, putJSON } from '../api.js';
import { confirmDialog } from '../confirm.js';
import { N, t } from '../i18n.js';
import { toast } from '../toast.js';
import { refreshAuth } from '../useAuth.js';
import { useFetch } from '../useFetch.js';
import { ErrorState, LoadingShimmer } from './EmptyState.jsx';

const ROLES = [
  { id: 'admin', label: N('Admin'), help: N('Can do everything.') },
  { id: 'user', label: N('User'), help: N('Browses the library, Wanted, History and the calendar. Changes nothing.') },
];

const inputClass = 'block w-full mt-1 px-3 py-2 text-sm rounded-sm surface outline-hidden';
const labelClass = 'font-mono text-xs uppercase tracking-wider';

function Field({ label, children }) {
  return (
    <label className="block">
      <span className={labelClass} style={{ color: 'var(--color-ink-dim)' }}>{label}</span>
      {children}
    </label>
  );
}

function AddForm({ onDone, onCancel }) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [role, setRole] = useState('user');
  const [saving, setSaving] = useState(false);
  async function save(e) {
    e.preventDefault();
    setSaving(true);
    try {
      await postJSON('/api/users', { username: username.trim(), password, role });
      toast.success(t('Added {name}.', { name: username.trim() }));
      onDone();
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      setSaving(false);
    }
  }
  return (
    <form className="surface-2 rounded-sm p-3 grid gap-3 max-w-xl" onSubmit={save} aria-label={t('Add a person')}>
      <Field label={t('Name')}>
        <input value={username} onChange={(e) => setUsername(e.target.value)} className={inputClass}
               style={{ color: 'var(--color-ink)' }} autoComplete="off" autoFocus />
      </Field>
      <Field label={t('Password')}>
        <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} className={inputClass}
               style={{ color: 'var(--color-ink)' }} placeholder={t('at least 8 characters')} autoComplete="new-password" />
      </Field>
      <fieldset className="min-w-0">
        <legend className={labelClass} style={{ color: 'var(--color-ink-dim)' }}>{t('Role')}</legend>
        {ROLES.map((r) => (
          <label key={r.id} className="flex items-start gap-2 mt-2 text-sm">
            <input type="radio" name="role" value={r.id} checked={role === r.id} onChange={() => setRole(r.id)} className="mt-1" />
            <span><strong>{t(r.label)}</strong> — {t(r.help)}</span>
          </label>
        ))}
      </fieldset>
      <div className="flex gap-2">
        <button type="submit" className="btn btn--primary" disabled={saving || !username.trim() || password.length < 8}>
          {saving ? t('Adding…') : t('Add')}
        </button>
        <button type="button" className="btn" onClick={onCancel}>{t('Cancel')}</button>
      </div>
    </form>
  );
}

export default function UsersPane() {
  const { data, loading, error, refetch } = useFetch('/api/users');
  const { data: log, refetch: refetchLog } = useFetch('/api/users/events');
  const [adding, setAdding] = useState(false);

  function changed() {
    refetch();
    refetchLog();
    refreshAuth();
  }

  async function act(fn, done) {
    try {
      await fn();
      if (done) toast.success(done);
      changed();
    } catch (err) {
      toast.error(errorText(err));
    }
  }

  async function rename(u) {
    const name = window.prompt(t('New name for {name}', { name: u.username }), u.username);
    if (!name || name.trim() === u.username) return;
    act(() => patchJSON(`/api/users/${u.id}`, { username: name.trim() }), t('Name changed.'));
  }

  async function setRole(u, role) {
    const ok = await confirmDialog({
      title: role === 'admin'
        ? t('Make {name} an Admin?', { name: u.username })
        : t('Make {name} a User?', { name: u.username }),
      body: role === 'admin'
        ? t('They’ll be able to change every setting, delete games and add people. They’re signed out and sign in again.')
        : t('They’ll only browse, and see no file paths or download links. They’re signed out and sign in again.'),
      confirmLabel: t('Change role'),
      danger: false,
    });
    if (ok) act(() => patchJSON(`/api/users/${u.id}`, { role }), t('Role changed.'));
  }

  async function resetPassword(u) {
    const password = window.prompt(t('New password for {name} (at least 8 characters). They’re signed out everywhere.', { name: u.username }));
    if (!password) return;
    act(() => postJSON(`/api/users/${u.id}/password`, { password }), t('{name}’s password changed.', { name: u.username }));
  }

  async function remove(u) {
    const ok = await confirmDialog({
      title: t('Remove {name}?', { name: u.username }),
      body: t('They can’t sign in any more. Nothing in the library changes.'),
      confirmLabel: t('Remove'),
    });
    if (ok) act(() => del(`/api/users/${u.id}`), t('Removed {name}.', { name: u.username }));
  }

  async function bypassOff() {
    act(() => putJSON('/api/security/local-bypass', { enabled: false }), t('Everyone signs in at home now.'));
  }

  if (loading) return <LoadingShimmer variant="block" count={3} />;
  if (error) return <ErrorState error={error} onRetry={refetch} />;
  const users = data?.users ?? [];
  const admins = users.filter((u) => u.role === 'admin').length;

  return (
    <section className="surface rounded-lg p-4 space-y-4" aria-labelledby="users-h">
      <div>
        <h2 id="users-h" className="font-body font-semibold text-lg">{t('Users')}</h2>
        <p className="text-sm mt-1" style={{ color: 'var(--color-ink-dim)' }}>
          {t('The people who sign in. An {admin} can do everything; a {user} browses the library, Wanted, History and the calendar, and changes nothing.', {
            admin: <strong>{t('Admin')}</strong>,
            user: <strong>{t('User')}</strong>,
          })}
        </p>
      </div>

      {data?.bypass_warning && (
        <div className="surface-2 rounded-sm p-3 text-sm" role="alert" style={{ borderLeft: '3px solid var(--color-warn)' }}>
          <p>
            {t('“No sign-in on this network” is on, so anyone on your home network is an Admin, whatever their role here.')}
          </p>
          <button type="button" className="btn mt-2" onClick={bypassOff}>{t('Turn it off')}</button>
        </div>
      )}

      {users.length === 1 && data?.my_name && (
        <p className="text-sm">
          {t('You sign in as {me}. Once you add someone, the sign-in page asks for a name, so use “{name}” with your password.', {
            me: <strong>{data.my_name}</strong>,
            name: data.my_name,
          })}
        </p>
      )}

      <ul className="divide-y divider">
        {users.map((u) => (
          <li key={u.id} className="py-3 flex flex-wrap items-center gap-3">
            <div className="flex-1 min-w-[12rem]">
              <div className="font-body font-semibold">
                {u.username}{u.id === data.me && <span className="font-mono text-xs ml-2" style={{ color: 'var(--color-ink-dim)' }}>{t('(you)')}</span>}
              </div>
              <div className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
                {u.role === 'admin' ? t('Admin') : t('User')}
                {u.last_login_at
                  ? ` · ${t('last signed in {when}', { when: new Date(u.last_login_at).toLocaleString() })}`
                  : ` · ${t('hasn’t signed in yet')}`}
                {!u.has_password && ` · ${t('password to be set (reset from the host)')}`}
              </div>
            </div>
            <label className="text-sm">
              <span className="sr-only">{t('Role for {name}', { name: u.username })}</span>
              <select
                value={u.role}
                disabled={u.role === 'admin' && admins === 1}
                title={u.role === 'admin' && admins === 1 ? t('The last admin stays an admin.') : undefined}
                onChange={(e) => setRole(u, e.target.value)}
                className="min-h-[44px] px-2 rounded-sm surface-2"
                style={{ color: 'var(--color-ink)' }}
              >
                {ROLES.map((r) => <option key={r.id} value={r.id}>{t(r.label)}</option>)}
              </select>
            </label>
            <button type="button" className="btn inline-flex items-center gap-1" onClick={() => rename(u)}>
              <Pencil size={14} aria-hidden="true" /> {t('Rename')}
            </button>
            <button type="button" className="btn inline-flex items-center gap-1" onClick={() => resetPassword(u)}>
              <KeyRound size={14} aria-hidden="true" /> {t('Password')}
            </button>
            {u.id !== data.me && !(u.role === 'admin' && admins === 1) && (
              <button type="button" className="btn inline-flex items-center gap-1" onClick={() => remove(u)}>
                <Trash2 size={14} aria-hidden="true" /> {t('Remove')}
              </button>
            )}
          </li>
        ))}
      </ul>

      {adding
        ? <AddForm onDone={() => { setAdding(false); changed(); }} onCancel={() => setAdding(false)} />
        : (
          <button type="button" className="btn btn--primary inline-flex items-center gap-1.5" onClick={() => setAdding(true)}>
            <UserPlus size={16} aria-hidden="true" /> {t('Add a person')}
          </button>
        )}

      {log?.events?.length > 0 && (
        <details>
          <summary className="cursor-pointer text-sm">{t('Recent changes')}</summary>
          <ul className="mt-2 space-y-1 font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
            {log.events.map((e) => (
              <li key={e.id}>
                {new Date(e.at).toLocaleString()} · {e.actor}: {e.action}{e.target ? ` (${e.target})` : ''}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
