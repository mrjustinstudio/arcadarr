import { t } from '../i18n.js';
import { useFetch } from '../useFetch.js';
import { useIsAdmin } from '../useAuth.js';
import { InlinePlaceholder, LoadingShimmer } from '../components/EmptyState.jsx';

function Stat({ label, value, accent }) {
  return (
    <div className="surface rounded-lg p-4 flex flex-col gap-1">
      <div className="font-mono text-[10px] uppercase tracking-wider"
           style={{ color: 'var(--color-ink-dim)' }}>
        {label}
      </div>
      <div className="font-display text-3xl"
           style={{ color: accent ? 'var(--color-accent)' : 'var(--color-ink)' }}>
        {value}
      </div>
    </div>
  );
}

function formatBytes(n) {
  if (!n) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let i = 0; let v = n;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
  return `${v.toFixed(v < 10 ? 1 : 0)} ${units[i]}`;
}

// Pull simple counts from the metrics endpoint by parsing it.
function parseMetric(body, name) {
  const lines = (typeof body === 'string' ? body : '').split('\n').filter((l) => !l.startsWith('#'));
  let total = 0;
  for (const line of lines) {
    if (!line.startsWith(name)) continue;
    const m = line.match(/\}?\s+([\d.]+)$/) ?? line.match(/\s+([\d.]+)$/);
    if (m) total += Number.parseFloat(m[1]);
  }
  return total;
}

export default function Dashboard() {
  const { data: games, error: gamesErr } = useFetch('/api/games?limit=1000');
  const { data: wanted, error: wantedErr } = useFetch('/api/wanted');
  const { data: platforms, error: platformsErr } = useFetch('/api/platforms');
  // System health is for admins (DESIGN-RULES, people side).
  const admin = useIsAdmin();
  const { data: health, error: healthErr } = useFetch(admin ? '/api/system/health' : null);
  const { data: metricsBody, error: metricsErr } = useFetch('/metrics');
  // A number still on its way pulses; one that failed shows a dash.
  const pending = (err, width = '3rem') =>
    err ? '—' : <InlinePlaceholder width={width} />;
  const checking = !health && !healthErr;

  const totalGames = games?.length ?? 0;
  const wantedCount = wanted?.length ?? 0;
  const platformCount = platforms?.length ?? 0;
  const librarySize = parseMetric(metricsBody, 'arcadarr_library_size_bytes');

  const dbOk = health?.checks?.db_write?.ok;
  const diskFree = health?.checks?.disk_space?.free_bytes;
  const lowSpace = health?.checks?.disk_space?.low_space;
  const lib = health?.checks?.library;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-2xl tracking-wider">{t('Dashboard')}</h1>
        <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
          {t('Library snapshot · {date}', { date: new Date().toISOString().slice(0, 10) })}
        </p>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        {/* Placeholders until each number arrives, never a "0" that isn't true. */}
        <Stat label={t('Games')} value={games ? totalGames : pending(gamesErr)} accent />
        <Stat label={t('Wanted')} value={wanted ? wantedCount : pending(wantedErr)} />
        <Stat label={t('Platforms')} value={platforms ? platformCount : pending(platformsErr)} />
        <Stat label={t('Library size')} value={metricsBody ? formatBytes(librarySize) : pending(metricsErr, '4rem')} />
      </div>

      {admin && (
      <section className="surface rounded-lg p-4">
        <h2 className="font-mono text-[11px] uppercase tracking-wider mb-3"
            style={{ color: 'var(--color-ink-dim)' }}>
          {t('System health')}
        </h2>
        <div className="grid grid-cols-2 md:grid-cols-3 gap-3 text-sm">
          <Health label={t('Status')} value={checking ? t('Checking…') : health?.status ?? t('failing')}
                  good={health?.status === 'ok'} />
          <Health label={t('DB write')} value={checking ? t('Checking…') : dbOk ? t('ok') : t('failing')}
                  good={dbOk} />
          <Health
            label={t('Disk free')}
            value={checking ? t('Checking…') : diskFree ? formatBytes(diskFree) : '—'}
            good={!lowSpace}
            warn={lowSpace}
          />
          {lib?.path && (
            <Health
              label={t('Library')}
              value={lib.ok ? (lib.read_only ? t('read-only') : t('ok')) : t('failing')}
              good={lib.ok}
            />
          )}
        </div>
        {lib?.path && !lib.ok && (
          <p className="font-mono text-xs mt-3" role="alert" style={{ color: 'var(--color-bad)' }}>
            {lib.message}
          </p>
        )}
      </section>
      )}

      <section className="surface rounded-lg p-4">
        <h2 className="font-mono text-[11px] uppercase tracking-wider mb-3"
            style={{ color: 'var(--color-ink-dim)' }}>
          {t('Recently added')}
        </h2>
        {!games && !gamesErr ? (
          <LoadingShimmer count={3} />
        ) : totalGames === 0 ? (
          <div className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
            {t('Nothing in the library yet. Use the search bar in the topbar to add games.')}
          </div>
        ) : (
          <ul className="divide-y divider">
            {[...(games ?? [])]
              .sort((a, b) => (b.added_at ?? '').localeCompare(a.added_at ?? ''))
              .slice(0, 5)
              .map((g) => (
                <li key={g.id} className="py-2 flex items-center justify-between text-sm">
                  <span className="truncate">{g.title}</span>
                  <span className="font-mono text-[10px]"
                        style={{ color: 'var(--color-ink-dim)' }}>
                    {g.added_at?.slice(0, 10)}
                  </span>
                </li>
              ))}
          </ul>
        )}
      </section>
    </div>
  );
}

function Health({ label, value, good, warn }) {
  const color = value === t('Checking…') ? 'var(--color-ink-dim)' : warn ? 'var(--color-warn)' : good ? 'var(--color-ok)' : 'var(--color-bad)';
  return (
    <div className="flex items-center justify-between">
      <span style={{ color: 'var(--color-ink-dim)' }} className="font-mono text-xs">
        {label}
      </span>
      <span className="font-mono text-xs" style={{ color }}>{value}</span>
    </div>
  );
}
