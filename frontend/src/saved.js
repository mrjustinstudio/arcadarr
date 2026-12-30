// View choices people make on a page (view, poster size, columns, sort),
// kept in this browser so the page opens the way they left it
// (DESIGN-RULES B2.2). Per browser until accounts have their own.
import { useCallback, useState } from 'react';

export function useSaved(key, fallback) {
  const full = `arcadarr.${key}`;
  const [value, setValue] = useState(() => {
    try {
      const raw = localStorage.getItem(full);
      return raw == null ? fallback : JSON.parse(raw);
    } catch {
      return fallback;
    }
  });
  const save = useCallback(
    (next) => {
      setValue((prev) => {
        const v = typeof next === 'function' ? next(prev) : next;
        try {
          localStorage.setItem(full, JSON.stringify(v));
        } catch {
          /* private mode: this visit only */
        }
        return v;
      });
    },
    [full],
  );
  return [value, save];
}
