import { describe, it, expect, afterEach, vi } from 'vitest';

import { installFetchBase, urlBase, withBase } from '../base.js';

afterEach(() => {
  delete window.__ARCADARR_BASE__;
  vi.unstubAllGlobals();
});

describe('URL base', () => {
  it('is empty at the root, so paths are unchanged', () => {
    expect(urlBase()).toBe('');
    expect(withBase('/api/games')).toBe('/api/games');
  });

  it('prefixes site paths once, and leaves full URLs alone', () => {
    window.__ARCADARR_BASE__ = '/arcadarr/';
    expect(urlBase()).toBe('/arcadarr');
    expect(withBase('/api/games')).toBe('/arcadarr/api/games');
    expect(withBase('/arcadarr/api/games')).toBe('/arcadarr/api/games');
    expect(withBase('https://example.test/x')).toBe('https://example.test/x');
    expect(withBase('//cdn.test/x')).toBe('//cdn.test/x');
    expect(withBase(null)).toBe(null);
  });

  it('fetch("/api/...") goes to the sub-path', async () => {
    window.__ARCADARR_BASE__ = 'arcadarr';
    const seen = [];
    vi.stubGlobal('fetch', async (url) => {
      seen.push(String(url));
      return new Response('{}');
    });
    installFetchBase();
    await window.fetch('/api/system/status');
    await window.fetch('https://example.test/other');
    expect(seen).toEqual(['/arcadarr/api/system/status', 'https://example.test/other']);
  });
});
