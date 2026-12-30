// Thin fetch wrappers used by every page and hook.
//
// On a 401 we dispatch a global `arcadarr:unauthorized` event so the
// app shell can redirect to /login without every caller having to
// know about auth. The status endpoint is excluded from the redirect
// since it's the thing that *tells* the shell auth is required.

import { reportTrouble } from './connection.js';
import { t } from './i18n.js';

const BASE = '';

const NEVER_REDIRECT = new Set([
  '/api/security/status',
  '/api/security/login',
  '/api/security/logout',
]);

async function send(method, path, body) {
  let res;
  try {
    res = await fetch(`${BASE}${path}`, {
      method,
      // X-Requested-With: the server refuses a change from another site
      // without it (Arcadarr's own pages are the same site anyway).
      headers: body
        ? { 'Content-Type': 'application/json', 'X-Requested-With': 'arcadarr' }
        : { 'X-Requested-With': 'arcadarr' },
      body: body ? JSON.stringify(body) : undefined,
      credentials: 'include',
    });
  } catch (e) {
    // No answer at all: the server (or the network to it) is down.
    reportTrouble();
    const err = new Error(`${method} ${path} → no answer (${e?.message ?? e})`);
    err.network = true;
    throw err;
  }
  if (res.status === 502 || res.status === 504) reportTrouble();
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

// A failed request as people should read it (DESIGN-RULES A3.4): one
// plain sentence, and the technical text kept apart for "Show details".
export function describeError(e) {
  const raw = String(e?.message ?? e ?? '');
  const offline = t("Can't reach Arcadarr. Check that it's running, then try again.");
  if (e?.network || /failed to fetch|networkerror|load failed/i.test(raw)) {
    return { sentence: offline, details: raw };
  }
  const m = /→ (\d+) ([\s\S]*)$/.exec(raw);
  if (!m) {
    // Not from send(): a page's own message, or a server body it passed on.
    let own = null;
    try {
      const parsed = JSON.parse(raw)?.detail;
      if (typeof parsed === 'string') own = parsed;
    } catch { /* not JSON */ }
    if (own) return { sentence: own, details: raw };
    if (raw && raw.length <= 200 && !raw.trimStart().startsWith('<')) return { sentence: raw, details: null };
    return { sentence: t('Something went wrong. Try again.'), details: raw || null };
  }
  const status = Number(m[1]);
  let detail = null;
  try {
    const parsed = JSON.parse(m[2])?.detail;
    if (typeof parsed === 'string') detail = parsed;
  } catch { /* not JSON */ }
  let sentence;
  if (detail) sentence = detail;
  else if (status === 401) sentence = t("You're signed out. Sign in again.");
  else if (status === 403) sentence = t("You aren't allowed to do this.");
  else if (status === 404) sentence = t("It isn't there any more. It may have been deleted.");
  else if (status === 429) sentence = t('Too many tries. Wait a few minutes and try again.');
  else if (status >= 500) sentence = t('Arcadarr hit a problem. Try again; if it keeps happening, the reason is in Logs.');
  else sentence = t('Something went wrong. Try again.');
  return { sentence, details: raw };
}

// The words to show for a failed request: the server's own "detail" when
// it sent one ("POST /api/x → 404 {"detail":"..."}"), else a plain line.
export function errorText(e) {
  const m = /→ (\d+) ([\s\S]*)$/.exec(e?.message ?? '');
  if (!m) return t('Something went wrong. Try again.');
  try {
    const detail = JSON.parse(m[2])?.detail;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) return t('Check what you typed and try again.');
  } catch { /* not JSON */ }
  if (m[1] === '429') return t('Too many tries. Wait a few minutes and try again.');
  return t('Something went wrong. Try again.');
}
