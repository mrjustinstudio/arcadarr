// "3 discs" on a game with several discs (a .m3u folder or Disc 1/2/3
// files); nothing on a single-disc game.
import { t, tp } from '../i18n.js';

export default function DiscBadge({ count }) {
  if (!count || count < 2) return null;
  return (
    <span
      className="inline-block px-1.5 py-0.5 text-[10px] font-mono uppercase tracking-wider rounded-sm"
      title={t('Multi-disc game')}
      style={{
        background: 'var(--color-surface-2)',
        color: 'var(--color-accent)',
        border: '1px solid var(--color-line)',
      }}
    >
      {tp(count, '{n} disc', '{n} discs')}
    </span>
  );
}
