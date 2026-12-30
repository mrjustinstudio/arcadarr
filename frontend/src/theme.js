import { useEffect, useState } from 'react';
import { applyColorMode, readStoredColorMode } from './colorMode.js';
import { N } from './i18n.js';

export const THEMES = [
  { id: 'arcade',     label: 'Arcade',      blurb: N('CRT neon · scanlines') },
  { id: 'cartridge',  label: 'Cartridge',   blurb: N('Clean dark · *arr-native') },
  { id: 'ghost',      label: 'Ghost',       blurb: N('Frosted glass · atomic purple') },
  // The ids stay as they were so a saved choice keeps working; the names
  // shown are our own.
  { id: 'playstation',label: 'Gray Disc',   blurb: N('Warm console gray · four button colors') },
  { id: 'atari',      label: 'Woodgrain',   blurb: N('Wood strip · orange') },
  { id: 'vapor',      label: 'Vapor',       blurb: N('Synthwave pink · cyan') },
];

const DEFAULT = 'ghost';
const KEY = 'arcadarr-theme';

function readStoredTheme() {
  try {
    const t = localStorage.getItem(KEY);
    if (t && THEMES.some((x) => x.id === t)) return t;
  } catch {
    // ignore
  }
  return DEFAULT;
}

// Set before the first render so the page doesn't flash in another theme.
export function applyTheme(theme = readStoredTheme()) {
  document.documentElement.setAttribute('data-theme', theme);
}

export function useTheme() {
  const [theme, setTheme] = useState(readStoredTheme);

  useEffect(() => {
    applyTheme(theme);
    try { localStorage.setItem(KEY, theme); } catch { /* ignore */ }
    // The browser bar's colour follows the new theme's background.
    applyColorMode(readStoredColorMode());
  }, [theme]);

  return [theme, setTheme];
}
