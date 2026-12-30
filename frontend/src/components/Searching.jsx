import { SLOW_WORDS, searchingFor, useSlow } from '../searching.js';
import { t } from '../i18n.js';

// What every search shows while it runs, the same way in all our apps: a
// spinner and "Searching…", pulsing placeholders shaped like the results,
// and a line after 8 seconds. With reduced motion on, nothing moves but the
// words stay.

export function Spinner({ className = 'size-3' }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" aria-hidden="true" className={`${className} shrink-0 motion-safe:animate-spin`}>
      <circle cx="12" cy="12" r="9" stroke="currentColor" strokeWidth="3" className="opacity-25" />
      <path d="M21 12a9 9 0 0 0-9-9" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
    </svg>
  );
}

// A spinner beside the words, for inside a button or next to a search box.
export function Working({ children = t('Searching…') }) {
  return (
    <span className="inline-flex items-center justify-center gap-1.5">
      <Spinner />
      {children}
    </span>
  );
}

const Bar = ({ className }) => (
  <div className={`rounded-sm ${className}`} style={{ background: 'var(--color-line)' }} />
);

// Grey lines shaped like the results: `cover` adds the little box art.
export function GreyRows({ count = 4, cover = false }) {
  return (
    <div aria-hidden="true" data-testid="searching" className="motion-safe:animate-pulse">
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="flex items-center gap-3 p-3">
          {cover && <Bar className="h-14 w-10 shrink-0" />}
          <div className="min-w-0 flex-1 space-y-2">
            <Bar className={`h-4 ${i % 2 ? 'w-3/5' : 'w-4/5'}`} />
            <Bar className="h-3 w-2/5" />
          </div>
        </div>
      ))}
    </div>
  );
}

// Which search is running (`words`, when words were typed) and the 8-second
// line, also for screen readers. Keep it on the page while nothing runs, so screen readers notice when the
// words arrive. `searching` names the search (what was asked for); null when
// none runs.
export function SearchSays({ searching, words, className = '' }) {
  const slow = useSlow(searching);
  return (
    <div aria-live="polite">
      {searching && !words && <span className="sr-only">{t('Searching')}</span>}
      {searching && words && (
        <p className={`text-xs wrap-anywhere ${className}`} style={{ color: 'var(--color-ink)' }}>{searchingFor(words)}</p>
      )}
      {searching && slow && (
        <p className={`text-xs ${className}`} style={{ color: 'var(--color-ink)' }}>{t(SLOW_WORDS)}</p>
      )}
    </div>
  );
}
