// Covers from the metadata sites go through Arcadarr (/api/covers), and one
// that fails shows the placeholder. From Bindarr's covers.test.js.
import { afterEach, describe, expect, test } from 'vitest';

import { coverFallback, coverPlaceholder, imageSrc } from '../base.js';

afterEach(() => {
  delete window.__ARCADARR_BASE__;
});

describe('imageSrc', () => {
  test('a cover on another site comes through Arcadarr', () => {
    expect(imageSrc('https://covers.example.org/b/1-M.jpg?x=1&y=2')).toBe(
      '/api/covers?url=https%3A%2F%2Fcovers.example.org%2Fb%2F1-M.jpg%3Fx%3D1%26y%3D2',
    );
    expect(imageSrc('HTTP://a.example.org/1.png')).toMatch(/^\/api\/covers\?url=/);
  });

  test("Arcadarr's own pictures and nothing stay as they are", () => {
    expect(imageSrc('/api/games/3/cover')).toBe('/api/games/3/cover');
    expect(imageSrc(null)).toBe(null);
    expect(imageSrc(undefined)).toBe(undefined);
    expect(imageSrc('data:image/png;base64,AAAA')).toBe('data:image/png;base64,AAAA');
  });

  test('under a URL base, both the proxy and the placeholder carry it', () => {
    window.__ARCADARR_BASE__ = '/arcadarr';
    expect(imageSrc('https://covers.example.org/1.jpg')).toMatch(/^\/arcadarr\/api\/covers\?url=/);
    expect(imageSrc('/api/games/3/cover')).toBe('/arcadarr/api/games/3/cover');
    expect(coverPlaceholder()).toBe('/arcadarr/cover-placeholder.svg');
  });
});

describe('coverFallback', () => {
  test('a cover that fails shows the placeholder, once', () => {
    const stop = coverFallback(document);
    const img = document.createElement('img');
    img.src = imageSrc('https://covers.example.org/1.jpg');
    document.body.appendChild(img);
    img.dispatchEvent(new Event('error'));
    expect(img.getAttribute('src')).toBe(coverPlaceholder());
    img.dispatchEvent(new Event('error'));
    expect(img.getAttribute('src')).toBe(coverPlaceholder());
    stop();
  });

  test('other pictures are left alone', () => {
    const stop = coverFallback(document);
    const img = document.createElement('img');
    img.src = '/api/games/3/cover';
    document.body.appendChild(img);
    img.dispatchEvent(new Event('error'));
    expect(img.getAttribute('src')).toBe('/api/games/3/cover');
    stop();
  });
});

test('no page shows a picture straight from another site', async () => {
  const fs = await import('node:fs');
  const path = await import('node:path');
  const root = path.resolve(__dirname, '..');
  const files = [];
  const walk = (dir) => {
    for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
      const p = path.join(dir, e.name);
      if (e.isDirectory()) { if (e.name !== '__tests__') walk(p); } else if (p.endsWith('.jsx')) files.push(p);
    }
  };
  walk(root);
  const bare = [];
  for (const f of files) {
    const text = fs.readFileSync(f, 'utf8');
    for (const m of text.matchAll(/src=\{([^}]*)\}/g)) {
      if (/cover_url|\.cover\b/.test(m[1]) && !/imageSrc\(/.test(m[1])) bare.push(`${path.basename(f)}: ${m[0]}`);
    }
  }
  expect(bare).toEqual([]);
});
