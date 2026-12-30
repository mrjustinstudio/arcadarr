// URL base: the sub-path Arcadarr is served under behind a reverse proxy
// (e.g. "/arcadarr"), or "" at the root, set in Settings > General or
// ARCADARR_URL_BASE.

// The server writes the base into index.html as <meta name="arcadarr-base">
// (a meta tag, since the CSP allows no inline script). Tests may set
// window.__ARCADARR_BASE__ instead.
function readBase() {
  if (typeof window === 'undefined') return '';
  if (window.__ARCADARR_BASE__ !== undefined) return window.__ARCADARR_BASE__;
  return document.querySelector('meta[name="arcadarr-base"]')?.getAttribute('content') ?? '';
}

export function urlBase() {
  const raw = readBase();
  if (!raw || raw === '/') return '';
  return `/${String(raw).replace(/^\/+|\/+$/g, '')}`;
}

// "/api/x" -> "/arcadarr/api/x". Leaves full URLs, protocol-relative
// URLs and paths that already carry the base alone.
export function withBase(path) {
  const base = urlBase();
  if (!base || typeof path !== 'string' || !path.startsWith('/') || path.startsWith('//')) return path;
  if (path === base || path.startsWith(`${base}/`) || path.startsWith(`${base}?`)) return path;
  return `${base}${path}`;
}

// A picture for an <img>: a cover from a metadata site comes through
// Arcadarr (/api/covers), so the page only loads pictures from Arcadarr
// itself (its CSP says img-src 'self') and the sites never see who looks at
// what. From Bindarr.
export function imageSrc(url) {
  if (typeof url === 'string' && /^https?:\/\//i.test(url)) {
    return `${urlBase()}/api/covers?url=${encodeURIComponent(url)}`;
  }
  return withBase(url);
}

// A cover Arcadarr couldn't fetch shows the plain placeholder instead of a
// broken picture. One listener for every page (errors don't bubble, so it
// listens on the way down). A picture with its own onError (game cards)
// still gets that first, and the placeholder only if it ends on a proxied one.
export function coverPlaceholder() {
  return `${urlBase()}/cover-placeholder.svg`;
}
export function coverFallback(root = document) {
  const onError = (e) => {
    const img = e.target;
    if (img instanceof HTMLImageElement && img.src.includes('/api/covers?') && !img.dataset.fallback) {
      img.dataset.fallback = '1';
      img.src = coverPlaceholder();
    }
  };
  root.addEventListener('error', onError, true);
  return () => root.removeEventListener('error', onError, true);
}

// Prefix every same-site fetch("/...") with the base, so the API calls
// written as "/api/..." work under a sub-path. Called once at start.
export function installFetchBase() {
  if (typeof window === 'undefined' || !urlBase() || window.fetch.__arcadarrBase) return;
  const original = window.fetch.bind(window);
  const wrapped = (input, init) => {
    if (typeof input === 'string') return original(withBase(input), init);
    if (input instanceof URL && input.origin === window.location.origin) {
      return original(new URL(withBase(input.pathname) + input.search + input.hash, input.origin), init);
    }
    return original(input, init);
  };
  wrapped.__arcadarrBase = true;
  window.fetch = wrapped;
}
