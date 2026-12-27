import { useEffect, useState } from 'react';

// The reading font (Settings → Appearance), saved per browser. "Standard"
// (the default) is the device's own font, as in Bindarr and Requestarr, for
// headings too. The others swap the body text and the small mono labels for
// fonts made to be read and keep the theme's display font for headings;
// "Arcade" is each theme's own fonts. The ARCADARR wordmark always keeps the
// theme's display font. The fonts ship with Arcadarr (see main.jsx): nothing
// loads from Google or any other site.
export const FONTS = [
  {
    id: 'system',
    label: 'Standard',
    blurb: "Your device's own font, as in Bindarr and Requestarr",
    sample: 'ui-sans-serif, system-ui, sans-serif',
  },
  {
    id: 'easy',
    label: 'Easy reading',
    blurb: 'Atkinson Hyperlegible · made to tell letters apart',
    sample: "'Atkinson Hyperlegible', system-ui, sans-serif",
  },
  {
    id: 'clean',
    label: 'Clean',
    blurb: 'Inter · plain and modern',
    sample: "'Inter', system-ui, sans-serif",
  },
  {
    id: 'classic',
    label: 'Classic',
    blurb: 'IBM Plex Sans · calm and even',
    sample: "'IBM Plex Sans', system-ui, sans-serif",
  },
  {
    id: 'lexend',
    label: 'Lexend',
    blurb: 'Wide letters · easy to scan',
    sample: "'Lexend', system-ui, sans-serif",
  },
  {
    id: 'arcade',
    label: 'Arcade',
    blurb: "Each theme's own fonts, the original look",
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
