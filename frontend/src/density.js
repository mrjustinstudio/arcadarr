import { useEffect, useState } from 'react';
import { t } from './i18n.js';

// label and blurb are translated each time they're read.
export const DENSITIES = [
  {
    id: 'compact',
    get label() { return t('Compact'); },
    get blurb() { return t('Tight padding, more content per screen.'); },
  },
  {
    id: 'comfortable',
    get label() { return t('Comfortable'); },
    get blurb() { return t('Default — what every screenshot in the docs uses.'); },
  },
  {
    id: 'spacious',
    get label() { return t('Spacious'); },
    get blurb() { return t('More breathing room, easier on tired eyes.'); },
  },
];

const KEY = 'arcadarr-density';
const DEFAULT = 'comfortable';

function read() {
  try {
    const v = localStorage.getItem(KEY);
    if (v && DENSITIES.some((d) => d.id === v)) return v;
  } catch { /* noop */ }
  return DEFAULT;
}

export function useDensity() {
  const [density, setDensity] = useState(read);
  useEffect(() => {
    document.documentElement.setAttribute('data-density', density);
    try { localStorage.setItem(KEY, density); } catch { /* noop */ }
  }, [density]);
  return [density, setDensity];
}
