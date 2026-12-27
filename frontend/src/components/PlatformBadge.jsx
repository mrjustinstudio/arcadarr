export default function PlatformBadge({ platform }) {
  if (!platform) return null;
  return (
    <span
      className="inline-block px-1.5 py-0.5 text-[10px] font-mono uppercase tracking-wider rounded-sm"
      style={{
        background: 'var(--color-surface-2)',
        color: 'var(--color-ink-dim)',
        border: '1px solid var(--color-line)',
      }}
    >
      {platform}
    </span>
  );
}
