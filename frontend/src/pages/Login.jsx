import { useState } from 'react';
import { useLocation, useNavigate } from 'react-router';
import { LogoMark } from '../components/Logo.jsx';
import { refreshAuth, safeNext, useAuthStatus } from '../useAuth.js';

export default function Login() {
  const status = useAuthStatus();
  const [password, setPassword] = useState('');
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
        body: JSON.stringify({ password }),
        credentials: 'include',
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.detail || 'Login failed.');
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
        throw new Error(body.detail || 'Could not set password.');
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
        <div className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
          Loading…
        </div>
      </div>
    );
  }

  // No password set yet → set-password screen instead of login.
  const firstSet = !status.has_password;

  return (
    <div className="min-h-[70vh] flex items-center justify-center">
      <div className="w-full max-w-sm surface rounded-lg p-6">
        <div className="flex items-center gap-3 mb-6">
          <span style={{ color: 'var(--color-accent)' }}>
            <LogoMark size={36} />
          </span>
          <div>
            <div className="font-logo text-xl tracking-wider">ARCADARR</div>
            <div className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
              {firstSet ? 'Create your admin account' : 'Sign in'}
            </div>
          </div>
        </div>

        {firstSet && (
          <p className="text-xs mb-4" style={{ color: 'var(--color-ink-dim)' }}>
            Welcome. Pick a password for this Arcadarr. You'll use it to sign in;
            nothing else works until it's set.
          </p>
        )}

        <form onSubmit={firstSet ? setFirstPassword : login} className="space-y-3">
          <label className="block">
            <span className="font-mono text-[10px] uppercase tracking-wider"
                  style={{ color: 'var(--color-ink-dim)' }}>
              Password
            </span>
            <input
              type="password"
              autoFocus
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder={firstSet ? 'at least 8 characters' : ''}
              className="block w-full mt-1 px-3 py-2 text-sm rounded-sm surface-2 outline-hidden"
              style={{ color: 'var(--color-ink)' }}
              autoComplete={firstSet ? 'new-password' : 'current-password'}
            />
          </label>

          {error && (
            <div className="font-mono text-[10px]" style={{ color: '#ef4444' }}>
              {String(error.message ?? error)}
            </div>
          )}

          <button
            type="submit"
            disabled={busy || password.length < (firstSet ? 8 : 1)}
            className="w-full px-3 py-2 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
            style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
          >
            {busy ? '…' : firstSet ? 'Create account' : 'Sign in'}
          </button>
        </form>

        {!firstSet && (
          <p className="font-mono text-[10px] mt-4" style={{ color: 'var(--color-ink-dim)' }}>
            Forgot? Run <code>arcadarr reset-auth</code> on the host.
          </p>
        )}
      </div>
    </div>
  );
}
