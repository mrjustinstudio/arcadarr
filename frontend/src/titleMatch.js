// Comparing game titles from links (Requestarr's /games?platform=&q=):
// case-insensitive, punctuation and spacing ignored, and a leading "The"
// (or a trailing ", The", as No-Intro writes it) dropped.

export function titleKey(title) {
  let t = String(title ?? '')
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim();
  t = t.replace(/^the\s+/, '').replace(/,\s*the$/, '').replace(/,\s*the(?=\s*[:(-])/, '');
  return t.replace(/&/g, 'and').replace(/[^a-z0-9]+/g, '');
}

// The one game whose title matches ``q`` exactly (by titleKey), or null
// when there are none or several.
export function exactMatch(games, q) {
  const key = titleKey(q);
  if (!key) return null;
  const hits = (games ?? []).filter((g) => titleKey(g.title) === key);
  return hits.length === 1 ? hits[0] : null;
}
