import { describe, it, expect, afterEach } from 'vitest';
import { render, cleanup, fireEvent, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';

import GameCard from '../components/GameCard.jsx';

afterEach(cleanup);

function card(game) {
  return render(
    <MemoryRouter>
      <GameCard game={{ id: 7, title: 'Super Metroid', platform: 'SNES', monitored: false, status: 'owned', ...game }} />
    </MemoryRouter>,
  );
}

describe('game card box art', () => {
  it('asks for the cover of a scanned game that has ES-DE art', () => {
    const { container } = card({ cover_url: null, has_cover: true });
    const img = container.querySelector('img');
    expect(img).not.toBeNull();
    expect(img.getAttribute('src')).toBe('/api/games/7/cover');
    expect(img.getAttribute('loading')).toBe('lazy');
  });

  it('shows the placeholder, with no request, when a game has no art', () => {
    const { container } = card({ cover_url: null, has_cover: false });
    expect(container.querySelector('img')).toBeNull();
  });

  it('puts the title and the system on the placeholder', () => {
    card({ title: 'Boulder Dash', platform: 'C64', platform_name: 'Commodore 64', platform_slug: 'c64' });
    const cover = within(screen.getByTestId('cover-placeholder'));
    expect(cover.getByText('Boulder Dash')).toBeDefined();
    expect(cover.getByText('Commodore 64')).toBeDefined();
  });

  it('puts a screenshot on the placeholder, under the title, until there is a cover', () => {
    const { container, rerender } = card({ has_cover: false, has_screenshot: true });
    const blank = screen.getByTestId('cover-placeholder');
    const shot = within(blank).getByAltText('Screenshot');
    expect(shot.getAttribute('src')).toBe('/api/games/7/screenshot');
    expect(shot.getAttribute('loading')).toBe('lazy');
    expect(blank.textContent).toContain('Super Metroid');
    expect(container.querySelectorAll('img')).toHaveLength(1);

    rerender(
      <MemoryRouter>
        <GameCard game={{ id: 7, title: 'Super Metroid', platform: 'SNES', has_cover: true, has_screenshot: false }} />
      </MemoryRouter>,
    );
    expect(screen.queryByTestId('cover-placeholder')).toBeNull();
    expect(container.querySelector('img').getAttribute('src')).toBe('/api/games/7/cover');
  });

  it('shows the plain placeholder when the screenshot does not load', () => {
    const { container } = card({ has_cover: false, has_screenshot: true });
    fireEvent.error(container.querySelector('img'));
    expect(container.querySelector('img')).toBeNull();
    expect(screen.getByTestId('cover-placeholder').textContent).toContain('Super Metroid');
  });

  it('shows the placeholder when no cover loads, after trying the one online', () => {
    const url = 'https://images.igdb.com/x.jpg';
    const { container } = card({ cover_url: url, cover: url, has_cover: true });
    fireEvent.error(container.querySelector('img'));
    // The one online comes through Arcadarr, never straight from the site.
    expect(container.querySelector('img').getAttribute('src')).toBe(`/api/covers?url=${encodeURIComponent(url)}`);
    fireEvent.error(container.querySelector('img'));
    expect(container.querySelector('img')).toBeNull();
    expect(screen.getByTestId('cover-placeholder').textContent).toContain('Super Metroid');
  });
});

describe('game card disc label', () => {
  it('says how many discs a multi-disc game has', () => {
    card({ disc_count: 3 });
    expect(screen.getByText('3 discs')).toBeDefined();
  });

  it('shows no label on a single-disc game', () => {
    card({ disc_count: null });
    expect(screen.queryByText(/discs/)).toBeNull();
  });
});
