import { Bookmark, BookmarkCheck } from 'lucide-react';
import { useState } from 'react';

import CoverPlaceholder from './CoverPlaceholder.jsx';
import DiscBadge from './DiscBadge.jsx';
import PlatformBadge from './PlatformBadge.jsx';
import VerificationBadge from './VerificationBadge.jsx';
import { imageSrc, withBase } from '../base.js';
import { t } from '../i18n.js';

export default function GameCard({
  game,
  onSelect,
  onToggleMonitor,
  selectMode = false,
  selected = false,
  onToggleSelect,
}) {
  // In select-mode the cover-click toggles selection rather than
  // opening the drawer. The monitor / cover-click handlers still
  // exist for non-select-mode.
  function handleCoverClick(e) {
    if (selectMode) {
      e.stopPropagation();
      onToggleSelect?.(game);
      return;
    }
    onSelect?.(game);
  }

  // A cover that won't load gets the placeholder too.
  const local = game.id && (game.cover_url || game.has_cover) ? withBase(`/api/games/${game.id}/cover`) : null;
  const [broken, setBroken] = useState([]);
  const src = [local, imageSrc(game.cover)].find((s) => s && !broken.includes(s));
  const shot = game.id && game.has_screenshot ? withBase(`/api/games/${game.id}/screenshot`) : null;

  return (
    <div
      className="game-card group rounded-lg overflow-hidden surface flex flex-col relative"
      style={{
        minHeight: 240,
        outline: selected ? '2px solid var(--color-accent)' : 'none',
      }}
    >
      {selectMode && (
        <label
          className="absolute top-2 left-2 z-10 cursor-pointer p-1 rounded-sm surface-2"
          style={{ background: 'var(--color-bg)', opacity: 0.85 }}
          onClick={(e) => e.stopPropagation()}
        >
          <input
            type="checkbox"
            checked={selected}
            onChange={() => onToggleSelect?.(game)}
            aria-label={t('Select {title}', { title: game.title })}
          />
        </label>
      )}
      <button
        onClick={handleCoverClick}
        className="block w-full aspect-[3/4] relative overflow-hidden"
        style={{ background: 'var(--color-surface-2)' }}
      >
        {/* Only games with a cover ask for one: a scanned library has
            thousands without, and each would be a wasted request. A scanned
            game's cover can come from ES-DE's media folder (has_cover). */}
        {src ? (
          <img
            src={src}
            loading="lazy"
            alt={game.title}
            onError={() => setBroken((all) => [...all, src])}
            className="w-full h-full object-cover"
          />
        ) : (
          <CoverPlaceholder
            title={game.title}
            system={game.platform_name || game.platform}
            platformSlug={game.platform_slug}
            shot={broken.includes(shot) ? null : shot}
            onShotError={() => setBroken((all) => [...all, shot])}
          />
        )}
        <div className="game-card__scanlines absolute inset-0 pointer-events-none" />
      </button>
      <div className="p-2.5 flex-1 flex flex-col gap-1.5">
        <div className="flex items-center justify-between gap-2">
          <span className="flex items-center gap-1 min-w-0">
            <PlatformBadge platform={game.platform} />
            <DiscBadge count={game.disc_count} />
          </span>
          <button
            onClick={() => onToggleMonitor?.(game)}
            className="admin-only text-base leading-none"
            title={game.monitored ? t('Monitored') : t('Not monitored')}
            aria-label={
              game.monitored
                ? t('Stop monitoring {title}', { title: game.title })
                : t('Monitor {title}', { title: game.title })
            }
            aria-pressed={Boolean(game.monitored)}
            style={{ color: game.monitored ? 'var(--color-accent)' : 'var(--color-ink-dim)' }}
          >
            {game.monitored
              ? <BookmarkCheck size={16} fill="currentColor" stroke="var(--color-bg)" aria-hidden="true" />
              : <Bookmark size={16} aria-hidden="true" />}
          </button>
        </div>
        <div className="font-display text-sm leading-tight line-clamp-2" title={game.title}>
          {game.title}
        </div>
        <div className="mt-auto flex items-center justify-between">
          <span className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
            {game.year ?? '—'} · {game.region ?? '—'}
          </span>
          {game.verification && <VerificationBadge status={game.verification} />}
        </div>
      </div>
    </div>
  );
}
