import { useState } from 'react';
import { useFetch } from '../useFetch.js';
import EmptyState, { ErrorState, LoadingShimmer } from '../components/EmptyState.jsx';
import PlatformBadge from '../components/PlatformBadge.jsx';

function feedUrl() {
  if (typeof window === 'undefined') return '/api/calendar/feed.ics';
  return `${window.location.origin}/api/calendar/feed.ics`;
}

export default function Calendar() {
  const [days, setDays] = useState(90);
  const { data, loading, error, refetch } = useFetch(`/api/calendar?days_ahead=${days}`);
  const [copied, setCopied] = useState(false);
  const list = data ?? [];

  function copyFeed() {
    navigator.clipboard?.writeText(feedUrl()).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    });
  }

  return (
    <div>
      <div className="flex items-end justify-between mb-4 gap-3 flex-wrap">
        <div>
          <h1 className="font-display text-2xl tracking-wider">Calendar</h1>
          <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
            {loading ? 'Loading…' : `${list.length} entries · next ${days} days`}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <select
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
            className="px-2 py-1.5 text-xs font-mono rounded-sm surface-2"
            style={{ color: 'var(--color-ink)' }}
          >
            <option value={30}>30 days</option>
            <option value={90}>90 days</option>
            <option value={180}>6 months</option>
            <option value={365}>1 year</option>
          </select>
          <button
            onClick={copyFeed}
            className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
            title={feedUrl()}
          >
            {copied ? 'Copied' : 'Copy ICS link'}
          </button>
          <a
            href="/api/calendar/feed.ics"
            className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
          >
            Download
          </a>
        </div>
      </div>

      {error && <ErrorState error={error} onRetry={refetch} />}
      {!error && loading && !data && <LoadingShimmer />}
      {!error && !loading && list.length === 0 && (
        <EmptyState
          icon="△"
          title="Nothing on the calendar"
          hint="Games appear here once their release_date is populated by metadata. Add games via the search bar to start filling in your library."
        />
      )}

      {list.length > 0 && (
        <div className="surface rounded-lg p-2">
          <ul className="divide-y divider">
            {list.map((c) => (
              <li
                key={`${c.game_id}-${c.release_date}`}
                className="flex items-center gap-4 px-3 py-3"
              >
                <span
                  className="font-mono text-xs w-24 whitespace-nowrap"
                  style={{ color: 'var(--color-ink-dim)' }}
                >
                  {c.release_date}
                </span>
                <span className="flex-1 truncate">{c.title}</span>
                <PlatformBadge platform={c.platform_short_name ?? c.platform_slug} />
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
