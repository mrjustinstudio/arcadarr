import { useFetch } from '../useFetch.js';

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
  const lines = (body ?? '').split('\n').filter((l) => !l.startsWith('#'));
  let total = 0;
  for (const line of lines) {
    if (!line.startsWith(name)) continue;
    const m = line.match(/\}?\s+([\d.]+)$/) ?? line.match(/\s+([\d.]+)$/);
    if (m) total += Number.parseFloat(m[1]);
  }
  return total;
}

export default function Dashboard() {
  const { data: games } = useFetch('/api/games?limit=1000');
  const { data: wanted } = useFetch('/api/wanted');
  const { data: platforms } = useFetch('/api/platforms');
  const { data: health } = useFetch('/api/system/health');
  const { data: metricsBody } = useFetch('/metrics');

  const totalGames = games?.length ?? 0;
  const wantedCount = wanted?.length ?? 0;
  const platformCount = platforms?.length ?? 0;
  const librarySize = parseMetric(metricsBody, 'arcadarr_library_size_bytes');

  const dbOk = health?.checks?.db_write?.ok;
  const diskFree = health?.checks?.disk_space?.free_bytes;
  const lowSpace = health?.checks?.disk_space?.low_space;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-2xl tracking-wider">Dashboard</h1>
        <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
          Library snapshot · {new Date().toISOString().slice(0, 10)}
        </p>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <Stat label="Games" value={totalGames} accent />
        <Stat label="Wanted" value={wantedCount} />
        <Stat label="Platforms" value={platformCount} />
        <Stat label="Library size" value={formatBytes(librarySize)} />
      </div>

      <section className="surface rounded-lg p-4">
        <h2 className="font-mono text-[11px] uppercase tracking-wider mb-3"
            style={{ color: 'var(--color-ink-dim)' }}>
          System health
        </h2>
        <div className="grid grid-cols-2 md:grid-cols-3 gap-3 text-sm">
          <Health label="Status" value={health?.status ?? '—'}
                  good={health?.status === 'ok'} />
          <Health label="DB write" value={dbOk ? 'ok' : 'failing'}
                  good={dbOk} />
          <Health
            label="Disk free"
            value={diskFree ? formatBytes(diskFree) : '—'}
            good={!lowSpace}
            warn={lowSpace}
          />
        </div>
      </section>

      <section className="surface rounded-lg p-4">
        <h2 className="font-mono text-[11px] uppercase tracking-wider mb-3"
            style={{ color: 'var(--color-ink-dim)' }}>
          Recently added
        </h2>
        {totalGames === 0 ? (
          <div className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
            Nothing in the library yet. Use the search bar in the topbar to add games.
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
  const color = warn ? '#f59e0b' : good ? '#22c55e' : '#ef4444';
  return (
    <div className="flex items-center justify-between">
      <span style={{ color: 'var(--color-ink-dim)' }} className="font-mono text-xs">
        {label}
      </span>
      <span className="font-mono text-xs" style={{ color }}>{value}</span>
    </div>
  );
}
