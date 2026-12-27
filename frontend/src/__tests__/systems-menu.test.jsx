import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, fireEvent, cleanup, within, waitFor } from '@testing-library/react';
import { MemoryRouter, useLocation } from 'react-router';
import { axe, toHaveNoViolations } from 'jest-axe';

import SystemsMenu from '../components/SystemsMenu.jsx';
import { best, byMaker, finds, listed, step } from '../systems.js';

expect.extend(toHaveNoViolations);

const system = (slug, name, short_name, manufacturer, game_count = 1, enabled = true) =>
  ({ id: slug, slug, name, short_name, manufacturer, game_count, enabled });

const SYSTEMS = [
  system('appleii', 'Apple II', 'A2', 'Apple', 928),
  system('a2600', 'Atari 2600', '2600', 'Atari', 600),
  system('atarist', 'Atari ST', 'ST', 'Atari', 149),
  system('dos', 'DOS', 'DOS', 'Various', 741),
  system('gb', 'Game Boy', 'GB', 'Nintendo', 1000),
  system('intellivision', 'Intellivision', 'INTV', 'Mattel', 120),
  system('megacd', 'Mega-CD / Sega CD', 'CD', 'Sega', 200),
  system('md', 'Mega Drive / Genesis', 'MD', 'Sega', 900),
  system('n64', 'Nintendo 64', 'N64', 'Nintendo', 0),
  system('nes', 'Nintendo Entertainment System', 'NES', 'Nintendo', 800),
  system('snes', 'Super Nintendo Entertainment System', 'SNES', 'Nintendo', 1),
  system('wii', 'Wii', 'Wii', 'Nintendo', 90, false),
];

function Where() {
  const { pathname, search } = useLocation();
  return <output data-testid="where">{pathname + search}</output>;
}

async function show(at = '/games', systems = SYSTEMS) {
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(systems), {
    status: 200, headers: { 'Content-Type': 'application/json' },
  })));
  const page = render(
    <MemoryRouter initialEntries={[at]}>
      <SystemsMenu />
      <Where />
    </MemoryRouter>,
  );
  await waitFor(() => expect(fetch).toHaveBeenCalled());
  return page;
}

const button = () => screen.findByRole('button', { name: /^Systems/ });
async function openMenu() {
  const b = await button();
  fireEvent.click(b);
  const panel = screen.getByRole('dialog', { name: 'Systems' });
  return { b, panel, box: within(panel).getByRole('searchbox', { name: 'Find a system' }) };
}
const where = () => screen.getByTestId('where').textContent;
const key = (k, options) => fireEvent.keyDown(document.activeElement, { key: k, ...options });
const names = (panel) => within(panel).queryAllByRole('link').map((a) => a.textContent);

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  document.body.style.overflow = '';
});

describe('the Systems button', () => {
  it('shows the current choice, and the cross clears it', async () => {
    await show('/games?platform=md');
    expect((await button()).textContent).toBe('SystemsMega Drive / Genesis');
    fireEvent.click(screen.getByRole('button', { name: 'Clear Mega Drive / Genesis, show all systems' }));
    expect(where()).toBe('/games');
    expect((await button()).textContent).toBe('SystemsAll systems');
    expect(screen.queryByRole('button', { name: /^Clear/ })).toBeNull();
  });

  it('has a short name ready for phones when the full one is long', async () => {
    await show('/games?platform=snes');
    const [short, full] = (await button()).querySelectorAll('span.truncate');
    expect([short.textContent, full.textContent]).toEqual(['SNES', 'Super Nintendo Entertainment System']);
  });

  it('has nothing chosen away from the Games page', async () => {
    await show('/wanted');
    expect((await button()).textContent).toBe('SystemsChoose a system');
    const { panel } = await openMenu();
    expect(panel.querySelector('[aria-current]')).toBeNull();
  });

  it('still names a system that has no games or is switched off', async () => {
    await show('/games?platform=wii');
    expect((await button()).textContent).toBe('SystemsWii');
  });

  it('stays away when no system has games', async () => {
    await show('/games', [system('snes', 'Super Nintendo', 'SNES', 'Nintendo', 0)]);
    expect(screen.queryByRole('button')).toBeNull();
  });
});

