// Thin fetch wrappers used by every page and hook.
//
// On a 401 we dispatch a global `arcadarr:unauthorized` event so the
// app shell can redirect to /login without every caller having to
// know about auth. The status endpoint is excluded from the redirect
// since it's the thing that *tells* the shell auth is required.

const BASE = '';

const NEVER_REDIRECT = new Set([
  '/api/security/status',
  '/api/security/login',
  '/api/security/logout',
]);

async function send(method, path, body) {
  const res = await fetch(`${BASE}${path}`, {
    method,
    // X-Requested-With: the server refuses a change from another site
    // without it (Arcadarr's own pages are the same site anyway).
    headers: body
      ? { 'Content-Type': 'application/json', 'X-Requested-With': 'arcadarr' }
      : { 'X-Requested-With': 'arcadarr' },
    body: body ? JSON.stringify(body) : undefined,
    credentials: 'include',
  });
  if (res.status === 401 && !NEVER_REDIRECT.has(path)) {
    window.dispatchEvent(new CustomEvent('arcadarr:unauthorized'));
  }
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(`${method} ${path} → ${res.status} ${text}`);
  }
  return res;
}

async function request(method, path, body) {
  const res = await send(method, path, body);
  return res.status === 204 ? null : res.json();
}

export const getJSON = (path) => request('GET', path);

// One page of a list, and how many there are on all pages together.
export async function getPage(path) {
  const res = await send('GET', path);
  const items = await res.json();
  const total = parseInt(res.headers.get('X-Total-Count') ?? '', 10);
  return { items, total: Number.isNaN(total) ? items.length : total };
}

export const postJSON = (path, body) => request('POST', path, body);
export const putJSON = (path, body) => request('PUT', path, body);
export const patchJSON = (path, body) => request('PATCH', path, body);
export const del = (path) => request('DELETE', path);

// The words to show for a failed request: the server's own "detail" when
// it sent one ("POST /api/x → 404 {"detail":"..."}"), else a plain line.
export function errorText(e) {
  const m = /→ (\d+) ([\s\S]*)$/.exec(e?.message ?? '');
  if (!m) return 'Something went wrong. Try again.';
  try {
    const detail = JSON.parse(m[2])?.detail;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) return 'Check what you typed and try again.';
  } catch { /* not JSON */ }
  if (m[1] === '429') return 'Too many tries. Wait a few minutes and try again.';
  return 'Something went wrong. Try again.';
}
