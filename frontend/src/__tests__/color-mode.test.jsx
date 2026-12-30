import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';

import {
  COLOR_MODES,
  applyColorMode,
  readStoredColorMode,
  resolveColorMode,
  useColorMode,
  watchSystemColorMode,
} from '../colorMode.js';

const read = (p) => readFileSync(resolve(process.cwd(), p), 'utf8');

let prefersLight = false;
let listeners = [];

beforeEach(() => {
  localStorage.clear();
  prefersLight = false;
  listeners = [];
  vi.stubGlobal('matchMedia', (q) => ({
    media: q,
    get matches() { return q.includes('light') && prefersLight; },
    addEventListener: (_e, fn) => listeners.push(fn),
    removeEventListener: () => {},
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function Picker() {
  const [mode, setMode] = useColorMode();
  return COLOR_MODES.map((m) => (
    <button key={m.id} aria-pressed={m.id === mode} onClick={() => setMode(m.id)}>{m.label}</button>
  ));
}

describe('light or dark', () => {
  it('follows the device by default', () => {
    expect(readStoredColorMode()).toBe('system');
    expect(resolveColorMode('system', true)).toBe('light');
    expect(resolveColorMode('system', false)).toBe('dark');
    prefersLight = true;
    expect(applyColorMode()).toBe('light');
    expect(document.documentElement.dataset.mode).toBe('light');
    expect(document.documentElement.dataset.colorMode).toBe('system');
  });

  it('a choice of Light or Dark wins over the device and is saved', () => {
    prefersLight = true;
    render(<Picker />);
    fireEvent.click(screen.getByRole('button', { name: 'Dark' }));
    expect(document.documentElement.dataset.mode).toBe('dark');
    expect(localStorage.getItem('arcadarr-color-mode')).toBe('dark');
    fireEvent.click(screen.getByRole('button', { name: 'Light' }));
    expect(document.documentElement.dataset.mode).toBe('light');
    expect(document.documentElement.style.colorScheme).toBe('light');
  });

  it('System changes with the device while the page is open', () => {
    applyColorMode('system');
    watchSystemColorMode();
    expect(document.documentElement.dataset.mode).toBe('dark');
    prefersLight = true;
    act(() => listeners.forEach((fn) => fn()));
    expect(document.documentElement.dataset.mode).toBe('light');
  });

  it('an unknown saved value falls back to System', () => {
    localStorage.setItem('arcadarr-color-mode', 'sepia');
    expect(readStoredColorMode()).toBe('system');
  });

  it('every theme has a palette for the other mode', () => {
    const css = read('src/themes/modes.css');
    for (const id of ['arcade', 'cartridge', 'ghost', 'atari', 'vapor']) {
      expect(css).toContain(`html[data-mode='light'][data-theme='${id}']`);
    }
    expect(css).toContain(`html[data-mode='dark'][data-theme='playstation']`);
    expect(read('src/main.jsx')).toContain("import './themes/modes.css'");
  });

  it('status colours come from the theme, not fixed values', () => {
    const index = read('src/index.css');
    for (const name of ['ok', 'bad', 'warn', 'info', 'busy']) {
      expect(index).toContain(`--color-${name}:`);
    }
    for (const file of ['components/VerificationBadge.jsx', 'pages/History.jsx', 'pages/Audit.jsx',
      'pages/Dashboard.jsx', 'pages/Settings.jsx', 'pages/Logs.jsx']) {
      expect(read(`src/${file}`)).not.toMatch(/#(ef4444|22c55e|f59e0b|dc2626|d97706|eab308)\b/i);
    }
  });
});
