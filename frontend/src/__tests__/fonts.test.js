import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

const read = (p) => readFileSync(resolve(process.cwd(), p), 'utf8');

describe('fonts', () => {
  it('ship with Arcadarr instead of loading from Google', () => {
    const html = read('index.html');
    expect(html).not.toMatch(/googleapis|gstatic/);
    const main = read('src/main.jsx');
    for (const family of ['orbitron', 'rajdhani', 'share-tech-mono', 'ibm-plex-mono', 'press-start-2p',
      'atkinson-hyperlegible', 'inter', 'ibm-plex-sans', 'lexend']) {
      expect(main).toContain(`@fontsource/${family}/`);
    }
  });

  it('every reading font but Arcade has its own rule', () => {
    const css = read('src/fonts.css');
    for (const id of ['system', 'easy', 'clean', 'classic', 'lexend']) {
      expect(css).toContain(`:root[data-font='${id}']`);
    }
    expect(css).not.toContain(`:root[data-font='arcade']`);
  });
});
