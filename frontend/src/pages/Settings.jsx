import { CircleCheck, CircleX, X } from 'lucide-react';
import { Fragment, useEffect, useRef, useState } from 'react';
import { THEMES, useTheme } from '../theme.js';
import { COLOR_MODES, useColorMode } from '../colorMode.js';
import { DENSITIES, useDensity } from '../density.js';
import { FONTS, useFont } from '../fonts.js';
import { getJSON, postJSON, putJSON, del, errorText } from '../api.js';
import { useFetch } from '../useFetch.js';
import { LoadingShimmer } from '../components/EmptyState.jsx';
import { withBase } from '../base.js';
import { confirmDialog } from '../confirm.js';
import { t, tp, N, labels } from '../i18n.js';
import LibraryFoldersPane from '../components/LibraryFoldersPane.jsx';
import UsersPane from '../components/UsersPane.jsx';

// The public repository (under the mrjustinstudio organization).
const REPO_URL = 'https://github.com/mrjustinstudio/arcadarr';

const SOURCE_LABEL = labels({
  nointro: 'No-Intro',
  redump: 'Redump',
  unknown: N('Unclassified'),
});

const METADATA_FIELDS = [
  {
    provider: 'igdb',
    label: 'IGDB',
    blurb: N('Primary source. Free key at api.igdb.com (Twitch).'),
    fields: [
      { key: 'metadata.igdb.client_id',    label: N('Client ID'),    secret: false },
      { key: 'metadata.igdb.client_secret', label: N('Client secret'), secret: true },
    ],
  },
  {
    provider: 'thegamesdb',
    label: 'TheGamesDB',
    blurb: N('Strong retro coverage, community-maintained. Free key at thegamesdb.net.'),
    fields: [
      { key: 'metadata.thegamesdb.api_key', label: N('API key'), secret: true },
    ],
  },
  {
    provider: 'mobygames',
    label: 'MobyGames',
    blurb: N('Deepest pre-NES + obscure-platform coverage. Free tier at mobygames.com/info/api.'),
    fields: [
      { key: 'metadata.mobygames.api_key', label: N('API key'), secret: true },
    ],
  },
  {
    provider: 'screenscraper',
    label: 'ScreenScraper',
    blurb: N('Best-in-class for arcade / MAME. Developer creds required, optional user creds raise rate limits.'),
    fields: [
      { key: 'metadata.screenscraper.dev_id',       label: N('Developer ID'),       secret: false },
      { key: 'metadata.screenscraper.dev_password', label: N('Developer password'), secret: true },
      { key: 'metadata.screenscraper.user',         label: N('User (optional)'),    secret: false },
      { key: 'metadata.screenscraper.password',     label: N('User password (optional)'), secret: true },
    ],
  },
];

const SECTIONS = [
  N('General'), N('Library Folders'), N('Metadata'), N('Indexers'), N('Download Clients'), N('Quality Profiles'),
  N('Discovery'), N('Schedules'), N('Notifications'), N('Integrations'),
  N('Security'), N('Users'), N('Maintenance'), N('Setup Wizard'), N('About'),
];

export default function Settings() {
  const [theme, setTheme] = useTheme();
  // ?section=about opens that pane (links from "Set up" buttons).
  const [pane, setPane] = useState(() => {
    const want = new URLSearchParams(window.location.search).get('section');
    const all = ['Appearance', ...SECTIONS];
    return all.find((s) => s.toLowerCase().replace(/ /g, '-') === want) ?? 'Appearance';
  });
  return (
    <div>
      <div className="mb-4">
        <h1 className="font-display text-2xl tracking-wider">{t('Settings')}</h1>
        <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
          {t('All configuration')}
        </p>
      </div>

      <div className="grid lg:grid-cols-[200px_1fr] gap-4 min-w-0">
        <label className="lg:hidden block">
          <span className="sr-only">{t('Settings section')}</span>
          <select
            value={pane}
            onChange={(e) => setPane(e.target.value)}
            className="w-full min-h-[44px] px-3 rounded-sm surface-2 font-body"
            style={{ color: 'var(--color-ink)' }}
          >
            {[N('Appearance'), ...SECTIONS].map((s) => (
              <option key={s} value={s}>{t(s)}</option>
            ))}
          </select>
        </label>
        <nav className="hidden lg:block surface rounded-lg p-2 h-fit" aria-label={t('Settings sections')}>
          {[N('Appearance'), ...SECTIONS].map((s) => (
            <button
              key={s}
              onClick={() => setPane(s)}
              className="w-full text-left px-3 py-2 text-sm font-body rounded-sm"
              style={{
                background: pane === s ? 'var(--color-surface-2)' : 'transparent',
                color: pane === s ? 'var(--color-ink)' : 'var(--color-ink-dim)',
              }}
            >
              {t(s)}
            </button>
          ))}
        </nav>

        <div className="min-w-0">
          {pane === 'Appearance' && (
            <AppearancePane theme={theme} setTheme={setTheme} />
          )}
          {pane === 'General' && <GeneralPane />}
          {pane === 'Library Folders' && <LibraryFoldersPane />}
          {pane === 'Metadata' && <MetadataPane />}
          {pane === 'Indexers' && <IndexersPane />}
          {pane === 'Quality Profiles' && <QualityPane />}
          {pane === 'Download Clients' && <DownloadClientsPane />}
          {pane === 'Notifications' && <NotificationsPane />}
          {pane === 'Schedules' && <SchedulesPane />}
          {pane === 'Security' && <SecurityPane />}
          {pane === 'Users' && <UsersPane />}
          {pane === 'Maintenance' && <MaintenancePane />}
          {pane === 'Discovery' && <DiscoveryPane />}
          {pane === 'Integrations' && <IntegrationsPane />}
          {pane === 'About' && <AboutPane />}
          {!['Appearance', 'General', 'Library Folders', 'Metadata', 'Indexers', 'Quality Profiles', 'Download Clients', 'Notifications', 'Schedules', 'Security', 'Users', 'Maintenance', 'Discovery', 'Integrations', 'About'].includes(pane) && (
            <Stub label={pane} />
          )}
        </div>
      </div>
    </div>
  );
}

function AppearancePane({ theme, setTheme }) {
  const [density, setDensity] = useDensity();
  const [font, setFont] = useFont();
  const [colorMode, setColorMode] = useColorMode();
  return (
    <div className="space-y-4">
      <section className="surface rounded-lg p-4" aria-labelledby="color-mode">
        <h2 id="color-mode" className="font-mono text-[11px] uppercase tracking-wider mb-1"
            style={{ color: 'var(--color-ink-dim)' }}>
          {t('Light or dark')}
        </h2>
        <p className="text-sm mb-3" style={{ color: 'var(--color-ink-dim)' }}>
          {t('Every theme comes in both. Saved in this browser.')}
        </p>
        <div className="grid gap-2" role="group" aria-labelledby="color-mode"
             style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))' }}>
          {COLOR_MODES.map((m) => (
            <button
              key={m.id}
              onClick={() => setColorMode(m.id)}
              aria-pressed={m.id === colorMode}
              className="text-left p-3 rounded-sm surface-2 transition min-h-[44px]"
              style={{ outline: m.id === colorMode ? '2px solid var(--color-accent)' : 'none' }}
            >
              <div className="font-display text-sm">{t(m.label)}</div>
              <div className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
                {t(m.blurb)}
              </div>
            </button>
          ))}
        </div>
      </section>

      <section className="surface rounded-lg p-4" aria-labelledby="reading-font">
        <h2 id="reading-font" className="font-mono text-[11px] uppercase tracking-wider mb-1"
            style={{ color: 'var(--color-ink-dim)' }}>
          {t('Reading font')}
        </h2>
        <p className="text-sm mb-3" style={{ color: 'var(--color-ink-dim)' }}>
          {t('For the text on every page, in any theme. Saved in this browser.')}
        </p>
        <div className="grid gap-2"
             style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))' }}>
          {FONTS.map((f) => (
            <button
              key={f.id}
              onClick={() => setFont(f.id)}
              aria-pressed={f.id === font}
              className="text-left p-3 rounded-sm surface-2 transition min-h-[44px]"
              style={{ outline: f.id === font ? '2px solid var(--color-accent)' : 'none' }}
            >
              <div className="text-base" style={{ fontFamily: f.sample }}>{t(f.label)}</div>
              <div className="text-xs" style={{ fontFamily: f.sample, color: 'var(--color-ink-dim)' }}>
                {t(f.blurb)}
              </div>
            </button>
          ))}
        </div>
      </section>

      <section className="surface rounded-lg p-4">
        <h2 className="font-mono text-[11px] uppercase tracking-wider mb-3"
            style={{ color: 'var(--color-ink-dim)' }}>
          {t('Theme')}
        </h2>
        <div className="grid gap-2"
             style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))' }}>
          {THEMES.map((th) => (
            <button
              key={th.id}
              onClick={() => setTheme(th.id)}
              className="text-left p-3 rounded-sm surface-2 transition"
              style={{ outline: th.id === theme ? '2px solid var(--color-accent)' : 'none' }}
            >
              <div className="font-display text-sm">{th.label}</div>
              <div className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
                {t(th.blurb)}
              </div>
            </button>
          ))}
        </div>
      </section>

      <section className="surface rounded-lg p-4">
        <h2 className="font-mono text-[11px] uppercase tracking-wider mb-3"
            style={{ color: 'var(--color-ink-dim)' }}>
          {t('Density')}
        </h2>
        <div className="grid gap-2"
             style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))' }}>
          {DENSITIES.map((d) => (
            <button
              key={d.id}
              onClick={() => setDensity(d.id)}
              className="text-left p-3 rounded-sm surface-2 transition"
              style={{ outline: d.id === density ? '2px solid var(--color-accent)' : 'none' }}
            >
              <div className="font-display text-sm">{t(d.label)}</div>
              <div className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
                {t(d.blurb)}
              </div>
            </button>
          ))}
        </div>
      </section>
    </div>
  );
}

