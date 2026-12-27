// Brand mark: the pixel-art "A" — a dark blocky letter on a rounded tile
// with Arcadarr's pink-to-purple gradient. The same artwork is the
// favicon (public/favicon.svg), the site logo and the share graphic, so
// it keeps its own colours instead of following the theme accent.
// Drawn on a 64-unit grid in whole-unit steps, so it stays crisp at 16px.

import { useId } from 'react';

export function LogoMark({ size = 28, className = '' }) {
  // Each mark needs its own gradient id: two logos on one page (sidebar
  // and mobile header) would otherwise share, and fight over, one id.
  const gradientId = `arcadarr-logo-${useId().replace(/:/g, '')}`;
  return (
    <svg
      viewBox="0 0 64 64"
      width={size}
      height={size}
      className={className}
      aria-hidden="true"
      role="img"
    >
      <defs>
        <linearGradient id={gradientId} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#ff3fc0" />
          <stop offset="1" stopColor="#a855f7" />
        </linearGradient>
      </defs>
      <rect width="64" height="64" rx="14" fill={`url(#${gradientId})`} />
      <path
        fill="#0c0c1a"
        d="M26 12h12v6h6v6h6v28h-6V40H20v12h-6V24h6v-6h6zM20 24v10h24V24h-6v-6H26v6z"
      />
    </svg>
  );
}

export default function Logo({ compact = false }) {
  return (
    <div className="flex items-center gap-2 min-w-0">
      <span className="shrink-0">
        <LogoMark size={26} />
      </span>
      {!compact && (
        <span
          className="font-logo font-black tracking-[0.06em] text-sm leading-none truncate"
          style={{ color: 'var(--color-ink)' }}
        >
          ARCADARR
        </span>
      )}
    </div>
  );
}
