// The page states every page shows (DESIGN-RULES A3): loading
// placeholders, empty, not set up, error with Try again, not allowed.
// Toasts are in Toasts.jsx, the confirm dialog in ConfirmDialog.jsx and
// the connection-lost banner in ConnectionBanner.jsx.
import { Inbox } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link } from 'react-router';

import { describeError } from '../api.js';
import { t } from '../i18n.js';

// Empty: a small picture, one sentence of what goes here, and the button
// that fills it.
export default function EmptyState({ icon = <Inbox size={32} />, title, hint, action }) {
  return (
    <div className="surface rounded-lg p-10 flex flex-col items-center justify-center text-center gap-2">
      <div className="flex justify-center" style={{ color: 'var(--color-ink-dim)' }} aria-hidden="true">
        {icon}
      </div>
      <div className="font-display text-lg">{title}</div>
      {hint && (
        <div className="text-sm max-w-md" style={{ color: 'var(--color-ink-dim)' }}>
          {hint}
        </div>
      )}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

// After this long, a placeholder adds "Still working…".
export const STILL_WORKING_MS = 5000;

function useStillWorking() {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setSlow(true), STILL_WORKING_MS);
    return () => clearTimeout(t);
  }, []);
  return slow;
}

// Loading: pulsing shapes in the layout's own form, never the bare word.
// variant: "rows" (lists and tables), "cards" (poster grids), "block"
// (a settings card or a panel of facts).
export function LoadingShimmer({ variant = 'rows', count }) {
  const slow = useStillWorking();
  const n = count ?? (variant === 'cards' ? 12 : variant === 'rows' ? 6 : 4);
  let body;
  if (variant === 'cards') {
    body = (
      <div className="grid gap-3" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(160px, 1fr))' }}>
        {Array.from({ length: n }, (_, i) => (
          <div key={i} className="space-y-2">
            <div className="placeholder-shape" style={{ aspectRatio: '3 / 4', borderRadius: 4 }} />
            <div className="placeholder-shape h-3 w-3/4" />
          </div>
        ))}
      </div>
    );
  } else if (variant === 'block') {
    body = (
      <div className="surface rounded-lg p-4 space-y-3">
        <div className="placeholder-shape h-5 w-1/3" />
        {Array.from({ length: n }, (_, i) => (
          <div key={i} className="placeholder-shape h-3" style={{ width: `${90 - i * 12}%` }} />
        ))}
      </div>
    );
  } else {
    body = (
      <div className="surface rounded-lg divide-y divider">
        {Array.from({ length: n }, (_, i) => (
          <div key={i} className="flex items-center gap-3 px-3 py-3">
            <div className="placeholder-shape h-4 w-4" />
            <div className="placeholder-shape h-3 flex-1" style={{ maxWidth: `${70 - (i % 3) * 15}%` }} />
            <div className="placeholder-shape h-3 w-16" />
          </div>
        ))}
      </div>
    );
  }
  return (
    <div role="status" aria-live="polite" aria-busy="true">
      <span className="sr-only">{t('Loading')}</span>
      {body}
      {slow && (
        <p className="text-sm mt-2" style={{ color: 'var(--color-ink-dim)' }}>
          {t('Still working…')}
        </p>
      )}
    </div>
  );
}

// A short pulsing bar standing in for a line of text (a page's subtitle
// while its numbers load).
export function InlinePlaceholder({ width = '8rem' }) {
  return (
    <span role="status" aria-label={t('Loading')} className="placeholder-shape inline-block align-middle h-3"
          style={{ width }} />
  );
}

// Error: a plain sentence of what went wrong, Try again, and the
// technical text only under "Show details".
export function ErrorState({ error, onRetry, title }) {
  const { sentence, details } = describeError(error);
  return (
    <div role="alert" className="surface rounded-lg p-6 text-center">
      <div className="font-display text-lg mb-1">{title ?? t("This didn't load")}</div>
      <p className="text-sm mb-3" style={{ color: 'var(--color-ink-dim)' }}>{sentence}</p>
      {onRetry && (
        <button type="button" onClick={onRetry} className="btn btn--primary">
          {t('Try again')}
        </button>
      )}
      {details && (
        <details className="mt-3 text-left max-w-xl mx-auto">
          <summary className="text-sm cursor-pointer" style={{ color: 'var(--color-ink-dim)' }}>
            {t('Show details')}
          </summary>
          <pre className="font-mono text-xs mt-2 whitespace-pre-wrap break-words"
               style={{ color: 'var(--color-ink-dim)' }}>{details}</pre>
        </details>
      )}
    </div>
  );
}

// Not set up: grey info styling, never red, and the button that goes
// straight to the settings card that fixes it.
export function NotSetUp({ title, hint, to, actionLabel = t('Set up') }) {
  return (
    <div className="surface rounded-lg p-6 flex flex-col items-center text-center gap-2"
         style={{ color: 'var(--color-ink-dim)' }}>
      <div className="font-display text-lg" style={{ color: 'var(--color-ink)' }}>{title}</div>
      {hint && <p className="text-sm max-w-md">{hint}</p>}
      {to && (
        <Link to={to} className="btn btn--primary mt-1">
          {actionLabel}
        </Link>
      )}
    </div>
  );
}

// Not allowed: says so, with a way home. No silent redirect.
export function NotAllowed({ message = t('Only admins can open this page.') }) {
  return (
    <div role="alert" className="surface rounded-lg p-6 flex flex-col items-center text-center gap-2">
      <div className="font-display text-lg">{t('Not allowed')}</div>
      <p className="text-sm" style={{ color: 'var(--color-ink-dim)' }}>{message}</p>
      <Link to="/" className="btn mt-1">{t('Go to the dashboard')}</Link>
    </div>
  );
}
