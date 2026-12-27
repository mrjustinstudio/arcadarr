export default function EmptyState({ icon = '◈', title, hint, action }) {
  return (
    <div className="surface rounded-lg p-10 flex flex-col items-center justify-center text-center gap-2">
      <div className="font-display text-3xl" style={{ color: 'var(--color-ink-dim)' }}>
        {icon}
      </div>
      <div className="font-display text-lg">{title}</div>
      {hint && (
        <div className="font-mono text-xs max-w-md" style={{ color: 'var(--color-ink-dim)' }}>
          {hint}
        </div>
      )}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

export function LoadingShimmer() {
  return (
    <div className="surface rounded-lg p-10 text-center font-mono text-xs"
         style={{ color: 'var(--color-ink-dim)' }}>
      Loading…
    </div>
  );
}

export function ErrorState({ error, onRetry }) {
  return (
    <div className="surface rounded-lg p-6 text-center">
      <div className="font-display text-lg mb-1">Something went wrong</div>
      <div className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
        {String(error?.message ?? error)}
      </div>
      {onRetry && (
        <button
          onClick={onRetry}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
        >
          Retry
        </button>
      )}
    </div>
  );
}
