import { useEffect, useRef, useState } from 'react';

const CACHE_TTL_MS = 60_000;
const DEBOUNCE_MS = 300;

// AbortController + 300ms debounce + 60s LRU cache.
// Real implementation backs the global search box. Right now the fetcher
// is whatever the caller passes; pages may pass mock data.
export function useSearch(query, fetcher) {
  const [results, setResults] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const cache = useRef(new Map());
  const ctrl = useRef(null);

  useEffect(() => {
    if (!query || query.trim().length < 2) {
      setResults([]);
      setLoading(false);
      return;
    }

    const cached = cache.current.get(query);
    if (cached && Date.now() - cached.t < CACHE_TTL_MS) {
      setResults(cached.v);
      return;
    }

    setLoading(true);
    const handle = setTimeout(async () => {
      ctrl.current?.abort();
      const c = new AbortController();
      ctrl.current = c;
      try {
        const v = await fetcher(query, c.signal);
        cache.current.set(query, { t: Date.now(), v });
        setResults(v);
        setError(null);
      } catch (e) {
        if (e.name !== 'AbortError') setError(e);
      } finally {
        setLoading(false);
      }
    }, DEBOUNCE_MS);

    return () => clearTimeout(handle);
  }, [query, fetcher]);

  return { results, loading, error };
}
