import { useCallback, useEffect, useRef, useState } from 'react';
import { getJSON } from './api.js';

// Lightweight one-shot GET hook with loading/error/refetch.
// Pass `null` as path to skip fetching (useful when conditional).
// `get` reads the answer; it must be the same function on every render.
export function useFetch(path, get = getJSON) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(path != null);
  const lastPath = useRef(path);

  const refetch = useCallback(async () => {
    if (lastPath.current == null) return;
    setLoading(true);
    try {
      const d = await get(lastPath.current);
      setData(d);
      setError(null);
    } catch (e) {
      setError(e);
    } finally {
      setLoading(false);
    }
  }, [get]);

  useEffect(() => {
    lastPath.current = path;
    if (path == null) {
      setLoading(false);
      return;
    }
    refetch();
  }, [path, refetch]);

  return { data, error, loading, refetch };
}
