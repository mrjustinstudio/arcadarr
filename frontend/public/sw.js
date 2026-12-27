/* Arcadarr service worker — minimal cache-first shell.
 *
 * We deliberately keep this tiny:
 *   - Precache the navigation shell ("/") so the app launches offline.
 *   - Stale-while-revalidate for /assets/* (Vite emits content-hashed
 *     filenames, so a stale entry is always still a valid bundle for
 *     some past version of the app).
 *   - NEVER cache /api/* — that data is real-time and authenticated.
 *
 * Bumping CACHE_VERSION invalidates everything on the next activation.
 */

const CACHE_VERSION = "v2";
const SHELL_CACHE = `arcadarr-shell-${CACHE_VERSION}`;
const ASSET_CACHE = `arcadarr-assets-${CACHE_VERSION}`;
const SHELL_URLS = ["/", "/favicon.svg", "/manifest.webmanifest"];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(SHELL_CACHE).then((cache) => cache.addAll(SHELL_URLS)),
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys
          .filter((k) => k !== SHELL_CACHE && k !== ASSET_CACHE)
          .map((k) => caches.delete(k)),
      ),
    ),
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;

  const url = new URL(request.url);

  // Never intercept the API. Auth headers, websockets, and live data
  // do not survive caching.
  if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/ws/")) {
    return;
  }

  // Asset bundles: stale-while-revalidate.
  if (url.pathname.startsWith("/assets/")) {
    event.respondWith(staleWhileRevalidate(request));
    return;
  }

  // Navigation requests: cache-first, fall back to network, fall back
  // to the shell cache "/" so the SPA still boots offline.
  if (request.mode === "navigate") {
    event.respondWith(navigationStrategy(request));
  }
});

async function staleWhileRevalidate(request) {
  const cache = await caches.open(ASSET_CACHE);
  const cached = await cache.match(request);
  const network = fetch(request)
    .then((response) => {
      if (response && response.ok) cache.put(request, response.clone());
      return response;
    })
    .catch(() => cached);
  return cached || network;
}

async function navigationStrategy(request) {
  const cache = await caches.open(SHELL_CACHE);
  try {
    const fresh = await fetch(request);
    if (fresh && fresh.ok) cache.put("/", fresh.clone());
    return fresh;
  } catch (_) {
    return (
      (await cache.match(request)) ||
      (await cache.match("/")) ||
      Response.error()
    );
  }
}
