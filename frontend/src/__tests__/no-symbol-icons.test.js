// Icons are Lucide (DESIGN-RULES A1.7), never Unicode symbols or emoji.
// Arrows inside sentences ("Settings → Metadata") are words and stay.
import { describe, it, expect } from 'vitest';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';

const SRC = join(__dirname, '..');
const ICONISH = /[\u25a0-\u25ff\u2600-\u27bf\u2300-\u23ff\u2913\u21ea\u21b5\u229e\u2261\u221e\u2713\u2715\u2717\u00d7]|[\u{1F300}-\u{1FAFF}]/u;

function files(dir) {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) return name === '__tests__' ? [] : files(p);
    return p.endsWith('.jsx') ? [p] : [];
  });
}

describe('icons', () => {
  it('no page uses a Unicode symbol or emoji as an icon', () => {
    const found = [];
    for (const f of files(SRC)) {
      readFileSync(f, 'utf8').split('\n').forEach((line, i) => {
        const s = line.trim();
        if (s.startsWith('//') || s.startsWith('*') || s.startsWith('{/*')) return;
        if (ICONISH.test(line)) found.push(`${f.slice(SRC.length + 1)}:${i + 1}: ${s.slice(0, 80)}`);
      });
    }
    expect(found).toEqual([]);
  });
});
