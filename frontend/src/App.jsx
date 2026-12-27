import { useCallback, useEffect, useState } from 'react';
import { NavLink, Route, Routes, useLocation, useNavigate } from 'react-router';
import { THEMES, useTheme } from './theme.js';
import Logo from './components/Logo.jsx';
import NavDrawer, { CloseIcon, FoldIcon, MENU_ID, MenuIcon, useSidebarCollapsed } from './components/NavDrawer.jsx';
import GlobalSearch from './components/GlobalSearch.jsx';
import SystemsMenu from './components/SystemsMenu.jsx';
import { useEvents } from './useEvents.js';
import { useFetch } from './useFetch.js';
import { useAppVersion } from './useAppVersion.js';
import { getJSON, postJSON } from './api.js';
import { refreshAuth, safeNext, useAuthStatus } from './useAuth.js';
import { t } from './i18n.js';
import Dashboard from './pages/Dashboard.jsx';
import Login from './pages/Login.jsx';
import Games from './pages/Games.jsx';
import Wanted from './pages/Wanted.jsx';
import Calendar from './pages/Calendar.jsx';
import History from './pages/History.jsx';
import Activity from './pages/Activity.jsx';
import Logs from './pages/Logs.jsx';
import ImportPage from './pages/Import.jsx';
import Platforms from './pages/Platforms.jsx';
import Settings from './pages/Settings.jsx';
import Wizard from './pages/Wizard.jsx';
import Discover from './pages/Discover.jsx';
import Audit from './pages/Audit.jsx';
import Collections from './pages/Collections.jsx';
import Franchises from './pages/Franchises.jsx';
import Couch, { CouchLinkPage } from './pages/Couch.jsx';

const NAV = [
  { to: '/',           label: t('nav.dashboard'), glyph: '◈' },
  { to: '/games',      label: t('nav.games'),     glyph: '✕' },
  { to: '/wanted',     label: t('nav.wanted'),    glyph: '○' },
  { to: '/discover',   label: t('nav.discover'),  glyph: '✦' },
  { to: '/collections',label: 'Collections',      glyph: '⊞' },
  { to: '/franchises', label: 'Franchises',       glyph: '∞' },
  { to: '/calendar',   label: t('nav.calendar'),  glyph: '△' },
  { to: '/history',    label: t('nav.history'),   glyph: '□' },
  { to: '/activity',   label: t('nav.activity'),  glyph: '⤓' },
  { to: '/import',     label: t('nav.import'),    glyph: '⇪' },
  { to: '/platforms',  label: t('nav.platforms'), glyph: '⌘' },
  { to: '/couch',      label: 'RetroCouch',       glyph: '▶' },
  { to: '/audit',      label: 'Audit',            glyph: '⚖' },
  { to: '/logs',       label: 'Logs',             glyph: '≡' },
  { to: '/settings',   label: t('nav.settings'),  glyph: '⚙' },
];


// The links, shared by the sidebar and the phone menu. Folded, each link
// keeps its name for screen readers and as a tooltip.
function NavItems({ activityCount, folded = false }) {
  return NAV.map((item) => (
    <NavLink
      key={item.to}
      to={item.to}
      end={item.to === '/'}
      title={folded ? item.label : undefined}
      className={({ isActive }) =>
        [
          'relative flex items-center gap-3 min-h-[44px] text-sm font-body font-medium transition-colors',
          folded ? 'justify-center' : 'px-4',
          isActive ? 'sidebar-active' : 'sidebar-link',
        ].join(' ')
      }
    >
      <span className="font-mono text-xs w-4 text-center opacity-80" aria-hidden="true">{item.glyph}</span>
      <span className={folded ? 'sr-only' : 'flex-1'}>{item.label}</span>
      {item.to === '/activity' && activityCount > 0 && (
        <span
          className={folded
            ? 'absolute top-1 right-1.5 font-mono text-[9px] leading-none px-1 py-0.5 rounded-sm'
            : 'font-mono text-[10px] px-1.5 rounded-sm'}
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {activityCount}
        </span>
      )}
    </NavLink>
  ));
}

