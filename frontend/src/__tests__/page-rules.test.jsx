// Source checks for two Lighthouse rules, so new code that breaks them fails
// here:
// 1. Every select has a name a screen reader can say: an aria-label, a
//    wrapping <label>, or a <label htmlFor> pointing at its id.
// 2. A link in a paragraph is underlined, not told apart by colour alone.
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

const SRC = join(__dirname, '..');

function sources(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return name === '__tests__' ? [] : sources(path);
    return name.endsWith('.jsx') && !name.endsWith('.test.jsx') ? [path] : [];
  });
}

function unnamedSelects(text) {
  const out = [];
  // `=>` inside an onChange is not the end of the tag.
  const tag = /<select\b((?:=>|[^>])*)>/g;
  let m;
  while ((m = tag.exec(text))) {
    const attrs = m[1];
    if (/aria-label(ledby)?=/.test(attrs)) continue;
    const before = text.slice(Math.max(0, m.index - 600), m.index);
    if (before.lastIndexOf('<label') > before.lastIndexOf('</label>')) continue;
    // A file's own Field wraps its control in a <label> (checked below).
    if (before.lastIndexOf('<Field ') > before.lastIndexOf('</Field>')) continue;
    const id = attrs.match(/\bid=(\{[^}]+\}|"[^"]+")/);
    if (id && text.includes(`htmlFor=${id[1]}`)) continue;
    out.push(text.slice(0, m.index).split('\n').length);
  }
  return out;
}

describe('form controls have names', () => {
  it('finds a select with no name', () => {
    expect(unnamedSelects('<select value={a} onChange={(e) => f(e)}>')).toEqual([1]);
    expect(unnamedSelects('<select aria-label={t("Kind")} onChange={(e) => f(e)}>')).toEqual([]);
    expect(unnamedSelects('<label>Kind <select value={a}>')).toEqual([]);
  });

  it("every file's Field is a <label>, so a select inside it is named", () => {
    const fields = sources(SRC).filter((path) => /function Field\(/.test(readFileSync(path, 'utf8')));
    for (const path of fields) {
      const text = readFileSync(path, 'utf8');
      const body = text.slice(text.indexOf('function Field('));
      expect(body.slice(0, 300), path).toMatch(/return \(\s*<label/);
    }
  });

  it('every select in the website has one', () => {
    const missing = sources(SRC).flatMap((path) =>
      unnamedSelects(readFileSync(path, 'utf8')).map((line) => `${path.slice(SRC.length + 1)}:${line}`),
    );
    expect(missing).toEqual([]);
  });
});

function plainLinksInParagraphs(text) {
  const out = [];
  const tag = /<(a|Link)\b((?:=>|[^>])*)>/g;
  let m;
  while ((m = tag.exec(text))) {
    if (/(^|[\s"'`])underline([\s"'`]|$)/.test(m[2])) continue;
    const before = text.slice(Math.max(0, m.index - 500), m.index);
    const open = Math.max(before.lastIndexOf('<p>'), before.lastIndexOf('<p '));
    if (open > before.lastIndexOf('</p>')) out.push(text.slice(0, m.index).split('\n').length);
  }
  return out;
}

describe('links in text', () => {
  it('finds a link in a paragraph with no underline', () => {
    expect(plainLinksInParagraphs('<p>See <a href="x">this</a></p>')).toEqual([1]);
    expect(plainLinksInParagraphs('<p>See <a href="x" className="hover:underline">this</a></p>')).toEqual([1]);
    expect(plainLinksInParagraphs('<p>See <a href="x" className="underline">this</a></p>')).toEqual([]);
  });

  it('every link in a paragraph is underlined', () => {
    const missing = sources(SRC).flatMap((path) =>
      plainLinksInParagraphs(readFileSync(path, 'utf8')).map((line) => `${path.slice(SRC.length + 1)}:${line}`),
    );
    expect(missing).toEqual([]);
  });
});
