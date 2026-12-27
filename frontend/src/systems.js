// The rules behind the Systems menu: which systems it lists, how they're
// grouped, what typing finds, and where the arrow keys go.

export const OTHER = 'Other makers';

// Systems that are switched on and have games.
export function listed(platforms) {
  return (Array.isArray(platforms) ? platforms : []).filter((p) => p.enabled !== false && p.game_count > 0);
}

// By maker, A to Z. A maker with a single system here (and "Various", which
// isn't a maker) goes under "Other makers" at the end, so the panel isn't
// half headings.
export function byMaker(systems) {
  const sizes = new Map();
  for (const p of systems) sizes.set(p.manufacturer, (sizes.get(p.manufacturer) ?? 0) + 1);
  const groups = new Map();
  for (const p of systems) {
    const own = p.manufacturer && p.manufacturer !== 'Various' && sizes.get(p.manufacturer) > 1;
    const maker = own ? p.manufacturer : OTHER;
    if (!groups.has(maker)) groups.set(maker, []);
    groups.get(maker).push(p);
  }
  const name = (p) => p.name ?? '';
  return [...groups]
    .map(([maker, items]) => ({ maker, items: items.sort((a, b) => name(a).localeCompare(name(b))) }))
    .sort((a, b) => (a.maker === OTHER) - (b.maker === OTHER) || a.maker.localeCompare(b.maker));
}

// Letters and digits only, so "gameboy", "game boy" and "Game Boy" are alike.
const plain = (text) =>
  String(text ?? '').normalize('NFKD').toLowerCase().replace(/[^a-z0-9]+/g, '');

// Every typed word has to be in the system's name, short name or maker:
// "sega cd", "c64", "gameboy" and "mattel" all find what they should.
export function finds(system, text) {
  const words = String(text ?? '').split(/\s+/).map(plain).filter(Boolean);
  const names = [system.name, system.short_name, system.manufacturer, system.slug].map(plain).join('|');
  return words.every((w) => names.includes(w));
}

// The one Enter opens: the system called exactly what was typed ("nes" is
// the NES, not the SNES), then one that starts with it, then the first.
export function best(systems, text) {
  const want = plain(text);
  if (!want) return null;
  const names = (p) => [p.name, p.short_name, p.slug].map(plain);
  return (
    systems.find((p) => names(p).includes(want))
    ?? systems.find((p) => names(p).some((n) => n.startsWith(want)))
    ?? systems[0]
    ?? null
  );
}

// Where an arrow key goes from `at` in a list laid out in columns. Up and
// down follow the list (the end of a column leads to the top of the next);
// left and right go to the nearest row of the column beside it. Undefined
// when there's nothing that way.
export function step(items, at, key) {
  const i = items.indexOf(at);
  if (key === 'Home') return items[0];
  if (key === 'End') return items[items.length - 1];
  if (key === 'ArrowDown') return items[i + 1];
  if (key === 'ArrowUp') return items[i - 1];
  const here = at.getBoundingClientRect();
  const side = key === 'ArrowRight' ? 1 : -1;
  const middle = here.top + here.height / 2;
  let found;
  let nearest = [Infinity, Infinity];
  for (const el of items) {
    const r = el.getBoundingClientRect();
    const across = (r.left - here.left) * side;
    // "All systems" is as wide as the panel: not a column of its own.
    if (across < 8 || r.width > here.width * 1.5) continue;
    const down = Math.abs(r.top + r.height / 2 - middle);
    if (across < nearest[0] - 8 || (across < nearest[0] + 8 && down < nearest[1])) {
      found = el;
      nearest = [across, down];
    }
  }
  return found;
}