// From 768 px wide. The button at the bottom folds it to an icon rail.
function Sidebar({ activityCount, folded, onFold }) {
  const foldLabel = folded ? 'Expand sidebar' : 'Collapse sidebar';
  const version = useAppVersion();
  const port = typeof window !== 'undefined' ? window.location.port : '';
  return (
    <aside
      className={`hidden md:flex flex-col ${folded ? 'w-14' : 'w-[160px]'} shrink-0 h-screen sticky top-0 z-10 border-r divider`}
      style={{ background: 'var(--color-surface)' }}
    >
      <div className={`py-4 border-b divider ${folded ? 'flex justify-center' : 'px-3'}`}>
        <Logo compact={folded} />
        {!folded && version && (
          <div className="font-mono text-[10px] mt-1.5 pl-9" style={{ color: 'var(--color-ink-dim)' }}>
            v{version}
          </div>
        )}
      </div>
      <nav className="flex-1 overflow-y-auto py-2" aria-label="Main">
        <NavItems activityCount={activityCount} folded={folded} />
      </nav>
      <div
        className={`flex items-center border-t divider font-mono text-[10px] ${folded ? 'justify-center' : 'pl-4'}`}
        style={{ color: 'var(--color-ink-dim)' }}
      >
        {!folded && <span className="flex-1">{port ? `:${port}` : ''}</span>}
        <button
          type="button"
          onClick={onFold}
          aria-label={foldLabel}
          aria-expanded={!folded}
          title={foldLabel}
          className="w-11 h-11 flex items-center justify-center sidebar-link"
        >
          <FoldIcon folded={folded} />
        </button>
      </div>
    </aside>
  );
}

// Under 768 px: the same links slide in from the left.
function MobileMenu({ open, onClose, activityCount }) {
  const version = useAppVersion();
  return (
    <NavDrawer
      open={open}
      onClose={onClose}
      label="Menu"
      className="border-r divider"
      style={{
        background: 'linear-gradient(var(--color-surface), var(--color-surface)), var(--color-bg)',
        color: 'var(--color-ink)',
      }}
    >
      <div className="flex items-center justify-between gap-2 pl-3 pr-1 h-14 border-b divider shrink-0">
        <Logo />
        <button
          type="button"
          onClick={onClose}
          aria-label="Close menu"
          className="w-11 h-11 flex items-center justify-center rounded-sm sidebar-link"
        >
          <CloseIcon />
        </button>
      </div>
      <nav className="flex-1 py-2" aria-label="Main">
        <NavItems activityCount={activityCount} />
      </nav>
      <div
        className="flex items-center justify-between gap-2 px-4 py-2 border-t divider font-mono text-[10px] shrink-0"
        style={{ color: 'var(--color-ink-dim)' }}
      >
        <span>{version ? `v${version}` : ''}</span>
        <LogoutButton className="min-h-[44px]" />
      </div>
    </NavDrawer>
  );
}

