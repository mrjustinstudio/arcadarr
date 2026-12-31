import { ArrowDownToLine, CalendarDays, Gamepad2, LayoutDashboard, Server, Settings as SettingsIcon, Target, Tv } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { Link, Route, Routes, useLocation, useNavigate } from 'react-router';
import Logo from './components/Logo.jsx';
import AccountMenu from './components/AccountMenu.jsx';
import NavDrawer, { CloseIcon, FoldIcon, MENU_ID, MenuIcon, useSidebarCollapsed } from './components/NavDrawer.jsx';
import GlobalSearch from './components/GlobalSearch.jsx';
import SystemsMenu from './components/SystemsMenu.jsx';
import { useEvents } from './useEvents.js';
import { useFetch } from './useFetch.js';
import { useAppVersion } from './useAppVersion.js';
import { getJSON } from './api.js';
import { isAdmin, refreshAuth, safeNext, useAuthStatus, useIsAdmin } from './useAuth.js';
import AdminOnly from './components/AdminOnly.jsx';
import MyAccount from './pages/MyAccount.jsx';
import NotFound from './pages/NotFound.jsx';
import { N, currentLanguage, fileFor, setLanguage, t, tp, useLanguage } from './i18n.js';
import Dashboard from './pages/Dashboard.jsx';
import Login from './pages/Login.jsx';
import Games from './pages/Games.jsx';
import Wanted from './pages/Wanted.jsx';
import Calendar from './pages/Calendar.jsx';
import History from './pages/History.jsx';
import Activity from './pages/Activity.jsx';
import Logs from './pages/Logs.jsx';
import System from './pages/System.jsx';
import UpdateBanner from './components/UpdateBanner.jsx';
import ConnectionBanner from './components/ConnectionBanner.jsx';
import { LoadingShimmer } from './components/EmptyState.jsx';
import { ToastHost } from './components/Toasts.jsx';
import { ConfirmHost } from './components/ConfirmDialog.jsx';
import ImportPage from './pages/Import.jsx';
import Platforms from './pages/Platforms.jsx';
import Settings from './pages/Settings.jsx';
import Wizard from './pages/Wizard.jsx';
import Discover from './pages/Discover.jsx';
import Audit from './pages/Audit.jsx';
import Collections from './pages/Collections.jsx';
import Franchises from './pages/Franchises.jsx';
import Couch, { CouchLinkPage } from './pages/Couch.jsx';

// Servarr order (DESIGN-RULES B1.2): the library, then Calendar, Activity
// and Wanted, then Settings, and System last. A group's other pages open
// under it while you're on one of them.
const NAV = [
  { to: '/',           label: N('Dashboard'), Icon: LayoutDashboard },
  { to: '/games',      label: N('Games'),     Icon: Gamepad2, children: [
    { to: '/games',       label: N('Library') },
    { to: '/discover',    label: N('Discover') },
    { to: '/import',      label: N('Import'), adminOnly: true },
    { to: '/collections', label: N('Collections') },
    { to: '/franchises',  label: N('Franchises') },
    { to: '/platforms',   label: N('Platforms') },
  ] },
  { to: '/calendar',   label: N('Calendar'),  Icon: CalendarDays },
  { to: '/activity',   label: N('Activity'),  Icon: ArrowDownToLine, children: [
    { to: '/activity', label: N('Queue'), adminOnly: true },
    { to: '/history',  label: N('History') },
  ] },
  { to: '/wanted',     label: N('Wanted'),    Icon: Target },
  { to: '/couch',      label: 'RetroCouch',       Icon: Tv, adminOnly: true },
  { to: '/settings',   label: N('Settings'),  Icon: SettingsIcon, adminOnly: true },
  { to: '/system',     label: N('System'),        Icon: Server, adminOnly: true, children: [
    { to: '/system',             label: N('Status') },
    { to: '/system?tab=Backups', label: N('Backups') },
    { to: '/system?tab=Updates', label: N('Updates') },
    { to: '/audit',              label: N('Audit') },
    { to: '/logs',               label: N('Logs') },
  ] },
];

function splitTo(to) {
  const [path, query = ''] = to.split('?');
  return [path, new URLSearchParams(query)];
}

