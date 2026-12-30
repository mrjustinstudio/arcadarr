import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router';
import { getJSON, postJSON } from '../api.js';
import { imageSrc } from '../base.js';
import { t } from '../i18n.js';
import { nothingFor, onceShown } from '../searching.js';
import { GreyRows, SearchSays, Working } from './Searching.jsx';

const DEBOUNCE_MS = 300;

export default function GlobalSearch() {
  const [q, setQ] = useState('');
  const [open, setOpen] = useState(false);
  const [results, setResults] = useState({ library: [], candidates: [] });
  const [loading, setLoading] = useState(false);
  const [asked, setAsked] = useState(''); // the words last searched for
  const [adding, setAdding] = useState(null);
  const [error, setError] = useState(null);
  const wrap = useRef(null);
  const navigate = useNavigate();

  useEffect(() => {
    if (!q || q.trim().length < 2) {
      setResults({ library: [], candidates: [] });
      setLoading(false);
      setError(null);
      return;
    }
    setLoading(true);
    setAsked(q.trim());
    setError(null);
    const began = Date.now();
    // Typing on drops the answer to what was typed before.
    let live = true;
    const show = (data, problem) => onceShown(began, () => {
      if (!live) return;
      setResults(data ?? { library: [], candidates: [] });
      setError(problem);
      setLoading(false);
    });
    const handle = setTimeout(() => {
      getJSON(`/api/search?q=${encodeURIComponent(q)}`).then((data) => show(data, null), (e) => show(null, e));
    }, DEBOUNCE_MS);
    return () => {
      live = false;
      clearTimeout(handle);
    };
  }, [q]);

  useEffect(() => {
    function onClick(e) {
      if (wrap.current && !wrap.current.contains(e.target)) setOpen(false);
    }
    document.addEventListener('mousedown', onClick);
    return () => document.removeEventListener('mousedown', onClick);
  }, []);

  async function addCandidate(c) {
    setAdding(`${c.provider}:${c.provider_id}`);
    try {
      const created = await postJSON('/api/games', {
        provider: c.provider,
        provider_id: c.provider_id,
        platform_slug: c.platform_slug,
        title: c.title,
      });
      setOpen(false);
      setQ('');
      navigate('/games');
      return created;
    } catch (e) {
      setError(e);
    } finally {
      setAdding(null);
    }
  }

  function openExisting() {
    setOpen(false);
    setQ('');
    navigate('/games');
  }

  const hasResults = (results.library?.length ?? 0) + (results.candidates?.length ?? 0) > 0;

  return (
    <div ref={wrap} className="relative w-72 min-w-40 hidden sm:block">
      <input
        value={q}
        onChange={(e) => { setQ(e.target.value); setOpen(true); }}
        onFocus={() => setOpen(true)}
        placeholder={t('Search library or metadata…')}
        className="w-full px-3 py-1.5 text-sm rounded-sm surface-2 outline-hidden focus:ring-2"
        style={{ color: 'var(--color-ink)' }}
      />
      {open && q.trim().length >= 2 && (
        <div
          className="absolute right-0 mt-2 w-[min(28rem,calc(100vw-1.5rem))] rounded-md surface-2 shadow-xl z-50 overflow-hidden"
          style={{ borderColor: 'var(--color-line)', maxHeight: '70vh', overflowY: 'auto' }}
        >
          {loading && (
            <div className="px-3 py-2 font-mono text-xs"
                 style={{ color: 'var(--color-ink-dim)' }}>
              <Working />
            </div>
          )}
          <SearchSays searching={loading ? asked : null} words={asked} className="px-3 pb-2" />
          {loading && <GreyRows cover />}
          {error && (
            <div className="px-3 py-2 font-mono text-xs" style={{ color: 'var(--color-bad)' }}>
              {String(error.message ?? error)}
            </div>
          )}
          {!loading && !error && !hasResults && (
            <div className="px-3 py-2 font-mono text-xs"
                 style={{ color: 'var(--color-ink-dim)' }}>
              <p className="wrap-anywhere">{nothingFor(asked)}</p>
              <p className="mt-1">{t('Configure a metadata provider in Settings to search externally.')}</p>
            </div>
          )}

          {!loading && results.library?.length > 0 && (
            <>
              <Heading>{t('In your library')}</Heading>
              {results.library.map((g) => (
                <button
                  key={`lib-${g.id}`}
                  onClick={() => openExisting()}
                  className="w-full text-left px-3 py-2 hover:opacity-90 flex items-center gap-3"
                  style={{ borderTop: '1px solid var(--color-line)' }}
                >
                  <span className="font-display text-sm">{g.title}</span>
                  <span className="ml-auto font-mono text-[10px] uppercase tracking-wider"
                        style={{ color: 'var(--color-ink-dim)' }}>
                    {t('Open')}
                  </span>
                </button>
              ))}
            </>
          )}

          {!loading && results.candidates?.length > 0 && (
            <>
              <Heading>{t('From metadata providers')}</Heading>
              {results.candidates.map((c) => {
                const id = `${c.provider}:${c.provider_id}`;
                return (
                  <button
                    key={id}
                    onClick={() => addCandidate(c)}
                    disabled={adding === id}
                    className="admin-only w-full text-left px-3 py-2 hover:opacity-90 flex items-center gap-3 disabled:opacity-50"
                    style={{ borderTop: '1px solid var(--color-line)' }}
                  >
                    {c.cover_url && (
                      <img src={imageSrc(c.cover_url)} alt="" className="w-8 h-10 object-cover rounded-sm" />
                    )}
                    <div className="min-w-0 flex-1">
                      <div className="font-display text-sm truncate">{c.title}</div>
                      <div className="font-mono text-[10px]"
                           style={{ color: 'var(--color-ink-dim)' }}>
                        {c.provider}
                        {c.platform_slug ? ` · ${c.platform_slug}` : ''}
                        {c.release_date ? ` · ${c.release_date.slice(0, 4)}` : ''}
                      </div>
                    </div>
                    <span className="font-mono text-[10px] uppercase tracking-wider"
                          style={{ color: 'var(--color-accent)' }}>
                      {adding === id ? t('Adding…') : t('+ Add')}
                    </span>
                  </button>
                );
              })}
            </>
          )}
        </div>
      )}
    </div>
  );
}

function Heading({ children }) {
  return (
    <div
      className="px-3 py-1.5 font-mono text-[10px] uppercase tracking-wider"
      style={{ background: 'var(--color-surface)', color: 'var(--color-ink-dim)' }}
    >
      {children}
    </div>
  );
}