function ThemeSwitcher() {
  const [theme, setTheme] = useTheme();
  const [open, setOpen] = useState(false);
  const current = THEMES.find((t) => t.id === theme) ?? THEMES[0];
  return (
    <div className="relative">
      <button
        onClick={() => setOpen((v) => !v)}
        className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2 hover:opacity-90"
        title="Switch theme"
      >
        <span style={{ color: 'var(--color-accent)' }}>◈</span>
        <span className="ml-2">{current.label}</span>
      </button>
      {open && (
        <div
          className="absolute right-0 mt-2 w-64 rounded-md surface-2 shadow-xl z-50 overflow-hidden"
          style={{ borderColor: 'var(--color-line)' }}
        >
          {THEMES.map((t) => (
            <button
              key={t.id}
              onClick={() => {
                setTheme(t.id);
                setOpen(false);
              }}
              className="w-full text-left px-3 py-2 hover:opacity-90 flex items-center justify-between"
              style={{
                background: t.id === theme ? 'var(--color-surface)' : 'transparent',
                borderBottom: '1px solid var(--color-line)',
              }}
            >
              <div>
                <div className="font-display text-sm">{t.label}</div>
                <div className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
                  {t.blurb}
                </div>
              </div>
              <ThemeSwatch id={t.id} />
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function ThemeSwatch({ id }) {
  const swatches = {
    arcade:      ['#ff00aa', '#00ffcc', '#0c0c1a'],
    cartridge:   ['#cba6f7', '#89b4fa', '#1a1a2e'],
    ghost:       ['#d4a8ff', '#9d6bff', '#100820'],
    playstation: ['#4169e1', '#dc143c', '#228b22'],
    atari:       ['#e06820', '#8b5a2a', '#1a1208'],
    vapor:       ['#ff6ec7', '#00e5ff', '#080016'],
  };
  return (
    <div className="flex gap-1 ml-2">
      {(swatches[id] ?? []).map((c, i) => (
        <span
          key={i}
          className="inline-block w-3 h-3 rounded-xs"
          style={{ background: c, boxShadow: '0 0 0 1px rgba(255,255,255,0.15) inset' }}
        />
      ))}
    </div>
  );
}

function Topbar({ menuOpen, onMenu }) {
  return (
    <header
      className="sticky top-0 z-20 border-b divider"
      style={{ background: 'var(--color-surface)', backdropFilter: 'blur(8px)' }}
    >
      <div className="topbar-strip" />
      <div className="flex items-center gap-2 md:gap-3 pl-1 pr-3 md:px-4 h-14">
        <button
          type="button"
          onClick={onMenu}
          aria-label="Open menu"
          data-menu-opener
          aria-expanded={menuOpen}
          aria-controls={menuOpen ? MENU_ID : undefined}
          className="md:hidden w-11 h-11 shrink-0 flex items-center justify-center rounded-sm sidebar-link"
        >
          <MenuIcon />
        </button>
        <div className="md:hidden shrink-0">
          <Logo compact />
        </div>
        <SystemsMenu />
        <div className="hidden flex-1 md:block" />
        <GlobalSearch />
        <div className="hidden md:flex items-center gap-3">
          <ThemeSwitcher />
          <LogoutButton />
        </div>
      </div>
    </header>
  );
}

function LogoutButton({ className = '' }) {
  const status = useAuthStatus();
  const navigate = useNavigate();
  if (!status.auth_required || !status.authenticated) return null;
  async function logout() {
    try { await postJSON('/api/security/logout'); } catch {}
    await refreshAuth();
    navigate('/login');
  }
  return (
    <button
      onClick={logout}
      className={`px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2 ${className}`}
      title="Sign out"
    >
      Sign out
    </button>
  );
}

function WizardBanner() {
  const { data, refetch } = useFetch('/api/system/wizard/state');
  const navigate = useNavigate();
  const { pathname } = useLocation();
  // The banner stays mounted while the wizard runs, so look again when the
  // page changes (Finish on /setup goes to /); otherwise it shows until reload.
  useEffect(() => {
    if (data && !data.completed) refetch();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pathname]);
  if (!data || data.completed) return null;
  return (
    <div
      className="px-4 py-2 flex items-center justify-between text-sm border-b divider"
      style={{ background: 'var(--color-surface-2)' }}
    >
      <span>
        <span className="font-display tracking-wider mr-2"
              style={{ color: 'var(--color-accent)' }}>
          Setup not complete
        </span>
        <span style={{ color: 'var(--color-ink-dim)' }}>
          Run the wizard to pick a device profile and library layout.
        </span>
      </span>
      <div className="flex items-center gap-2">
        <button
          onClick={() => navigate('/setup')}
          className="px-3 py-1 rounded-sm text-xs font-mono uppercase tracking-wider"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          Run wizard
        </button>
        <button
          onClick={async () => {
            await fetch('/api/system/wizard/complete', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ profile_id: 'custom' }),
              credentials: 'include',
            });
            refetch();
          }}
          className="px-3 py-1 rounded-sm text-xs font-mono uppercase tracking-wider surface"
        >
          Dismiss
        </button>
      </div>
    </div>
  );
}

export default function App() {
  const [activityCount, setActivityCount] = useState(0);
  const [menuOpen, setMenuOpen] = useState(false);
  const [folded, setFolded] = useSidebarCollapsed('arcadarr-sidebar-collapsed');
  const closeMenu = useCallback(() => setMenuOpen(false), []);
  const navigate = useNavigate();
  const location = useLocation();
  const auth = useAuthStatus();

  // Back/forward or a redirect also closes the phone menu.
  useEffect(() => {
    setMenuOpen(false);
  }, [location.pathname]);

  // Redirect to /login on any 401 from a protected request, and on
  // initial load when auth is required but the operator isn't logged in.
  // A 401 means the sign-in ended: ask again, and the effect below sends
  // us to /login (with the way back) once the answer says signed out.
  useEffect(() => {
    function on401() {
      if (location.pathname !== '/login') refreshAuth();
    }
    window.addEventListener('arcadarr:unauthorized', on401);
    return () => window.removeEventListener('arcadarr:unauthorized', on401);
  }, [location.pathname]);

  useEffect(() => {
    if (auth.loading) return;
    if (auth.auth_required && !auth.authenticated && location.pathname !== '/login') {
      // Stash the path we're trying to reach so /login can hand us back.
      const target = encodeURIComponent(location.pathname + location.search);
      navigate(`/login?next=${target}`);
    }
    if (location.pathname === '/login' && auth.authenticated && auth.has_password) {
      navigate(safeNext(new URLSearchParams(location.search).get('next')), { replace: true });
    }
  }, [auth, location.pathname, location.search, navigate]);

  // First-run: if the wizard hasn't been completed and the operator is
  // currently on the dashboard, redirect them to /setup once per session.
  // We deliberately don't force a redirect on every page load — once the
  // operator has navigated elsewhere (or dismissed the banner), they
  // shouldn't keep getting bounced.
  useEffect(() => {
    if (auth.loading) return;
    if (auth.auth_required && !auth.authenticated) return;
    if (location.pathname !== '/') return;
    if (sessionStorage.getItem('arcadarr.wizard_redirect_done')) return;
    let cancelled = false;
    getJSON('/api/system/wizard/state').then((data) => {
      if (cancelled) return;
      sessionStorage.setItem('arcadarr.wizard_redirect_done', '1');
      if (data && data.completed === false) navigate('/setup');
    }).catch(() => {});
    return () => { cancelled = true; };
  }, [auth.loading, auth.auth_required, auth.authenticated, location.pathname, navigate]);

  // Periodic + event-driven refresh of the activity badge.
  useEffect(() => {
    if (auth.loading || (auth.auth_required && !auth.authenticated)) return;
    let cancelled = false;
    async function poll() {
      try {
        const data = await getJSON('/api/queue');
        if (!cancelled) {
          const count = (data?.items ?? []).filter(
            (i) => (i.progress ?? 1) < 0.999,
          ).length;
          setActivityCount(count);
        }
      } catch {
        if (!cancelled) setActivityCount(0);
      }
    }
    poll();
    const interval = setInterval(poll, 30_000);
    return () => { cancelled = true; clearInterval(interval); };
  }, [auth.loading, auth.auth_required, auth.authenticated]);

  useEvents(
    (frame) => {
      // Any of these events is a hint to refresh the queue / library.
      if (['queue_tick', 'grab_recorded', 'imported', 'library_changed'].includes(frame.event)) {
        getJSON('/api/queue').then((data) => {
          const count = (data?.items ?? []).filter(
            (i) => (i.progress ?? 1) < 0.999,
          ).length;
          setActivityCount(count);
        }).catch(() => {});
      }
    },
    { enabled: !auth.loading && (!auth.auth_required || auth.authenticated) },
  );

  // The login page renders without the app shell.
  if (location.pathname === '/login') {
    return (
      <Routes>
        <Route path="/login" element={<Login />} />
      </Routes>
    );
  }

  // None of the app until we know you're signed in: its pages would ask for
  // their data first and get 401s. (Signed out, the effect above is already
  // on its way to /login.)
  if (auth.loading || (auth.auth_required && !auth.authenticated)) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <div className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>Loading…</div>
      </div>
    );
  }

  return (
    <div className="flex relative" style={{ minHeight: '100vh' }}>
      <a href="#main-content" className="skip-link">Skip to main content</a>
      <Sidebar activityCount={activityCount} folded={folded} onFold={() => setFolded((f) => !f)} />
      <MobileMenu open={menuOpen} onClose={closeMenu} activityCount={activityCount} />
      <div className="flex-1 flex flex-col min-w-0 relative" style={{ zIndex: 1 }}>
        <Topbar menuOpen={menuOpen} onMenu={() => setMenuOpen(true)} />
        <WizardBanner />
        <main id="main-content" className="flex-1 min-w-0 p-4 md:p-6" tabIndex={-1}>
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/games" element={<Games />} />
            <Route path="/wanted" element={<Wanted />} />
            <Route path="/discover" element={<Discover />} />
            <Route path="/collections" element={<Collections />} />
            <Route path="/franchises" element={<Franchises />} />
            <Route path="/calendar" element={<Calendar />} />
            <Route path="/history" element={<History />} />
            <Route path="/activity" element={<Activity />} />
            <Route path="/import" element={<ImportPage />} />
            <Route path="/platforms" element={<Platforms />} />
            <Route path="/couch" element={<Couch />} />
            <Route path="/couch/link" element={<CouchLinkPage />} />
            <Route path="/audit" element={<Audit />} />
            <Route path="/logs" element={<Logs />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="/setup" element={<Wizard />} />
          </Routes>
        </main>
      </div>
    </div>
  );
}
