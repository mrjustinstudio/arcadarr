// My account: who I'm signed in as, and changing my own password. Open to
// everyone who signs in, User or Admin.
import { useState } from 'react';
import { errorText, postJSON } from '../api.js';
import { toast } from '../toast.js';
import { useAuthStatus } from '../useAuth.js';
import { LANGUAGES, currentLanguage, t, useLanguage } from '../i18n.js';
import { chooseLanguage } from '../language.js';

const inputClass = 'block w-full mt-1 px-3 py-2 text-sm rounded-sm surface-2 outline-hidden';

export default function MyAccount() {
  const status = useAuthStatus();
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [again, setAgain] = useState('');
  const [saving, setSaving] = useState(false);
  const user = status.user;

  async function save(e) {
    e.preventDefault();
    setSaving(true);
    try {
      await postJSON('/api/users/me/password', { current_password: current, new_password: next });
      toast.success(t('Password changed. Your other devices are signed out.'));
      setCurrent('');
      setNext('');
      setAgain('');
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-4 max-w-xl">
      <h1 className="font-display text-2xl tracking-wider">{t('My account')}</h1>
      <LanguageRow saved={user?.language ?? ''} />
      {!user ? (
        <p className="text-sm">{t('You aren’t signed in as anyone (sign-in is off, or this is the API key).')}</p>
      ) : (
        <>
          <p className="text-sm">
            {t('Signed in as {name} · {role}', {
              name: <strong>{user.username}</strong>,
              role: user.role === 'admin' ? t('Admin') : t('User'),
            })}
          </p>
          <form onSubmit={save} className="surface rounded-lg p-4 grid gap-3" aria-label={t('Change my password')}>
            <h2 className="font-body font-semibold">{t('Change my password')}</h2>
            {[[t('Current password'), current, setCurrent, 'current-password'],
              [t('New password'), next, setNext, 'new-password'],
              [t('New password again'), again, setAgain, 'new-password']].map(([label, value, set, ac]) => (
              <label key={label} className="block">
                <span className="font-mono text-xs uppercase tracking-wider" style={{ color: 'var(--color-ink-dim)' }}>{label}</span>
                <input type="password" value={value} onChange={(e) => set(e.target.value)} className={inputClass}
                       style={{ color: 'var(--color-ink)' }} autoComplete={ac} />
              </label>
            ))}
            {again && next !== again && (
              <p className="text-xs" style={{ color: 'var(--color-bad)' }}>{t('The new passwords don’t match.')}</p>
            )}
            <button type="submit" className="btn btn--primary w-fit"
                    disabled={saving || !current || next.length < 8 || next !== again}>
              {saving ? t('Saving…') : t('Change password')}
            </button>
          </form>
        </>
      )}
    </div>
  );
}

function LanguageRow({ saved }) {
  useLanguage();
  return (
    <section className="surface rounded-lg p-4 grid gap-2" aria-labelledby="language-heading">
      <h2 id="language-heading" className="font-body font-semibold">{t('Language')}</h2>
      <label className="block">
        <span className="font-mono text-xs uppercase tracking-wider" style={{ color: 'var(--color-ink-dim)' }}>
          {t('Language')}
        </span>
        <select value={saved} onChange={(e) => chooseLanguage(e.target.value)} className={inputClass}
                style={{ color: 'var(--color-ink)' }}>
          <option value="">{t('Follow my browser')}</option>
          {LANGUAGES.map((l) => (
            <option key={l.code} value={l.code} lang={l.code}>{l.name}</option>
          ))}
        </select>
      </label>
      {currentLanguage() !== 'en' && (
        <p className="text-xs" style={{ color: 'var(--color-ink-dim)' }}>
          {t('These words were translated by machine. Help fix them: see TRANSLATING.md.')}
        </p>
      )}
    </section>
  );
}
