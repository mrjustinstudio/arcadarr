// Five languages (APP-BASELINE.md, item 6): the helpers, every word in
// every file, and picking a language from the account menu.
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';

import App from '../App.jsx';
import { LANGUAGES, N, currentLanguage, fileFor, setLanguage, t, tp } from '../i18n.js';
import { keysIn } from '../../scripts/i18n-keys.mjs';
import { resetAuthForTests } from '../useAuth.js';

const SRC = join(__dirname, '..');

describe('t and tp in English', () => {
  it('give the English back, filled in', () => {
    expect(t('Save')).toBe('Save');
    expect(t('Remove {name}?', { name: 'kid' })).toBe('Remove kid?');
    expect(t('Keep {missing}')).toBe('Keep {missing}');
    expect(N('Owned')).toBe('Owned');
  });

  it('count with English rules', () => {
    expect(tp(1, '{n} game', '{n} games')).toBe('1 game');
    expect(tp(0, '{n} game', '{n} games')).toBe('0 games');
    expect(tp(41225, '{n} game', '{n} games')).toBe('41,225 games');
  });

  it('finds the file for a language and its country', () => {
    expect(fileFor('es-MX')).toBe('es');
    expect(fileFor('pt-PT')).toBe('pt-BR');
    expect(fileFor('de-AT')).toBe('de');
    expect(fileFor('en-US')).toBeNull();
    expect(fileFor('xx')).toBeNull();
  });
});

describe('another language', () => {
  afterEach(() => setLanguage('en'));

  it('shows its words and remembers the language on this device', async () => {
    await setLanguage('de-DE');
    expect(currentLanguage()).toBe('de');
    expect(document.documentElement.lang).toBe('de');
    expect(t('Language')).not.toBe('Language');
    expect(localStorage.getItem('arcadarr-language')).toBe('de-DE');
  });
});

// Every word the code asks for is in every language file (the check fails
// on missing words), nothing stale, and each translation keeps the
// English's {values}.
describe('translation files', () => {
  const dir = join(SRC, 'locales');
  const files = readdirSync(dir).filter((f) => f.endsWith('.json'));

  function sources(folder) {
    return readdirSync(folder).flatMap((name) => {
      const path = join(folder, name);
      if (statSync(path).isDirectory()) return ['locales', '__tests__'].includes(name) ? [] : sources(path);
      return /\.(jsx?)$/.test(name) && !/\.test\./.test(name) && name !== 'i18n.js' ? [readFileSync(path, 'utf8')] : [];
    });
  }
  const used = new Set(sources(SRC).flatMap(keysIn));

  it('has a file for every language in the picker', () => {
    expect(used.size).toBeGreaterThan(500);
    expect(files.map((f) => f.slice(0, -5)).sort()).toEqual(
      LANGUAGES.filter((l) => l.code !== 'en').map((l) => l.code).sort(),
    );
  });

  it.each(files)('%s has every word and only words the code uses', (file) => {
    const words = JSON.parse(readFileSync(join(dir, file), 'utf8'));
    const missing = [...used].filter((k) => !words[k] || (typeof words[k] === 'object' && !(words[k].one && words[k].other)));
    expect(missing, `${file} is missing words (node scripts/i18n-check.mjs --write ${file.slice(0, -5)})`).toEqual([]);
    for (const [key, value] of Object.entries(words)) {
      expect(used.has(key), `${file}: "${key}" isn't in the code any more`).toBe(true);
      const plural = key.includes('|');
      const english = plural ? key.split('|')[1] : key;
      const values = new Set([...english.matchAll(/\{(\w+)\}/g)].map((m) => m[1]));
      for (const [form, text] of plural ? Object.entries(value) : [['', value]]) {
        expect(typeof text, `${file}: "${key}"`).toBe('string');
        const theirs = new Set([...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]));
        // A "one" form may leave the number out ("keeps the last one").
        if (form === 'one' && values.has('n')) theirs.add('n');
        expect(theirs, `${file}: "${key}" should keep the English's {values}`).toEqual(values);
      }
    }
  });

  // A sentence both the website and the server say must read the same.
  it.each(files)('%s says shared sentences the way the server does', (file) => {
    const server = join(SRC, '..', '..', 'backend', 'arcadarr', 'locales', file);
    const ours = JSON.parse(readFileSync(join(dir, file), 'utf8'));
    const theirs = JSON.parse(readFileSync(server, 'utf8'));
    for (const key of Object.keys(ours).filter((k) => k in theirs)) {
      expect(ours[key], `${file}: "${key}"`).toEqual(theirs[key]);
    }
  });
});

class QuietSocket {
  close() {}
  addEventListener() {}
  removeEventListener() {}
}

function json(body, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

describe('picking a language', () => {
  afterEach(async () => {
    cleanup();
    vi.unstubAllGlobals();
    localStorage.clear();
    resetAuthForTests();
    await setLanguage('en');
  });

  it('changes the pages at once and keeps it on the account', async () => {
    const puts = [];
    let user = { id: 2, username: 'kid', role: 'admin', language: null };
    const routes = {
      '/api/security/status': () => ({ auth_required: true, authenticated: true, user }),
      '/api/system/wizard/state': () => ({ completed: true }),
      '/api/queue': () => ({ items: [] }),
      '/api/platforms': () => [],
      '/api/system/version': () => ({ version: '9.8.7' }),
    };
    vi.stubGlobal('WebSocket', QuietSocket);
    vi.stubGlobal('fetch', vi.fn(async (url, init = {}) => {
      const path = String(url).split('?')[0];
      if (init.method === 'PUT' && path === '/api/users/me/language') {
        const { language } = JSON.parse(init.body);
        puts.push(language);
        user = { ...user, language };
        return json({ language, saved: true });
      }
      const route = routes[path];
      return route ? json(route()) : json(null, 404);
    }));
    render(
      <MemoryRouter initialEntries={['/account']}>
        <App />
      </MemoryRouter>,
    );
    fireEvent.click(await screen.findByRole('button', { name: 'Account' }));
    fireEvent.click(within(screen.getByRole('menu')).getByRole('menuitemradio', { name: 'Español' }));
    expect(await screen.findByRole('heading', { name: 'Mi cuenta' })).toBeTruthy();
    expect(currentLanguage()).toBe('es');
    expect(puts).toEqual(['es']);
    expect(screen.getAllByText(/TRANSLATING\.md/).length).toBeGreaterThan(0);
  });

  it('opens in the language kept on the account', async () => {
    vi.stubGlobal('WebSocket', QuietSocket);
    vi.stubGlobal('fetch', vi.fn(async (url) => {
      const path = String(url).split('?')[0];
      const routes = {
        '/api/security/status': { auth_required: true, authenticated: true, user: { id: 2, username: 'kid', role: 'admin', language: 'fr' } },
        '/api/system/wizard/state': { completed: true },
        '/api/queue': { items: [] },
        '/api/platforms': [],
      };
      return path in routes ? json(routes[path]) : json(null, 404);
    }));
    render(
      <MemoryRouter initialEntries={['/account']}>
        <App />
      </MemoryRouter>,
    );
    await screen.findByRole('heading', { name: 'Mon compte' });
    expect(currentLanguage()).toBe('fr');
  });
});
