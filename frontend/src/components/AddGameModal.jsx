import { X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useFetch } from '../useFetch.js';
import { getJSON, postJSON } from '../api.js';
import { imageSrc } from '../base.js';
import { nothingFor, onceShown } from '../searching.js';
import { GreyRows, SearchSays, Working } from './Searching.jsx';
import { t } from '../i18n.js';

/**
 * Manual Add Game flow.
 *
 * Two tabs:
 *  - "From metadata" — search across configured providers, preview a
 *    candidate, click Add to create the game with the candidate's
 *    metadata pre-filled.
 *  - "Manual" — title + platform + optional publisher/developer/year.
 *    For obscure titles no provider returns.
 *
 * Renders as a side-sheet (matches GameDrawer) for visual consistency.
 * Handles its own keyboard escape + click-outside dismiss.
 */
export default function AddGameModal({ open, onClose, onAdded }) {
  const [tab, setTab] = useState('search');

  // Reset to the search tab whenever the modal re-opens.
  useEffect(() => { if (open) setTab('search'); }, [open]);

  // Esc-to-close.
  useEffect(() => {
    if (!open) return;
    function onKey(e) { if (e.key === 'Escape') onClose(); }
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <>
      <div className="fixed inset-0 z-40 bg-black/40" onClick={onClose} />
      <aside
        className="fixed top-0 right-0 z-50 h-full w-full max-w-md surface overflow-y-auto"
        style={{ borderLeft: '1px solid var(--color-line)' }}
        role="dialog"
        aria-modal="true"
        aria-label={t('Add game')}
      >
        <header className="p-4 flex items-center justify-between border-b divider">
          <div>
            <h2 className="font-display text-xl">{t('Add game')}</h2>
            <p className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
              {t('Pull metadata from a provider or enter the basics by hand.')}
            </p>
          </div>
          <button onClick={onClose} className="text-2xl leading-none w-11 h-11 -mr-2 shrink-0 flex items-center justify-center"
                  aria-label={t('Close')}><X size={20} aria-hidden="true" /></button>
        </header>

        <div className="px-4 pt-3 flex gap-2">
          <TabButton active={tab === 'search'} onClick={() => setTab('search')}>
            {t('From metadata')}
          </TabButton>
          <TabButton active={tab === 'manual'} onClick={() => setTab('manual')}>
            {t('Manual')}
          </TabButton>
        </div>

        <div className="p-4">
          {tab === 'search' ? (
            <SearchTab onAdded={onAdded} onClose={onClose} />
          ) : (
            <ManualTab onAdded={onAdded} onClose={onClose} />
          )}
        </div>
      </aside>
    </>
  );
}


function TabButton({ active, onClick, children }) {
  return (
    <button
      onClick={onClick}
      className="px-3 py-1.5 text-xs font-mono uppercase tracking-wider rounded-sm"
      style={{
        background: active ? 'var(--color-accent)' : 'transparent',
        color: active ? 'var(--color-bg)' : 'var(--color-ink)',
        border: '1px solid var(--color-line)',
      }}
    >
      {children}
    </button>
  );
}


// ---------- Metadata search tab ----------


function SearchTab({ onAdded, onClose }) {
  const { data: platforms } = useFetch('/api/platforms');
  const [q, setQ] = useState('');
  const [platformSlug, setPlatformSlug] = useState('');
  const [results, setResults] = useState(null);
  const [loading, setLoading] = useState(false);
  const [asked, setAsked] = useState(''); // the words last searched for
  const [error, setError] = useState(null);
  const [adding, setAdding] = useState(null);
  const inputRef = useRef(null);

  useEffect(() => { inputRef.current?.focus(); }, []);

  // Debounced search.
  useEffect(() => {
    if (!q || q.trim().length < 2) {
      setResults(null);
      setLoading(false);
      setError(null);
      return;
    }
    setLoading(true); setError(null);
    setAsked(q.trim());
    const began = Date.now();
    // Typing on, or another platform, drops the answer to the search before.
    let live = true;
    const show = (data, problem) => onceShown(began, () => {
      if (!live) return;
      setResults(data);
      setError(problem);
      setLoading(false);
    });
    const handle = setTimeout(() => {
      const params = new URLSearchParams({ q: q.trim(), limit: '20' });
      if (platformSlug) params.set('platform', platformSlug);
      getJSON(`/api/search?${params.toString()}`).then((data) => show(data, null), (e) => show(null, String(e.message ?? e)));
    }, 300);
    return () => {
      live = false;
      clearTimeout(handle);
    };
  }, [q, platformSlug]);

  async function add(c) {
    const id = `${c.provider}:${c.provider_id}`;
    setAdding(id);
    try {
      const created = await postJSON('/api/games', {
        provider: c.provider,
        provider_id: c.provider_id,
        platform_slug: c.platform_slug || platformSlug || null,
        title: c.title,
      });
      onAdded?.(created);
      onClose();
    } catch (e) {
      setError(String(e.message ?? e));
    } finally {
      setAdding(null);
    }
  }

  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2">
        <input
          ref={inputRef}
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder={t('Title…')}
          className="flex-1 px-3 py-2 text-sm rounded-sm surface-2 outline-hidden"
          style={{ color: 'var(--color-ink)' }}
          aria-label={t('Search title')}
        />
        <select
          value={platformSlug}
          onChange={(e) => setPlatformSlug(e.target.value)}
          className="px-2 py-2 text-xs font-mono rounded-sm surface-2"
          style={{ color: 'var(--color-ink)' }}
          aria-label={t('Platform')}
        >
          <option value="">{t('Any platform')}</option>
          {(platforms ?? []).map((p) => (
            <option key={p.slug} value={p.slug}>{p.short_name ?? p.slug}</option>
          ))}
        </select>
      </div>

      {q.trim().length < 2 && (
        <p className="text-xs" style={{ color: 'var(--color-ink-dim)' }}>
          {t("Type at least two characters. Pick a platform if you want to narrow across providers that don't always supply one.")}
        </p>
      )}

      {loading && (
        <p className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
          <Working />
        </p>
      )}
      <SearchSays searching={loading ? `${platformSlug}|${asked}` : null} words={asked} />
      {loading && <div className="rounded-sm surface-2"><GreyRows cover count={5} /></div>}

      {error && (
        <p className="font-mono text-xs" style={{ color: 'var(--color-bad)' }}>{error}</p>
      )}

      {results && !loading && results.candidates?.length === 0 && (
        <p className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
          {t('{nothing}. Configure a provider in Settings, or use the Manual tab.', {
            nothing: <span className="wrap-anywhere">{nothingFor(asked)}</span>,
          })}
        </p>
      )}

      {!loading && results?.candidates?.length > 0 && (
        <ul className="rounded-sm surface-2 divide-y divider max-h-[60vh] overflow-y-auto">
          {results.candidates.map((c) => {
            const id = `${c.provider}:${c.provider_id}`;
            return (
              <li key={id} className="p-3 flex gap-3 items-start">
                {c.cover_url ? (
                  <img src={imageSrc(c.cover_url)} alt=""
                       className="w-12 h-16 object-cover rounded-sm shrink-0" />
                ) : (
                  <div className="w-12 h-16 rounded-sm surface shrink-0" />
                )}
                <div className="min-w-0 flex-1">
                  <div className="font-display text-sm">{c.title}</div>
                  <div className="font-mono text-[10px]"
                       style={{ color: 'var(--color-ink-dim)' }}>
                    {c.provider}
                    {c.platform_slug && ` · ${c.platform_slug}`}
                    {c.release_date && ` · ${c.release_date.slice(0, 4)}`}
                    {c.developer && ` · ${c.developer}`}
                  </div>
                  {c.description && (
                    <p className="text-xs mt-1 line-clamp-3"
                       style={{ color: 'var(--color-ink-dim)' }}>
                      {c.description}
                    </p>
                  )}
                </div>
                <button
                  onClick={() => add(c)}
                  disabled={adding === id}
                  className="px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm shrink-0 disabled:opacity-50"
                  style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
                >
                  {adding === id ? t('Adding…') : t('Add')}
                </button>
              </li>
            );
          })}
        </ul>
      )}

      {!loading && results?.library?.length > 0 && (
        <details className="rounded-sm surface-2 p-3 text-xs" open>
          <summary className="font-mono text-[10px] uppercase tracking-wider cursor-pointer"
                   style={{ color: 'var(--color-ink-dim)' }}>
            {t('Already in library ({count})', { count: results.library.length })}
          </summary>
          <ul className="mt-2 space-y-1">
            {results.library.map((g) => (
              <li key={g.id}>{g.title}</li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}


// ---------- Manual tab ----------


function ManualTab({ onAdded, onClose }) {
  const { data: platforms } = useFetch('/api/platforms');
  const [title, setTitle] = useState('');
  const [platformSlug, setPlatformSlug] = useState('');
  const [publisher, setPublisher] = useState('');
  const [developer, setDeveloper] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  async function submit(e) {
    e.preventDefault();
    if (!title.trim() || !platformSlug) return;
    setBusy(true); setError(null);
    try {
      const created = await postJSON('/api/games', {
        title: title.trim(),
        platform_slug: platformSlug,
        publisher: publisher.trim() || null,
        developer: developer.trim() || null,
      });
      onAdded?.(created);
      onClose();
    } catch (e) {
      setError(String(e.message ?? e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-3">
      <p className="text-xs" style={{ color: 'var(--color-ink-dim)' }}>
        {t('For obscure titles no provider returns. You can fill in metadata later from the Game drawer.')}
      </p>

      <Field label={t('Title')} value={title} onChange={setTitle} required autoFocus />
      <PlatformSelect
        platforms={platforms} value={platformSlug} onChange={setPlatformSlug}
      />
      <Field label={t('Publisher (optional)')} value={publisher} onChange={setPublisher} />
      <Field label={t('Developer (optional)')} value={developer} onChange={setDeveloper} />

      {error && (
        <p className="font-mono text-xs" style={{ color: 'var(--color-bad)' }}>{error}</p>
      )}

      <div className="flex justify-end gap-2 pt-2">
        <button
          type="button"
          onClick={onClose}
          className="px-3 py-1.5 text-xs font-mono uppercase tracking-wider rounded-sm surface-2"
        >
          {t('Cancel')}
        </button>
        <button
          type="submit"
          disabled={busy || !title.trim() || !platformSlug}
          className="px-3 py-1.5 text-xs font-mono uppercase tracking-wider rounded-sm disabled:opacity-50"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {busy ? t('Adding…') : t('Add')}
        </button>
      </div>
    </form>
  );
}


function Field({ label, value, onChange, required = false, autoFocus = false }) {
  return (
    <label className="block">
      <span className="font-mono text-[10px] uppercase tracking-wider"
            style={{ color: 'var(--color-ink-dim)' }}>
        {label}
      </span>
      <input
        value={value}
        onChange={(e) => onChange(e.target.value)}
        required={required}
        autoFocus={autoFocus}
        className="block w-full mt-1 px-3 py-2 text-sm rounded-sm surface-2 outline-hidden"
        style={{ color: 'var(--color-ink)' }}
      />
    </label>
  );
}


function PlatformSelect({ platforms, value, onChange }) {
  return (
    <label className="block">
      <span className="font-mono text-[10px] uppercase tracking-wider"
            style={{ color: 'var(--color-ink-dim)' }}>
        {t('Platform')}
      </span>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        required
        className="block w-full mt-1 px-3 py-2 text-sm rounded-sm surface-2 outline-hidden"
        style={{ color: 'var(--color-ink)' }}
      >
        <option value="">{t('Choose a platform…')}</option>
        {(platforms ?? []).map((p) => (
          <option key={p.slug} value={p.slug}>{p.name}</option>
        ))}
      </select>
    </label>
  );
}
