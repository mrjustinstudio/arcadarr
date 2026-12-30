// reserve: while the name is still loading, keep the badge's space (hidden),
// so the row doesn't grow when it arrives.
export default function PlatformBadge({ platform, reserve = false }) {
  if (!platform && !reserve) return null;
  return (
    <span
      aria-hidden={platform ? undefined : 'true'}
      className={`inline-block px-1.5 py-0.5 text-[10px] font-mono uppercase tracking-wider rounded-sm${platform ? '' : ' invisible'}`}
      style={{
        background: 'var(--color-surface-2)',
        color: 'var(--color-ink-dim)',
        border: '1px solid var(--color-line)',
      }}
    >
      {platform || '\u00a0'}
    </span>
  );
}
