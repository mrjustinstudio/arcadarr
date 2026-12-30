import { CalendarDays, Download, Eye, Link2 } from 'lucide-react';
import PageToolbar, { MenuRadio, ToolbarButton, ToolbarMenu } from '../components/PageToolbar.jsx';
import { useState } from 'react';
import { useFetch } from '../useFetch.js';
import EmptyState, { ErrorState, InlinePlaceholder, LoadingShimmer } from '../components/EmptyState.jsx';
import PlatformBadge from '../components/PlatformBadge.jsx';
import { withBase } from '../base.js';
import { t, tp } from '../i18n.js';

function feedUrl() {
  if (typeof window === 'undefined') return '/api/calendar/feed.ics';
  return `${window.location.origin}${withBase('/api/calendar/feed.ics')}`;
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
          <h1 className="font-display text-2xl tracking-wider">{t('Calendar')}</h1>
          <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
            {loading ? (
              <InlinePlaceholder />
            ) : (
              tp(list.length, '{n} entry · next {days} days', '{n} entries · next {days} days', { days })
            )}
          </p>
        </div>
      </div>
      <PageToolbar
        label={t('Calendar')}
        actions={
          <>
            <ToolbarButton
              icon={Link2}
              label={copied ? t('Copied') : t('Copy link')}
              title={t('Copy the calendar feed link: {url}', { url: feedUrl() })}
              onClick={copyFeed}
            />
            <a href={withBase('/api/calendar/feed.ics')} className="toolbar-button" download>
              <Download size={18} aria-hidden="true" />
              <span>{t('Download')}</span>
            </a>
          </>
        }
      >
        <ToolbarMenu icon={Eye} label={t('View')}>
          {[[30, t('Next 30 days')], [90, t('Next 90 days')], [180, t('Next 6 months')], [365, t('Next 1 year')]].map(([n, label]) => (
            <MenuRadio key={n} checked={days === n} onSelect={() => setDays(n)}>{label}</MenuRadio>
          ))}
        </ToolbarMenu>
      </PageToolbar>

      {error && <ErrorState error={error} onRetry={refetch} />}
      {!error && loading && !data && <LoadingShimmer />}
      {!error && !loading && list.length === 0 && (
        <EmptyState
          icon={<CalendarDays size={32} />}
          title={t('Nothing on the calendar')}
          hint={t('Games appear here once their release_date is populated by metadata. Add games via the search bar to start filling in your library.')}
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
