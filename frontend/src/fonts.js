import { useEffect, useState } from 'react';
import { t } from './i18n.js';

// The reading font (Settings → Appearance), saved per browser. "Standard"
// (the default) is the device's own font, as in Bindarr and Requestarr, for
// headings too. The others swap the body text and the small mono labels for
// fonts made to be read and keep the theme's display font for headings;
// "Arcade" is each theme's own fonts. The ARCADARR wordmark always keeps the
// theme's display font. The fonts ship with Arcadarr (see main.jsx): nothing
// loads from Google or any other site.
// label and blurb are translated each time they're read; the names of fonts
// (Lexend) and of the Arcade look stay as they are.
export const FONTS = [
  {
    id: 'system',
    get label() { return t('Standard'); },
    get blurb() { return t("Your device's own font, as in Bindarr and Requestarr"); },
    sample: 'ui-sans-serif, system-ui, sans-serif',
  },
  {
    id: 'easy',
    get label() { return t('Easy reading'); },
    get blurb() { return t('Atkinson Hyperlegible · made to tell letters apart'); },
    sample: "'Atkinson Hyperlegible', system-ui, sans-serif",
  },
  {
    id: 'clean',
    get label() { return t('Clean'); },
    get blurb() { return t('Inter · plain and modern'); },
    sample: "'Inter', system-ui, sans-serif",
  },
  {
    id: 'classic',
    get label() { return t('Classic'); },
    get blurb() { return t('IBM Plex Sans · calm and even'); },
    sample: "'IBM Plex Sans', system-ui, sans-serif",
  },
  {
    id: 'lexend',
    label: 'Lexend',
    get blurb() { return t('Wide letters · easy to scan'); },
    sample: "'Lexend', system-ui, sans-serif",
  },
  {
    id: 'arcade',
    label: 'Arcade',
    get blurb() { return t("Each theme's own fonts, the original look"); },
    sample: "'Rajdhani', system-ui, sans-serif",
  },
];

export const DEFAULT_FONT = 'system';
const KEY = 'arcadarr-font';

export function readStoredFont() {
  try {
    const f = localStorage.getItem(KEY);
    if (f && FONTS.some((x) => x.id === f)) return f;
  } catch {
    // ignore
  }
  return DEFAULT_FONT;
}

// Set before the first render so the page doesn't flash in another font.
export function applyFont(font = readStoredFont()) {
  document.documentElement.setAttribute('data-font', font);
}

export function useFont() {
  const [font, setFont] = useState(readStoredFont);
  useEffect(() => {
    applyFont(font);
    try { localStorage.setItem(KEY, font); } catch { /* ignore */ }
  }, [font]);
  return [font, setFont];
}