// Box art from IGDB for games ES-DE's media folder didn't have (mostly
// computer games). Uses the IGDB key above; the server does the lookups.
function BoxArt({ savedAt }) {
  const { data, refetch } = useFetch('/api/metadata/box-art');
  const [problem, setProblem] = useState(null);
  const running = Boolean(data?.running);

  useEffect(() => {
    if (savedAt) refetch();
  }, [savedAt, refetch]);

  useEffect(() => {
    if (!running) return undefined;
    const t = setInterval(refetch, 3000);
    return () => clearInterval(t);
  }, [running, refetch]);

  async function start(retry) {
    setProblem(null);
    try {
      await postJSON('/api/metadata/box-art', { retry });
    } catch (e) {
      setProblem(String(e.message ?? e));
    }
    refetch();
  }

  if (!data) return null;
  const n = (x) => Number(x ?? 0).toLocaleString();
  const dim = { color: 'var(--color-ink-dim)' };
  return (
    <section className="surface rounded-lg p-4" aria-label={t('Box art from IGDB')}>
      <h2 className="font-display text-lg">{t('Box art from IGDB')}</h2>
      <p className="text-xs mt-1" style={dim}>
        {tp(Number(data.missing ?? 0), "{n} game has no box art. Arcadarr reads IGDB's list of games for each system and matches yours by name. When it isn't sure, the game stays without a cover. Covers you already have are never changed.", "{n} games have no box art. Arcadarr reads IGDB's list of games for each system and matches yours by name. When it isn't sure, the game stays without a cover. Covers you already have are never changed.")}
      </p>
      {data.screenshots > 0 && (
        <p className="text-xs mt-2" style={dim}>
          {t("{count} of them show a screenshot from ES-DE's media folder until they get a cover. New pictures there are picked up every 6 hours.", { count: n(data.screenshots) })}
        </p>
      )}
      {!data.ready && (
        <p className="text-xs mt-2" style={dim}>
          {t('Add the IGDB Client ID and Client secret above, then Save.')}
        </p>
      )}
      {running && (
        <p className="text-xs mt-2" role="status">
          {data.stage ? t('Looking up {stage}.', { stage: data.stage }) : t('Looking up…')}{' '}
          {t('{checked} of {total} games checked, {found} covers found.', {
            checked: n(data.checked), total: n(data.total), found: n(data.found),
          })}
        </p>
      )}
      {running && data.total > 0 && (
        <progress
          className="w-full mt-2 h-2"
          aria-label={t('Games checked')}
          max={data.total}
          value={data.checked}
          style={{ accentColor: 'var(--color-accent)' }}
        />
      )}
      {!running && data.finished_at && !data.error && (
        <p className="text-xs mt-2" role="status">
          {t('Last run found box art for {found} of {total} games.', { found: n(data.found), total: n(data.total) })}
        </p>
      )}
      {!running && data.warning && !data.error && (
        <p className="text-xs mt-2 pl-3 py-1" role="alert" style={{ borderLeft: '3px solid var(--color-warn)' }}>
          {data.warning}
        </p>
      )}
      {(data.error || problem) && (
        <p className="text-xs mt-2" role="alert" style={{ color: 'var(--color-bad)' }}>
          {data.error || problem}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2 mt-3">
        <button
          onClick={() => start(false)}
          disabled={!data.ready || running || data.unchecked === 0}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {t('Find box art ({count} to check)', { count: n(data.unchecked) })}
        </button>
        <button
          onClick={() => start(true)}
          disabled={!data.ready || running || data.missing === 0}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2 disabled:opacity-50"
        >
          {t('Look again for all {count}', { count: n(data.missing) })}
        </button>
      </div>
    </section>
  );
}

function GeneralPane() {
  const { data, refetch } = useFetch('/api/system/url-base');
  const [edited, setValue] = useState(null);
  const value = edited ?? data?.saved ?? '';
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);

  async function save() {
    setBusy(true);
    setMessage(null);
    try {
      await putJSON('/api/settings', { values: { 'server.url_base': value } });
      const fresh = await getJSON('/api/system/url-base');
      refetch();
      setMessage({ ok: true, text: fresh?.restart_needed ? t('Saved. Restart Arcadarr to use it.') : t('Saved.') });
    } catch (e) {
      setMessage({ ok: false, text: errorText(e) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="surface rounded-lg p-4 space-y-3">
      <div>
        <h2 className="font-display text-lg">{t('URL base')}</h2>
        <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
          {t('For a reverse proxy that serves Arcadarr under a sub-path, such as https://example.com/arcadarr. Leave it empty to serve at the root. The API, the calendar feed, /metrics, /docs and RetroCouch all move with it. Takes effect after a restart.')}
        </p>
      </div>
      {data?.env && (
        <p className="text-sm" role="status" style={{ color: 'var(--color-warn)' }}>
          {t('Set by ARCADARR_URL_BASE to “{env}”, which wins over this setting.', { env: data.env })}
        </p>
      )}
      <label className="block max-w-md">
        <span className="font-mono text-[10px] uppercase tracking-wider" style={{ color: 'var(--color-ink-dim)' }}>
          {t('URL base')}
        </span>
        <input
          value={value}
          onChange={(e) => setValue(e.target.value)}
          placeholder="/arcadarr"
          className="mt-1 w-full px-3 py-2 rounded-sm surface-2 font-mono text-sm"
          style={{ color: 'var(--color-ink)' }}
        />
      </label>
      <p className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
        {t('In use now: {where}', { where: data?.active ? <code>{data.active}</code> : t('the root (/)') })}
      </p>
      <div className="flex items-center gap-2">
        <button
          onClick={save}
          disabled={busy}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {busy ? t('Saving…') : t('Save')}
        </button>
        {message && (
          <span
            className="font-mono text-xs"
            role={message.ok ? 'status' : 'alert'}
            style={{ color: message.ok ? 'var(--color-ok)' : 'var(--color-bad)' }}
          >
            {message.text}
          </span>
        )}
      </div>
    </section>
  );
}

function MetadataPane() {
  const { data: settings, refetch } = useFetch('/api/settings');
  const { data: providers, refetch: refetchProviders } = useFetch('/api/metadata/providers');
  const [form, setForm] = useState({});
  const [saving, setSaving] = useState(false);
  const [savedAt, setSavedAt] = useState(null);
  const [test, setTest] = useState({});

  useEffect(() => {
    if (!settings?.values) return;
    const next = {};
    for (const block of METADATA_FIELDS) {
      for (const f of block.fields) {
        next[f.key] = settings.values[f.key] ?? '';
      }
    }
    setForm(next);
  }, [settings]);

  async function save() {
    setSaving(true);
    try {
      await getJSON('/api/settings'); // touch session
      const res = await fetch('/api/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ values: form }),
        credentials: 'include',
      });
      if (!res.ok) throw new Error(await res.text());
      setSavedAt(new Date());
      refetch();
      refetchProviders();
    } finally {
      setSaving(false);
    }
  }

  async function runTest(provider) {
    setTest((t) => ({ ...t, [provider]: { loading: true } }));
    try {
      const r = await postJSON(`/api/metadata/test/${provider}`, { values: form });
      setTest((t) => ({ ...t, [provider]: r }));
    } catch (e) {
      setTest((t) => ({ ...t, [provider]: { ok: false, message: String(e.message ?? e) } }));
    }
  }

  const configured = new Map((providers ?? []).map((p) => [p.name, p.configured]));

  return (
    <div className="space-y-4">
      {METADATA_FIELDS.map((block) => (
        <Fragment key={block.provider}>
        <section className="surface rounded-lg p-4">
          <div className="flex items-center justify-between mb-1">
            <h2 className="font-display text-lg">{block.label}</h2>
            <span className="font-mono text-[10px] uppercase tracking-wider"
                  style={{ color: configured.get(block.provider) ? 'var(--color-ok)' : 'var(--color-ink-dim)' }}>
              {configured.get(block.provider) ? t('Configured') : t('Not configured')}
            </span>
          </div>
          <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
            {t(block.blurb)}
          </p>
          <div className="grid gap-3 max-w-xl">
            {block.fields.map((f) => (
              <label key={f.key} className="block">
                <span className="font-mono text-[10px] uppercase tracking-wider"
                      style={{ color: 'var(--color-ink-dim)' }}>
                  {t(f.label)}
                </span>
                <input
                  type={f.secret ? 'password' : 'text'}
                  value={form[f.key] ?? ''}
                  onChange={(e) => setForm({ ...form, [f.key]: e.target.value })}
                  placeholder={f.secret ? t('(unchanged if left as ***)') : ''}
                  className="block w-full mt-1 px-3 py-2 text-sm rounded-sm surface-2 outline-hidden"
                  style={{ color: 'var(--color-ink)' }}
                />
              </label>
            ))}
          </div>
          <div className="flex items-center gap-2 mt-4">
            <button
              onClick={save}
              disabled={saving}
              className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
              style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
            >
              {saving ? t('Saving…') : t('Save')}
            </button>
            <button
              onClick={() => runTest(block.provider)}
              className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
              disabled={test[block.provider]?.loading}
            >
              {test[block.provider]?.loading ? t('Testing…') : t('Test connection')}
            </button>
            {savedAt && (
              <span className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
                {t('Saved {time}', { time: savedAt.toLocaleTimeString() })}
              </span>
            )}
            {test[block.provider] && !test[block.provider].loading && (
              <span
                className="font-mono text-[10px]"
                style={{ color: test[block.provider].ok ? 'var(--color-ok)' : 'var(--color-bad)' }}
              >
                {test[block.provider].message}
              </span>
            )}
          </div>
        </section>
        {block.provider === 'igdb' && <BoxArt savedAt={savedAt} />}
        </Fragment>
      ))}
    </div>
  );
}

function IndexersPane() {
  const { data: indexers, refetch } = useFetch('/api/indexers');
  const { data: cardigannErrors, refetch: refetchErrors } = useFetch('/api/indexers/cardigann/errors');
  const { data: settings, refetch: refetchSettings } = useFetch('/api/settings');
  const [form, setForm] = useState({});
  const [saving, setSaving] = useState(false);
  const [test, setTest] = useState(null);

  useEffect(() => {
    if (!settings?.values) return;
    setForm({
      'indexers.prowlarr.url': settings.values['indexers.prowlarr.url'] ?? '',
      'indexers.prowlarr.api_key': settings.values['indexers.prowlarr.api_key'] ?? '',
    });
  }, [settings]);

  async function save() {
    setSaving(true);
    try {
      await fetch('/api/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ values: form }),
        credentials: 'include',
      });
      refetchSettings();
      refetch();
    } finally {
      setSaving(false);
    }
  }

  async function runTest() {
    setTest({ loading: true });
    try {
      const r = await postJSON('/api/indexers/test/prowlarr', { values: form });
      setTest(r);
    } catch (e) {
      setTest({ ok: false, message: String(e.message ?? e) });
    }
  }

  async function refreshCardigann() {
    await postJSON('/api/indexers/cardigann/refresh');
    refetch();
    refetchErrors();
  }

  const cardigannList = (indexers ?? []).filter((i) => i.kind === 'cardigann');
  const prowlarr = (indexers ?? []).find((i) => i.kind === 'prowlarr');

  return (
    <div className="space-y-4">
      <section className="surface rounded-lg p-4">
        <div className="flex items-center justify-between mb-1">
          <h2 className="font-display text-lg">Prowlarr</h2>
          <span className="font-mono text-[10px] uppercase tracking-wider"
                style={{ color: prowlarr?.configured ? 'var(--color-ok)' : 'var(--color-ink-dim)' }}>
            {prowlarr?.configured ? t('Configured') : t('Not configured')}
          </span>
        </div>
        <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
          {t('Aggregator for many indexers. Set its URL + API key in your Prowlarr instance.')}
        </p>
        <div className="grid gap-3 max-w-xl">
          <Field
            label={t('URL')} value={form['indexers.prowlarr.url'] ?? ''}
            onChange={(v) => setForm({ ...form, 'indexers.prowlarr.url': v })}
            placeholder="http://prowlarr.local:9696"
          />
          <Field
            label={t('API key')} value={form['indexers.prowlarr.api_key'] ?? ''}
            onChange={(v) => setForm({ ...form, 'indexers.prowlarr.api_key': v })}
            secret
          />
        </div>
        <div className="flex items-center gap-2 mt-4">
          <button
            onClick={save}
            disabled={saving}
            className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
            style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
          >
            {saving ? t('Saving…') : t('Save')}
          </button>
          <button
            onClick={runTest}
            disabled={test?.loading}
            className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
          >
            {test?.loading ? t('Testing…') : t('Test connection')}
          </button>
          {test && !test.loading && (
            <span className="font-mono text-[10px]"
                  style={{ color: test.ok ? 'var(--color-ok)' : 'var(--color-bad)' }}>
              {test.message}
            </span>
          )}
        </div>
      </section>

      <section className="surface rounded-lg p-4">
        <div className="flex items-center justify-between mb-1">
          <h2 className="font-display text-lg">Cardigann</h2>
          <button
            onClick={refreshCardigann}
            className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
          >
            {t('Refresh')}
          </button>
        </div>
        <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
          {t('Drop community-contributed YAML definitions into {folder} and click Refresh.', {
            folder: <code>$ARCADARR_DATA_DIR/indexers/</code>,
          })}
        </p>
        {cardigannList.length === 0 && (
          <div className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
            {t('No Cardigann definitions loaded.')}
          </div>
        )}
        {cardigannList.length > 0 && (
          <ul className="rounded-sm surface-2 divide-y divider">
            {cardigannList.map((c) => (
              <li key={c.detail ?? c.name} className="px-3 py-2 flex items-center justify-between text-sm">
                <div className="min-w-0">
                  <div className="truncate">{c.name}</div>
                  <div className="font-mono text-[10px] truncate"
                       style={{ color: 'var(--color-ink-dim)' }}>
                    {c.base_url}
                  </div>
                </div>
                <span className="font-mono text-[10px] uppercase tracking-wider"
                      style={{ color: 'var(--color-ok)' }}>
                  {t('Loaded')}
                </span>
              </li>
            ))}
          </ul>
        )}
        {(cardigannErrors?.length ?? 0) > 0 && (
          <div className="mt-3">
            <div className="font-mono text-[10px] uppercase tracking-wider mb-1"
                 style={{ color: 'var(--color-bad)' }}>
              {t('Load errors')}
            </div>
            <ul className="rounded-sm surface-2 divide-y divider">
              {cardigannErrors.map((e) => (
                <li key={e.path} className="px-3 py-2 text-xs">
                  <div className="truncate font-mono" style={{ color: 'var(--color-ink-dim)' }}>
                    {e.path}
                  </div>
                  <div style={{ color: 'var(--color-bad)' }}>{e.message}</div>
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>

      <FederationSection />
      <IndexerHealthSection />
    </div>
  );
}


function FederationSection() {
  const { data: regUrl, refetch: refetchUrl } = useFetch('/api/federation/registry-url');
  const [registry, setRegistry] = useState(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState(null);
  const [url, setUrl] = useState('');
  const [busy, setBusy] = useState({});

  useEffect(() => { setUrl(regUrl?.url ?? ''); }, [regUrl?.url]);

  async function loadRegistry() {
    setLoading(true); setErr(null);
    try {
      const r = await getJSON('/api/federation/indexers');
      setRegistry(r.indexers ?? []);
    } catch (e) {
      setErr(String(e.message ?? e));
    } finally { setLoading(false); }
  }

  async function saveUrl() {
    await fetch('/api/federation/registry-url', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url }),
      credentials: 'include',
    });
    refetchUrl();
  }

  async function install(id) {
    setBusy((s) => ({ ...s, [id]: 'install' }));
    try { await postJSON(`/api/federation/indexers/${id}/install`); await loadRegistry(); }
    finally { setBusy((s) => ({ ...s, [id]: null })); }
  }

  async function uninstall(id) {
    setBusy((s) => ({ ...s, [id]: 'uninstall' }));
    try { await del(`/api/federation/indexers/${id}`); await loadRegistry(); }
    finally { setBusy((s) => ({ ...s, [id]: null })); }
  }

  return (
    <section className="surface rounded-lg p-4">
      <h2 className="font-display text-lg mb-1">{t('Federated registry')}</h2>
      <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
        {t("Browse a registry of Cardigann indexer YAMLs and install them in one click. There's no registry by default: enter the address of one you trust.")}
      </p>

      <div className="flex items-center gap-2 mb-3">
        <input
          value={url} onChange={(e) => setUrl(e.target.value)}
          placeholder={regUrl?.default || 'https://example.com/registry.json'}
          aria-label={t('Registry address')}
          className="flex-1 px-3 py-2 text-sm rounded-sm surface-2 outline-hidden"
          style={{ color: 'var(--color-ink)' }}
        />
        <button
          onClick={saveUrl}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
        >
          {t('Save')}
        </button>
        <button
          onClick={loadRegistry}
          disabled={loading}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {loading ? t('Fetching…') : t('Browse')}
        </button>
      </div>

      {err && (
        <div className="text-xs mb-2" style={{ color: 'var(--color-bad)' }}>{err}</div>
      )}

      {registry === null && !loading && (
        <p className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
          {t('Click {browse} to fetch the registry.', { browse: <strong>{t('Browse')}</strong> })}
        </p>
      )}

      {registry && registry.length === 0 && (
        <p className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
          {t('Registry is empty.')}
        </p>
      )}

      {registry && registry.length > 0 && (
        <ul className="rounded-sm surface-2 divide-y divider">
          {registry.map((entry) => (
            <li key={entry.id} className="px-3 py-2 text-sm">
              <div className="flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="font-display">{entry.name}</div>
                  <div className="font-mono text-[10px]"
                       style={{ color: 'var(--color-ink-dim)' }}>
                    {entry.description}
                    {entry.categories?.length > 0 && ` · ${entry.categories.join(', ')}`}
                    {entry.updated_at && ` · ${entry.updated_at}`}
                  </div>
                </div>
                {entry.installed ? (
                  <button
                    onClick={() => uninstall(entry.id)}
                    disabled={busy[entry.id]}
                    className="px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm surface"
                  >
                    {busy[entry.id] === 'uninstall' ? '…' : t('Uninstall')}
                  </button>
                ) : (
                  <button
                    onClick={() => install(entry.id)}
                    disabled={busy[entry.id]}
                    className="px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm"
                    style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
                  >
                    {busy[entry.id] === 'install' ? '…' : t('Install')}
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}


function IndexerHealthSection() {
  const { data, refetch } = useFetch('/api/indexers/health');
  const rows = data?.indexers ?? data ?? [];

  return (
    <section className="surface rounded-lg p-4">
      <div className="flex items-center justify-between mb-2">
        <h2 className="font-display text-lg">{t('Indexer health')}</h2>
        <button onClick={refetch}
                className="px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm surface-2">
          {t('Refresh')}
        </button>
      </div>
      <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
        {t('Per-indexer search outcomes: success/fail counts, average latency, last status message. Reset by deleting rows from the IndexerHealth table.')}
      </p>
      {rows.length === 0 ? (
        <p className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
          {t('No searches recorded yet.')}
        </p>
      ) : (
        <ul className="rounded-sm surface-2 divide-y divider">
          {rows.map((r) => {
            const total = (r.success_count ?? 0) + (r.fail_count ?? 0);
            const successRate = total ? Math.round(((r.success_count ?? 0) / total) * 100) : null;
            const avgLatency = total ? Math.round((r.total_latency_ms ?? 0) / total) : null;
            return (
              <li key={r.name} className="px-3 py-2">
                <div className="flex items-center justify-between text-sm">
                  <span className="font-display">{r.name}</span>
                  <span className="font-mono text-[10px]"
                        style={{ color: successRate >= 80 ? 'var(--color-ok)' : successRate >= 50 ? 'var(--color-warn)' : 'var(--color-bad)' }}>
                    {successRate != null ? `${successRate}%` : '—'}
                  </span>
                </div>
                <div className="font-mono text-[10px]"
                     style={{ color: 'var(--color-ink-dim)' }}>
                  {t('{ok} ok · {fail} fail', { ok: r.success_count ?? 0, fail: r.fail_count ?? 0 })}
                  {avgLatency != null && ` · ${t('{ms}ms avg', { ms: avgLatency })}`}
                  {r.last_status && ` · ${r.last_status}`}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

function Field({ label, value, onChange, placeholder, secret = false }) {
  return (
    <label className="block">
      <span className="font-mono text-[10px] uppercase tracking-wider"
            style={{ color: 'var(--color-ink-dim)' }}>
        {label}
      </span>
      <input
        type={secret ? 'password' : 'text'}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        className="block w-full mt-1 px-3 py-2 text-sm rounded-sm surface-2 outline-hidden"
        style={{ color: 'var(--color-ink)' }}
      />
    </label>
  );
}

function QualityPane() {
  const { data: profiles, refetch } = useFetch('/api/quality');
  const [editing, setEditing] = useState(null);
  const list = profiles ?? [];

  return (
    <div className="space-y-4">
    <QualityPresetsSection onApplied={refetch} />
    <section className="surface rounded-lg p-4 space-y-4">
      <div className="flex items-center justify-between">
        <h2 className="font-display text-lg">{t('Quality profiles')}</h2>
        <button
          onClick={() => setEditing({ name: '', region_order: ['USA', 'Europe', 'Japan', 'World'],
                                     categories: ['home_console'], require_verified: false,
                                     cutoff: 0, reject_regex: [], prefer_regex: [] })}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
        >
          {t('+ New')}
        </button>
      </div>
      <p className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
        {t("Profiles drive auto-grab decisions. The default profile applies to any platform whose category doesn't match a more specific profile.")}
      </p>
      <ul className="rounded-sm surface-2 divide-y divider">
        {list.map((p) => (
          <li key={p.id} className="px-3 py-2 flex items-center justify-between text-sm">
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <span className="font-display">{p.name}</span>
                {p.is_default && (
                  <span className="font-mono text-[10px] uppercase tracking-wider"
                        style={{ color: 'var(--color-accent)' }}>
                    {t('Default')}
                  </span>
                )}
              </div>
              <div className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
                {p.region_order.join(' › ')}
                {p.require_verified ? ` · ${t('verified-only')}` : ''}
                {` · ${t('cutoff {n}', { n: p.cutoff })}`}
              </div>
            </div>
            <button
              onClick={() => setEditing({ ...p })}
              className="font-mono text-[10px] uppercase tracking-wider px-2 py-1 rounded-sm surface-2"
            >
              {t('Edit')}
            </button>
          </li>
        ))}
      </ul>
      {editing && (
        <ProfileEditor
          profile={editing}
          onClose={() => setEditing(null)}
          onSaved={() => { setEditing(null); refetch(); }}
        />
      )}
    </section>
    </div>
  );
}


function QualityPresetsSection({ onApplied }) {
  const { data: presets } = useFetch('/api/quality-presets');
  const [busy, setBusy] = useState({});
  const [result, setResult] = useState(null);

  async function apply(preset) {
    setBusy((s) => ({ ...s, [preset.id]: true })); setResult(null);
    try {
      const profile = await postJSON('/api/quality-presets/apply', { preset_id: preset.id });
      setResult({ ok: true, name: profile.name });
      onApplied?.();
    } catch (e) {
      setResult({ ok: false, detail: String(e.message ?? e) });
    } finally { setBusy((s) => ({ ...s, [preset.id]: false })); }
  }

  return (
    <section className="surface rounded-lg p-4">
      <h2 className="font-display text-lg mb-1">{t('Trash Guides-style presets')}</h2>
      <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
        {t('One-click profile starters. Applying a preset upserts its profile by name — re-applying overwrites; renaming a preset-derived profile turns it into your own.')}
      </p>
      {result && (
        <div className="mb-3 text-xs" style={{ color: result.ok ? 'var(--color-ok)' : 'var(--color-bad)' }}>
          {result.ok ? t('Applied → {name}', { name: result.name }) : t('Failed: {detail}', { detail: result.detail })}
        </div>
      )}
      <ul className="rounded-sm surface-2 divide-y divider">
        {(presets ?? []).map((p) => (
          <li key={p.id} className="px-3 py-2 flex items-start justify-between gap-3">
            <div className="min-w-0">
              <div className="font-display text-sm">{p.name}</div>
              <div className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
                {p.summary}
              </div>
            </div>
            <button
              onClick={() => apply(p)}
              disabled={busy[p.id]}
              className="px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm shrink-0"
              style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
            >
              {busy[p.id] ? '…' : t('Apply')}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

function ProfileEditor({ profile, onClose, onSaved }) {
  const [form, setForm] = useState(profile);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  const isNew = !profile.id;

  async function save() {
    setSaving(true);
    setError(null);
    try {
      const path = isNew ? '/api/quality' : `/api/quality/${profile.id}`;
      const method = isNew ? 'POST' : 'PATCH';
      const body = JSON.stringify({
        name: form.name,
        is_default: form.is_default,
        categories: form.categories,
        region_order: form.region_order,
        min_size_bytes: form.min_size_bytes ?? null,
        max_size_bytes: form.max_size_bytes ?? null,
        require_verified: !!form.require_verified,
        cutoff: Number(form.cutoff || 0),
        reject_regex: form.reject_regex,
        prefer_regex: form.prefer_regex,
      });
      const res = await fetch(path, {
        method, headers: { 'Content-Type': 'application/json' }, body, credentials: 'include',
      });
      if (!res.ok) throw new Error(await res.text());
      onSaved();
    } catch (e) {
      setError(e);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="rounded-sm surface-2 p-4 space-y-3">
      <div className="flex items-center justify-between">
        <div className="font-display text-sm">
          {isNew ? t('New profile') : t('Editing — {name}', { name: profile.name })}
        </div>
        <button onClick={onClose} className="text-lg leading-none w-11 h-11 -mr-2 shrink-0 flex items-center justify-center" aria-label={t('Close')}><X size={20} aria-hidden="true" /></button>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <Field label={t('Name')} value={form.name ?? ''}
               onChange={(v) => setForm({ ...form, name: v })} />
        <label className="block">
          <span className="font-mono text-[10px] uppercase tracking-wider"
                style={{ color: 'var(--color-ink-dim)' }}>{t('Cutoff')}</span>
          <input type="number" value={form.cutoff ?? 0}
                 onChange={(e) => setForm({ ...form, cutoff: e.target.value })}
                 className="block w-full mt-1 px-3 py-2 text-sm rounded-sm surface outline-hidden" />
        </label>
        <Field label={t('Region order (comma)')} value={(form.region_order ?? []).join(', ')}
               onChange={(v) => setForm({ ...form, region_order: v.split(',').map(s => s.trim()).filter(Boolean) })} />
        <Field label={t('Categories (comma)')} value={(form.categories ?? []).join(', ')}
               onChange={(v) => setForm({ ...form, categories: v.split(',').map(s => s.trim()).filter(Boolean) })} />
        <Field label={t('Min size (bytes)')}
               value={form.min_size_bytes ?? ''}
               onChange={(v) => setForm({ ...form, min_size_bytes: v ? Number(v) : null })} />
        <Field label={t('Max size (bytes)')}
               value={form.max_size_bytes ?? ''}
               onChange={(v) => setForm({ ...form, max_size_bytes: v ? Number(v) : null })} />
        <Field label={t('Reject regex (comma)')} value={(form.reject_regex ?? []).join(', ')}
               onChange={(v) => setForm({ ...form, reject_regex: v.split(',').map(s => s.trim()).filter(Boolean) })} />
        <Field label={t('Prefer regex (comma)')} value={(form.prefer_regex ?? []).join(', ')}
               onChange={(v) => setForm({ ...form, prefer_regex: v.split(',').map(s => s.trim()).filter(Boolean) })} />
        <label className="flex items-center gap-2 mt-5">
          <input type="checkbox" checked={!!form.require_verified}
                 onChange={(e) => setForm({ ...form, require_verified: e.target.checked })} />
          <span className="text-sm">{t('Require verified (No-Intro / Redump in title)')}</span>
        </label>
        <label className="flex items-center gap-2 mt-5">
          <input type="checkbox" checked={!!form.is_default}
                 onChange={(e) => setForm({ ...form, is_default: e.target.checked })} />
          <span className="text-sm">{t('Default profile')}</span>
        </label>
      </div>
      <div className="flex items-center gap-2 mt-2">
        <button onClick={save} disabled={saving || !form.name}
                className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
                style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}>
          {saving ? t('Saving…') : t('Save')}
        </button>
        <button onClick={onClose}
                className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface">
          {t('Cancel')}
        </button>
        {error && (
          <span className="font-mono text-[10px]" style={{ color: 'var(--color-bad)' }}>
            {String(error.message ?? error)}
          </span>
        )}
      </div>
    </div>
  );
}

const DOWNLOAD_CLIENTS = [
  {
    name: 'qbittorrent',
    label: 'qBittorrent',
    blurb: N('Most popular torrent client. Web UI on :8080 by default.'),
    fields: [
      { key: 'download_clients.qbittorrent.url',      label: N('URL'),       placeholder: 'http://qbittorrent:8080' },
      { key: 'download_clients.qbittorrent.username', label: N('Username'),  placeholder: 'admin' },
      { key: 'download_clients.qbittorrent.password', label: N('Password'),  secret: true },
    ],
  },
  {
    name: 'deluge',
    label: 'Deluge',
    blurb: N('Deluge Web UI. Default port :8112.'),
    fields: [
      { key: 'download_clients.deluge.url',      label: N('URL'), placeholder: 'http://deluge:8112' },
      { key: 'download_clients.deluge.password', label: N('Password'), secret: true },
    ],
  },
  {
    name: 'transmission',
    label: 'Transmission',
    blurb: N('Transmission RPC. Default port :9091.'),
    fields: [
      { key: 'download_clients.transmission.url',      label: N('URL'),      placeholder: 'http://transmission:9091' },
      { key: 'download_clients.transmission.username', label: N('Username (optional)') },
      { key: 'download_clients.transmission.password', label: N('Password (optional)'), secret: true },
    ],
  },
  {
    name: 'sabnzbd',
    label: 'SABnzbd',
    blurb: N('Usenet (NZB) downloader. Default port :8080.'),
    fields: [
      { key: 'download_clients.sabnzbd.url',      label: N('URL'),     placeholder: 'http://sabnzbd:8080' },
      { key: 'download_clients.sabnzbd.api_key', label: N('API key'), secret: true },
    ],
  },
  {
    name: 'nzbget',
    label: 'NZBGet',
    blurb: N('Usenet (NZB) downloader. Default port :6789; user and password are its Control settings.'),
    fields: [
      { key: 'download_clients.nzbget.url',      label: N('URL'),      placeholder: 'http://nzbget:6789' },
      { key: 'download_clients.nzbget.username', label: N('Username'), placeholder: 'nzbget' },
      { key: 'download_clients.nzbget.password', label: N('Password'), secret: true },
    ],
  },
  {
    name: 'rtorrent',
    label: 'rTorrent / ruTorrent',
    blurb: N("rTorrent's XML-RPC address, path included: http://host/RPC2, or ruTorrent's /plugins/httprpc/action.php. Removing a download leaves its files."),
    fields: [
      { key: 'download_clients.rtorrent.url',       label: N('XML-RPC URL'), placeholder: 'http://rutorrent:8080/RPC2' },
      { key: 'download_clients.rtorrent.username',  label: N('Username (optional)') },
      { key: 'download_clients.rtorrent.password',  label: N('Password (optional)'), secret: true },
      { key: 'download_clients.rtorrent.directory', label: N('Download folder (optional)'), placeholder: '/downloads/arcadarr' },
    ],
  },
  {
    name: 'download_station',
    label: 'Synology Download Station',
    blurb: N('Your Synology (DSM) address. Use an account without two-step sign-in. Add a remote path mapping for the folder.'),
    fields: [
      { key: 'download_clients.download_station.url',         label: N('URL'),      placeholder: 'http://synology:5000' },
      { key: 'download_clients.download_station.username',    label: N('Username') },
      { key: 'download_clients.download_station.password',    label: N('Password'), secret: true },
      { key: 'download_clients.download_station.destination', label: N('Folder (optional, shared-folder path)'), placeholder: 'downloads/arcadarr' },
    ],
  },
  {
    name: 'flood',
    label: 'Flood',
    blurb: N('Flood web UI (in front of rTorrent, qBittorrent or Transmission). Default port :3000.'),
    fields: [
      { key: 'download_clients.flood.url',         label: N('URL'),      placeholder: 'http://flood:3000' },
      { key: 'download_clients.flood.username',    label: N('Username') },
      { key: 'download_clients.flood.password',    label: N('Password'), secret: true },
      { key: 'download_clients.flood.destination', label: N('Download folder (optional)'), placeholder: '/downloads/arcadarr' },
    ],
  },
  {
    name: 'aria2',
    label: 'Aria2',
    blurb: N('aria2 started with --enable-rpc. Default port :6800. Removing a download leaves its files.'),
    fields: [
      { key: 'download_clients.aria2.url',       label: N('RPC URL'),  placeholder: 'http://aria2:6800/jsonrpc' },
      { key: 'download_clients.aria2.secret',    label: N('RPC secret (optional)'), secret: true },
      { key: 'download_clients.aria2.directory', label: N('Download folder (optional)'), placeholder: '/downloads/arcadarr' },
    ],
  },
  {
    name: 'torrent_blackhole',
    label: N('Torrent Blackhole'),
    blurb: N('For any torrent program: Arcadarr writes .torrent (and .magnet) files into the watch folder, then imports what appears in the completed folder.'),
    fields: [
      { key: 'download_clients.torrent_blackhole.watch_folder',      label: N('Watch folder'), placeholder: '/downloads/watch' },
      { key: 'download_clients.torrent_blackhole.completed_folder',  label: N('Completed folder'), placeholder: '/downloads/complete' },
      { key: 'download_clients.torrent_blackhole.save_magnet_files', label: N('Save magnet links as .magnet files (true/false)'), placeholder: 'true' },
    ],
  },
  {
    name: 'usenet_blackhole',
    label: N('Usenet Blackhole'),
    blurb: N('For any Usenet program: Arcadarr writes .nzb files into the watch folder, then imports the folder of the same name from the completed folder.'),
    fields: [
      { key: 'download_clients.usenet_blackhole.watch_folder',     label: N('Watch folder'), placeholder: '/downloads/nzb-watch' },
      { key: 'download_clients.usenet_blackhole.completed_folder', label: N('Completed folder'), placeholder: '/downloads/complete' },
    ],
  },
];

// Download handling (services.download_care / services.seeding on the backend).
const DOWNLOAD_CARE_KEYS = [
  'download_care.stalled_hours',
  'download_care.remove_completed_public',
  'download_care.seed_rules_enabled',
  'download_care.public_seed_ratio',
  'download_care.public_seed_minutes',
];

function DownloadHandling({ form, setForm, save, saving }) {
  const on = (k) => String(form[k] ?? '').toLowerCase() === 'true';
  const toggle = (k) => (e) => setForm({ ...form, [k]: e.target.checked ? 'true' : 'false' });
  return (
    <section className="surface rounded-lg p-4">
      <h2 className="font-display text-lg mb-2">{t('Download handling')}</h2>
      <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
        {t("Like Sonarr's failed download handling. A download that stops making progress, or that the client reports as errored, is removed and blocklisted so another release is tried. Downloads from private trackers are never removed, only flagged.")}
      </p>
      <div className="grid gap-3 max-w-xl">
        <Field
          label={t('Stalled after (hours, 0 = never)')}
          value={form['download_care.stalled_hours'] ?? ''}
          onChange={(v) => setForm({ ...form, 'download_care.stalled_hours': v })}
          placeholder="6"
        />
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={on('download_care.remove_completed_public')}
                 onChange={toggle('download_care.remove_completed_public')} />
          <span className="text-sm">{t('Remove finished public torrents (and their files) once imported and done seeding')}</span>
        </label>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={on('download_care.seed_rules_enabled')}
                 onChange={toggle('download_care.seed_rules_enabled')} />
          <span className="text-sm">{t('Set seeding goals per torrent (qBittorrent): private trackers seed without limit')}</span>
        </label>
        {on('download_care.seed_rules_enabled') && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field
              label={t('Public sites: seed ratio')}
              value={form['download_care.public_seed_ratio'] ?? ''}
              onChange={(v) => setForm({ ...form, 'download_care.public_seed_ratio': v })}
              placeholder="1.0"
            />
            <Field
              label={t('Public sites: seed minutes')}
              value={form['download_care.public_seed_minutes'] ?? ''}
              onChange={(v) => setForm({ ...form, 'download_care.public_seed_minutes': v })}
              placeholder="1440"
            />
          </div>
        )}
      </div>
      <div className="mt-3">
        <button
          onClick={save}
          disabled={saving}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {saving ? t('Saving…') : t('Save')}
        </button>
      </div>
    </section>
  );
}

function DownloadClientsPane() {
  const { data: clients, refetch } = useFetch('/api/download-clients');
  const { data: settings, refetch: refetchSettings } = useFetch('/api/settings');
  const [form, setForm] = useState({});
  const [saving, setSaving] = useState(false);
  const [test, setTest] = useState({});

  useEffect(() => {
    if (!settings?.values) return;
    const next = {
      'download_clients.primary': settings.values['download_clients.primary'] ?? '',
      'download_clients.remote_path_mappings': settings.values['download_clients.remote_path_mappings'] ?? '',
    };
    for (const k of DOWNLOAD_CARE_KEYS) next[k] = settings.values[k] ?? '';
    for (const c of DOWNLOAD_CLIENTS) {
      for (const f of c.fields) {
        next[f.key] = settings.values[f.key] ?? '';
      }
    }
    setForm(next);
  }, [settings]);

  async function save() {
    setSaving(true);
    try {
      await fetch('/api/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ values: form }),
        credentials: 'include',
      });
      refetchSettings();
      refetch();
    } finally {
      setSaving(false);
    }
  }

  async function runTest(name) {
    setTest((t) => ({ ...t, [name]: { loading: true } }));
    try {
      const r = await postJSON(`/api/download-clients/test/${name}`, { values: form });
      setTest((t) => ({ ...t, [name]: r }));
    } catch (e) {
      setTest((t) => ({ ...t, [name]: { ok: false, message: String(e.message ?? e) } }));
    }
  }

  const status = new Map((clients ?? []).map((c) => [c.name, c]));

  return (
    <div className="space-y-4">
      <section className="surface rounded-lg p-4">
        <h2 className="font-display text-lg mb-2">{t('Active client')}</h2>
        <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
          {t('Auto-grab and the queue watcher route through this client. If unset, the first configured torrent client is used.')}
        </p>
        <select
          aria-label={t('Active client')}
          value={form['download_clients.primary'] ?? ''}
          onChange={(e) => setForm({ ...form, 'download_clients.primary': e.target.value })}
          className="px-3 py-2 text-sm rounded-sm surface-2 outline-hidden"
          style={{ color: 'var(--color-ink)' }}
        >
          <option value="">{t('(auto-pick)')}</option>
          {DOWNLOAD_CLIENTS.map((c) => (
            <option key={c.name} value={c.name}>{t(c.label)}</option>
          ))}
        </select>
        <h3 className="font-display text-base mt-4 mb-1">{t('Remote path mappings')}</h3>
        <p className="font-mono text-xs mb-2" style={{ color: 'var(--color-ink-dim)' }}>
          {t('For a client on another machine (a seedbox, or a NAS with different folders): one {example} per line. Finished downloads are imported once their files appear at the local path.', {
            example: <code>client path=path here</code>,
          })}
        </p>
        <textarea
          aria-label={t('Remote path mappings')}
          rows={3}
          value={form['download_clients.remote_path_mappings'] ?? ''}
          onChange={(e) => setForm({ ...form, 'download_clients.remote_path_mappings': e.target.value })}
          placeholder="/home/me/downloads/arcadarr=/downloads/arcadarr"
          className="w-full max-w-xl px-3 py-2 text-sm rounded-sm surface-2 outline-hidden font-mono"
          style={{ color: 'var(--color-ink)' }}
        />
        <div className="mt-3">
          <button
            onClick={save}
            disabled={saving}
            className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
            style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
          >
            {saving ? t('Saving…') : t('Save')}
          </button>
        </div>
      </section>

      <DownloadHandling form={form} setForm={setForm} save={save} saving={saving} />

      {DOWNLOAD_CLIENTS.map((c) => {
        const s = status.get(c.name);
        return (
          <section key={c.name} className="surface rounded-lg p-4">
            <div className="flex items-center justify-between mb-1">
              <h2 className="font-display text-lg">{t(c.label)}</h2>
              <div className="flex items-center gap-2">
                {s?.active && (
                  <span className="font-mono text-[10px] uppercase tracking-wider"
                        style={{ color: 'var(--color-accent)' }}>
                    {t('Active')}
                  </span>
                )}
                <span className="font-mono text-[10px] uppercase tracking-wider"
                      style={{ color: s?.configured ? 'var(--color-ok)' : 'var(--color-ink-dim)' }}>
                  {s?.configured ? t('Configured') : t('Not configured')}
                </span>
              </div>
            </div>
            <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
              {t(c.blurb)}
            </p>
            <div className="grid gap-3 max-w-xl">
              {c.fields.map((f) => (
                <Field
                  key={f.key}
                  label={t(f.label)}
                  value={form[f.key] ?? ''}
                  onChange={(v) => setForm({ ...form, [f.key]: v })}
                  placeholder={f.placeholder}
                  secret={!!f.secret}
                />
              ))}
            </div>
            <div className="flex items-center gap-2 mt-4">
              <button
                onClick={save}
                disabled={saving}
                className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
                style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
              >
                {saving ? t('Saving…') : t('Save')}
              </button>
              <button
                onClick={() => runTest(c.name)}
                disabled={test[c.name]?.loading}
                className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
              >
                {test[c.name]?.loading ? t('Testing…') : t('Test connection')}
              </button>
              {test[c.name] && !test[c.name].loading && (
                <span className="font-mono text-[10px]"
                      style={{ color: test[c.name].ok ? 'var(--color-ok)' : 'var(--color-bad)' }}>
                  {test[c.name].message}
                </span>
              )}
            </div>
          </section>
        );
      })}
    </div>
  );
}

const NOTIFICATION_CHANNELS = [
  {
    name: 'discord',
    label: 'Discord',
    blurb: N('Posts coloured embeds via an incoming webhook.'),
    fields: [
      { key: 'notifications.discord.webhook_url', label: N('Webhook URL'), secret: true,
        placeholder: 'https://discord.com/api/webhooks/...' },
    ],
  },
  {
    name: 'ntfy',
    label: 'ntfy',
    blurb: N('Push to your phone via ntfy.sh or a self-hosted instance.'),
    fields: [
      { key: 'notifications.ntfy.topic_url', label: N('Topic URL'),
        placeholder: 'https://ntfy.sh/my-arcadarr' },
      { key: 'notifications.ntfy.token', label: N('Bearer token (optional)'), secret: true },
    ],
  },
  {
    name: 'pushover',
    label: 'Pushover',
    blurb: N('Per-user mobile push. Requires an app token + your user key.'),
    fields: [
      { key: 'notifications.pushover.app_token', label: N('App token'), secret: true },
      { key: 'notifications.pushover.user_key',  label: N('User key'),  secret: true },
    ],
  },
  {
    name: 'slack',
    label: 'Slack',
    blurb: N('Posts a Block Kit message via an incoming webhook.'),
    fields: [
      { key: 'notifications.slack.webhook_url', label: N('Webhook URL'), secret: true },
    ],
  },
  {
    name: 'webhook',
    label: N('Generic webhook'),
    blurb: N('POSTs {"event": "...", "context": {...}} to your URL.'),
    fields: [
      { key: 'notifications.webhook.url',         label: N('URL') },
      { key: 'notifications.webhook.auth_header', label: N('Authorization header (optional)'), secret: true,
        placeholder: 'Bearer …' },
    ],
  },
  {
    name: 'smtp',
    label: N('SMTP / email'),
    blurb: N('Plain-text emails. Optional STARTTLS + auth.'),
    fields: [
      { key: 'notifications.smtp.host',         label: N('Host'), placeholder: 'smtp.example.com' },
      { key: 'notifications.smtp.port',         label: N('Port'), placeholder: '587' },
      { key: 'notifications.smtp.username',     label: N('Username (optional)') },
      { key: 'notifications.smtp.password',     label: N('Password (optional)'), secret: true },
      { key: 'notifications.smtp.from_addr',    label: N('From address'), placeholder: 'arcadarr@example.com' },
      { key: 'notifications.smtp.to_addr',      label: N('To address') },
      { key: 'notifications.smtp.use_starttls', label: N('STARTTLS (true/false)'), placeholder: 'true' },
    ],
  },
  {
    name: 'telegram',
    label: 'Telegram',
    blurb: N('A bot posts to a chat. Make the bot with @BotFather, add it to the chat, and use the chat id.'),
    fields: [
      { key: 'notifications.telegram.bot_token', label: N('Bot token'), secret: true },
      { key: 'notifications.telegram.chat_id',   label: N('Chat id'), placeholder: '-1001234567890' },
      { key: 'notifications.telegram.topic_id',  label: N('Topic id (optional, for forum groups)') },
    ],
  },
  {
    name: 'gotify',
    label: 'Gotify',
    blurb: N('Push through your own Gotify server. Make an application there for the token.'),
    fields: [
      { key: 'notifications.gotify.url',       label: N('Server URL'), placeholder: 'http://gotify:80' },
      { key: 'notifications.gotify.app_token', label: N('App token'), secret: true },
      { key: 'notifications.gotify.priority',  label: N('Priority (0-10, optional)'), placeholder: '5' },
    ],
  },
  {
    name: 'apprise',
    label: 'Apprise',
    blurb: N('Through an Apprise API server, to 100+ services. Use a saved config key, or Apprise URLs.'),
    fields: [
      { key: 'notifications.apprise.url',         label: N('Apprise API URL'), placeholder: 'http://apprise:8000' },
      { key: 'notifications.apprise.config_key',  label: N('Config key (or URLs below)') },
      { key: 'notifications.apprise.notify_urls', label: N('Apprise URLs (optional)'), secret: true, placeholder: 'tgram://bottoken/chatid' },
      { key: 'notifications.apprise.tags',        label: N('Tags (optional)') },
    ],
  },
  {
    name: 'pushbullet',
    label: 'Pushbullet',
    blurb: N('Note pushes to your devices. Access token from Pushbullet > Settings > Account.'),
    fields: [
      { key: 'notifications.pushbullet.access_token', label: N('Access token'), secret: true },
      { key: 'notifications.pushbullet.device_iden',  label: N('Device id (optional)') },
      { key: 'notifications.pushbullet.channel_tag',  label: N('Channel tag (optional)') },
    ],
  },
  {
    name: 'signal',
    label: 'Signal',
    blurb: N('Through signal-cli-rest-api with a registered or linked number.'),
    fields: [
      { key: 'notifications.signal.url',           label: N('signal-cli-rest-api URL'), placeholder: 'http://signal-cli:8080' },
      { key: 'notifications.signal.sender_number', label: N('Sender number'), placeholder: '+15551234567' },
      { key: 'notifications.signal.recipients',    label: N('Recipients (comma-separated numbers or group ids)') },
      { key: 'notifications.signal.username',      label: N('Username (optional)') },
      { key: 'notifications.signal.password',      label: N('Password (optional)'), secret: true },
    ],
  },
  {
    name: 'notifiarr',
    label: 'Notifiarr',
    blurb: N('Posts to your Discord through notifiarr.com. API key from Profile > API Keys.'),
    fields: [
      { key: 'notifications.notifiarr.api_key',         label: N('API key'), secret: true },
      { key: 'notifications.notifiarr.discord_channel', label: N('Discord channel id') },
    ],
  },
  {
    name: 'join',
    label: 'Join',
    blurb: N("Pushes to Android and desktop with joaoapps' Join."),
    fields: [
      { key: 'notifications.join.api_key',    label: N('API key'), secret: true },
      { key: 'notifications.join.device_ids', label: N('Device ids (optional, comma-separated)'), placeholder: 'group.all' },
    ],
  },
  {
    name: 'prowl',
    label: 'Prowl',
    blurb: N('Pushes to iOS through prowlapp.com.'),
    fields: [
      { key: 'notifications.prowl.api_key',  label: N('API key'), secret: true },
      { key: 'notifications.prowl.priority', label: N('Priority (-2 to 2, optional)'), placeholder: '0' },
    ],
  },
  {
    name: 'pushcut',
    label: 'Pushcut',
    blurb: N('Triggers a notification you made in the Pushcut app (iOS).'),
    fields: [
      { key: 'notifications.pushcut.api_key',           label: N('API key'), secret: true },
      { key: 'notifications.pushcut.notification_name', label: N('Notification name') },
    ],
  },
  {
    name: 'pushsafer',
    label: 'Pushsafer',
    blurb: N('Pushes to iOS, Android and desktop through pushsafer.com.'),
    fields: [
      { key: 'notifications.pushsafer.private_key', label: N('Private key'), secret: true },
      { key: 'notifications.pushsafer.device',      label: N('Device or group id (optional)'), placeholder: 'a' },
    ],
  },
  {
    name: 'simplepush',
    label: 'Simplepush',
    blurb: N('Pushes to the Simplepush app.'),
    fields: [
      { key: 'notifications.simplepush.key',   label: N('Key'), secret: true },
      { key: 'notifications.simplepush.event', label: N('Event (optional)') },
    ],
  },
  {
    name: 'mailgun',
    label: 'Mailgun',
    blurb: N("Email through Mailgun's API."),
    fields: [
      { key: 'notifications.mailgun.api_key',   label: N('API key'), secret: true },
      { key: 'notifications.mailgun.domain',    label: N('Sending domain'), placeholder: 'mg.example.com' },
      { key: 'notifications.mailgun.from_addr', label: N('From address'), placeholder: 'arcadarr@mg.example.com' },
      { key: 'notifications.mailgun.to_addr',   label: N('To address') },
      { key: 'notifications.mailgun.eu_region', label: N('EU region (true/false)'), placeholder: 'false' },
    ],
  },
  {
    name: 'sendgrid',
    label: 'SendGrid',
    blurb: N('Email through SendGrid. The From address must be a verified sender.'),
    fields: [
      { key: 'notifications.sendgrid.api_key',   label: N('API key'), secret: true },
      { key: 'notifications.sendgrid.from_addr', label: N('From address') },
      { key: 'notifications.sendgrid.to_addr',   label: N('To address') },
    ],
  },
  {
    name: 'custom_script',
    label: N('Custom Script'),
    blurb: N('Runs your own program on every event, with details in arcadarr_* environment variables (like Radarr).'),
    fields: [
      { key: 'notifications.custom_script.path', label: N('Script path (absolute)'), placeholder: '/config/scripts/on-event.sh' },
    ],
  },
];

// Events each channel can send; all on unless turned off per channel.
const NOTIFICATION_EVENTS = [
  { id: 'grabbed', label: N('Grabbed') },
  { id: 'imported', label: N('Imported') },
  { id: 'upgraded', label: N('Upgraded') },
  { id: 'import_failed', label: N('Import failed') },
  { id: 'grab_failed', label: N('Grab failed') },
  { id: 'bad_dump_detected', label: N('Bad dump') },
  { id: 'discovered', label: N('Discovered') },
  { id: 'library_audit_alert', label: N('Library audit') },
  { id: 'health_issue', label: N('Health issue') },
  { id: 'update_available', label: N('Update available') },
];

function eventKey(channel, event) {
  return `notifications.${channel}.events.${event}`;
}

function eventOn(value) {
  if (value === undefined || value === null || value === '') return true;
  return ['1', 'true', 'yes', 'on'].includes(String(value).trim().toLowerCase());
}

function NotificationsPane() {
  const { data: channels, refetch } = useFetch('/api/notifications');
  const { data: settings, refetch: refetchSettings } = useFetch('/api/settings');
  const [form, setForm] = useState({});
  const [saving, setSaving] = useState(false);
  const [test, setTest] = useState({});

  useEffect(() => {
    if (!settings?.values) return;
    const next = {};
    for (const c of NOTIFICATION_CHANNELS) {
      for (const f of c.fields) {
        next[f.key] = settings.values[f.key] ?? '';
      }
      for (const e of NOTIFICATION_EVENTS) {
        next[eventKey(c.name, e.id)] = eventOn(settings.values[eventKey(c.name, e.id)]) ? 'true' : 'false';
      }
    }
    setForm(next);
  }, [settings]);

  async function save() {
    setSaving(true);
    try {
      await fetch('/api/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ values: form }),
        credentials: 'include',
      });
      refetchSettings();
      refetch();
    } finally {
      setSaving(false);
    }
  }

  async function runTest(name) {
    setTest((t) => ({ ...t, [name]: { loading: true } }));
    try {
      const r = await postJSON(`/api/notifications/test/${name}`, { values: form });
      setTest((t) => ({ ...t, [name]: r }));
    } catch (e) {
      setTest((t) => ({ ...t, [name]: { ok: false, message: String(e.message ?? e) } }));
    }
  }

  const status = new Map((channels ?? []).map((c) => [c.name, c]));

  return (
    <div className="space-y-4">
      {NOTIFICATION_CHANNELS.map((c) => {
        const s = status.get(c.name);
        return (
          <section key={c.name} className="surface rounded-lg p-4">
            <div className="flex items-center justify-between mb-1">
              <h2 className="font-display text-lg">{t(c.label)}</h2>
              <span className="font-mono text-[10px] uppercase tracking-wider"
                    style={{ color: s?.configured ? 'var(--color-ok)' : 'var(--color-ink-dim)' }}>
                {s?.configured ? t('Configured') : t('Not configured')}
              </span>
            </div>
            <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
              {t(c.blurb)}
            </p>
            <div className="grid gap-3 max-w-xl">
              {c.fields.map((f) => (
                <Field
                  key={f.key}
                  label={t(f.label)}
                  value={form[f.key] ?? ''}
                  onChange={(v) => setForm({ ...form, [f.key]: v })}
                  placeholder={f.placeholder}
                  secret={!!f.secret}
                />
              ))}
            </div>
            <fieldset className="mt-3 min-w-0">
              <legend className="font-mono text-[10px] uppercase tracking-wider mb-1" style={{ color: 'var(--color-ink-dim)' }}>
                {t('Send on')}
              </legend>
              <div className="flex flex-wrap gap-x-4 gap-y-1">
                {NOTIFICATION_EVENTS.map((e) => {
                  const k = eventKey(c.name, e.id);
                  return (
                    <label key={e.id} className="flex items-center gap-1.5 text-sm">
                      <input
                        type="checkbox"
                        checked={eventOn(form[k])}
                        onChange={(ev) => setForm({ ...form, [k]: ev.target.checked ? 'true' : 'false' })}
                      />
                      {t(e.label)}
                    </label>
                  );
                })}
              </div>
            </fieldset>
            <div className="flex items-center gap-2 mt-4">
              <button
                onClick={save}
                disabled={saving}
                className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
                style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
              >
                {saving ? t('Saving…') : t('Save')}
              </button>
              <button
                onClick={() => runTest(c.name)}
                disabled={test[c.name]?.loading}
                className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
              >
                {test[c.name]?.loading ? t('Sending…') : t('Send test')}
              </button>
              {test[c.name] && !test[c.name].loading && (
                <span className="font-mono text-[10px]"
                      style={{ color: test[c.name].ok ? 'var(--color-ok)' : 'var(--color-bad)' }}>
                  {test[c.name].message}
                </span>
              )}
            </div>
          </section>
        );
      })}
    </div>
  );
}

function SchedulesPane() {
  const { data: loops, refetch } = useFetch('/api/system/loops');
  const { data: settings, refetch: refetchSettings } = useFetch('/api/settings');
  const [pending, setPending] = useState({});
  const [running, setRunning] = useState(null);
  const [error, setError] = useState(null);
  // One save at a time, and none lost: a change made while a save runs (a
  // tick right after typing an interval, whose blur started a save) is
  // remembered and sent, with everything else, when that save ends.
  const values = useRef({});
  const busy = useRef(false);
  const again = useRef(false);

  useEffect(() => {
    if (!settings?.values || busy.current) return;
    const fresh = {
      'loops.queue_watcher.enabled': settings.values['loops.queue_watcher.enabled'] ?? '',
      'loops.grab_sweep.enabled':    settings.values['loops.grab_sweep.enabled'] ?? '',
      'schedules.queue_watcher':     settings.values['schedules.queue_watcher'] ?? '',
      'schedules.grab_sweep':        settings.values['schedules.grab_sweep'] ?? '',
    };
    values.current = fresh;
    setPending(fresh);
  }, [settings]);

  async function save(updates) {
    values.current = { ...values.current, ...updates };
    setPending(values.current);
    if (busy.current) {
      again.current = true;
      return;
    }
    busy.current = true;
    setError(null);
    try {
      do {
        again.current = false;
        try {
          await putJSON('/api/settings', { values: values.current });
        } catch (e) {
          setError(errorText(e));
        }
      } while (again.current);
    } finally {
      busy.current = false;
    }
    refetchSettings();
    refetch();
  }

  async function trigger(name) {
    setRunning(name);
    try {
      await postJSON(`/api/system/loops/${name}/run`);
      refetch();
    } finally {
      setRunning(null);
    }
  }

  return (
    <section className="surface rounded-lg p-4 space-y-4">
      <div>
        <h2 className="font-display text-lg">{t('Schedules')}</h2>
        <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
          {t("Background loops are off by default. Turn one on once you've configured the dependencies it needs (a download client for queue_watcher, an indexer + download client for grab_sweep).")}
        </p>
        {error && (
          <p className="text-xs mt-2" role="alert" style={{ color: 'var(--color-bad)' }}>
            {error}
          </p>
        )}
      </div>
      {(loops ?? []).map((loop) => {
        const enabledKey = `loops.${loop.name}.enabled`;
        const intervalKey = `schedules.${loop.name}`;
        return (
          <div key={loop.name} className="rounded-sm surface-2 p-3 space-y-2">
            <div className="flex items-center justify-between">
              <div>
                <div className="font-display">{loop.name}</div>
                <div className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
                  {t('Interval {seconds}s', { seconds: loop.interval_seconds })}
                  {loop.next_run_at && ` · ${t('next at {time}', { time: new Date(loop.next_run_at * 1000).toLocaleTimeString() })}`}
                </div>
                {loop.last_run && (
                  <div className="font-mono text-[10px]"
                       style={{ color: loop.last_run.ok ? 'var(--color-ok)' : 'var(--color-bad)' }}>
                    {t('Last: {result}', { result: loop.last_run.message ?? (loop.last_run.ok ? t('ok') : t('failed')) })}
                  </div>
                )}
              </div>
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={pending[enabledKey] ? pending[enabledKey] === 'true' : loop.enabled}
                  onChange={(e) =>
                    save({ [enabledKey]: e.target.checked ? 'true' : 'false' })
                  }
                />
                <span className="text-sm">{t('Enabled')}</span>
              </label>
            </div>
            <div className="flex items-center gap-2">
              <label className="text-sm flex items-center gap-2">
                {t('Interval (s):')}
                <input
                  type="number"
                  defaultValue={loop.interval_seconds}
                  onBlur={(e) => save({ [intervalKey]: e.target.value })}
                  className="px-2 py-1 w-24 rounded-sm surface text-sm outline-hidden"
                  style={{ color: 'var(--color-ink)' }}
                />
              </label>
              <button
                onClick={() => trigger(loop.name)}
                disabled={running === loop.name}
                className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface disabled:opacity-50"
              >
                {running === loop.name ? t('Running…') : t('Run now')}
              </button>
            </div>
          </div>
        );
      })}
    </section>
  );
}

function SecurityPane() {
  const { data: status, refetch } = useFetch('/api/security/status');
  const [keyResp, setKeyResp] = useState(null);
  const [keyVisible, setKeyVisible] = useState(false);
  const [pwForm, setPwForm] = useState({ current: '', next: '', confirm: '' });
  const [pwBusy, setPwBusy] = useState(false);
  const [pwError, setPwError] = useState(null);
  const [pwOk, setPwOk] = useState(false);
  const [toggleBusy, setToggleBusy] = useState(false);
  const [toggleError, setToggleError] = useState(null);

  async function loadKey() {
    try {
      const r = await getJSON('/api/security/api-key');
      setKeyResp(r);
    } catch (e) {
      const msg = String(e.message ?? e);
      setKeyResp({
        error: msg.includes('401')
          ? t('Sign in to see the API key. Set a password above first.')
          : msg,
      });
    }
  }

  useEffect(() => {
    if (status && (!status.auth_required || status.authenticated)) loadKey();
  }, [status?.auth_required, status?.authenticated, status?.has_password]);

  async function toggleLocalBypass(enabled) {
    setToggleBusy(true);
    setToggleError(null);
    try {
      const res = await fetch('/api/security/local-bypass', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled }),
        credentials: 'include',
      });
      if (!res.ok) {
        const b = await res.json().catch(() => ({}));
        throw new Error(b.detail || t('Could not save.'));
      }
      refetch();
    } catch (e) {
      setToggleError(e);
    } finally {
      setToggleBusy(false);
    }
  }

  async function rotateKey() {
    const r = await postJSON('/api/security/api-key/rotate');
    setKeyResp(r);
    setKeyVisible(true);
  }

  function copyKey() {
    if (keyResp?.api_key) navigator.clipboard?.writeText(keyResp.api_key);
  }

  async function changePassword(e) {
    e.preventDefault();
    setPwBusy(true);
    setPwError(null);
    setPwOk(false);
    if (pwForm.next !== pwForm.confirm) {
      setPwError(new Error(t("Passwords don't match.")));
      setPwBusy(false);
      return;
    }
    try {
      const body = { new_password: pwForm.next };
      if (status?.has_password) body.current_password = pwForm.current;
      const res = await fetch('/api/security/password', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
        credentials: 'include',
      });
      if (!res.ok) {
        const b = await res.json().catch(() => ({}));
        throw new Error(b.detail || t('Could not save password.'));
      }
      setPwForm({ current: '', next: '', confirm: '' });
      setPwOk(true);
      refetch();
    } catch (e) {
      setPwError(e);
    } finally {
      setPwBusy(false);
    }
  }

  async function toggleAuth(enabled) {
    setToggleBusy(true);
    setToggleError(null);
    try {
      const res = await fetch('/api/security/auth-required', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled }),
        credentials: 'include',
      });
      if (!res.ok) {
        const b = await res.json().catch(() => ({}));
        throw new Error(b.detail || t('Could not toggle.'));
      }
      refetch();
    } catch (e) {
      setToggleError(e);
    } finally {
      setToggleBusy(false);
    }
  }

  if (!status) return <LoadingShimmer />;

  return (
    <div className="space-y-4">
      <section className="surface rounded-lg p-4">
        <h2 className="font-display text-lg">{t('Forms login')}</h2>
        <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
          {t('When enabled, the web UI requires a password to access. External clients (Prowlarr, download clients) keep using the API key — that keeps working regardless of this toggle.')}
        </p>
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={!!status.auth_required}
            disabled={toggleBusy || !status.has_password}
            onChange={(e) => toggleAuth(e.target.checked)}
          />
          <span className="text-sm">
            {t('Require password to access the UI')}
          </span>
        </label>
        {!status.has_password && (
          <p className="font-mono text-[10px] mt-2" style={{ color: 'var(--color-ink-dim)' }}>
            {t('Set a password below before you can flip this on.')}
          </p>
        )}
        {!status.auth_required && (
          <p className="font-mono text-[10px] mt-2" style={{ color: 'var(--color-warn)' }}>
            {t('Sign-in is off: anyone who can reach this address can use Arcadarr.')}
          </p>
        )}
        {status.auth_required && (
          <label className="flex items-center gap-2 mt-3">
            <input
              type="checkbox"
              checked={!!status.local_bypass}
              disabled={toggleBusy || !status.has_password}
              onChange={(e) => toggleLocalBypass(e.target.checked)}
            />
            <span className="text-sm">
              {t('Not required for local addresses (your home network)')}
            </span>
          </label>
        )}
        {status.auth_required && (
          <p
            className="font-mono text-[10px] mt-2"
            style={{ color: status.local_bypass ? 'var(--color-warn)' : 'var(--color-ink-dim)' }}
          >
            {t('Behind a reverse proxy, every visitor can look local. Leave this off unless ARCADARR_TRUSTED_PROXIES names exactly your proxy\'s address (never "*"). See docs/auth.md.')}
          </p>
        )}
        {toggleError && (
          <div className="font-mono text-[10px] mt-2" style={{ color: 'var(--color-bad)' }}>
            {String(toggleError.message ?? toggleError)}
          </div>
        )}
      </section>

      <section className="surface rounded-lg p-4">
        <h2 className="font-display text-lg">
          {status.has_password ? t('Change password') : t('Set password')}
        </h2>
        <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
          {status.has_password
            ? t('Lost it? On the host, run {command}', { command: <code>arcadarr reset-auth</code> })
            : t('No password set yet. Pick something at least 8 characters.')}
        </p>
        <form onSubmit={changePassword} className="grid gap-3 max-w-sm">
          {status.has_password && (
            <Field
              label={t('Current password')}
              value={pwForm.current}
              onChange={(v) => setPwForm({ ...pwForm, current: v })}
              secret
            />
          )}
          <Field
            label={t('New password')}
            value={pwForm.next}
            onChange={(v) => setPwForm({ ...pwForm, next: v })}
            secret
          />
          <Field
            label={t('Confirm new password')}
            value={pwForm.confirm}
            onChange={(v) => setPwForm({ ...pwForm, confirm: v })}
            secret
          />
          <div className="flex items-center gap-2">
            <button
              type="submit"
              disabled={pwBusy || pwForm.next.length < 8}
              className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
              style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
            >
              {pwBusy ? t('Saving…') : t('Save')}
            </button>
            {pwOk && (
              <span className="font-mono text-[10px]" style={{ color: 'var(--color-ok)' }}>
                {t('Saved')}
              </span>
            )}
            {pwError && (
              <span className="font-mono text-[10px]" style={{ color: 'var(--color-bad)' }}>
                {String(pwError.message ?? pwError)}
              </span>
            )}
          </div>
        </form>
      </section>

      <ApiKeysSection />
      <BackupSecrets />
      <section className="surface rounded-lg p-4">
        <h2 className="font-display text-lg">{t('Legacy single API key')}</h2>
        <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
          {t('Original single-key field. Continues to work for backward compatibility; prefer named keys above for new integrations.')}
        </p>
        <div className="flex items-center gap-2">
          <input
            type={keyVisible ? 'text' : 'password'}
            readOnly
            value={keyResp?.api_key ?? ''}
            placeholder={keyResp?.error ?? t('loading…')}
            className="flex-1 px-3 py-2 text-sm rounded-sm surface-2 outline-hidden font-mono"
            style={{ color: 'var(--color-ink)' }}
            aria-label={t('Legacy API key')}
          />
          <button
            onClick={() => setKeyVisible((v) => !v)}
            className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
          >
            {keyVisible ? t('Hide') : t('Show')}
          </button>
          <button
            onClick={copyKey}
            className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
          >
            {t('Copy')}
          </button>
          <button
            onClick={rotateKey}
            className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider"
            style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
          >
            {t('Rotate')}
          </button>
        </div>
      </section>
    </div>
  );
}

// System > Backups sends people here to set the passphrase; the webhook sends
// each new backup somewhere else. Saved secrets come back as *** and are kept
// when left so (unless the webhook's address changes: then the server asks for
// the header again).
const BACKUP_FIELDS = [
  { key: 'security.backup_passphrase', label: N('Passphrase'), secret: true,
    help: N('New backups are locked with AES-256. Write it down somewhere safe: without it an encrypted backup can’t be opened by anyone. Leave it empty for unencrypted backups.') },
  { key: 'security.backup_webhook_url', label: N('Send each backup to (optional)'), secret: false,
    help: N('An address that receives each new backup as a file upload.') },
  { key: 'security.backup_webhook_auth_header', label: N('Authorization header (optional)'), secret: true },
];

function BackupSecrets() {
  const { data: settings, refetch } = useFetch('/api/settings');
  // What's typed so far, over the saved values (*** for a saved secret).
  const [edits, setEdits] = useState({});
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState(null);
  const form = Object.fromEntries(
    BACKUP_FIELDS.map((f) => [f.key, edits[f.key] ?? settings?.values?.[f.key] ?? '']),
  );

  async function save() {
    setSaving(true);
    setMessage(null);
    try {
      await putJSON('/api/settings', { values: form });
      setMessage({ ok: true, text: t('Saved.') });
      setEdits({});
      refetch();
    } catch (e) {
      setMessage({ ok: false, text: errorText(e) });
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="surface rounded-lg p-4">
      <h2 className="font-display text-lg">{t('Backups')}</h2>
      <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
        {t('Backups hold your saved keys and passwords. Encrypt them if they’re kept anywhere others can read.')}
      </p>
      <div className="grid gap-3 max-w-xl">
        {BACKUP_FIELDS.map((f) => (
          <label key={f.key} className="block">
            <span className="font-mono text-[10px] uppercase tracking-wider" style={{ color: 'var(--color-ink-dim)' }}>
              {t(f.label)}
            </span>
            <input
              type={f.secret ? 'password' : 'text'}
              value={form[f.key] ?? ''}
              onChange={(e) => setEdits({ ...edits, [f.key]: e.target.value })}
              placeholder={f.secret ? t('(unchanged if left as ***)') : ''}
              autoComplete="off"
              className="block w-full mt-1 px-3 py-2 text-sm rounded-sm surface-2 outline-hidden"
              style={{ color: 'var(--color-ink)' }}
            />
            {f.help && (
              <span className="block mt-1 font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>{t(f.help)}</span>
            )}
          </label>
        ))}
      </div>
      <div className="flex items-center gap-2 mt-4 flex-wrap">
        <button
          onClick={save}
          disabled={saving || !settings}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {saving ? t('Saving…') : t('Save')}
        </button>
        {message && (
          <span role={message.ok ? 'status' : 'alert'} className="font-mono text-[10px]"
                style={{ color: message.ok ? 'var(--color-ok)' : 'var(--color-bad)' }}>
            {message.text}
          </span>
        )}
      </div>
    </section>
  );
}

function ApiKeysSection() {
  const { data: keys, refetch } = useFetch('/api/security/api-keys');
  const [name, setName] = useState('');
  const [creating, setCreating] = useState(false);
  const [justCreated, setJustCreated] = useState(null);
  const [error, setError] = useState(null);

  async function create(e) {
    e.preventDefault();
    if (!name) return;
    setCreating(true);
    setError(null);
    try {
      const res = await fetch('/api/security/api-keys', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name }),
        credentials: 'include',
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.detail || t('Could not create key.'));
      }
      const body = await res.json();
      setJustCreated(body);
      setName('');
      refetch();
    } catch (e) {
      setError(e);
    } finally {
      setCreating(false);
    }
  }

  async function revoke(id) {
    await postJSON(`/api/security/api-keys/${id}/revoke`);
    refetch();
  }

  async function destroy(id) {
    await fetch(`/api/security/api-keys/${id}`, { method: 'DELETE', credentials: 'include' });
    refetch();
  }

  const list = keys ?? [];

  return (
    <section className="surface rounded-lg p-4">
      <h2 className="font-display text-lg">{t('Named API keys')}</h2>
      <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
        {t('One key per integration. The plaintext shows exactly once at creation — copy it then. Revoked keys stop authenticating immediately; deleted keys are gone for good.')}
      </p>

      <form onSubmit={create} className="flex items-center gap-2 mb-4">
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder={t('e.g. prowlarr, deluge, monitoring')}
          className="flex-1 px-3 py-2 text-sm rounded-sm surface-2 outline-hidden"
          style={{ color: 'var(--color-ink)' }}
          aria-label={t('Key name')}
        />
        <button
          type="submit"
          disabled={creating || !name}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {creating ? '…' : t('Create')}
        </button>
      </form>

      {error && (
        <div className="font-mono text-[10px] mb-3" style={{ color: 'var(--color-bad)' }}>
          {String(error.message ?? error)}
        </div>
      )}

      {justCreated && (
        <div className="surface-2 rounded-sm p-3 mb-4" style={{ borderLeft: '3px solid var(--color-accent)' }}>
          <div className="font-mono text-[10px] uppercase tracking-wider mb-1"
               style={{ color: 'var(--color-accent)' }}>
            {t('New key — copy now')}
          </div>
          <div className="font-mono text-sm break-all">{justCreated.key}</div>
          <button
            onClick={() => navigator.clipboard?.writeText(justCreated.key)}
            className="mt-2 px-2 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface"
          >
            {t('Copy')}
          </button>
          <button
            onClick={() => setJustCreated(null)}
            className="mt-2 ml-2 px-2 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface"
          >
            {t("I've saved it")}
          </button>
        </div>
      )}

      {list.length === 0 ? (
        <div className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
          {t('No named keys yet.')}
        </div>
      ) : (
        <ul className="rounded-sm surface-2 divide-y divider">
          {list.map((k) => (
            <li key={k.id} className="px-3 py-2 flex items-center justify-between text-sm">
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <span className="font-display">{k.name}</span>
                  {k.revoked && (
                    <span className="font-mono text-[10px] uppercase tracking-wider"
                          style={{ color: 'var(--color-bad)' }}>
                      {t('Revoked')}
                    </span>
                  )}
                </div>
                <div className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
                  {k.key_prefix}…
                  {` · ${t('created {date}', { date: new Date(k.created_at).toLocaleDateString() })}`}
                  {` · ${k.last_used_at
                    ? t('last used {date}', { date: new Date(k.last_used_at).toLocaleString() })
                    : t('never used')}`}
                </div>
              </div>
              <div className="flex gap-2">
                {!k.revoked && (
                  <button
                    onClick={() => revoke(k.id)}
                    className="px-2 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface"
                  >
                    {t('Revoke')}
                  </button>
                )}
                <button
                  onClick={() => destroy(k.id)}
                  className="px-2 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface"
                >
                  {t('Delete')}
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

// Where an upgrade puts the ROM it replaced (organize/recycle.py). Empty keeps
// the old behaviour: the replaced file stays next to the new one.
// Off = an in-place library: imports stay where they land and the library
// folder is only read, so it can be mounted read-only (services/library_dir.py).
export function LibraryOrganizeSection() {
  const { data: settings, refetch } = useFetch('/api/settings');
  const [saving, setSaving] = useState(false);
  const raw = settings?.values?.['library.organize'];
  const envVar = settings?.env_controlled?.['library.organize'];
  const on = raw == null || raw === '' ? true : !['0', 'false', 'no', 'off'].includes(String(raw).toLowerCase());

  async function set(value) {
    setSaving(true);
    try {
      await fetch('/api/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ values: { 'library.organize': value ? 'true' : 'false' } }),
        credentials: 'include',
      });
      refetch();
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="surface rounded-lg p-4">
      <h2 className="font-display text-lg mb-1">{t('Library')}</h2>
      <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
        {t('On: Arcadarr files each import into the library folder (hardlink, or a copy across drives), so it needs to write there. Off: an in-place library. Imports stay where they land and the library folder is only read, so it can be mounted read-only.')}
      </p>
      <label className="flex items-center gap-2 font-mono text-xs">
        <input
          type="checkbox"
          checked={on}
          disabled={saving || !settings || !!envVar}
          onChange={(e) => set(e.target.checked)}
          aria-describedby={envVar ? 'library-organize-env' : undefined}
        />
        {t('File imports into the library')}
      </label>
      {envVar && (
        <p id="library-organize-env" className="font-mono text-xs mt-2" style={{ color: 'var(--color-warn)' }}>
          {t('Set by the environment ({setting}). Change or remove the variable to change this.', {
            setting: `${envVar}=${on ? 'true' : 'false'}`,
          })}
        </p>
      )}
    </section>
  );
}

function RecycleBinSection() {
  const { data: settings, refetch } = useFetch('/api/settings');
  const [path, setPath] = useState('');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (settings?.values) setPath(settings.values['library.recycle_bin'] ?? '');
  }, [settings]);

  async function save() {
    setSaving(true);
    try {
      await fetch('/api/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ values: { 'library.recycle_bin': path } }),
        credentials: 'include',
      });
      refetch();
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="surface rounded-lg p-4">
      <h2 className="font-display text-lg mb-1">{t('Recycle bin')}</h2>
      <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
        {t("When an upgrade replaces a ROM, or Requestarr's Search again takes out a copy reported as bad, the old file (with the tracks its .cue / .gdi / .m3u lists) moves here, logged in _moves_log.csv. Arcadarr never empties it. Leave empty to keep replaced files where they are; a copy taken out by Search again is then deleted.")}
      </p>
      <div className="max-w-xl">
        <Field label={t('Folder')} value={path} onChange={setPath} placeholder="/recycle/arcadarr" />
      </div>
      <div className="mt-3">
        <button
          onClick={save}
          disabled={saving}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {saving ? t('Saving…') : t('Save')}
        </button>
      </div>
    </section>
  );
}

function MaintenancePane() {
  const { data: dats, refetch, loading } = useFetch('/api/system/dats');
  const [refreshing, setRefreshing] = useState(false);

  async function refresh() {
    setRefreshing(true);
    try {
      await postJSON('/api/system/dats/refresh');
      refetch();
    } finally {
      setRefreshing(false);
    }
  }

  const grouped = (dats ?? []).reduce((acc, d) => {
    (acc[d.source] = acc[d.source] || []).push(d);
    return acc;
  }, {});
  const sources = ['nointro', 'redump', 'unknown'];

  return (
    <div className="space-y-4">
      <LibraryOrganizeSection />
      <RecycleBinSection />
    <section className="surface rounded-lg p-4 space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="font-display text-lg">{t('Verification dats')}</h2>
          <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
            {t('Drop No-Intro and Redump {dat} files into {folder}, then refresh. Sub-folders named {nointro} or {redump} classify the source explicitly.', {
              dat: <code>.dat</code>,
              folder: <code>$ARCADARR_DATA_DIR/dats/</code>,
              nointro: <code>no-intro</code>,
              redump: <code>redump</code>,
            })}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <label className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2 cursor-pointer">
            {t('Upload .dat')}
            <input
              type="file"
              accept=".dat,.xml"
              className="hidden"
              onChange={async (e) => {
                const f = e.target.files?.[0];
                if (!f) return;
                const fd = new FormData();
                fd.append('file', f);
                await fetch('/api/system/dats/upload', {
                  method: 'POST',
                  body: fd,
                  credentials: 'include',
                });
                refetch();
                e.target.value = '';
              }}
            />
          </label>
          <button
            onClick={refresh}
            disabled={refreshing}
            className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2 disabled:opacity-50"
          >
            {refreshing ? t('Refreshing…') : t('Refresh')}
          </button>
        </div>
      </div>

      {loading && (
        <LoadingShimmer />
      )}

      {!loading && (dats?.length ?? 0) === 0 && (
        <div className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
          {t('No dat files loaded yet. Drop some into the dats directory and click Refresh.')}
        </div>
      )}

      {sources.map((src) => {
        const items = grouped[src] ?? [];
        if (items.length === 0) return null;
        const totalEntries = items.reduce((s, d) => s + (d.entry_count ?? 0), 0);
        return (
          <div key={src} className="rounded-sm surface-2 overflow-hidden">
            <div className="px-3 py-2 flex items-center justify-between">
              <span className="font-display text-sm">{SOURCE_LABEL[src] ?? src}</span>
              <span className="font-mono text-[10px] uppercase tracking-wider"
                    style={{ color: 'var(--color-ink-dim)' }}>
                {tp(items.length, '{n} file', '{n} files')} · {tp(totalEntries, '{n} entry', '{n} entries')}
              </span>
            </div>
            <ul className="divide-y divider">
              {items.map((d) => (
                <li key={d.path} className="px-3 py-2 flex items-center justify-between text-sm">
                  <div className="min-w-0">
                    <div className="truncate">{d.name}</div>
                    <div className="font-mono text-[10px] truncate"
                         style={{ color: 'var(--color-ink-dim)' }}>
                      {d.path}{d.version ? ` · v${d.version}` : ''}
                    </div>
                  </div>
                  <span className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
                    {d.entry_count.toLocaleString()}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        );
      })}
      <DatSourcesSection />
    </section>
    <GamelistExportSection />
    <PostImportHookSection />
    <ListsSection />
    <ImportListSourcesSection />
    </div>
  );
}


function PostImportHookSection() {
  const { data: settings, refetch } = useFetch('/api/settings');
  const [path, setPath] = useState('');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setPath(settings?.values?.['post_import.trigger_file_path'] ?? '');
  }, [settings?.values]);

  async function save() {
    setSaving(true);
    try {
      await putJSON('/api/settings', {
        values: { 'post_import.trigger_file_path': path },
      });
      refetch();
    } finally { setSaving(false); }
  }

  return (
    <section className="surface rounded-lg p-4 space-y-3">
      <h2 className="font-display text-lg">{t('Post-import trigger file')}</h2>
      <p className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
        {t('After every successful import, Arcadarr writes a small JSON record to this path. Tools that watch a file (Steam ROM Manager, EmuDeck parsers, custom rsync hooks) can use the mtime change to re-scan. Leave blank to disable. Relative paths resolve under {folder}.', {
          folder: <code>ARCADARR_DATA_DIR</code>,
        })}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <input
          value={path}
          onChange={(e) => setPath(e.target.value)}
          placeholder="/srm-watch/arcadarr-trigger.json"
          className="flex-1 min-w-[min(260px,100%)] px-3 py-2 text-sm rounded-sm surface-2 outline-hidden"
          style={{ color: 'var(--color-ink)' }}
        />
        <button
          onClick={save}
          disabled={saving}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {saving ? t('Saving…') : t('Save')}
        </button>
      </div>
    </section>
  );
}


function GamelistExportSection() {
  const { data: platforms } = useFetch('/api/platforms');
  const list = platforms ?? [];
  const enabled = list.filter((p) => p.enabled !== false && (p.game_count ?? 0) > 0);

  return (
    <section className="surface rounded-lg p-4 space-y-3">
      <h2 className="font-display text-lg">{t('EmulationStation gamelist export')}</h2>
      <p className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
        {t("Per-platform {file} built from Arcadarr's metadata. Drop the file in the same folder as the ROMs and your front-end (ES-DE, Batocera, RetroPie) reads it instead of re-scraping.", {
          file: <code>gamelist.xml</code>,
        })}
      </p>
      {enabled.length === 0 ? (
        <p className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
          {t('No platforms with games yet — import a ROM first.')}
        </p>
      ) : (
        <div className="flex flex-wrap gap-2">
          {enabled.map((p) => (
            <a
              key={p.slug}
              href={withBase(`/api/platforms/${p.slug}/gamelist.xml`)}
              download
              className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
              title={tp(p.game_count ?? 0, '{n} game', '{n} games')}
            >
              {p.short_name || p.name}
              <span className="font-mono text-[10px] ml-1"
                    style={{ color: 'var(--color-ink-dim)' }}>
                ({p.game_count})
              </span>
            </a>
          ))}
        </div>
      )}
      <GamelistAutoWrite />
    </section>
  );
}


function GamelistAutoWrite() {
  const { data: settings, refetch } = useFetch('/api/settings');
  const [auto, setAuto] = useState(false);
  const [dir, setDir] = useState('');
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);

  useEffect(() => {
    const v = settings?.values ?? {};
    setAuto(['1', 'true', 'yes', 'on'].includes(String(v['gamelist.auto_write'] ?? '').toLowerCase()));
    setDir(v['gamelist.directory'] ?? '');
  }, [settings?.values]);

  async function save() {
    setBusy(true);
    try {
      await putJSON('/api/settings', {
        values: { 'gamelist.auto_write': auto ? 'true' : 'false', 'gamelist.directory': dir },
      });
      refetch();
    } finally { setBusy(false); }
  }

  async function writeNow() {
    setBusy(true);
    setResult(null);
    try {
      setResult(await postJSON('/api/platforms/gamelists/write', {}));
    } catch (e) {
      setResult({ error: e.message });
    } finally { setBusy(false); }
  }

  const failed = (result?.results ?? []).filter((r) => !r.ok);

  return (
    <div className="space-y-2 pt-2" style={{ borderTop: '1px solid var(--color-line, rgba(127,127,127,0.2))' }}>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} />
        {t('Update the gamelist after every import')}
      </label>
      <p className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
        {t('Leave the folder blank to write {file} next to the ROMs (RetroPie, Batocera). For ES-DE, enter its gamelists folder, such as {folder}. Existing entries are merged, so play counts and favourites are kept. ES-DE shows new games after a restart.', {
          file: <code>gamelist.xml</code>,
          folder: <code> ~/ES-DE/gamelists</code>,
        })}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <input
          value={dir}
          onChange={(e) => setDir(e.target.value)}
          placeholder={t('Gamelists folder (optional)')}
          className="flex-1 min-w-[min(260px,100%)] px-3 py-2 text-sm rounded-sm surface-2 outline-hidden"
          style={{ color: 'var(--color-ink)' }}
        />
        <button
          onClick={save}
          disabled={busy}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {t('Save')}
        </button>
        <button
          onClick={writeNow}
          disabled={busy}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2 disabled:opacity-50"
        >
          {t('Write all now')}
        </button>
      </div>
      {result && (
        <p className="font-mono text-xs" style={{ color: result.error || failed.length ? 'var(--color-bad)' : 'var(--color-ink-dim)' }}>
          {result.error
            ? result.error
            : tp(result.written ?? 0, 'Wrote {n} gamelist.', 'Wrote {n} gamelists.')
              + (failed.length ? ` ${t('Failed: {list}', { list: failed.map((r) => `${r.platform} (${r.error})`).join('; ') })}` : '')}
        </p>
      )}
    </div>
  );
}


const IMPORT_LIST_SOURCES = [
  {
    name: 'custom',
    label: N('Custom list (JSON URL)'),
    blurb: N('Any URL that returns a JSON array of games, or Arcadarr\'s own export. Each game needs a platform_slug (snes, n64, ps1 …) and a title.'),
    fields: [
      { key: 'import_lists.custom.url', label: N('List URL'), placeholder: 'https://example.com/my-list.json' },
      { key: 'import_lists.custom.auth_header', label: N('Authorization header (optional)'), secret: true, placeholder: 'Bearer …' },
    ],
  },
  {
    name: 'arcadarr',
    label: N('Another Arcadarr'),
    blurb: N('Adds the games another Arcadarr has. Use the API key from Settings > Security on that instance.'),
    fields: [
      { key: 'import_lists.arcadarr.url', label: N('Arcadarr URL'), placeholder: 'http://other-host:6502' },
      { key: 'import_lists.arcadarr.api_key', label: N('API key'), secret: true },
      { key: 'import_lists.arcadarr.monitored_only', label: N('Only monitored games (true/false)'), placeholder: 'true' },
      { key: 'import_lists.arcadarr.platforms', label: N('Platforms (optional, comma-separated)'), placeholder: 'snes, gba' },
    ],
  },
];


function ImportListSourcesSection() {
  const { data: settings, refetch } = useFetch('/api/settings');
  const { data: sources, refetch: refetchSources } = useFetch('/api/lists/sources');
  const [form, setForm] = useState({});
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState({});
  const [syncResult, setSyncResult] = useState(null);

  useEffect(() => {
    const v = settings?.values ?? {};
    const next = { 'import_lists.monitor': v['import_lists.monitor'] ?? '' };
    IMPORT_LIST_SOURCES.forEach((src) => src.fields.forEach((f) => { next[f.key] = v[f.key] ?? ''; }));
    setForm(next);
  }, [settings?.values]);

  const configured = new Map((sources ?? []).map((s) => [s.name, s.configured]));

  async function save(keys) {
    setBusy(true);
    try {
      const values = Object.fromEntries(keys.map((k) => [k, form[k] ?? '']));
      await putJSON('/api/settings', { values });
      refetch();
      refetchSources();
    } finally { setBusy(false); }
  }

  async function test(name) {
    setStatus((s) => ({ ...s, [name]: { loading: true } }));
    try {
      const r = await postJSON(`/api/lists/sources/${name}/test`, { values: form });
      setStatus((s) => ({ ...s, [name]: r }));
    } catch (e) {
      setStatus((s) => ({ ...s, [name]: { ok: false, message: String(e.message ?? e) } }));
    }
  }

  async function sync(dryRun) {
    setBusy(true);
    setSyncResult(null);
    try {
      setSyncResult(await postJSON(`/api/lists/sources/sync?dry_run=${dryRun}`, {}));
    } catch (e) {
      setSyncResult({ error: String(e.message ?? e) });
    } finally { setBusy(false); }
  }

  const monitorOff = String(form['import_lists.monitor'] ?? '').toLowerCase() === 'false';

  return (
    <section className="surface rounded-lg p-4 space-y-4">
      <div>
        <h2 className="font-display text-lg">{t('Import lists')}</h2>
        <p className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
          {t('Lists that Arcadarr checks on a schedule (Settings > Schedules, "import_lists") and adds new games from. Games are only ever added, never removed.')}
        </p>
      </div>
      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          checked={!monitorOff}
          onChange={(e) => {
            const v = e.target.checked ? 'true' : 'false';
            setForm((f) => ({ ...f, 'import_lists.monitor': v }));
          }}
        />
        {t('Monitor games added from lists, so Arcadarr searches for them')}
      </label>
      {IMPORT_LIST_SOURCES.map((src) => (
        <div key={src.name} className="space-y-2 pt-3" style={{ borderTop: '1px solid var(--color-line, rgba(127,127,127,0.2))' }}>
          <div className="flex items-center justify-between">
            <h3 className="font-display">{t(src.label)}</h3>
            <span className="font-mono text-[10px] uppercase tracking-wider"
                  style={{ color: configured.get(src.name) ? 'var(--color-ok)' : 'var(--color-ink-dim)' }}>
              {configured.get(src.name) ? t('Configured') : t('Not configured')}
            </span>
          </div>
          <p className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>{t(src.blurb)}</p>
          <div className="grid gap-3 max-w-xl">
            {src.fields.map((f) => (
              <label key={f.key} className="block">
                <span className="font-mono text-[10px] uppercase tracking-wider" style={{ color: 'var(--color-ink-dim)' }}>
                  {t(f.label)}
                </span>
                <input
                  type={f.secret ? 'password' : 'text'}
                  value={form[f.key] ?? ''}
                  onChange={(e) => setForm({ ...form, [f.key]: e.target.value })}
                  placeholder={f.secret ? t('(unchanged if left as ***)') : (f.placeholder ?? '')}
                  className="block w-full mt-1 px-3 py-2 text-sm rounded-sm surface-2 outline-hidden"
                  style={{ color: 'var(--color-ink)' }}
                />
              </label>
            ))}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              onClick={() => save([...src.fields.map((f) => f.key), 'import_lists.monitor'])}
              disabled={busy}
              className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
              style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
            >
              {t('Save')}
            </button>
            <button
              onClick={() => test(src.name)}
              disabled={status[src.name]?.loading}
              className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
            >
              {status[src.name]?.loading ? t('Testing…') : t('Test')}
            </button>
            {status[src.name] && !status[src.name].loading && (
              <span className="font-mono text-[10px]" style={{ color: status[src.name].ok ? 'var(--color-ok)' : 'var(--color-bad)' }}>
                {status[src.name].message}
              </span>
            )}
          </div>
        </div>
      ))}
      <div className="flex flex-wrap items-center gap-2 pt-3" style={{ borderTop: '1px solid var(--color-line, rgba(127,127,127,0.2))' }}>
        <button
          onClick={() => sync(true)}
          disabled={busy}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2 disabled:opacity-50"
        >
          {t('Preview sync')}
        </button>
        <button
          onClick={() => sync(false)}
          disabled={busy}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {t('Sync now')}
        </button>
        {syncResult && (
          <span className="font-mono text-xs" style={{ color: syncResult.error || syncResult.errors ? 'var(--color-bad)' : 'var(--color-ink-dim)' }}>
            {syncResult.error
              ? syncResult.error
              : syncResult.lists === 0
                ? t('No lists are set up yet.')
                : (syncResult.dry_run
                  ? tp(syncResult.added ?? 0, 'Would add {n} game.', 'Would add {n} games.')
                  : tp(syncResult.added ?? 0, 'Added {n} game.', 'Added {n} games.'))
                  + (syncResult.results ?? []).filter((r) => !r.ok).map((r) => ` ${r.label}: ${r.error}`).join('')}
          </span>
        )}
      </div>
    </section>
  );
}


function ListsSection() {
  const [csvText, setCsvText] = useState('');
  const [dryRun, setDryRun] = useState(true);
  const [updateExisting, setUpdateExisting] = useState(false);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);

  async function importCsv() {
    if (!csvText.trim()) return;
    setBusy(true); setResult(null);
    try {
      const r = await postJSON('/api/lists/import-csv', {
        csv_text: csvText,
        dry_run: dryRun,
        update_existing: updateExisting,
      });
      setResult(r);
    } catch (e) {
      setResult({ error: String(e.message ?? e) });
    } finally { setBusy(false); }
  }

  return (
    <section className="surface rounded-lg p-4 space-y-3">
      <h2 className="font-display text-lg">{t('Lists import / export')}</h2>
      <p className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
        {t('Round-trip your library as JSON or CSV. Imports match by {key} then by case-insensitive title; never delete. Use {dryRun} to preview without writing.', {
          key: <code> (platform_slug, slug)</code>,
          dryRun: <strong>{t('Dry run')}</strong>,
        })}
      </p>

      <div className="flex flex-wrap gap-2">
        <a
          href={withBase('/api/lists/export?fmt=json')}
          download
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
        >
          {t('Export JSON')}
        </a>
        <a
          href={withBase('/api/lists/export?fmt=csv')}
          download
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
        >
          {t('Export CSV')}
        </a>
        <a
          href={withBase('/api/lists/export?fmt=json&monitored_only=true')}
          download
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
        >
          {t('Export JSON (monitored only)')}
        </a>
      </div>

      <div className="pt-2 border-t divider">
        <div className="font-mono text-[10px] uppercase tracking-wider mb-2"
             style={{ color: 'var(--color-ink-dim)' }}>
          {t('Import CSV')}
        </div>
        <textarea
          value={csvText} onChange={(e) => setCsvText(e.target.value)}
          rows={6}
          placeholder="platform_slug,slug,title,monitored,publisher,developer&#10;snes,chrono-trigger,Chrono Trigger,true,Square,Square"
          className="w-full px-3 py-2 text-xs font-mono rounded-sm surface-2 outline-hidden"
          style={{ color: 'var(--color-ink)' }}
        />
        <div className="flex flex-wrap items-center gap-3 mt-2">
          <label className="text-xs flex items-center gap-1">
            <input type="checkbox" checked={dryRun} onChange={(e) => setDryRun(e.target.checked)} />
            {t('Dry run')}
          </label>
          <label className="text-xs flex items-center gap-1">
            <input type="checkbox" checked={updateExisting} onChange={(e) => setUpdateExisting(e.target.checked)} />
            {t('Update existing')}
          </label>
          <button
            onClick={importCsv}
            disabled={busy || !csvText.trim()}
            className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
            style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
          >
            {busy ? t('Importing…') : t('Import')}
          </button>
        </div>
        {result && (
          <pre className="mt-3 p-2 text-[10px] font-mono rounded-sm surface-2 whitespace-pre-wrap"
               style={{ color: result.error ? 'var(--color-bad)' : 'var(--color-ink-dim)' }}>
            {JSON.stringify(result, null, 2)}
          </pre>
        )}
      </div>
    </section>
  );
}

function DatSourcesSection() {
  const { data: sources, refetch } = useFetch('/api/system/dats/sources');
  const [form, setForm] = useState({
    name: '', url: '', classification: 'unknown', auth_header: '',
  });
  const [creating, setCreating] = useState(false);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState(null);

  async function add(e) {
    e.preventDefault();
    setCreating(true);
    setError(null);
    try {
      const res = await fetch('/api/system/dats/sources', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...form, auth_header: form.auth_header || null }),
        credentials: 'include',
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.detail || t('Could not add source.'));
      }
      setForm({ name: '', url: '', classification: 'unknown', auth_header: '' });
      refetch();
    } catch (e) {
      setError(e);
    } finally {
      setCreating(false);
    }
  }

  async function remove(id) {
    await fetch(`/api/system/dats/sources/${id}`, { method: 'DELETE', credentials: 'include' });
    refetch();
  }

  async function runNow() {
    setRunning(true);
    try {
      await postJSON('/api/system/dats/sources/run-now');
      refetch();
    } finally { setRunning(false); }
  }

  const list = sources ?? [];

  return (
    <div className="rounded-sm surface-2 p-3 mt-4">
      <div className="flex items-center justify-between mb-2">
        <h3 className="font-display text-sm">{t('Auto-fetch sources')}</h3>
        <button
          onClick={runNow}
          disabled={running || list.length === 0}
          className="px-3 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface disabled:opacity-50"
        >
          {running ? t('Fetching…') : t('Fetch all now')}
        </button>
      </div>
      <p className="font-mono text-[10px] mb-3" style={{ color: 'var(--color-ink-dim)' }}>
        {t('URLs the dat fetcher loop pulls daily. Classification routes the file into a sub-folder so the verification cache classifies it correctly.')}
      </p>

      <form onSubmit={add} className="grid gap-2 mb-3 sm:grid-cols-2">
        <input
          value={form.name}
          onChange={(e) => setForm({ ...form, name: e.target.value })}
          placeholder={t('Name')}
          className="px-2 py-1.5 text-xs rounded-sm surface outline-hidden"
          style={{ color: 'var(--color-ink)' }}
          aria-label={t('Source name')}
        />
        <select
          value={form.classification}
          onChange={(e) => setForm({ ...form, classification: e.target.value })}
          className="px-2 py-1.5 text-xs rounded-sm surface outline-hidden"
          style={{ color: 'var(--color-ink)' }}
          aria-label={t('Classification')}
        >
          <option value="unknown">{t('Unclassified')}</option>
          <option value="nointro">No-Intro</option>
          <option value="redump">Redump</option>
        </select>
        <input
          value={form.url}
          onChange={(e) => setForm({ ...form, url: e.target.value })}
          placeholder="https://example.com/foo.dat"
          className="sm:col-span-2 px-2 py-1.5 text-xs rounded-sm surface outline-hidden font-mono"
          style={{ color: 'var(--color-ink)' }}
          aria-label={t('URL')}
        />
        <input
          value={form.auth_header}
          onChange={(e) => setForm({ ...form, auth_header: e.target.value })}
          placeholder={t('Authorization header (optional)')}
          className="sm:col-span-2 px-2 py-1.5 text-xs rounded-sm surface outline-hidden font-mono"
          style={{ color: 'var(--color-ink)' }}
          aria-label={t('Authorization header')}
        />
        <button
          type="submit"
          disabled={creating || !form.name || !form.url}
          className="sm:col-span-2 px-2 py-1.5 rounded-sm text-[10px] font-mono uppercase tracking-wider disabled:opacity-50"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {creating ? '…' : t('Add source')}
        </button>
      </form>

      {error && (
        <div className="font-mono text-[10px] mb-2" style={{ color: 'var(--color-bad)' }}>
          {String(error.message ?? error)}
        </div>
      )}

      {list.length === 0 ? (
        <div className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
          {t('No sources yet.')}
        </div>
      ) : (
        <ul className="rounded-sm surface divide-y divider">
          {list.map((s) => (
            <li key={s.id} className="px-3 py-2 flex items-center justify-between text-sm">
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <span className="font-display">{s.name}</span>
                  <span className="font-mono text-[9px] uppercase tracking-wider"
                        style={{ color: 'var(--color-ink-dim)' }}>
                    {SOURCE_LABEL[s.classification] ?? s.classification}
                  </span>
                </div>
                <div className="font-mono text-[10px] truncate"
                     style={{ color: 'var(--color-ink-dim)' }}>
                  {s.url}
                </div>
                {s.last_status && (
                  <div className="font-mono text-[10px] mt-0.5"
                       style={{ color: s.last_status === 'ok' ? 'var(--color-ok)' : 'var(--color-bad)' }}>
                    {t('Last: {result}', { result: s.last_status })}
                    {s.last_size_bytes ? ` · ${(s.last_size_bytes / 1024).toFixed(0)} KB` : ''}
                  </div>
                )}
              </div>
              <button
                onClick={() => remove(s.id)}
                className="px-2 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface"
              >
                {t('Remove')}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Stub({ label }) {
  return (
    <section className="surface rounded-lg p-6">
      <div className="font-display text-lg mb-1">{t(label)}</div>
      <div className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
        {t('Coming in a later batch.')}
      </div>
    </section>
  );
}


// ---------- Discovery (Monitor Rules) ----------


const RULE_KINDS = ['developer', 'publisher', 'genre', 'franchise'];

function DiscoveryPane() {
  const { data: rules, refetch } = useFetch('/api/monitor-rules');
  const [kind, setKind] = useState('developer');
  const [value, setValue] = useState('');
  const [busy, setBusy] = useState(false);

  async function add(e) {
    e.preventDefault();
    if (!value.trim()) return;
    setBusy(true);
    try {
      await postJSON('/api/monitor-rules', { kind, value: value.trim() });
      setValue('');
      refetch();
    } finally { setBusy(false); }
  }

  async function remove(id) {
    await del(`/api/monitor-rules/${id}`);
    refetch();
  }

  const list = rules ?? [];

  return (
    <div className="space-y-4">
      <section className="surface rounded-lg p-4">
        <h2 className="font-display text-lg mb-1">{t('Monitor rules')}</h2>
        <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
          {t("When a new game appears in the discovery feed and matches one of these rules, it's auto-monitored. Match kinds: {developer}, {publisher}, {genre}, {franchise}.", {
            developer: <code>developer</code>,
            publisher: <code>publisher</code>,
            genre: <code>genre</code>,
            franchise: <code>franchise</code>,
          })}
        </p>

        <form onSubmit={add} className="flex flex-wrap items-center gap-2 mb-3">
          <select
            value={kind} onChange={(e) => setKind(e.target.value)}
            aria-label={t('Rule type')}
            className="px-2 py-1 text-xs font-mono rounded-sm surface-2 outline-hidden"
          >
            {RULE_KINDS.map((k) => <option key={k} value={k}>{k}</option>)}
          </select>
          <input
            value={value} onChange={(e) => setValue(e.target.value)}
            placeholder={kind === 'genre' ? 'RPG' : kind === 'franchise' ? 'Castlevania' : 'Squaresoft'}
            className="flex-1 min-w-[min(200px,100%)] px-3 py-1.5 text-sm rounded-sm surface-2 outline-hidden"
            style={{ color: 'var(--color-ink)' }}
          />
          <button
            type="submit" disabled={busy || !value.trim()}
            className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
            style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
          >
            {busy ? '…' : t('Add rule')}
          </button>
        </form>

        {list.length === 0 ? (
          <p className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
            {t('No rules yet. Discovery still runs but only auto-monitors games whose existing franchise / publisher / etc. is already in your library.')}
          </p>
        ) : (
          <ul className="rounded-sm surface-2 divide-y divider">
            {list.map((r) => (
              <li key={r.id} className="px-3 py-2 flex items-center justify-between text-sm">
                <div>
                  <span className="font-mono text-[10px] uppercase tracking-wider mr-2"
                        style={{ color: 'var(--color-accent)' }}>
                    {r.kind}
                  </span>
                  <span>{r.value}</span>
                </div>
                <button onClick={() => remove(r.id)}
                        className="text-[10px] font-mono uppercase tracking-wider"
                        style={{ color: 'var(--color-ink-dim)' }}>
                  {t('Remove')}
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}


// ---------- Integrations (RetroAchievements + Webhooks) ----------


const WEBHOOK_ACTIONS = ['run_grab_sweep', 'run_rescan', 'monitor_igdb', 'noop'];

function IntegrationsPane() {
  return (
    <div className="space-y-4">
      <RetroAchievementsSection />
      <WebhooksSection />
    </div>
  );
}


function RetroAchievementsSection() {
  const { data: settings, refetch } = useFetch('/api/settings');
  const [form, setForm] = useState({});
  const [test, setTest] = useState(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setForm({
      'retroachievements.username': settings?.values?.['retroachievements.username'] ?? '',
      'retroachievements.api_key':  settings?.values?.['retroachievements.api_key']  ?? '',
    });
  }, [settings?.values]);

  async function save() {
    setSaving(true);
    try {
      await putJSON('/api/settings', { values: form });
      refetch();
    } finally { setSaving(false); }
  }

  async function runTest() {
    setTest({ loading: true });
    try {
      const r = await postJSON('/api/retroachievements/test', { values: form });
      setTest(r);
    } catch (e) {
      setTest({ ok: false, detail: String(e.message ?? e) });
    }
  }

  return (
    <section className="surface rounded-lg p-4">
      <h2 className="font-display text-lg mb-1">RetroAchievements</h2>
      <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
        {t('Operator-supplied API key + username from {site}. Read-only progress overlay; we never post anything back.', {
          site: <code>retroachievements.org</code>,
        })}
      </p>
      <div className="grid gap-3 max-w-xl">
        <Field
          label={t('Username')} placeholder={t('your-RA-handle')}
          value={form['retroachievements.username'] ?? ''}
          onChange={(v) => setForm({ ...form, 'retroachievements.username': v })}
        />
        <Field
          label={t('API key')} secret
          value={form['retroachievements.api_key'] ?? ''}
          onChange={(v) => setForm({ ...form, 'retroachievements.api_key': v })}
        />
      </div>
      <div className="flex items-center gap-2 mt-4">
        <button
          onClick={save} disabled={saving}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {saving ? t('Saving…') : t('Save')}
        </button>
        <button
          onClick={runTest} disabled={test?.loading}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
        >
          {t('Test')}
        </button>
        {test && !test.loading && (
          <span className="font-mono text-[10px] uppercase tracking-wider"
                style={{ color: test.ok ? 'var(--color-ok)' : 'var(--color-bad)' }}>
            {test.ok ? <CircleCheck size={12} className="inline mr-1" aria-label={t('Passed:')} role="img" /> : <CircleX size={12} className="inline mr-1" aria-label={t('Failed:')} role="img" />}{test.detail}
          </span>
        )}
      </div>
    </section>
  );
}


function WebhooksSection() {
  const { data: hooks, refetch } = useFetch('/api/webhooks');
  const [name, setName] = useState('');
  const [action, setAction] = useState('run_grab_sweep');
  const [busy, setBusy] = useState(false);
  const [reveal, setReveal] = useState({});

  async function create(e) {
    e.preventDefault();
    if (!name.trim()) return;
    setBusy(true);
    try {
      await postJSON('/api/webhooks', { name: name.trim(), action });
      setName('');
      refetch();
    } finally { setBusy(false); }
  }

  async function remove(id) {
    await del(`/api/webhooks/${id}`);
    refetch();
  }

  async function rotate(id) {
    const ok = await confirmDialog({
      title: t('Make a new token?'),
      body: t('Anything still using the old token stops working right away.'),
      confirmLabel: t('Make a new token'),
    });
    if (!ok) return;
    await postJSON(`/api/webhooks/${id}/rotate-token`);
    refetch();
  }

  return (
    <section className="surface rounded-lg p-4">
      <h2 className="font-display text-lg mb-1">{t('Incoming webhooks')}</h2>
      <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
        {t('External systems POST to {path} with the token (header {header} or query {query}) to trigger an action.', {
          path: <code>/api/webhooks/incoming/&lt;name&gt;</code>,
          header: <code>X-Webhook-Token</code>,
          query: <code>?token=</code>,
        })}
      </p>

      <form onSubmit={create} className="flex flex-wrap items-center gap-2 mb-3">
        <input
          aria-label={t('hook name (e.g. nightly-grab)')}
          value={name} onChange={(e) => setName(e.target.value)}
          placeholder={t('hook name (e.g. nightly-grab)')}
          className="flex-1 min-w-[min(200px,100%)] px-3 py-1.5 text-sm rounded-sm surface-2 outline-hidden"
          style={{ color: 'var(--color-ink)' }}
        />
        <select
          aria-label={t('Action')}
          value={action} onChange={(e) => setAction(e.target.value)}
          className="px-2 py-1.5 text-xs font-mono rounded-sm surface-2 outline-hidden"
        >
          {WEBHOOK_ACTIONS.map((a) => <option key={a} value={a}>{a}</option>)}
        </select>
        <button
          type="submit" disabled={busy || !name.trim()}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {busy ? '…' : t('Create')}
        </button>
      </form>

      {(hooks ?? []).length === 0 ? (
        <p className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
          {t('No webhook receivers configured.')}
        </p>
      ) : (
        <ul className="rounded-sm surface-2 divide-y divider">
          {hooks.map((h) => (
            <li key={h.id} className="p-3 space-y-1">
              <div className="flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="font-display text-sm">
                    {h.name}{' '}
                    <span className="font-mono text-[10px]"
                          style={{ color: h.enabled ? 'var(--color-ok)' : 'var(--color-ink-dim)' }}>
                      {h.enabled ? t('enabled') : t('disabled')}
                    </span>
                  </div>
                  <div className="font-mono text-[10px]"
                       style={{ color: 'var(--color-ink-dim)' }}>
                    {h.action} · {tp(h.call_count ?? 0, '{n} call', '{n} calls')}
                    {h.last_called_at && ` · ${t('last {date}', { date: h.last_called_at.slice(0, 10) })}`}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <button onClick={() => rotate(h.id)}
                          className="px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm surface">
                    {t('Rotate')}
                  </button>
                  <button onClick={() => remove(h.id)}
                          className="px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm"
                          style={{ color: 'var(--color-bad)', border: '1px solid var(--color-line)' }}>
                    {t('Delete')}
                  </button>
                </div>
              </div>
              <div className="flex items-center gap-2">
                <code className="flex-1 font-mono text-[10px] truncate px-2 py-1 rounded-sm surface"
                      style={{ color: 'var(--color-ink-dim)' }}>
                  {reveal[h.id] ? h.token : '•'.repeat(40)}
                </code>
                <button onClick={() => setReveal({ ...reveal, [h.id]: !reveal[h.id] })}
                        className="text-[10px] font-mono uppercase tracking-wider"
                        style={{ color: 'var(--color-ink-dim)' }}>
                  {reveal[h.id] ? t('Hide') : t('Reveal')}
                </button>
                <button onClick={() => navigator.clipboard?.writeText(h.token)}
                        className="text-[10px] font-mono uppercase tracking-wider"
                        style={{ color: 'var(--color-ink-dim)' }}>
                  {t('Copy')}
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}


// ---------- About ----------


function AboutPane() {
  const { data: version } = useFetch('/api/system/version');
  const { data: health } = useFetch('/api/system/health');

  return (
    <div className="space-y-4">
      <section className="surface rounded-lg p-4 space-y-3">
        <h2 className="font-display text-lg">{t('About this Arcadarr')}</h2>
        <p className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
          {t("What's running on this box right now. Useful when reporting bugs or comparing across instances.")}
        </p>

        <dl className="grid grid-cols-1 sm:grid-cols-[180px_1fr] gap-y-1 text-sm">
          <Term label={t('Version')}>{version?.version ?? '—'}</Term>
          <Term label="Python">{version?.python_version ?? '—'}</Term>
          <Term label={t('Platform')}>{version?.platform ?? '—'}</Term>
          <Term label={t('Hostname')}>{version?.hostname ?? '—'}</Term>
          <Term label={t('Started at')}>{version?.started_at ?? '—'}</Term>
        </dl>
      </section>

      <UpdatesSection />

      <section className="surface rounded-lg p-4 space-y-3">
        <h2 className="font-display text-lg">{t('Health')}</h2>
        <p className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
          {t('From {path}. Your reverse-proxy or Kubernetes probe can call it without a key, but then it gets only the overall status and version; the checks below need sign-in or the API key.', {
            path: <code>/api/system/health</code>,
          })}
        </p>
        {!health ? (
          <LoadingShimmer variant="block" count={6} />
        ) : (
          <pre className="text-[11px] font-mono p-3 rounded-sm surface-2 overflow-x-auto"
               style={{ color: 'var(--color-ink-dim)' }}>
            {JSON.stringify(health, null, 2)}
          </pre>
        )}
      </section>

      <section className="surface rounded-lg p-4 space-y-2 text-sm">
        <h2 className="font-display text-lg">{t('Project')}</h2>
        <ul className="space-y-1">
          <li>
            <a href={REPO_URL}
               target="_blank" rel="noopener noreferrer" className="underline"
               style={{ color: 'var(--color-accent)' }}>
              {t('GitHub repository')}
            </a>
          </li>
          <li>
            <a href={`${REPO_URL}/blob/main/CHANGELOG.md`}
               target="_blank" rel="noopener noreferrer" className="underline"
               style={{ color: 'var(--color-accent)' }}>
              {t('Changelog')}
            </a>
          </li>
          <li>
            <a href={`${REPO_URL}/issues`}
               target="_blank" rel="noopener noreferrer" className="underline"
               style={{ color: 'var(--color-accent)' }}>
              {t('File a bug')}
            </a>
          </li>
        </ul>
        <p className="font-mono text-xs mt-2"
           style={{ color: 'var(--color-ink-dim)' }}>
          {t('Licensed GPL-3.0 — same as Sonarr / Radarr / Prowlarr / Lidarr.')}
        </p>
      </section>
    </div>
  );
}

// The daily "new version available" check (services/update_check.py).
function UpdatesSection() {
  const { data, refetch } = useFetch('/api/system/update');
  const [busy, setBusy] = useState(false);

  async function setEnabled(on) {
    setBusy(true);
    try {
      await fetch('/api/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ values: { 'updates.check_enabled': on ? 'true' : 'false' } }),
        credentials: 'include',
      });
      refetch();
    } finally {
      setBusy(false);
    }
  }

  async function checkNow() {
    setBusy(true);
    try {
      await fetch('/api/system/update/check', { method: 'POST', credentials: 'include' });
      refetch();
    } finally {
      setBusy(false);
    }
  }

  let line = t('Not checked yet.');
  if (data && !data.enabled) line = t('The check is off.');
  else if (data?.update_available) line = t('Arcadarr {version} is available.', { version: String(data.latest).replace(/^v/, '') });
  else if (data?.checked_at) line = t('Up to date (checked {time}).', { time: new Date(data.checked_at).toLocaleString() });

  return (
    <section className="surface rounded-lg p-4 space-y-3">
      <h2 className="font-display text-lg">{t('Updates')}</h2>
      <p className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
        {t('Once a day Arcadarr asks GitHub for its latest release, and for the release notes when you open System > Updates. Nothing about this install is sent. Pre-releases are never offered. Docker: pull the new image; pip: {pip}; Homebrew: {brew}.', {
          pip: 'pip install -U arcadarr',
          brew: 'brew upgrade arcadarr',
        })}
      </p>
      <p className="text-sm" role="status">
        {line}{' '}
        {data?.update_available && data.url && (
          <a href={data.url} target="_blank" rel="noopener noreferrer" className="underline" style={{ color: 'var(--color-accent)' }}>
            {t('Release notes')}
          </a>
        )}
      </p>
      <div className="flex items-center gap-4 flex-wrap">
        <label className="flex items-center gap-2 font-mono text-xs">
          <input
            type="checkbox"
            checked={data?.enabled ?? true}
            disabled={busy || !data}
            onChange={(e) => setEnabled(e.target.checked)}
          />
          {t('Check for new versions')}
        </label>
        <button
          onClick={checkNow}
          disabled={busy || !data?.enabled}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
          style={{ background: 'var(--color-surface-2)', color: 'var(--color-ink)' }}
        >
          {busy ? t('Checking…') : t('Check now')}
        </button>
      </div>
    </section>
  );
}

function Term({ label, children }) {
  return (
    <>
      <dt className="font-mono text-[10px] uppercase tracking-wider self-center"
          style={{ color: 'var(--color-ink-dim)' }}>
        {label}
      </dt>
      <dd className="font-mono text-xs min-w-0 break-words">{children}</dd>
    </>
  );
}