// A child link is current when its path matches and, if it names a tab,
// that tab is the one open (no tab named means the first one).
function childIsCurrent(to, location, siblings) {
  const [path, query] = splitTo(to);
  if (path !== location.pathname) return false;
  const tab = new URLSearchParams(location.search).get('tab');
  const want = query.get('tab');
  if (want) return tab === want;
  // The plain link is current unless a sibling claims the open tab.
  return !siblings.some((s) => {
    const [sp, sq] = splitTo(s.to);
    return sp === path && sq.get('tab') && sq.get('tab') === tab;
  });
}

function groupIsOpen(item, location) {
  if (item.to === '/') return location.pathname === '/';
  const paths = [item.to, ...(item.children ?? []).map((c) => splitTo(c.to)[0])];
  return paths.some((p) => location.pathname === p || location.pathname.startsWith(`${p}/`));
}

// The links, shared by the sidebar and the phone menu. Folded, each link
// keeps its name for screen readers and as a tooltip, and groups show only
// their own icon. The phone menu (expanded) lists every group's pages.
// What a User sees: no admin pages, and a group whose own page is admin-only
// opens its first page they may see (Activity → History).
function navFor(admin) {
  if (admin) return NAV;
  return NAV.filter((item) => !item.adminOnly).map((item) => {
    if (!item.children) return item;
    const children = item.children.filter((c) => !c.adminOnly);
    return { ...item, to: children[0]?.to ?? item.to, children };
  });
}