describe('the Systems panel', () => {
  it('lists All systems first, then every system with games by maker, with its count', async () => {
    await show('/games?platform=snes');
    const { b, panel, box } = await openMenu();
    expect(b.getAttribute('aria-expanded')).toBe('true');
    expect(document.activeElement).toBe(box);
    expect(within(panel).getAllByRole('heading').map((h) => h.textContent))
      .toEqual(['Atari', 'Nintendo', 'Sega', 'Other makers']);
    expect(names(panel)).toEqual([
      'All systems5,439 games',
      'Atari 2600600 games',
      'Atari ST149 games',
      'Game Boy1,000 games',
      'Nintendo Entertainment System800 games',
      'Super Nintendo Entertainment System1 game',
      'Mega Drive / Genesis900 games',
      'Mega-CD / Sega CD200 games',
      'Apple II928 games',
      'DOS741 games',
      'Intellivision · Mattel120 games',
    ]);
    const on = panel.querySelectorAll('[aria-current="page"]');
    expect([...on].map((a) => a.getAttribute('href'))).toEqual(['/games?platform=snes']);
    expect(on[0].querySelector('svg')).not.toBeNull(); // the tick
    expect(await axe(document.body)).toHaveNoViolations();
  });

  it('opens the library filtered to the one chosen, and closes', async () => {
    await show('/wanted');
    const { b, panel } = await openMenu();
    expect(document.body.style.overflow).toBe('hidden');
    fireEvent.click(within(panel).getByRole('link', { name: /^Atari ST/ }));
    expect(where()).toBe('/games?platform=atarist');
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(document.body.style.overflow).toBe('');
    expect(document.activeElement).toBe(b);
  });

  it('closes when the one already chosen is picked again', async () => {
    await show('/games?platform=gb');
    const { panel } = await openMenu();
    fireEvent.click(within(panel).getByRole('link', { name: /^Game Boy/ }));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('filters while typing, and Enter opens the best match', async () => {
    await show();
    const { panel, box } = await openMenu();
    fireEvent.change(box, { target: { value: 'nes' } });
    // Genesis and SNES have "nes" in them too; the NES is the one meant.
    expect(names(panel)).toHaveLength(3);
    expect(within(panel).getByText('3 systems. Enter opens Nintendo Entertainment System.')).toBeDefined();
    key('Enter');
    expect(where()).toBe('/games?platform=nes');
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('says so when nothing matches, and Enter then does nothing', async () => {
    await show();
    const { panel, box } = await openMenu();
    fireEvent.change(box, { target: { value: 'toaster' } });
    expect(within(panel).getByText('No system matches “toaster”.')).toBeDefined();
    key('Enter');
    expect(where()).toBe('/games');
    expect(screen.getByRole('dialog')).toBeDefined();
  });

  it('works with the arrow keys, Escape and typing on a system', async () => {
    await show();
    const { b, panel, box } = await openMenu();
    const all = within(panel).getAllByRole('link');
    key('ArrowDown');
    expect(document.activeElement).toBe(all[0]);
    key('ArrowDown');
    key('ArrowDown');
    expect(document.activeElement).toBe(all[2]);
    key('End');
    expect(document.activeElement).toBe(all[all.length - 1]);
    key('ArrowDown'); // nothing below the last one
    expect(document.activeElement).toBe(all[all.length - 1]);
    key('Home');
    key('ArrowUp'); // above the first one is the box
    expect(document.activeElement).toBe(box);
    key('ArrowDown');
    key('g');
    expect(document.activeElement).toBe(box);
    key('Escape');
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(document.activeElement).toBe(b);
  });

  it('keeps Tab inside while open', async () => {
    await show();
    const { panel, box } = await openMenu();
    const all = within(panel).getAllByRole('link');
    key('Tab', { shiftKey: true }); // from the box, the first stop
    expect(document.activeElement).toBe(all[all.length - 1]);
    key('Tab');
    expect(document.activeElement).toBe(box);
  });

  it('closes with the cross and with a click outside', async () => {
    await show();
    const { panel } = await openMenu();
    fireEvent.click(within(panel).getByRole('button', { name: 'Close' }));
    expect(screen.queryByRole('dialog')).toBeNull();
    await openMenu();
    fireEvent.click(screen.getByTestId('systems-backdrop'));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it("doesn't bring up the keyboard on a phone", async () => {
    vi.stubGlobal('matchMedia', (query) => ({ matches: query.includes('max-width: 767px') }));
    await show();
    const { panel } = await openMenu();
    expect(document.activeElement).toBe(panel);
    key('ArrowDown');
    expect(document.activeElement).toBe(within(panel).getAllByRole('link')[0]);
  });

  it('asks for the counts again each time it opens', async () => {
    await show();
    await button();
    const before = fetch.mock.calls.length;
    await openMenu();
    expect(fetch.mock.calls.length).toBe(before + 1);
  });
});

describe('the rules behind it', () => {
  const all = listed(SYSTEMS);
  const found = (text) => all.filter((p) => finds(p, text)).map((p) => p.slug);

  it('lists systems that are on and have games', () => {
    expect(all.map((p) => p.slug)).not.toContain('n64');
    expect(all.map((p) => p.slug)).not.toContain('wii');
    expect(listed(null)).toEqual([]);
  });

  it('finds a system by name, short name or maker, however it is spaced', () => {
    expect(found('gameboy')).toEqual(['gb']);
    expect(found('game boy')).toEqual(['gb']);
    expect(found('sega cd')).toEqual(['megacd']);
    expect(found('mattel')).toEqual(['intellivision']);
    expect(found('atari st')).toEqual(['atarist']);
    expect(found('')).toHaveLength(all.length);
  });

  it('opens the one typed exactly, then one that starts that way', () => {
    expect(best(all, 'nes').slug).toBe('nes');
    expect(best(all.filter((p) => finds(p, 'mega')), 'mega').slug).toBe('megacd');
    expect(best([], 'x')).toBeNull();
    expect(best(all, ' ')).toBeNull();
  });

  it('puts makers with one system together at the end', () => {
    const groups = byMaker([system('b', 'B', 'B', 'Zenith'), system('a', 'A', 'A', null), ...all]);
    expect(groups.map((g) => g.maker)).toEqual(['Atari', 'Nintendo', 'Sega', 'Other makers']);
    expect(groups[3].items.map((p) => p.name)).toEqual(['A', 'Apple II', 'B', 'DOS', 'Intellivision']);
  });

  it('goes left and right to the nearest row of the next column', () => {
    const at = (left, top, width = 200) => ({ getBoundingClientRect: () => ({ left, top, width, height: 44 }) });
    const wide = at(0, 0, 640);
    const [a1, a2, a3] = [at(0, 60), at(0, 104), at(0, 148)];
    const [b1, b2] = [at(220, 60), at(220, 104)];
    const c1 = at(440, 140);
    const items = [wide, a1, a2, a3, b1, b2, c1];
    expect(step(items, a2, 'ArrowRight')).toBe(b2);
    expect(step(items, a3, 'ArrowRight')).toBe(b2);
    expect(step(items, b1, 'ArrowRight')).toBe(c1);
    expect(step(items, c1, 'ArrowLeft')).toBe(b2);
    expect(step(items, b1, 'ArrowLeft')).toBe(a1);
    expect(step(items, a1, 'ArrowLeft')).toBeUndefined();
    expect(step(items, a3, 'ArrowDown')).toBe(b1);
  });
});
