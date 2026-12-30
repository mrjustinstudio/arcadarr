import { useEffect, useState } from 'react';
import { t } from './i18n.js';

// Light or dark (Settings → Appearance), saved per browser. "System" (the
// default) follows the device's own setting and changes with it. Every
// theme has a light and a dark palette; html[data-mode] picks one, and
// html[data-color-mode] keeps the choice itself (system, light or dark).
// label and blurb are translated each time they're read.
export const COLOR_MODES = [
  {
    id: 'system',
    get label() { return t('System'); },
    get blurb() { return t("Follows your device's light or dark setting"); },
  },
  {
    id: 'light',
    get label() { return t('Light'); },
    get blurb() { return t('Light backgrounds, dark text'); },
  },
  {
    id: 'dark',
    get label() { return t('Dark'); },
    get blurb() { return t('Dark backgrounds, light text'); },
  },
];

export const DEFAULT_COLOR_MODE = 'system';
const KEY = 'arcadarr-color-mode';
const QUERY = '(prefers-color-scheme: light)';

export function readStoredColorMode() {
  try {
    const m = localStorage.getItem(KEY);
    if (m && COLOR_MODES.some((x) => x.id === m)) return m;
  } catch {
    // ignore
  }
  return DEFAULT_COLOR_MODE;
}

function systemPrefersLight() {
  try {
    return typeof window.matchMedia === 'function' && window.matchMedia(QUERY).matches;
  } catch {
    return false;
  }
}

export function resolveColorMode(choice, prefersLight = systemPrefersLight()) {
  if (choice === 'light' || choice === 'dark') return choice;
  return prefersLight ? 'light' : 'dark';
}

// Set before the first render so the page doesn't flash in the other mode.
export function applyColorMode(choice = readStoredColorMode()) {
  const root = document.documentElement;
  const mode = resolveColorMode(choice);
  root.setAttribute('data-color-mode', choice);
  root.setAttribute('data-mode', mode);
  // The browser's own controls (scrollbars, date pickers) match.
  root.style.colorScheme = mode;
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) {
    const bg = getComputedStyle(root).getPropertyValue('--color-bg').trim();
    if (bg) meta.setAttribute('content', bg);
  }
  return mode;
}

let listening = false;

// "System" changes with the device: follow it while the page is open.
export function watchSystemColorMode() {
  if (listening || typeof window.matchMedia !== 'function') return;
  const mq = window.matchMedia(QUERY);
  const onChange = () => {
    if (readStoredColorMode() === 'system') applyColorMode('system');
  };
  if (mq.addEventListener) mq.addEventListener('change', onChange);
  else if (mq.addListener) mq.addListener(onChange);
  listening = true;
}

export function useColorMode() {
  const [choice, setChoice] = useState(readStoredColorMode);
  useEffect(() => {
    try { localStorage.setItem(KEY, choice); } catch { /* ignore */ }
    applyColorMode(choice);
  }, [choice]);
  return [choice, setChoice];
}
