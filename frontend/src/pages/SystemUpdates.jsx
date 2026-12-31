// System > Updates (DESIGN-RULES A7): every recent version with its notes
// from the GitHub release, "You're on this one", and how to update.
// Arcadarr never updates itself.
import { useFetch } from '../useFetch.js';
import { getJSON } from '../api.js';
import { ErrorState, LoadingShimmer, NotSetUp } from '../components/EmptyState.jsx';
import ReleaseNotes from '../components/ReleaseNotes.jsx';
import { currentLanguage, t } from '../i18n.js';

const GUIDE_URL = 'https://github.com/mrjustinstudio/arcadarr#updating';

function day(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? ''
    : d.toLocaleDateString(currentLanguage() === 'en' ? 'en-US' : currentLanguage(), { year: 'numeric', month: 'short', day: 'numeric' });
}

function HowToUpdate({ latest, external }) {
  return (
    <section className="surface rounded-lg p-4">
      <h2 className="font-display text-lg mb-1">{t('How to update')}</h2>
      <p className="text-sm mb-3" style={{ color: 'var(--color-ink-dim)' }}>
        {external
          ? t("Arcadarr never updates itself, and doesn't back up a Postgres database: back it up with pg_dump before you update its container.")
          : latest
          ? t(
              'Arcadarr never updates itself. Update its container to {version}; the database is backed up by itself before the new version changes it.',
              { version: latest },
            )
          : t(
              'Arcadarr never updates itself. Update its container; the database is backed up by itself before the new version changes it.',
            )}
      </p>
      <p className="text-sm mb-1">{t('With Docker Compose, in the folder with your docker-compose.yml:')}</p>
      <pre className="font-mono text-xs surface-2 rounded-md p-3 overflow-x-auto mb-3">
        {'docker compose pull arcadarr\ndocker compose up -d arcadarr'}
      </pre>
      <p className="text-sm">
        {t('On Unraid, Synology, TrueNAS or CasaOS, update the container from their app. {guide}', {
          guide: (
            <a href={GUIDE_URL} target="_blank" rel="noreferrer" className="underline">
              {t('The updating guide')}
            </a>
          ),
        })}
      </p>
    </section>
  );
}

export default function SystemUpdates() {
  const { data, error, loading, refetch } = useFetch('/api/system/update/releases');
  const refresh = async () => {
    await getJSON('/api/system/update/releases?refresh=true').catch(() => {});
    refetch();
  };

  if (error && !data) return <ErrorState error={error} onRetry={refetch} />;
  if (loading && !data) return <LoadingShimmer variant="block" count={6} />;

  const current = data.current;
  const list = data.releases ?? [];
  // The server marks each release newer than this install ("newer").
  const latest = list[0]?.version;
  const behind = Boolean(list[0]?.newer);

  return (
    <div className="space-y-4">
      <section className="surface rounded-lg p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="font-display text-lg">
            {behind ? t('Arcadarr {version} is out', { version: latest }) : t("You're up to date")}
          </div>
          <p className="text-sm" style={{ color: 'var(--color-ink-dim)' }}>
            {t("You're on {version}.", { version: current })}
            {data.error && ' '}
            {data.error && t("Couldn't reach GitHub just now, so this is the list from before.")}
          </p>
        </div>
        <div className="flex gap-2">
          {data.enabled && (
            <button type="button" className="btn" onClick={refresh}>{t('Refresh')}</button>
          )}
          <a className="btn" href={data.releases_url} target="_blank" rel="noreferrer">
            {t('On GitHub')}
          </a>
        </div>
      </section>

      {behind && <HowToUpdate latest={latest} external={data.external_database} />}

      {!data.enabled ? (
        <NotSetUp
          title={t('The update check is off')}
          hint={t("Turn it on to see new versions and their notes here. It's one anonymous request to GitHub a day.")}
          to="/settings?section=about"
          actionLabel={t('Turn it on')}
        />
      ) : list.length === 0 ? (
        <section className="surface rounded-lg p-6 text-center text-sm" style={{ color: 'var(--color-ink-dim)' }}>
          {t('No release notes yet. They appear here once a version is published on GitHub.')}
        </section>
      ) : (
        list.map((r) => {
          const mine = r.version === current;
          return (
            <article key={r.tag} className="surface rounded-lg p-4" aria-label={`Arcadarr ${r.version}`}>
              <div className="flex flex-wrap items-baseline gap-2 mb-2">
                <h3 className="font-display text-lg">{r.version}</h3>
                <span className="text-sm" style={{ color: 'var(--color-ink-dim)' }}>{day(r.published_at)}</span>
                {mine && (
                  <span className="text-xs font-semibold px-2 py-0.5 rounded-md"
                        style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}>
                    {t("You're on this one")}
                  </span>
                )}
                {!mine && r.newer && (
                  <span className="text-xs font-semibold px-2 py-0.5 rounded-md surface-2">{t('New')}</span>
                )}
                {r.url && (
                  <a href={r.url} target="_blank" rel="noreferrer" className="text-sm underline ml-auto">
                    {t('On GitHub')}
                  </a>
                )}
              </div>
              <ReleaseNotes text={r.notes} />
            </article>
          );
        })
      )}

      {!behind && <HowToUpdate external={data.external_database} />}
    </div>
  );
}
