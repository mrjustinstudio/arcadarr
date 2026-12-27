import { useEffect, useState } from 'react';
import { getJSON } from './api.js';

// The running server's version (backend/arcadarr/__init__.py), asked once
// per page load and shared. Empty until it arrives, or if it can't be read.
let cached = null;
let pending = null;

export function useAppVersion() {
  const [version, setVersion] = useState(cached ?? '');
  useEffect(() => {
    if (cached) return undefined;
    let alive = true;
    pending ??= getJSON('/api/system/version')
      .then((r) => { cached = r?.version ?? ''; return cached; })
      .catch(() => { pending = null; return ''; });
    pending.then((v) => { if (alive) setVersion(v); });
    return () => { alive = false; };
  }, []);
  return version;
}

// For tests: forget the answer, as on a fresh page load.
export function resetAppVersionForTests() {
  cached = null;
  pending = null;
}