function NavItems({ activityCount, systemCount = 0, folded = false, expanded = false }) {
  const location = useLocation();
  const admin = useIsAdmin();
  return navFor(admin).map((item) => {
    const open = groupIsOpen(item, location);
    return (
      <div key={item.to}>
        <Link
          to={item.to}
          title={folded ? t(item.label) : undefined}
          // A group's own page is marked on its child link instead; folded,
          // the children are hidden, so the group carries it.
          aria-current={open && (!item.children || folded) ? 'page' : undefined}
          className={[
            'relative flex items-center gap-3 min-h-[44px] text-sm font-body font-medium transition-colors',
            folded ? 'justify-center' : 'px-4',
            open ? 'sidebar-active' : 'sidebar-link',
          ].join(' ')}
        >
          <span className="w-4 flex justify-center opacity-80" aria-hidden="true"><item.Icon size={16} /></span>
          <span className={folded ? 'sr-only' : 'flex-1'}>{t(item.label)}</span>
          {[['/activity', activityCount], ['/system', systemCount]].map(([to, count]) => item.to === to && count > 0 && (
            <span
              key={to}
              aria-label={to === '/system' ? tp(count, '{n} to look at', '{n} to look at') : tp(count, '{n} active', '{n} active')}
              className={folded
                ? 'absolute top-1 right-1.5 font-mono text-[9px] leading-none px-1 py-0.5 rounded-sm'
                : 'font-mono text-[10px] px-1.5 rounded-sm'}
              style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
            >
              {count}
            </span>
          ))}
        </Link>
        {(open || expanded) && !folded && item.children && (
          <ul className="pb-1">
            {item.children.map((c) => {
              const current = childIsCurrent(c.to, location, item.children);
              return (
                <li key={c.to}>
                  <Link
                    to={c.to}
                    aria-current={current ? 'page' : undefined}
                    className={`flex items-center min-h-[44px] md:min-h-[36px] pl-11 pr-4 text-sm transition-colors ${current ? 'sidebar-child-active' : 'sidebar-link'}`}
                  >
                    {t(c.label)}
                  </Link>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    );
  });
}

// From 768 px wide. The button at the bottom folds it to an icon rail.
function Sidebar({ activityCount, systemCount, folded, onFold }) {
  const foldLabel = folded ? t('Expand sidebar') : t('Collapse sidebar');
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
      <nav className="flex-1 overflow-y-auto py-2" aria-label={t('Main')}>
        <NavItems activityCount={activityCount} systemCount={systemCount} folded={folded} />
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
function MobileMenu({ open, onClose, activityCount, systemCount }) {
  const version = useAppVersion();
  return (
    <NavDrawer
      open={open}
      onClose={onClose}
      label={t('Menu')}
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
          aria-label={t('Close menu')}
          className="w-11 h-11 flex items-center justify-center rounded-sm sidebar-link"
        >
          <CloseIcon />
        </button>
      </div>
      <nav className="flex-1 py-2" aria-label={t('Main')}>
        <NavItems activityCount={activityCount} systemCount={systemCount} expanded />
      </nav>
      <div
        className="flex items-center justify-between gap-2 px-4 py-2 border-t divider font-mono text-[10px] shrink-0"
        style={{ color: 'var(--color-ink-dim)' }}
      >
        <span className="min-h-[44px] flex items-center">{version ? `v${version}` : ''}</span>
      </div>
    </NavDrawer>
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
          aria-label={t('Open menu')}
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
        <AccountMenu />
      </div>
    </header>
  );
}

function WizardBanner({ state }) {
  // Setup is an admin's: a User can't open /setup, so their pages don't ask.
  // App asks, and draws an admin's page once the answer is in, so the page
  // doesn't jump down when the banner comes (Lighthouse's layout shift).
  const { data, refetch } = state;
  const navigate = useNavigate();
  const { pathname } = useLocation();
  // The banner stays mounted while the wizard runs, so look again when the
  // page changes (Finish on /setup goes to /); otherwise it shows until reload.
  useEffect(() => {
    if (data && !data.completed) refetch();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pathname]);
  if (!data || data.completed) return null;
  // A named section is a landmark, so screen readers can find it and nothing
  // on the page sits outside one.
  return (
    <section
      aria-label={t('Setup not complete')}
      className="px-4 py-2 flex items-center justify-between text-sm border-b divider"
      style={{ background: 'var(--color-surface-2)' }}
    >
      <span>
        <span className="font-display tracking-wider mr-2"
              style={{ color: 'var(--color-accent)' }}>
          {t('Setup not complete')}
        </span>
        <span style={{ color: 'var(--color-ink-dim)' }}>
          {t('Run the wizard to pick a device profile and library layout.')}
        </span>
      </span>
      <div className="flex items-center gap-2">
        <button
          onClick={() => navigate('/setup')}
          className="px-3 py-1 rounded-sm text-xs font-mono uppercase tracking-wider"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {t('Run wizard')}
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
          {t('Dismiss')}
        </button>
      </div>
    </section>
  );
}

const BANNER_WAIT_MS = 1500;

export default function App() {
  const [activityCount, setActivityCount] = useState(0);
  const [systemCount, setSystemCount] = useState(0);
  const [menuOpen, setMenuOpen] = useState(false);
  const [folded, setFolded] = useSidebarCollapsed('arcadarr-sidebar-collapsed');
  const closeMenu = useCallback(() => setMenuOpen(false), []);
  const navigate = useNavigate();
  const location = useLocation();
  const auth = useAuthStatus();
  const admin = isAdmin(auth);
  // The pages draw again in a newly picked language; a language kept on
  // the account wins over this device's.
  useLanguage();
  const wanted = auth.user?.language;
  useEffect(() => {
    const target = wanted ? fileFor(wanted) || 'en' : null;
    if (target && target !== currentLanguage()) setLanguage(wanted);
  }, [wanted]);
  // Change buttons are marked .admin-only; a User doesn't see them (the
  // server refuses those requests anyway).
  useEffect(() => {
    document.documentElement.dataset.role = admin ? 'admin' : 'user';
  }, [admin]);
  // The admin's two banners above every page (setup not done, a new
  // version). Asked here, and an admin's page waits for both answers (at
  // most BANNER_WAIT_MS): a banner arriving after the page would push all of
  // it down, which on a phone was most of Lighthouse's layout-shift score.
  const signedIn = !auth.loading && (!auth.auth_required || auth.authenticated);
  const asksBanners = signedIn && admin;
  const wizardState = useFetch(asksBanners ? '/api/system/wizard/state' : null);
  const updateState = useFetch(asksBanners ? '/api/system/update' : null);
  const [bannerWaitOver, setBannerWaitOver] = useState(false);
  useEffect(() => {
    if (!asksBanners) return undefined;
    const timer = setTimeout(() => setBannerWaitOver(true), BANNER_WAIT_MS);
    return () => clearTimeout(timer);
  }, [asksBanners]);
  const answered = (s) => s.data != null || s.error != null;
  const bannersKnown = !asksBanners || bannerWaitOver || (answered(wizardState) && answered(updateState));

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
    if (!admin) return; // the wizard is an admin's
    if (sessionStorage.getItem('arcadarr.wizard_redirect_done')) return;
    let cancelled = false;
    getJSON('/api/system/wizard/state').then((data) => {
      if (cancelled) return;
      sessionStorage.setItem('arcadarr.wizard_redirect_done', '1');
      if (data && data.completed === false) navigate('/setup');
    }).catch(() => {});
    return () => { cancelled = true; };
  }, [auth.loading, auth.auth_required, auth.authenticated, admin, location.pathname, navigate]);

  // The System badge (DESIGN-RULES A7.2): failing health checks plus a new
  // version. Checked on load and every 10 minutes.
  useEffect(() => {
    if (auth.loading || (auth.auth_required && !auth.authenticated) || !admin) return;
    let cancelled = false;
    async function poll() {
      try {
        const data = await getJSON('/api/system/status');
        if (cancelled) return;
        const failing = (data?.checks ?? []).filter((c) => c.status === 'fail').length;
        setSystemCount(failing + (data?.update?.update_available ? 1 : 0));
      } catch {
        /* keep the last count */
      }
    }
    poll();
    const t = setInterval(poll, 10 * 60 * 1000);
    return () => {
      cancelled = true;
      clearInterval(t);
    };
  }, [auth.loading, auth.auth_required, auth.authenticated, admin]);

  // Periodic + event-driven refresh of the activity badge (admins: the
  // queue and live events are theirs).
  useEffect(() => {
    if (auth.loading || (auth.auth_required && !auth.authenticated) || !admin) return;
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
  }, [auth.loading, auth.auth_required, auth.authenticated, admin]);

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
    { enabled: !auth.loading && (!auth.auth_required || auth.authenticated) && admin },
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
  if (auth.loading || (auth.auth_required && !auth.authenticated) || !bannersKnown) {
    return (
      <div className="min-h-screen flex items-center justify-center p-6">
        <div className="w-full max-w-md">
          <LoadingShimmer variant="block" count={3} />
        </div>
      </div>
    );
  }

  return (
    <div className="flex relative" style={{ minHeight: '100vh' }}>
      <a href="#main-content" className="skip-link">{t('Skip to main content')}</a>
      <Sidebar activityCount={activityCount} systemCount={systemCount} folded={folded} onFold={() => setFolded((f) => !f)} />
      <MobileMenu open={menuOpen} onClose={closeMenu} activityCount={activityCount} systemCount={systemCount} />
      <div className="flex-1 flex flex-col min-w-0 relative" style={{ zIndex: 1 }}>
        <Topbar menuOpen={menuOpen} onMenu={() => setMenuOpen(true)} />
        <ConnectionBanner />
        <WizardBanner state={wizardState} />
        <UpdateBanner data={updateState.data} />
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
            <Route path="/activity" element={<AdminOnly what={t('the queue')}><Activity /></AdminOnly>} />
            <Route path="/import" element={<AdminOnly what={t('Import')}><ImportPage /></AdminOnly>} />
            <Route path="/platforms" element={<Platforms />} />
            <Route path="/couch" element={<AdminOnly what="RetroCouch"><Couch /></AdminOnly>} />
            <Route path="/couch/link" element={<AdminOnly what="RetroCouch"><CouchLinkPage /></AdminOnly>} />
            <Route path="/audit" element={<AdminOnly what={t('the audit')}><Audit /></AdminOnly>} />
            <Route path="/system" element={<AdminOnly what={t('System')}><System /></AdminOnly>} />
            <Route path="/logs" element={<AdminOnly what={t('the logs')}><Logs /></AdminOnly>} />
            <Route path="/account" element={<MyAccount />} />
            <Route path="/settings" element={<AdminOnly what={t('Settings')}><Settings /></AdminOnly>} />
            <Route path="/setup" element={<AdminOnly what={t('the setup wizard')}><Wizard /></AdminOnly>} />
            <Route path="*" element={<NotFound />} />
          </Routes>
        </main>
      </div>
      <ToastHost />
      <ConfirmHost />
    </div>
  );
}
