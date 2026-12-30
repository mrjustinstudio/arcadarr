import { useCallback, useEffect, useRef, useState } from 'react';
import { getJSON } from './api.js';

// Lightweight one-shot GET hook with loading/error/refetch.
// Pass `null` as path to skip fetching (useful when conditional).
// `get` reads the answer; it must be the same function on every render.
//
// When Arcadarr can't be reached, a page that already has data keeps it
// (the connection banner says what's wrong) instead of turning into an
// error, and every hook fetches again once the server answers.
export function useFetch(path, get = getJSON) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(path != null);
  const lastPath = useRef(path);
  const hasData = useRef(false);

  const refetch = useCallback(async () => {
    if (lastPath.current == null) return;
    setLoading(true);
    try {
      const d = await get(lastPath.current);
      hasData.current = true;
      setData(d);
      setError(null);
    } catch (e) {
      if (e?.network && hasData.current) return; // keep what it showed
      setError(e);
    } finally {
      setLoading(false);
    }
  }, [get]);

  useEffect(() => {
    if (lastPath.current !== path) hasData.current = false;
    lastPath.current = path;
    if (path == null) {
      setLoading(false);
      return;
    }
    refetch();
  }, [path, refetch]);

  useEffect(() => {
    window.addEventListener('arcadarr:reconnected', refetch);
    return () => window.removeEventListener('arcadarr:reconnected', refetch);
  }, [refetch]);

  return { data, error, loading, refetch };
}
