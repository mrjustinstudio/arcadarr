import { useEffect, useSyncExternalStore } from 'react';
import { getJSON } from './api.js';

// Single-operator auth state, shared by every component that asks. The
// backend exposes /api/security/status without auth so the frontend can
// know whether to show the login form before any privileged request fires.
//
// It's one shared copy on purpose: signing in on /login has to flip the app
// shell to "signed in" too. With a copy per component the shell kept its
// "signed out" answer from page load and sent the operator straight back to
// /login after a good password.

let state = { loading: true };
let started = false;
let latest = 0;
const listeners = new Set();

function publish(next) {
  state = next;
  listeners.forEach((listener) => listener());
}

function subscribe(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function snapshot() {
  return state;
}

// Ask the server again. Resolves once every component has the answer. When
// two asks overlap, the later one wins.
export function refreshAuth() {
  started = true;
  const mine = ++latest;
  return getJSON('/api/security/status').then(
    (s) => {
      if (mine === latest) publish({ loading: false, ...s });
    },
    (e) => {
      if (mine === latest) publish({ loading: false, error: e });
    },
  );
}

// For tests: forget the answer, as on a fresh page load.
export function resetAuthForTests() {
  state = { loading: true };
  started = false;
  latest += 1;
}

export function useAuthStatus() {
  const current = useSyncExternalStore(subscribe, snapshot);
  useEffect(() => {
    if (!started) refreshAuth();
  }, []);
  return { ...current, refresh: refreshAuth };
}

// Where /login may send the operator afterwards: a path on this site only.
// "//host" and "/\host" are other sites to a browser.
export function safeNext(next) {
  if (typeof next !== 'string' || !next.startsWith('/')) return '/';
  if (next.startsWith('//') || next.includes('\\')) return '/';
  return next;
}

// Admin unless a signed-in person's role says otherwise: the API key,
// sign-in off and "no sign-in on this network" count as an admin.
export function isAdmin(status) {
  return !status?.user || status.user.role === 'admin';
}

export function useIsAdmin() {
  return isAdmin(useAuthStatus());
}
