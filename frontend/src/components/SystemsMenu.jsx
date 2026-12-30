import { CornerDownLeft } from 'lucide-react';
import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Link, useLocation, useNavigate } from 'react-router';
import { useFetch } from '../useFetch.js';
import { best, byMaker, finds, listed, step } from '../systems.js';
import { CloseIcon } from './NavDrawer.jsx';
import { t, tp } from '../i18n.js';

// The Systems button at the top of every page. It shows the system the Games
// page is filtered to, and opens a wide panel with every system that has
// games, in columns by maker. The choice stays in the address
// (/games?platform=snes), so links and the Back button work.
//
// The systems are ordinary links: Tab, middle-click and screen readers work
// as everywhere else. On top of that the arrow keys move between them,
// Enter in the box opens the best match and typing goes back to the box.

const PANEL_ID = 'systems-panel';
const PHONE = '(max-width: 767px)';
const href = (slug) => (slug ? `/games?platform=${encodeURIComponent(slug)}` : '/games');
const number = (n) => n.toLocaleString('en-US');
const ARROWS = ['ArrowDown', 'ArrowUp', 'ArrowLeft', 'ArrowRight', 'Home', 'End'];

export default function SystemsMenu() {
  const { data, refetch } = useFetch('/api/platforms');
  const opener = useRef(null);
  const { pathname, search } = useLocation();
  const navigate = useNavigate();
  // Open at one address only: choosing a system, Back and Forward all change
  // it, and that closes the panel.
  const [openAt, setOpenAt] = useState(null);
  const open = openAt === pathname + search;

  const systems = listed(data);
  if (systems.length === 0) return null;

  const onGames = pathname === '/games';
  const slug = onGames ? new URLSearchParams(search).get('platform') || '' : null;
  const system = slug ? data.find((p) => p.slug === slug) : null;
  const chosen = slug ? (system?.name ?? slug) : null;
  const says = chosen ?? (onGames ? t('All systems') : t('Choose a system'));
  // "Super Nintendo Entertainment System" doesn't fit on a phone or small
  // tablet; "SNES" does.
  const short = chosen && chosen.length > 20 ? system?.short_name : null;

  return (
    <nav aria-label={t('Systems')} className="flex min-w-0 flex-1 items-stretch md:flex-none md:shrink">
      <button
        ref={opener}
        type="button"
        onClick={() => {
          if (!open) refetch(); // a scan may have changed the counts
          setOpenAt(open ? null : pathname + search);
        }}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={open ? PANEL_ID : undefined}
        title={chosen ?? undefined}
        className={`flex min-h-[46px] min-w-0 items-center gap-2.5 px-3 flex-1 text-left surface-2 hover:opacity-90 md:max-w-96 md:flex-initial lg:min-w-60 ${chosen ? 'rounded-l-md' : 'rounded-md'}`}
        style={chosen ? { borderColor: 'var(--color-accent)' } : undefined}
      >
        <GridIcon />
        <span className="flex min-w-0 flex-1 flex-col">
          <span className="font-mono text-[10px] uppercase leading-tight tracking-wider" style={{ color: 'var(--color-ink-dim)' }}>
            {t('Systems')}
          </span>
          {short && <span className="truncate text-sm font-semibold leading-tight lg:hidden">{short}</span>}
          <span className={`truncate text-sm font-semibold leading-tight ${short ? 'max-lg:hidden' : ''}`}>{says}</span>
        </span>
        <Chevron up={open} />
      </button>
      {chosen && (
        <button
          type="button"
          onClick={() => navigate('/games')}
          aria-label={t('Clear {name}, show all systems', { name: chosen })}
          title={t('Show all systems')}
          className="flex w-11 shrink-0 items-center justify-center rounded-r-md border-l-0! surface-2 hover:opacity-90"
          style={{ borderColor: 'var(--color-accent)' }}
        >
          <CloseIcon />
        </button>
      )}
      {open && createPortal(
        <Panel systems={systems} slug={slug} opener={opener} onClose={() => setOpenAt(null)} />,
        document.body,
      )}
    </nav>
  );
}

