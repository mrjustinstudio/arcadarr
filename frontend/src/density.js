import { useEffect, useState } from 'react';

export const DENSITIES = [
  { id: 'compact',     label: 'Compact',     blurb: 'Tight padding, more content per screen.' },
  { id: 'comfortable', label: 'Comfortable', blurb: 'Default — what every screenshot in the docs uses.' },
  { id: 'spacious',    label: 'Spacious',    blurb: 'More breathing room, easier on tired eyes.' },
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
