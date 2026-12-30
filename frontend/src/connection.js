// Whether Arcadarr's own server can be reached (DESIGN-RULES A3.5).
//
// api.js reports trouble (a request that never got an answer, or a 502 /
// 504 from a proxy in front). That alone proves little: Arcadarr itself
// answers 502 when qBittorrent is down. So a report starts a probe of
// /api/system/health; only when that fails too is the app "offline". It
// then probes every few seconds, and on the first answer goes back
// online and fires `arcadarr:reconnected`, which useFetch listens to.

export const RETRY_MS = 5000;

let offline = false;
let probing = false;
let timer = null;
const listeners = new Set();

function set(next) {
  if (next === offline) return;
  offline = next;
  listeners.forEach((fn) => fn(offline));
  if (!offline) window.dispatchEvent(new CustomEvent('arcadarr:reconnected'));
}

export function isOffline() {
  return offline;
}

export function subscribe(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

async function reachable() {
  try {
    const res = await fetch('/api/system/health', { cache: 'no-store', credentials: 'include' });
    // Up, signed out, or showing its "can't open the database" page:
    // the server answered either way.
    return res.ok || res.status === 401 || res.status === 503;
  } catch {
    return false;
  }
}

export async function probe() {
  if (probing) return;
  probing = true;
  clearTimeout(timer);
  try {
    const up = await reachable();
    set(!up);
    if (!up) timer = setTimeout(probe, RETRY_MS);
  } finally {
    probing = false;
  }
}

export function reportTrouble() {
  if (!offline) probe();
}

// Tests only.
export function _reset() {
  offline = false;
  probing = false;
  clearTimeout(timer);
  listeners.clear();
}