function Panel({ systems, slug, opener, onClose }) {
  const [text, setText] = useState('');
  const [place, setPlace] = useState(null);
  const panel = useRef(null);
  const box = useRef(null);
  const navigate = useNavigate();
  const close = useRef(onClose);
  useEffect(() => {
    close.current = onClose;
  });

  const groups = byMaker(systems)
    .map((g) => ({ ...g, items: g.items.filter((p) => finds(p, text)) }))
    .filter((g) => g.items.length > 0);
  const shown = groups.flatMap((g) => g.items);
  const typed = text.trim() !== '';
  const enter = best(shown, text);
  const total = systems.reduce((sum, p) => sum + p.game_count, 0);

  // Under the button; on phones the stylesheet makes it fill the screen.
  useLayoutEffect(() => {
    const measure = () => {
      const r = opener.current?.getBoundingClientRect();
      if (r) setPlace({ '--at-top': `${Math.round(r.bottom + 8)}px`, '--at-left': `${Math.round(r.left)}px` });
    };
    measure();
    window.addEventListener('resize', measure);
    return () => window.removeEventListener('resize', measure);
  }, [opener]);

  useEffect(() => {
    const button = opener.current;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    // Ready to type; on a phone that would cover the list with the keyboard.
    if (window.matchMedia?.(PHONE)?.matches) panel.current?.focus();
    else box.current?.focus();
    panel.current?.querySelector('[aria-current]')?.scrollIntoView?.({ block: 'center' });
    return () => {
      document.body.style.overflow = overflow;
      if (button?.isConnected) button.focus();
    };
  }, [opener]);

  const links = () => [...(panel.current?.querySelectorAll('a[href]') ?? [])];

  function onKeyDown(e) {
    if (e.key === 'Escape') {
      e.preventDefault();
      onClose();
      return;
    }
    if (e.key === 'Tab') {
      // Round and round inside the panel while it's open.
      const stops = [...panel.current.querySelectorAll('button, input, a[href]')];
      const last = stops[stops.length - 1];
      const at = document.activeElement;
      if (e.shiftKey && (at === stops[0] || at === panel.current)) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && at === last) {
        e.preventDefault();
        stops[0].focus();
      }
      return;
    }
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const at = document.activeElement;
    if (at === box.current) {
      if (e.key === 'ArrowDown') {
        e.preventDefault();
        links()[0]?.focus();
      } else if (e.key === 'Enter' && enter) {
        e.preventDefault();
        navigate(href(enter.slug));
        onClose();
      }
      return;
    }
    if (ARROWS.includes(e.key)) {
      e.preventDefault();
      const all = links();
      const to = all.includes(at) ? step(all, at, e.key) : all[0];
      if (to) to.focus();
      else if (e.key === 'ArrowUp') box.current?.focus();
    } else if ((e.key.length === 1 && e.key !== ' ') || e.key === 'Backspace') {
      box.current?.focus(); // and the key lands in the box
    }
  }

  return (
    <div className="fixed inset-0 z-50">
      <div className="absolute inset-0 bg-black/50" onClick={onClose} aria-hidden="true" data-testid="systems-backdrop" />
      <div
        ref={panel}
        id={PANEL_ID}
        role="dialog"
        aria-modal="true"
        aria-label={t('Systems')}
        tabIndex={-1}
        onKeyDown={onKeyDown}
        className="systems-panel flex flex-col shadow-2xl outline-hidden"
        style={{
          ...place,
          background: 'linear-gradient(var(--color-surface), var(--color-surface)), var(--color-bg)',
          color: 'var(--color-ink)',
        }}
      >
        <div className="flex shrink-0 items-center gap-2 border-b p-3 divider">
          <input
            ref={box}
            type="search"
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder={t('Type to find a system')}
            aria-label={t('Find a system')}
            autoComplete="off"
            spellCheck={false}
            className="min-h-[46px] min-w-0 flex-1 rounded-md px-3 text-base surface-2"
            style={{ color: 'var(--color-ink)' }}
          />
          <button
            type="button"
            onClick={onClose}
            aria-label={t('Close')}
            className="flex h-[46px] w-[46px] shrink-0 items-center justify-center rounded-md surface-2 hover:opacity-90"
          >
            <CloseIcon />
          </button>
        </div>
        <div aria-live="polite" className="sr-only">
          {typed && (enter
            ? tp(shown.length, '{n} system. Enter opens {name}.', '{n} systems. Enter opens {name}.', { name: enter.name })
            : t('No system by that name.'))}
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain p-3">
          {!typed && (
            <div className="mb-3">
              <System slug="" name={t('All systems')} count={total} on={slug === ''} onPick={onClose} />
            </div>
          )}
          {typed && shown.length === 0 && (
            <p className="px-3 py-6 text-center wrap-anywhere">{t('No system matches “{text}”.', { text: text.trim() })}</p>
          )}
          <div className="systems-columns">
            {groups.map((g) => (
              <section key={g.maker} aria-label={g.maker} className="mb-4 break-inside-avoid">
                <h2 className="px-3 pb-1 font-mono text-xs uppercase tracking-wider" style={{ color: 'var(--color-ink-dim)' }}>
                  {g.maker}
                </h2>
                <ul>
                  {g.items.map((p) => (
                    <li key={p.slug}>
                      <System
                        slug={p.slug}
                        name={p.name}
                        maker={note(p, g.maker)}
                        count={p.game_count}
                        on={slug === p.slug}
                        enter={enter?.slug === p.slug}
                        onPick={onClose}
                      />
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

// Under "Other makers" a system says who made it, unless its name does.
function note(p, heading) {
  const maker = p.manufacturer;
  if (!maker || maker === heading || maker === 'Various' || p.name.includes(maker)) return null;
  return maker;
}

function System({ slug, name, maker, count, on, enter = false, onPick }) {
  return (
    <Link
      to={href(slug)}
      onClick={(e) => {
        // A new tab or window (Ctrl, Shift or the middle button) leaves it open.
        if (!e.ctrlKey && !e.metaKey && !e.shiftKey) onPick();
      }}
      aria-current={on ? 'page' : undefined}
      className={`system-row flex min-h-[44px] items-center gap-2 rounded-md px-3 py-1.5 ${enter ? 'system-row--enter' : ''}`}
    >
      {on && <CheckIcon />}
      <span className="min-w-0 flex-1 text-base font-medium leading-tight">
        {name}
        {maker && <span className="system-row__dim text-sm font-normal"> · {maker}</span>}
      </span>
      {enter && <span className="system-row__dim font-mono text-xs" aria-hidden="true" title={t('Enter opens this one')}><CornerDownLeft size={14} /></span>}
      <span className="system-row__dim shrink-0 font-mono text-sm">
        {number(count)}<span className="sr-only"> {tp(count, 'game', 'games')}</span>
      </span>
    </Link>
  );
}

const icon = { fill: 'none', stroke: 'currentColor', strokeWidth: 2, strokeLinecap: 'round', strokeLinejoin: 'round', 'aria-hidden': true };

function GridIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" {...icon} className="shrink-0" style={{ color: 'var(--color-accent)' }}>
      <rect x="4" y="4" width="6" height="6" rx="1" />
      <rect x="14" y="4" width="6" height="6" rx="1" />
      <rect x="4" y="14" width="6" height="6" rx="1" />
      <rect x="14" y="14" width="6" height="6" rx="1" />
    </svg>
  );
}

function Chevron({ up }) {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" {...icon} className="shrink-0">
      {up ? <polyline points="6 15 12 9 18 15" /> : <polyline points="6 9 12 15 18 9" />}
    </svg>
  );
}

function CheckIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" {...icon} strokeWidth="3" className="shrink-0">
      <polyline points="5 12 10 17 19 7" />
    </svg>
  );
}
