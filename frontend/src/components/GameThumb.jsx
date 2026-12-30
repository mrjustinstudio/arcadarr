// A small cover for list rows (Overview, Table): the game's own cover when
// it has one, else the drawn placeholder. Same sources as GameCard.
import { useState } from 'react';

import CoverPlaceholder from './CoverPlaceholder.jsx';
import { imageSrc, withBase } from '../base.js';

export default function GameThumb({ game, width = 64 }) {
  const local = game.id && (game.cover_url || game.has_cover) ? withBase(`/api/games/${game.id}/cover`) : null;
  const [broken, setBroken] = useState([]);
  const src = [local, imageSrc(game.cover_url)].find((s) => s && !broken.includes(s));
  return (
    <div className="relative shrink-0 overflow-hidden rounded-md" aria-hidden="true" style={{ width, aspectRatio: '3 / 4', background: 'var(--color-surface-2)' }}>
      {src ? (
        <img src={src} alt="" loading="lazy" className="w-full h-full object-cover"
             onError={() => setBroken((all) => [...all, src])} />
      ) : (
        <CoverPlaceholder platformSlug={game.platform_slug} />
      )}
    </div>
  );
}
