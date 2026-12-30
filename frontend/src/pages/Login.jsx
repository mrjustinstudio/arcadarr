import { LoadingShimmer } from '../components/EmptyState.jsx';
import { useState } from 'react';
import { useLocation, useNavigate } from 'react-router';
import { LogoMark } from '../components/Logo.jsx';
import { t } from '../i18n.js';
import { refreshAuth, safeNext, useAuthStatus } from '../useAuth.js';

export default function Login() {
  const status = useAuthStatus();
  const [password, setPassword] = useState('');
  const [username, setUsername] = useState('');
  // After `arcadarr reset-auth`, someone else may still want to sign in.
  const [signInInstead, setSignInInstead] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const navigate = useNavigate();
  const location = useLocation();
  const nextPath = safeNext(new URLSearchParams(location.search).get('next'));

  async function login(e) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await fetch('/api/security/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username: username.trim() || null, password }),
        credentials: 'include',
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.detail || t('Login failed.'));
      }
      // Tell the whole app we're signed in before leaving /login, or the
      // shell still has "signed out" and sends us straight back.
      await refreshAuth();
      navigate(nextPath, { replace: true });
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  async function setFirstPassword(e) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await fetch('/api/security/password', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ new_password: password }),
        credentials: 'include',
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.detail || t('Could not set password.'));
      }
      // The server signs us in with the new account.
      await refreshAuth();
      navigate(nextPath, { replace: true });
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  if (status.loading) {
    return (
      <div className="min-h-[60vh] flex items-center justify-center">
        <div className="w-full max-w-sm">
          <LoadingShimmer variant="block" count={3} />
        </div>
      </div>
    );
  }

  // No account yet → create the first admin. After reset-auth → that admin
  // sets a new password (others can still sign in). Otherwise sign in; the
  // name is asked once more than one person signs in.
  const resetFor = status.reset_for && !signInInstead ? status.reset_for : null;
  const firstSet = (!status.has_password && !status.reset_for) || !!resetFor;
  const askName = !firstSet && status.name_required;

  // Drawn outside the app's layout, so this page has its own main landmark.
  return (
    <main className="min-h-[70vh] flex items-center justify-center">
      <div className="w-full max-w-sm surface rounded-lg p-6">
        <div className="flex items-center gap-3 mb-6">
          <span style={{ color: 'var(--color-accent)' }}>
            <LogoMark size={36} />
          </span>
          <div>
            <div className="font-logo text-xl tracking-wider">ARCADARR</div>
            {/* The page's one heading: what this page is for. */}
            <h1 className="font-mono text-[10px] font-normal" style={{ color: 'var(--color-ink-dim)' }}>
              {resetFor ? t('New password for {name}', { name: resetFor }) : firstSet ? t('Create your admin account') : t('Sign in')}
            </h1>
          </div>
        </div>

        {firstSet && !resetFor && (
          <p className="text-xs mb-4" style={{ color: 'var(--color-ink-dim)' }}>
            {t("Welcome. Pick a password for this Arcadarr. You'll sign in as “admin” with it; nothing else works until it's set.")}
          </p>
        )}
        {resetFor && (
          <p className="text-xs mb-4" style={{ color: 'var(--color-ink-dim)' }}>
            {t('The sign-in for “{name}” was reset from the host. Pick their new password. Everyone else keeps theirs.', { name: resetFor })}{' '}
            <button type="button" className="underline" onClick={() => setSignInInstead(true)}>
              {t('Sign in as someone else')}
            </button>
          </p>
        )}

        <form onSubmit={firstSet ? setFirstPassword : login} className="space-y-3">
          {askName && (
            <label className="block">
              <span className="font-mono text-xs uppercase tracking-wider" style={{ color: 'var(--color-ink-dim)' }}>
                {t('Name')}
              </span>
              <input
                type="text"
                autoFocus
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                className="block w-full mt-1 px-3 py-2 text-sm rounded-sm surface-2 outline-hidden"
                style={{ color: 'var(--color-ink)' }}
                autoComplete="username"
              />
            </label>
          )}
          <label className="block">
            <span className="font-mono text-[10px] uppercase tracking-wider"
                  style={{ color: 'var(--color-ink-dim)' }}>
              {t('Password')}
            </span>
            <input
              type="password"
              autoFocus={!askName}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder={firstSet ? t('at least 8 characters') : ''}
              className="block w-full mt-1 px-3 py-2 text-sm rounded-sm surface-2 outline-hidden"
              style={{ color: 'var(--color-ink)' }}
              autoComplete={firstSet ? 'new-password' : 'current-password'}
            />
          </label>

          {error && (
            <div className="font-mono text-[10px]" style={{ color: 'var(--color-bad)' }}>
              {String(error.message ?? error)}
            </div>
          )}

          <button
            type="submit"
            disabled={busy || password.length < (firstSet ? 8 : 1)}
            className="w-full px-3 py-2 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
            style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
          >
            {busy ? '…' : resetFor ? t('Set password') : firstSet ? t('Create account') : t('Sign in')}
          </button>
        </form>

        {!firstSet && (
          <p className="font-mono text-[10px] mt-4" style={{ color: 'var(--color-ink-dim)' }}>
            {t('Forgot? Run {command} on the host.', { command: <code>arcadarr reset-auth</code> })}
          </p>
        )}
      </div>
    </main>
  );
}
