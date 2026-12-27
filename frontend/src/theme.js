import { useEffect, useState } from 'react';

export const THEMES = [
  { id: 'arcade',     label: 'Arcade',      blurb: 'CRT neon · scanlines' },
  { id: 'cartridge',  label: 'Cartridge',   blurb: 'Clean dark · *arr-native' },
  { id: 'ghost',      label: 'Ghost',       blurb: 'Frosted glass · atomic purple' },
  // The ids stay as they were so a saved choice keeps working; the names
  // shown are our own.
  { id: 'playstation',label: 'Gray Disc',   blurb: 'Warm console gray · four button colors' },
  { id: 'atari',      label: 'Woodgrain',   blurb: 'Wood strip · orange' },
  { id: 'vapor',      label: 'Vapor',       blurb: 'Synthwave pink · cyan' },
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

export function useTheme() {
  const [theme, setTheme] = useState(readStoredTheme);

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
    try { localStorage.setItem(KEY, theme); } catch { /* ignore */ }
  }, [theme]);

  return [theme, setTheme];
}
