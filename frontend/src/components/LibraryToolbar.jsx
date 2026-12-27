export default function LibraryToolbar({
  sort = 'title',
  onSortChange,
  view = 'grid',
  onViewChange,
  filters = [],
  onFilterToggle,
}) {
  return (
    <div className="flex flex-wrap items-center gap-2 mb-4">
      <select
        value={sort}
        onChange={(e) => onSortChange?.(e.target.value)}
        className="px-2 py-1.5 text-xs font-mono rounded-sm surface-2"
        style={{ color: 'var(--color-ink)' }}
      >
        <option value="title">Title</option>
        <option value="added">Added</option>
        <option value="released">Released</option>
        <option value="size">Size</option>
        <option value="quality">Quality</option>
      </select>
      <div className="flex gap-1">
        {filters.map((f) => (
          <button
            key={f.id}
            onClick={() => onFilterToggle?.(f.id)}
            className="px-2 py-1.5 text-xs font-mono uppercase tracking-wider rounded-sm"
            style={{
              background: f.active ? 'var(--color-accent)' : 'transparent',
              color: f.active ? 'var(--color-bg)' : 'var(--color-ink-dim)',
              border: '1px solid var(--color-line)',
            }}
          >
            {f.label}
          </button>
        ))}
      </div>
      <div className="flex-1" />
      <div className="flex">
        {['grid', 'list'].map((v) => (
          <button
            key={v}
            onClick={() => onViewChange?.(v)}
            className="px-2 py-1.5 text-xs font-mono uppercase"
            style={{
              background: v === view ? 'var(--color-surface-2)' : 'transparent',
              color: v === view ? 'var(--color-ink)' : 'var(--color-ink-dim)',
              border: '1px solid var(--color-line)',
            }}
          >
            {v}
          </button>
        ))}
      </div>
    </div>
  );
}
