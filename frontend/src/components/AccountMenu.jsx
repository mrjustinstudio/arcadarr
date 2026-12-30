// The round person icon at top right (DESIGN-RULES B1.4): Theme, Language,
// then Restart and Shut down, then My account and Sign out. Keyboard
// shortcuts come when that page does.
import { Check, CircleUser, KeyRound, LogOut, Power, RotateCcw } from 'lucide-react';
import { useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useNavigate } from 'react-router';

import { postJSON } from '../api.js';
import { LANGUAGES, currentLanguage, t, useLanguage } from '../i18n.js';
import { chooseLanguage } from '../language.js';
import { confirmDialog } from '../confirm.js';
import { THEMES, useTheme } from '../theme.js';
import { toast } from '../toast.js';
import { isAdmin, refreshAuth, useAuthStatus } from '../useAuth.js';
import { useFetch } from '../useFetch.js';
import { waitForRestart } from '../restart.js';

export default function AccountMenu() {
  const [open, setOpen] = useState(false);
  const [phase, setPhase] = useState(null); // null | restarting | slow | stopped
  const [theme, setTheme] = useTheme();
  const status = useAuthStatus();
  const lang = useLanguage();
  const navigate = useNavigate();
  const wrap = useRef(null);
  const button = useRef(null);
  const id = useId();
  const signedIn = !status.auth_required || status.authenticated;
  // Restart and Shut down are an admin's (DESIGN-RULES: roles decide).
  const admin = isAdmin(status);
  const { data: life } = useFetch(open && signedIn && admin ? '/api/system/lifecycle' : null);

  useEffect(() => {
    if (!open) return undefined;
    function outside(e) {
      if (!wrap.current?.contains(e.target)) setOpen(false);
    }
    document.addEventListener('mousedown', outside);
    wrap.current?.querySelector('[role^="menuitem"]')?.focus();
    return () => document.removeEventListener('mousedown', outside);
  }, [open]);

  function close() {
    setOpen(false);
    button.current?.focus();
  }

  function onKeyDown(e) {
    if (e.key === 'Escape' && open) {
      e.stopPropagation();
      close();
      return;
    }
    if (!open || !['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(e.key)) return;
    e.preventDefault();
    const items = [...wrap.current.querySelectorAll('[role^="menuitem"]')];
    const at = items.indexOf(document.activeElement);
    const next = {
      ArrowDown: (at + 1) % items.length,
      ArrowUp: (at - 1 + items.length) % items.length,
      Home: 0,
      End: items.length - 1,
    }[e.key];
    items[next]?.focus();
  }

  async function restart() {
    close();
    const ok = await confirmDialog({
      title: t('Restart Arcadarr?'),
      body: life?.in_container
        ? t('Arcadarr finishes any file moves and database writes first, then stops, and the container starts it again. The page reloads by itself when it’s back.')
        : t('Arcadarr finishes any file moves and database writes first, then starts again. The page reloads by itself when it’s back.'),
      confirmLabel: t('Restart'),
      danger: false,
    });
    if (!ok) return;
    try {
      await postJSON('/api/system/restart');
    } catch (e) {
      toast.error(t('Couldn’t restart: {error}', { error: e.message }));
      return;
    }
    setPhase('restarting');
    waitForRestart({ onSlow: () => setPhase('slow') });
  }

  async function shutDown() {
    close();
    const ok = await confirmDialog({
      title: t('Shut down Arcadarr?'),
      body: t('Arcadarr finishes any file moves and database writes first, then stops. Downloads stop being checked until you start it again where it runs.'),
      confirmLabel: t('Shut down'),
    });
    if (!ok) return;
    try {
      await postJSON('/api/system/shutdown');
    } catch (e) {
      toast.error(t('Couldn’t shut down: {error}', { error: e.message }));
      return;
    }
    setPhase('stopped');
  }

  async function signOut() {
    close();
    try {
      await postJSON('/api/security/logout');
    } catch {
      /* signed out anyway once the cookie is gone */
    }
    await refreshAuth();
    navigate('/login');
  }

  return (
    <div className="relative shrink-0" ref={wrap} onKeyDown={onKeyDown}>
      <button
        ref={button}
        type="button"
        aria-label={t('Account')}
        title={t('Account')}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        onClick={() => setOpen((v) => !v)}
        className="w-11 h-11 rounded-full flex items-center justify-center sidebar-link"
      >
        <CircleUser size={24} aria-hidden="true" />
      </button>
      {open && (
        <div id={id} role="menu" aria-label={t('Account')}
             className="overlay-solid absolute right-0 mt-1 z-50 w-64 rounded-lg py-1 shadow-xl">
          <div className="px-3 pt-2 pb-1 text-xs font-semibold" style={{ color: 'var(--color-ink-dim)' }}>{t('Theme')}</div>
          {THEMES.map((th) => (
            <button key={th.id} type="button" role="menuitemradio" aria-checked={th.id === theme}
                    className="menu-item" onClick={() => { setTheme(th.id); close(); }}>
              <span className="w-4 shrink-0">{th.id === theme && <Check size={14} aria-hidden="true" />}</span>
              {th.label}
            </button>
          ))}
          <div role="separator" className="my-1 border-t divider" />
          <div className="px-3 pt-2 pb-1 text-xs font-semibold" style={{ color: 'var(--color-ink-dim)' }}>{t('Language')}</div>
          {LANGUAGES.map((l) => (
            <button key={l.code} type="button" role="menuitemradio" aria-checked={l.code === lang}
                    lang={l.code} className="menu-item" onClick={() => { chooseLanguage(l.code); close(); }}>
              <span className="w-4 shrink-0">{l.code === lang && <Check size={14} aria-hidden="true" />}</span>
              {l.name}
            </button>
          ))}
          {currentLanguage() !== 'en' && (
            <p className="px-3 pb-2 text-xs" style={{ color: 'var(--color-ink-dim)' }}>
              {t('These words were translated by machine. Help fix them: see TRANSLATING.md.')}
            </p>
          )}
          {signedIn && admin && (
            <>
              <div role="separator" className="my-1 border-t divider" />
              <button type="button" role="menuitem" className="menu-item" onClick={restart}>
                <RotateCcw size={16} aria-hidden="true" className="shrink-0" /> {t('Restart')}
              </button>
              {life?.can_shut_down && (
                <button type="button" role="menuitem" className="menu-item" onClick={shutDown}>
                  <Power size={16} aria-hidden="true" className="shrink-0" /> {t('Shut down')}
                </button>
              )}
            </>
          )}
          {status.auth_required && status.authenticated && (
            <>
              <div role="separator" className="my-1 border-t divider" />
              {status.user && (
                <button type="button" role="menuitem" className="menu-item"
                        onClick={() => { close(); navigate('/account'); }}>
                  <KeyRound size={16} aria-hidden="true" className="shrink-0" /> {t('My account ({name})', { name: status.user.username })}
                </button>
              )}
              <button type="button" role="menuitem" className="menu-item" onClick={signOut}>
                <LogOut size={16} aria-hidden="true" className="shrink-0" /> {t('Sign out')}
              </button>
            </>
          )}
        </div>
      )}
      {phase && <StoppingScreen phase={phase} />}
    </div>
  );
}

// Drawn on <body>: the top bar's blur would otherwise hold it inside the bar.
function StoppingScreen({ phase }) {
  const text = {
    restarting: [t('Restarting…'), t('Arcadarr finishes what it’s doing, then starts again. This page reloads by itself.')],
    slow: [t('Still restarting…'), t('Arcadarr hasn’t answered for 3 minutes. Check that it’s running where you installed it; this page keeps trying.')],
    stopped: [t('Arcadarr is shutting down'), t('Start it again where it runs, then reload this page.')],
  }[phase];
  return createPortal(
    <div className="fixed inset-0 z-[100] flex items-center justify-center p-6"
         style={{ background: 'var(--color-bg)' }} role="alertdialog" aria-modal="true" aria-labelledby="stopping-title">
      <div className="max-w-sm text-center">
        <h2 id="stopping-title" className="font-display text-2xl mb-2">{text[0]}</h2>
        <p role="status" style={{ color: 'var(--color-ink-dim)' }}>{text[1]}</p>
      </div>
    </div>,
    document.body,
  );
}
