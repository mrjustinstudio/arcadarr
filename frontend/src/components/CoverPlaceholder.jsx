// What a game without box art shows: a plain cover with the system's name,
// the game's title, and a faint drawing of what it came on. Each system has
// its own tint, mixed into the theme's own colours so the text stays easy
// to read in every theme.
//
// With a screenshot (``shot``) that takes the drawing's place. It's shown
// whole, in its own shape, under the title, so it can't pass for the box.
import { t } from '../i18n.js';

const HANDHELD = new Set([
  'gb', 'gbc', 'gba', 'nds', '3ds', 'psp', 'vita', 'gg', 'lynx', 'ngp', 'ngpc', 'ws', 'wsc', 'gameandwatch', 'switch',
]);
const DISC = new Set([
  'ps1', 'ps2', 'ps3', 'saturn', 'dreamcast', 'megacd', 'pcecd', 'pcfx', 'neogeocd', '3do', 'gamecube', 'wii', 'wiiu',
  'xbox', 'xbox360',
]);
const ARCADE = new Set(['arcade', 'mame']);
const COMPUTER = new Set(['c64', 'atari800', 'zx', 'appleii', 'dos', 'amiga', 'atarist', 'msx', 'scummvm']);

function shape(slug) {
  const s = (slug ?? '').toLowerCase();
  if (HANDHELD.has(s)) return 'handheld';
  if (DISC.has(s)) return 'disc';
  if (ARCADE.has(s)) return 'arcade';
  if (COMPUTER.has(s)) return 'floppy';
  return 'cartridge';
}

// The same system always gets the same tint. These two numbers keep the
// systems with the most games without art well apart.
function hue(text) {
  let h = 13;
  for (const c of text) h = (h * 157 + c.charCodeAt(0)) % 360;
  return h;
}

// Title size as a share of the cover's width: smaller for long titles, and
// small enough that the longest word fits on a line.
function size(title) {
  const longest = Math.max(1, ...title.split(/[\s/-]+/).map((w) => w.length));
  const byLength = title.length <= 18 ? 12 : title.length <= 40 ? 9.5 : 7.5;
  return Math.min(byLength, 115 / longest);
}

const DRAWINGS = {
  cartridge: (
    <>
      <path d="M14 10h72v66a4 4 0 0 1-4 4h-8v10H26V80h-8a4 4 0 0 1-4-4z" />
      <rect x="26" y="22" width="48" height="40" rx="3" />
    </>
  ),
  handheld: (
    <>
      <rect x="20" y="4" width="60" height="92" rx="8" />
      <rect x="28" y="14" width="44" height="36" rx="3" />
      <path d="M36 62v14M29 69h14" />
      <circle cx="64" cy="69" r="5" />
    </>
  ),
  disc: (
    <>
      <circle cx="50" cy="50" r="44" />
      <circle cx="50" cy="50" r="16" />
      <circle cx="50" cy="50" r="6" />
    </>
  ),
  arcade: (
    <>
      <path d="M24 4h52v34l8 14v44H16V52l8-14z" />
      <rect x="32" y="12" width="36" height="24" rx="2" />
      <path d="M36 60V50" />
      <circle cx="58" cy="55" r="3" />
      <circle cx="68" cy="55" r="3" />
    </>
  ),
  floppy: (
    <>
      <path d="M8 8h84v84H8z" />
      <circle cx="50" cy="48" r="13" />
      <path d="M44 72h12v20H44zM92 22h-6v10h6" />
    </>
  ),
};

export default function CoverPlaceholder({ title, system, platformSlug, shot, onShotError }) {
  const name = title?.trim() || '';
  const label = system || platformSlug?.toUpperCase() || '';
  const tint = `hsl(${hue(platformSlug || label)} 70% 50%)`;
  const points = shot ? Math.min(size(name), 9.5) : size(name);
  return (
    <div
      className="cover-blank absolute inset-0 overflow-hidden"
      data-testid="cover-placeholder"
      style={{
        background: `linear-gradient(160deg,
          color-mix(in srgb, ${tint} 26%, var(--color-surface-2)),
          color-mix(in srgb, ${tint} 8%, var(--color-surface-2)))`,
        color: 'var(--color-ink)',
      }}
    >
      {!shot && (
        <svg
          viewBox="0 0 100 100"
          aria-hidden="true"
          className="absolute"
          style={{ width: '72%', right: '-14%', bottom: '-6%', opacity: 0.16 }}
          fill="none"
          stroke="currentColor"
          strokeWidth="3"
          strokeLinejoin="round"
          strokeLinecap="round"
        >
          {DRAWINGS[shape(platformSlug)]}
        </svg>
      )}
      <span className="cover-blank__spine" style={{ background: tint }} aria-hidden="true" />
      <span className="cover-blank__text">
        {label && <span className="cover-blank__system">{label}</span>}
        {name && (
          <span
            className="cover-blank__title font-display"
            style={{
              fontSize: `clamp(10px, ${points.toFixed(1)}cqw, 30px)`,
              ...(shot && { WebkitLineClamp: points > 8 ? 2 : 3 }),
            }}
          >
            {name}
          </span>
        )}
      </span>
      {shot && (
        <img className="cover-blank__shot" src={shot} alt={t('Screenshot')} loading="lazy" onError={onShotError} />
      )}
    </div>
  );
}
