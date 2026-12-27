import { Fragment, useEffect, useState } from 'react';
import { THEMES, useTheme } from '../theme.js';
import { DENSITIES, useDensity } from '../density.js';
import { FONTS, useFont } from '../fonts.js';
import { getJSON, postJSON, putJSON, del } from '../api.js';
import { useFetch } from '../useFetch.js';
import { LoadingShimmer } from '../components/EmptyState.jsx';

// The public repository (under the mrjustinstudio organization).
const REPO_URL = 'https://github.com/mrjustinstudio/arcadarr';

const SOURCE_LABEL = {
  nointro: 'No-Intro',
  redump: 'Redump',
  unknown: 'Unclassified',
};

const METADATA_FIELDS = [
  {
    provider: 'igdb',
    label: 'IGDB',
    blurb: 'Primary source. Free key at api.igdb.com (Twitch).',
    fields: [
      { key: 'metadata.igdb.client_id',    label: 'Client ID',    secret: false },
      { key: 'metadata.igdb.client_secret', label: 'Client secret', secret: true },
    ],
  },
  {
    provider: 'thegamesdb',
    label: 'TheGamesDB',
    blurb: 'Strong retro coverage, community-maintained. Free key at thegamesdb.net.',
    fields: [
      { key: 'metadata.thegamesdb.api_key', label: 'API key', secret: true },
    ],
  },
  {
    provider: 'mobygames',
    label: 'MobyGames',
    blurb: 'Deepest pre-NES + obscure-platform coverage. Free tier at mobygames.com/info/api.',
    fields: [
      { key: 'metadata.mobygames.api_key', label: 'API key', secret: true },
    ],
  },
  {
    provider: 'screenscraper',
    label: 'ScreenScraper',
    blurb: 'Best-in-class for arcade / MAME. Developer creds required, optional user creds raise rate limits.',
    fields: [
      { key: 'metadata.screenscraper.dev_id',       label: 'Developer ID',       secret: false },
      { key: 'metadata.screenscraper.dev_password', label: 'Developer password', secret: true },
      { key: 'metadata.screenscraper.user',         label: 'User (optional)',    secret: false },
      { key: 'metadata.screenscraper.password',     label: 'User password (optional)', secret: true },
    ],
  },
];

const SECTIONS = [
  'Metadata', 'Indexers', 'Download Clients', 'Quality Profiles',
  'Discovery', 'Schedules', 'Notifications', 'Integrations',
  'Security', 'Maintenance', 'Setup Wizard', 'About',
];

export default function Settings() {
  const [theme, setTheme] = useTheme();
  const [pane, setPane] = useState('Appearance');
  return (
    <div>
      <div className="mb-4">
        <h1 className="font-display text-2xl tracking-wider">Settings</h1>
        <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
          All configuration
        </p>
      </div>

      <div className="grid lg:grid-cols-[200px_1fr] gap-4 min-w-0">
        <label className="lg:hidden block">
          <span className="sr-only">Settings section</span>
          <select
            value={pane}
            onChange={(e) => setPane(e.target.value)}
            className="w-full min-h-[44px] px-3 rounded-sm surface-2 font-body"
            style={{ color: 'var(--color-ink)' }}
          >
            {['Appearance', ...SECTIONS].map((s) => (
              <option key={s} value={s}>{s}</option>
            ))}
          </select>
        </label>
        <nav className="hidden lg:block surface rounded-lg p-2 h-fit" aria-label="Settings sections">
          {['Appearance', ...SECTIONS].map((s) => (
            <button
              key={s}
              onClick={() => setPane(s)}
              className="w-full text-left px-3 py-2 text-sm font-body rounded-sm"
              style={{
                background: pane === s ? 'var(--color-surface-2)' : 'transparent',
                color: pane === s ? 'var(--color-ink)' : 'var(--color-ink-dim)',
              }}
            >
              {s}
            </button>
          ))}
        </nav>

        <div className="min-w-0">
          {pane === 'Appearance' && (
            <AppearancePane theme={theme} setTheme={setTheme} />
          )}
          {pane === 'Metadata' && <MetadataPane />}
          {pane === 'Indexers' && <IndexersPane />}
          {pane === 'Quality Profiles' && <QualityPane />}
          {pane === 'Download Clients' && <DownloadClientsPane />}
          {pane === 'Notifications' && <NotificationsPane />}
          {pane === 'Schedules' && <SchedulesPane />}
          {pane === 'Security' && <SecurityPane />}
          {pane === 'Maintenance' && <MaintenancePane />}
          {pane === 'Discovery' && <DiscoveryPane />}
          {pane === 'Integrations' && <IntegrationsPane />}
          {pane === 'About' && <AboutPane />}
          {!['Appearance', 'Metadata', 'Indexers', 'Quality Profiles', 'Download Clients', 'Notifications', 'Schedules', 'Security', 'Maintenance', 'Discovery', 'Integrations', 'About'].includes(pane) && (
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
  return (
    <div className="space-y-4">
      <section className="surface rounded-lg p-4" aria-labelledby="reading-font">
        <h2 id="reading-font" className="font-mono text-[11px] uppercase tracking-wider mb-1"
            style={{ color: 'var(--color-ink-dim)' }}>
          Reading font
        </h2>
        <p className="text-sm mb-3" style={{ color: 'var(--color-ink-dim)' }}>
          For the text on every page, in any theme. Saved in this browser.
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
              <div className="text-base" style={{ fontFamily: f.sample }}>{f.label}</div>
              <div className="text-xs" style={{ fontFamily: f.sample, color: 'var(--color-ink-dim)' }}>
                {f.blurb}
              </div>
            </button>
          ))}
        </div>
      </section>

      <section className="surface rounded-lg p-4">
        <h2 className="font-mono text-[11px] uppercase tracking-wider mb-3"
            style={{ color: 'var(--color-ink-dim)' }}>
          Theme
        </h2>
        <div className="grid gap-2"
             style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))' }}>
          {THEMES.map((t) => (
            <button
              key={t.id}
              onClick={() => setTheme(t.id)}
              className="text-left p-3 rounded-sm surface-2 transition"
              style={{ outline: t.id === theme ? '2px solid var(--color-accent)' : 'none' }}
            >
              <div className="font-display text-sm">{t.label}</div>
              <div className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
                {t.blurb}
              </div>
            </button>
          ))}
        </div>
      </section>

      <section className="surface rounded-lg p-4">
        <h2 className="font-mono text-[11px] uppercase tracking-wider mb-3"
            style={{ color: 'var(--color-ink-dim)' }}>
          Density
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
              <div className="font-display text-sm">{d.label}</div>
              <div className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
                {d.blurb}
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
    <section className="surface rounded-lg p-4" aria-label="Box art from IGDB">
      <h2 className="font-display text-lg">Box art from IGDB</h2>
      <p className="text-xs mt-1" style={dim}>
        {n(data.missing)} games have no box art. Arcadarr reads IGDB's list of games for each
        system and matches yours by name. When it isn't sure, the game stays without a cover.
        Covers you already have are never changed.
      </p>
      {data.screenshots > 0 && (
        <p className="text-xs mt-2" style={dim}>
          {n(data.screenshots)} of them show a screenshot from ES-DE's media folder until they get a
          cover. New pictures there are picked up every 6 hours.
        </p>
      )}
      {!data.ready && (
        <p className="text-xs mt-2" style={dim}>
          Add the IGDB Client ID and Client secret above, then Save.
        </p>
      )}
      {running && (
        <p className="text-xs mt-2" role="status">
          {data.stage ? `Looking up ${data.stage}. ` : 'Looking up… '}
          {n(data.checked)} of {n(data.total)} games checked, {n(data.found)} covers found.
        </p>
      )}
      {running && data.total > 0 && (
        <progress
          className="w-full mt-2 h-2"
          aria-label="Games checked"
          max={data.total}
          value={data.checked}
          style={{ accentColor: 'var(--color-accent)' }}
        />
      )}
      {!running && data.finished_at && !data.error && (
        <p className="text-xs mt-2" role="status">
          Last run found box art for {n(data.found)} of {n(data.total)} games.
        </p>
      )}
      {!running && data.warning && !data.error && (
        <p className="text-xs mt-2 pl-3 py-1" role="alert" style={{ borderLeft: '3px solid #f59e0b' }}>
          {data.warning}
        </p>
      )}
      {(data.error || problem) && (
        <p className="text-xs mt-2" role="alert" style={{ color: '#ef4444' }}>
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
          Find box art ({n(data.unchecked)} to check)
        </button>
        <button
          onClick={() => start(true)}
          disabled={!data.ready || running || data.missing === 0}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2 disabled:opacity-50"
        >
          Look again for all {n(data.missing)}
        </button>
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
      const r = await postJSON(`/api/metadata/test/${provider}`);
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
                  style={{ color: configured.get(block.provider) ? '#22c55e' : 'var(--color-ink-dim)' }}>
              {configured.get(block.provider) ? 'Configured' : 'Not configured'}
            </span>
          </div>
          <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
            {block.blurb}
          </p>
          <div className="grid gap-3 max-w-xl">
            {block.fields.map((f) => (
              <label key={f.key} className="block">
                <span className="font-mono text-[10px] uppercase tracking-wider"
                      style={{ color: 'var(--color-ink-dim)' }}>
                  {f.label}
                </span>
                <input
                  type={f.secret ? 'password' : 'text'}
                  value={form[f.key] ?? ''}
                  onChange={(e) => setForm({ ...form, [f.key]: e.target.value })}
                  placeholder={f.secret ? '(unchanged if left as ***)' : ''}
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
              {saving ? 'Saving…' : 'Save'}
            </button>
            <button
              onClick={() => runTest(block.provider)}
              className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
              disabled={test[block.provider]?.loading}
            >
              {test[block.provider]?.loading ? 'Testing…' : 'Test connection'}
            </button>
            {savedAt && (
              <span className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
                Saved {savedAt.toLocaleTimeString()}
              </span>
            )}
            {test[block.provider] && !test[block.provider].loading && (
              <span
                className="font-mono text-[10px]"
                style={{ color: test[block.provider].ok ? '#22c55e' : '#ef4444' }}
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
      const r = await postJSON('/api/indexers/test/prowlarr');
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
                style={{ color: prowlarr?.configured ? '#22c55e' : 'var(--color-ink-dim)' }}>
            {prowlarr?.configured ? 'Configured' : 'Not configured'}
          </span>
        </div>
        <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
          Aggregator for many indexers. Set its URL + API key in your Prowlarr instance.
        </p>
        <div className="grid gap-3 max-w-xl">
          <Field
            label="URL" value={form['indexers.prowlarr.url'] ?? ''}
            onChange={(v) => setForm({ ...form, 'indexers.prowlarr.url': v })}
            placeholder="http://prowlarr.local:9696"
          />
          <Field
            label="API key" value={form['indexers.prowlarr.api_key'] ?? ''}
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
            {saving ? 'Saving…' : 'Save'}
          </button>
          <button
            onClick={runTest}
            disabled={test?.loading}
            className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
          >
            {test?.loading ? 'Testing…' : 'Test connection'}
          </button>
          {test && !test.loading && (
            <span className="font-mono text-[10px]"
                  style={{ color: test.ok ? '#22c55e' : '#ef4444' }}>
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
            Refresh
          </button>
        </div>
        <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
          Drop community-contributed YAML definitions into <code>$ARCADARR_DATA_DIR/indexers/</code>{' '}
          and click Refresh.
        </p>
        {cardigannList.length === 0 && (
          <div className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
            No Cardigann definitions loaded.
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
                      style={{ color: '#22c55e' }}>
                  Loaded
                </span>
              </li>
            ))}
          </ul>
        )}
        {(cardigannErrors?.length ?? 0) > 0 && (
          <div className="mt-3">
            <div className="font-mono text-[10px] uppercase tracking-wider mb-1"
                 style={{ color: '#ef4444' }}>
              Load errors
            </div>
            <ul className="rounded-sm surface-2 divide-y divider">
              {cardigannErrors.map((e) => (
                <li key={e.path} className="px-3 py-2 text-xs">
                  <div className="truncate font-mono" style={{ color: 'var(--color-ink-dim)' }}>
                    {e.path}
                  </div>
                  <div style={{ color: '#ef4444' }}>{e.message}</div>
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
      <h2 className="font-display text-lg mb-1">Federated registry</h2>
      <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
        Browse a registry of Cardigann indexer YAMLs and install them in one click. There's
        no registry by default: enter the address of one you trust.
      </p>

      <div className="flex items-center gap-2 mb-3">
        <input
          value={url} onChange={(e) => setUrl(e.target.value)}
          placeholder={regUrl?.default || 'https://example.com/registry.json'}
          aria-label="Registry address"
          className="flex-1 px-3 py-2 text-sm rounded-sm surface-2 outline-hidden"
          style={{ color: 'var(--color-ink)' }}
        />
        <button
          onClick={saveUrl}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
        >
          Save
        </button>
        <button
          onClick={loadRegistry}
          disabled={loading}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {loading ? 'Fetching…' : 'Browse'}
        </button>
      </div>

      {err && (
        <div className="text-xs mb-2" style={{ color: '#ef4444' }}>{err}</div>
      )}

      {registry === null && !loading && (
        <p className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
          Click <strong>Browse</strong> to fetch the registry.
        </p>
      )}

      {registry && registry.length === 0 && (
        <p className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
          Registry is empty.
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
                    {busy[entry.id] === 'uninstall' ? '…' : 'Uninstall'}
                  </button>
                ) : (
                  <button
                    onClick={() => install(entry.id)}
                    disabled={busy[entry.id]}
                    className="px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm"
                    style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
                  >
                    {busy[entry.id] === 'install' ? '…' : 'Install'}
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
        <h2 className="font-display text-lg">Indexer health</h2>
        <button onClick={refetch}
                className="px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm surface-2">
          Refresh
        </button>
      </div>
      <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
        Per-indexer search outcomes: success/fail counts, average latency, last status
        message. Reset by deleting rows from the IndexerHealth table.
      </p>
      {rows.length === 0 ? (
        <p className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
          No searches recorded yet.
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
                        style={{ color: successRate >= 80 ? '#22c55e' : successRate >= 50 ? '#eab308' : '#ef4444' }}>
                    {successRate != null ? `${successRate}%` : '—'}
                  </span>
                </div>
                <div className="font-mono text-[10px]"
                     style={{ color: 'var(--color-ink-dim)' }}>
                  {r.success_count ?? 0} ok · {r.fail_count ?? 0} fail
                  {avgLatency != null && ` · ${avgLatency}ms avg`}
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
        <h2 className="font-display text-lg">Quality profiles</h2>
        <button
          onClick={() => setEditing({ name: '', region_order: ['USA', 'Europe', 'Japan', 'World'],
                                     categories: ['home_console'], require_verified: false,
                                     cutoff: 0, reject_regex: [], prefer_regex: [] })}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
        >
          + New
        </button>
      </div>
      <p className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
        Profiles drive auto-grab decisions. The default profile applies to any platform whose
        category doesn't match a more specific profile.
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
                    Default
                  </span>
                )}
              </div>
              <div className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
                {p.region_order.join(' › ')}
                {p.require_verified ? ' · verified-only' : ''}
                {' · cutoff '}{p.cutoff}
              </div>
            </div>
            <button
              onClick={() => setEditing({ ...p })}
              className="font-mono text-[10px] uppercase tracking-wider px-2 py-1 rounded-sm surface-2"
            >
              Edit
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
      <h2 className="font-display text-lg mb-1">Trash Guides-style presets</h2>
      <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
        One-click profile starters. Applying a preset upserts its profile by name —
        re-applying overwrites; renaming a preset-derived profile turns it into your own.
      </p>
      {result && (
        <div className="mb-3 text-xs" style={{ color: result.ok ? '#22c55e' : '#ef4444' }}>
          {result.ok ? `Applied → ${result.name}` : `Failed: ${result.detail}`}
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
              {busy[p.id] ? '…' : 'Apply'}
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
          {isNew ? 'New profile' : `Editing — ${profile.name}`}
        </div>
        <button onClick={onClose} className="text-lg leading-none w-11 h-11 -mr-2 shrink-0 flex items-center justify-center" aria-label="Close">×</button>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <Field label="Name" value={form.name ?? ''}
               onChange={(v) => setForm({ ...form, name: v })} />
        <label className="block">
          <span className="font-mono text-[10px] uppercase tracking-wider"
                style={{ color: 'var(--color-ink-dim)' }}>Cutoff</span>
          <input type="number" value={form.cutoff ?? 0}
                 onChange={(e) => setForm({ ...form, cutoff: e.target.value })}
                 className="block w-full mt-1 px-3 py-2 text-sm rounded-sm surface outline-hidden" />
        </label>
        <Field label="Region order (comma)" value={(form.region_order ?? []).join(', ')}
               onChange={(v) => setForm({ ...form, region_order: v.split(',').map(s => s.trim()).filter(Boolean) })} />
        <Field label="Categories (comma)" value={(form.categories ?? []).join(', ')}
               onChange={(v) => setForm({ ...form, categories: v.split(',').map(s => s.trim()).filter(Boolean) })} />
        <Field label="Min size (bytes)"
               value={form.min_size_bytes ?? ''}
               onChange={(v) => setForm({ ...form, min_size_bytes: v ? Number(v) : null })} />
        <Field label="Max size (bytes)"
               value={form.max_size_bytes ?? ''}
               onChange={(v) => setForm({ ...form, max_size_bytes: v ? Number(v) : null })} />
        <Field label="Reject regex (comma)" value={(form.reject_regex ?? []).join(', ')}
               onChange={(v) => setForm({ ...form, reject_regex: v.split(',').map(s => s.trim()).filter(Boolean) })} />
        <Field label="Prefer regex (comma)" value={(form.prefer_regex ?? []).join(', ')}
               onChange={(v) => setForm({ ...form, prefer_regex: v.split(',').map(s => s.trim()).filter(Boolean) })} />
        <label className="flex items-center gap-2 mt-5">
          <input type="checkbox" checked={!!form.require_verified}
                 onChange={(e) => setForm({ ...form, require_verified: e.target.checked })} />
          <span className="text-sm">Require verified (No-Intro / Redump in title)</span>
        </label>
        <label className="flex items-center gap-2 mt-5">
          <input type="checkbox" checked={!!form.is_default}
                 onChange={(e) => setForm({ ...form, is_default: e.target.checked })} />
          <span className="text-sm">Default profile</span>
        </label>
      </div>
      <div className="flex items-center gap-2 mt-2">
        <button onClick={save} disabled={saving || !form.name}
                className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
                style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}>
          {saving ? 'Saving…' : 'Save'}
        </button>
        <button onClick={onClose}
                className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface">
          Cancel
        </button>
        {error && (
          <span className="font-mono text-[10px]" style={{ color: '#ef4444' }}>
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
    blurb: 'Most popular torrent client. Web UI on :8080 by default.',
    fields: [
      { key: 'download_clients.qbittorrent.url',      label: 'URL',       placeholder: 'http://qbittorrent:8080' },
      { key: 'download_clients.qbittorrent.username', label: 'Username',  placeholder: 'admin' },
      { key: 'download_clients.qbittorrent.password', label: 'Password',  secret: true },
    ],
  },
  {
    name: 'deluge',
    label: 'Deluge',
    blurb: 'Deluge Web UI. Default port :8112.',
    fields: [
      { key: 'download_clients.deluge.url',      label: 'URL', placeholder: 'http://deluge:8112' },
      { key: 'download_clients.deluge.password', label: 'Password', secret: true },
    ],
  },
  {
    name: 'transmission',
    label: 'Transmission',
    blurb: 'Transmission RPC. Default port :9091.',
    fields: [
      { key: 'download_clients.transmission.url',      label: 'URL',      placeholder: 'http://transmission:9091' },
      { key: 'download_clients.transmission.username', label: 'Username (optional)' },
      { key: 'download_clients.transmission.password', label: 'Password (optional)', secret: true },
    ],
  },
  {
    name: 'sabnzbd',
    label: 'SABnzbd',
    blurb: 'Usenet (NZB) downloader. Default port :8080.',
    fields: [
      { key: 'download_clients.sabnzbd.url',      label: 'URL',     placeholder: 'http://sabnzbd:8080' },
      { key: 'download_clients.sabnzbd.api_key', label: 'API key', secret: true },
    ],
  },
  {
    name: 'nzbget',
    label: 'NZBGet',
    blurb: 'Usenet (NZB) downloader. Default port :6789; user and password are its Control settings.',
    fields: [
      { key: 'download_clients.nzbget.url',      label: 'URL',      placeholder: 'http://nzbget:6789' },
      { key: 'download_clients.nzbget.username', label: 'Username', placeholder: 'nzbget' },
      { key: 'download_clients.nzbget.password', label: 'Password', secret: true },
    ],
  },
  {
    name: 'rtorrent',
    label: 'rTorrent / ruTorrent',
    blurb: "rTorrent's XML-RPC address, path included: http://host/RPC2, or ruTorrent's /plugins/httprpc/action.php. Removing a download leaves its files.",
    fields: [
      { key: 'download_clients.rtorrent.url',       label: 'XML-RPC URL', placeholder: 'http://rutorrent:8080/RPC2' },
      { key: 'download_clients.rtorrent.username',  label: 'Username (optional)' },
      { key: 'download_clients.rtorrent.password',  label: 'Password (optional)', secret: true },
      { key: 'download_clients.rtorrent.directory', label: 'Download folder (optional)', placeholder: '/downloads/arcadarr' },
    ],
  },
  {
    name: 'download_station',
    label: 'Synology Download Station',
    blurb: 'Your Synology (DSM) address. Use an account without two-step sign-in. Add a remote path mapping for the folder.',
    fields: [
      { key: 'download_clients.download_station.url',         label: 'URL',      placeholder: 'http://synology:5000' },
      { key: 'download_clients.download_station.username',    label: 'Username' },
      { key: 'download_clients.download_station.password',    label: 'Password', secret: true },
      { key: 'download_clients.download_station.destination', label: 'Folder (optional, shared-folder path)', placeholder: 'downloads/arcadarr' },
    ],
  },
  {
    name: 'flood',
    label: 'Flood',
    blurb: 'Flood web UI (in front of rTorrent, qBittorrent or Transmission). Default port :3000.',
    fields: [
      { key: 'download_clients.flood.url',         label: 'URL',      placeholder: 'http://flood:3000' },
      { key: 'download_clients.flood.username',    label: 'Username' },
      { key: 'download_clients.flood.password',    label: 'Password', secret: true },
      { key: 'download_clients.flood.destination', label: 'Download folder (optional)', placeholder: '/downloads/arcadarr' },
    ],
  },
  {
    name: 'aria2',
    label: 'Aria2',
    blurb: 'aria2 started with --enable-rpc. Default port :6800. Removing a download leaves its files.',
    fields: [
      { key: 'download_clients.aria2.url',       label: 'RPC URL',  placeholder: 'http://aria2:6800/jsonrpc' },
      { key: 'download_clients.aria2.secret',    label: 'RPC secret (optional)', secret: true },
      { key: 'download_clients.aria2.directory', label: 'Download folder (optional)', placeholder: '/downloads/arcadarr' },
    ],
  },
  {
    name: 'torrent_blackhole',
    label: 'Torrent Blackhole',
    blurb: 'For any torrent program: Arcadarr writes .torrent (and .magnet) files into the watch folder, then imports what appears in the completed folder.',
    fields: [
      { key: 'download_clients.torrent_blackhole.watch_folder',      label: 'Watch folder', placeholder: '/downloads/watch' },
      { key: 'download_clients.torrent_blackhole.completed_folder',  label: 'Completed folder', placeholder: '/downloads/complete' },
      { key: 'download_clients.torrent_blackhole.save_magnet_files', label: 'Save magnet links as .magnet files (true/false)', placeholder: 'true' },
    ],
  },
  {
    name: 'usenet_blackhole',
    label: 'Usenet Blackhole',
    blurb: 'For any Usenet program: Arcadarr writes .nzb files into the watch folder, then imports the folder of the same name from the completed folder.',
    fields: [
      { key: 'download_clients.usenet_blackhole.watch_folder',     label: 'Watch folder', placeholder: '/downloads/nzb-watch' },
      { key: 'download_clients.usenet_blackhole.completed_folder', label: 'Completed folder', placeholder: '/downloads/complete' },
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
      <h2 className="font-display text-lg mb-2">Download handling</h2>
      <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
        Like Sonarr's failed download handling. A download that stops making progress, or that the
        client reports as errored, is removed and blocklisted so another release is tried. Downloads
        from private trackers are never removed, only flagged.
      </p>
      <div className="grid gap-3 max-w-xl">
        <Field
          label="Stalled after (hours, 0 = never)"
          value={form['download_care.stalled_hours'] ?? ''}
          onChange={(v) => setForm({ ...form, 'download_care.stalled_hours': v })}
          placeholder="6"
        />
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={on('download_care.remove_completed_public')}
                 onChange={toggle('download_care.remove_completed_public')} />
          <span className="text-sm">Remove finished public torrents (and their files) once imported and done seeding</span>
        </label>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={on('download_care.seed_rules_enabled')}
                 onChange={toggle('download_care.seed_rules_enabled')} />
          <span className="text-sm">Set seeding goals per torrent (qBittorrent): private trackers seed without limit</span>
        </label>
        {on('download_care.seed_rules_enabled') && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field
              label="Public sites: seed ratio"
              value={form['download_care.public_seed_ratio'] ?? ''}
              onChange={(v) => setForm({ ...form, 'download_care.public_seed_ratio': v })}
              placeholder="1.0"
            />
            <Field
              label="Public sites: seed minutes"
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
          {saving ? 'Saving…' : 'Save'}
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
      const r = await postJSON(`/api/download-clients/test/${name}`);
      setTest((t) => ({ ...t, [name]: r }));
    } catch (e) {
      setTest((t) => ({ ...t, [name]: { ok: false, message: String(e.message ?? e) } }));
    }
  }

  const status = new Map((clients ?? []).map((c) => [c.name, c]));

  return (
    <div className="space-y-4">
      <section className="surface rounded-lg p-4">
        <h2 className="font-display text-lg mb-2">Active client</h2>
        <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
          Auto-grab and the queue watcher route through this client. If unset, the first configured
          torrent client is used.
        </p>
        <select
          value={form['download_clients.primary'] ?? ''}
          onChange={(e) => setForm({ ...form, 'download_clients.primary': e.target.value })}
          className="px-3 py-2 text-sm rounded-sm surface-2 outline-hidden"
          style={{ color: 'var(--color-ink)' }}
        >
          <option value="">(auto-pick)</option>
          {DOWNLOAD_CLIENTS.map((c) => (
            <option key={c.name} value={c.name}>{c.label}</option>
          ))}
        </select>
        <h3 className="font-display text-base mt-4 mb-1">Remote path mappings</h3>
        <p className="font-mono text-xs mb-2" style={{ color: 'var(--color-ink-dim)' }}>
          For a client on another machine (a seedbox, or a NAS with different folders): one
          {' '}<code>client path=path here</code> per line. Finished downloads are imported once
          their files appear at the local path.
        </p>
        <textarea
          aria-label="Remote path mappings"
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
            {saving ? 'Saving…' : 'Save'}
          </button>
        </div>
      </section>

      <DownloadHandling form={form} setForm={setForm} save={save} saving={saving} />

      {DOWNLOAD_CLIENTS.map((c) => {
        const s = status.get(c.name);
        return (
          <section key={c.name} className="surface rounded-lg p-4">
            <div className="flex items-center justify-between mb-1">
              <h2 className="font-display text-lg">{c.label}</h2>
              <div className="flex items-center gap-2">
                {s?.active && (
                  <span className="font-mono text-[10px] uppercase tracking-wider"
                        style={{ color: 'var(--color-accent)' }}>
                    Active
                  </span>
                )}
                <span className="font-mono text-[10px] uppercase tracking-wider"
                      style={{ color: s?.configured ? '#22c55e' : 'var(--color-ink-dim)' }}>
                  {s?.configured ? 'Configured' : 'Not configured'}
                </span>
              </div>
            </div>
            <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
              {c.blurb}
            </p>
            <div className="grid gap-3 max-w-xl">
              {c.fields.map((f) => (
                <Field
                  key={f.key}
                  label={f.label}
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
                {saving ? 'Saving…' : 'Save'}
              </button>
              <button
                onClick={() => runTest(c.name)}
                disabled={test[c.name]?.loading}
                className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
              >
                {test[c.name]?.loading ? 'Testing…' : 'Test connection'}
              </button>
              {test[c.name] && !test[c.name].loading && (
                <span className="font-mono text-[10px]"
                      style={{ color: test[c.name].ok ? '#22c55e' : '#ef4444' }}>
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
    blurb: 'Posts coloured embeds via an incoming webhook.',
    fields: [
      { key: 'notifications.discord.webhook_url', label: 'Webhook URL', secret: true,
        placeholder: 'https://discord.com/api/webhooks/...' },
    ],
  },
  {
    name: 'ntfy',
    label: 'ntfy',
    blurb: 'Push to your phone via ntfy.sh or a self-hosted instance.',
    fields: [
      { key: 'notifications.ntfy.topic_url', label: 'Topic URL',
        placeholder: 'https://ntfy.sh/my-arcadarr' },
      { key: 'notifications.ntfy.token', label: 'Bearer token (optional)', secret: true },
    ],
  },
  {
    name: 'pushover',
    label: 'Pushover',
    blurb: 'Per-user mobile push. Requires an app token + your user key.',
    fields: [
      { key: 'notifications.pushover.app_token', label: 'App token', secret: true },
      { key: 'notifications.pushover.user_key',  label: 'User key',  secret: true },
    ],
  },
  {
    name: 'slack',
    label: 'Slack',
    blurb: 'Posts a Block Kit message via an incoming webhook.',
    fields: [
      { key: 'notifications.slack.webhook_url', label: 'Webhook URL', secret: true },
    ],
  },
  {
    name: 'webhook',
    label: 'Generic webhook',
    blurb: 'POSTs {"event": "...", "context": {...}} to your URL.',
    fields: [
      { key: 'notifications.webhook.url',         label: 'URL' },
      { key: 'notifications.webhook.auth_header', label: 'Authorization header (optional)', secret: true,
        placeholder: 'Bearer …' },
    ],
  },
  {
    name: 'smtp',
    label: 'SMTP / email',
    blurb: 'Plain-text emails. Optional STARTTLS + auth.',
    fields: [
      { key: 'notifications.smtp.host',         label: 'Host', placeholder: 'smtp.example.com' },
      { key: 'notifications.smtp.port',         label: 'Port', placeholder: '587' },
      { key: 'notifications.smtp.username',     label: 'Username (optional)' },
      { key: 'notifications.smtp.password',     label: 'Password (optional)', secret: true },
      { key: 'notifications.smtp.from_addr',    label: 'From address', placeholder: 'arcadarr@example.com' },
      { key: 'notifications.smtp.to_addr',      label: 'To address' },
      { key: 'notifications.smtp.use_starttls', label: 'STARTTLS (true/false)', placeholder: 'true' },
    ],
  },
  {
    name: 'telegram',
    label: 'Telegram',
    blurb: 'A bot posts to a chat. Make the bot with @BotFather, add it to the chat, and use the chat id.',
    fields: [
      { key: 'notifications.telegram.bot_token', label: 'Bot token', secret: true },
      { key: 'notifications.telegram.chat_id',   label: 'Chat id', placeholder: '-1001234567890' },
      { key: 'notifications.telegram.topic_id',  label: 'Topic id (optional, for forum groups)' },
    ],
  },
  {
    name: 'gotify',
    label: 'Gotify',
    blurb: 'Push through your own Gotify server. Make an application there for the token.',
    fields: [
      { key: 'notifications.gotify.url',       label: 'Server URL', placeholder: 'http://gotify:80' },
      { key: 'notifications.gotify.app_token', label: 'App token', secret: true },
      { key: 'notifications.gotify.priority',  label: 'Priority (0-10, optional)', placeholder: '5' },
    ],
  },
  {
    name: 'apprise',
    label: 'Apprise',
    blurb: 'Through an Apprise API server, to 100+ services. Use a saved config key, or Apprise URLs.',
    fields: [
      { key: 'notifications.apprise.url',         label: 'Apprise API URL', placeholder: 'http://apprise:8000' },
      { key: 'notifications.apprise.config_key',  label: 'Config key (or URLs below)' },
      { key: 'notifications.apprise.notify_urls', label: 'Apprise URLs (optional)', secret: true, placeholder: 'tgram://bottoken/chatid' },
      { key: 'notifications.apprise.tags',        label: 'Tags (optional)' },
    ],
  },
  {
    name: 'pushbullet',
    label: 'Pushbullet',
    blurb: 'Note pushes to your devices. Access token from Pushbullet > Settings > Account.',
    fields: [
      { key: 'notifications.pushbullet.access_token', label: 'Access token', secret: true },
      { key: 'notifications.pushbullet.device_iden',  label: 'Device id (optional)' },
      { key: 'notifications.pushbullet.channel_tag',  label: 'Channel tag (optional)' },
    ],
  },
  {
    name: 'signal',
    label: 'Signal',
    blurb: 'Through signal-cli-rest-api with a registered or linked number.',
    fields: [
      { key: 'notifications.signal.url',           label: 'signal-cli-rest-api URL', placeholder: 'http://signal-cli:8080' },
      { key: 'notifications.signal.sender_number', label: 'Sender number', placeholder: '+15551234567' },
      { key: 'notifications.signal.recipients',    label: 'Recipients (comma-separated numbers or group ids)' },
      { key: 'notifications.signal.username',      label: 'Username (optional)' },
      { key: 'notifications.signal.password',      label: 'Password (optional)', secret: true },
    ],
  },
  {
    name: 'notifiarr',
    label: 'Notifiarr',
    blurb: 'Posts to your Discord through notifiarr.com. API key from Profile > API Keys.',
    fields: [
      { key: 'notifications.notifiarr.api_key',         label: 'API key', secret: true },
      { key: 'notifications.notifiarr.discord_channel', label: 'Discord channel id' },
    ],
  },
  {
    name: 'join',
    label: 'Join',
    blurb: "Pushes to Android and desktop with joaoapps' Join.",
    fields: [
      { key: 'notifications.join.api_key',    label: 'API key', secret: true },
      { key: 'notifications.join.device_ids', label: 'Device ids (optional, comma-separated)', placeholder: 'group.all' },
    ],
  },
  {
    name: 'prowl',
    label: 'Prowl',
    blurb: 'Pushes to iOS through prowlapp.com.',
    fields: [
      { key: 'notifications.prowl.api_key',  label: 'API key', secret: true },
      { key: 'notifications.prowl.priority', label: 'Priority (-2 to 2, optional)', placeholder: '0' },
    ],
  },
  {
    name: 'pushcut',
    label: 'Pushcut',
    blurb: 'Triggers a notification you made in the Pushcut app (iOS).',
    fields: [
      { key: 'notifications.pushcut.api_key',           label: 'API key', secret: true },
      { key: 'notifications.pushcut.notification_name', label: 'Notification name' },
    ],
  },
  {
    name: 'pushsafer',
    label: 'Pushsafer',
    blurb: 'Pushes to iOS, Android and desktop through pushsafer.com.',
    fields: [
      { key: 'notifications.pushsafer.private_key', label: 'Private key', secret: true },
      { key: 'notifications.pushsafer.device',      label: 'Device or group id (optional)', placeholder: 'a' },
    ],
  },
  {
    name: 'simplepush',
    label: 'Simplepush',
    blurb: 'Pushes to the Simplepush app.',
    fields: [
      { key: 'notifications.simplepush.key',   label: 'Key', secret: true },
      { key: 'notifications.simplepush.event', label: 'Event (optional)' },
    ],
  },
  {
    name: 'mailgun',
    label: 'Mailgun',
    blurb: "Email through Mailgun's API.",
    fields: [
      { key: 'notifications.mailgun.api_key',   label: 'API key', secret: true },
      { key: 'notifications.mailgun.domain',    label: 'Sending domain', placeholder: 'mg.example.com' },
      { key: 'notifications.mailgun.from_addr', label: 'From address', placeholder: 'arcadarr@mg.example.com' },
      { key: 'notifications.mailgun.to_addr',   label: 'To address' },
      { key: 'notifications.mailgun.eu_region', label: 'EU region (true/false)', placeholder: 'false' },
    ],
  },
  {
    name: 'sendgrid',
    label: 'SendGrid',
    blurb: 'Email through SendGrid. The From address must be a verified sender.',
    fields: [
      { key: 'notifications.sendgrid.api_key',   label: 'API key', secret: true },
      { key: 'notifications.sendgrid.from_addr', label: 'From address' },
      { key: 'notifications.sendgrid.to_addr',   label: 'To address' },
    ],
  },
  {
    name: 'custom_script',
    label: 'Custom Script',
    blurb: 'Runs your own program on every event, with details in arcadarr_* environment variables (like Radarr).',
    fields: [
      { key: 'notifications.custom_script.path', label: 'Script path (absolute)', placeholder: '/config/scripts/on-event.sh' },
    ],
  },
];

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
      const r = await postJSON(`/api/notifications/test/${name}`);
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
              <h2 className="font-display text-lg">{c.label}</h2>
              <span className="font-mono text-[10px] uppercase tracking-wider"
                    style={{ color: s?.configured ? '#22c55e' : 'var(--color-ink-dim)' }}>
                {s?.configured ? 'Configured' : 'Not configured'}
              </span>
            </div>
            <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
              {c.blurb}
            </p>
            <div className="grid gap-3 max-w-xl">
              {c.fields.map((f) => (
                <Field
                  key={f.key}
                  label={f.label}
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
                {saving ? 'Saving…' : 'Save'}
              </button>
              <button
                onClick={() => runTest(c.name)}
                disabled={test[c.name]?.loading}
                className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
              >
                {test[c.name]?.loading ? 'Sending…' : 'Send test'}
              </button>
              {test[c.name] && !test[c.name].loading && (
                <span className="font-mono text-[10px]"
                      style={{ color: test[c.name].ok ? '#22c55e' : '#ef4444' }}>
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

  useEffect(() => {
    if (!settings?.values) return;
    setPending({
      'loops.queue_watcher.enabled': settings.values['loops.queue_watcher.enabled'] ?? '',
      'loops.grab_sweep.enabled':    settings.values['loops.grab_sweep.enabled'] ?? '',
      'schedules.queue_watcher':     settings.values['schedules.queue_watcher'] ?? '',
      'schedules.grab_sweep':        settings.values['schedules.grab_sweep'] ?? '',
    });
  }, [settings]);

  async function save(updates) {
    setPending((p) => ({ ...p, ...updates }));
    await fetch('/api/settings', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ values: { ...pending, ...updates } }),
      credentials: 'include',
    });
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
        <h2 className="font-display text-lg">Schedules</h2>
        <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
          Background loops are off by default. Turn one on once you've configured the
          dependencies it needs (a download client for queue_watcher, an indexer +
          download client for grab_sweep).
        </p>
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
                  Interval {loop.interval_seconds}s
                  {loop.next_run_at && ` · next at ${new Date(loop.next_run_at * 1000).toLocaleTimeString()}`}
                </div>
                {loop.last_run && (
                  <div className="font-mono text-[10px]"
                       style={{ color: loop.last_run.ok ? '#22c55e' : '#ef4444' }}>
                    Last: {loop.last_run.message ?? (loop.last_run.ok ? 'ok' : 'failed')}
                  </div>
                )}
              </div>
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={loop.enabled}
                  onChange={(e) =>
                    save({ [enabledKey]: e.target.checked ? 'true' : 'false' })
                  }
                />
                <span className="text-sm">Enabled</span>
              </label>
            </div>
            <div className="flex items-center gap-2">
              <label className="text-sm flex items-center gap-2">
                Interval (s):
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
                {running === loop.name ? 'Running…' : 'Run now'}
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
          ? 'Sign in to see the API key. Set a password above first.'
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
        throw new Error(b.detail || 'Could not save.');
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
      setPwError(new Error("Passwords don't match."));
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
        throw new Error(b.detail || 'Could not save password.');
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
        throw new Error(b.detail || 'Could not toggle.');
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
        <h2 className="font-display text-lg">Forms login</h2>
        <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
          When enabled, the web UI requires a password to access. External clients
          (Prowlarr, download clients) keep using the API key — that keeps working
          regardless of this toggle.
        </p>
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={!!status.auth_required}
            disabled={toggleBusy || !status.has_password}
            onChange={(e) => toggleAuth(e.target.checked)}
          />
          <span className="text-sm">
            Require password to access the UI
          </span>
        </label>
        {!status.has_password && (
          <p className="font-mono text-[10px] mt-2" style={{ color: 'var(--color-ink-dim)' }}>
            Set a password below before you can flip this on.
          </p>
        )}
        {!status.auth_required && (
          <p className="font-mono text-[10px] mt-2" style={{ color: '#f59e0b' }}>
            Sign-in is off: anyone who can reach this address can use Arcadarr.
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
              Not required for local addresses (your home network)
            </span>
          </label>
        )}
        {status.auth_required && (
          <p
            className="font-mono text-[10px] mt-2"
            style={{ color: status.local_bypass ? '#f59e0b' : 'var(--color-ink-dim)' }}
          >
            Behind a reverse proxy, every visitor can look local. Leave this off
            unless ARCADARR_TRUSTED_PROXIES names exactly your proxy's address
            (never "*"). See docs/auth.md.
          </p>
        )}
        {toggleError && (
          <div className="font-mono text-[10px] mt-2" style={{ color: '#ef4444' }}>
            {String(toggleError.message ?? toggleError)}
          </div>
        )}
      </section>

      <section className="surface rounded-lg p-4">
        <h2 className="font-display text-lg">
          {status.has_password ? 'Change password' : 'Set password'}
        </h2>
        <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
          {status.has_password
            ? "Lost it? On the host, run "
            : 'No password set yet. Pick something at least 8 characters.'}
          {status.has_password && <code>arcadarr reset-auth</code>}
        </p>
        <form onSubmit={changePassword} className="grid gap-3 max-w-sm">
          {status.has_password && (
            <Field
              label="Current password"
              value={pwForm.current}
              onChange={(v) => setPwForm({ ...pwForm, current: v })}
              secret
            />
          )}
          <Field
            label="New password"
            value={pwForm.next}
            onChange={(v) => setPwForm({ ...pwForm, next: v })}
            secret
          />
          <Field
            label="Confirm new password"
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
              {pwBusy ? 'Saving…' : 'Save'}
            </button>
            {pwOk && (
              <span className="font-mono text-[10px]" style={{ color: '#22c55e' }}>
                Saved
              </span>
            )}
            {pwError && (
              <span className="font-mono text-[10px]" style={{ color: '#ef4444' }}>
                {String(pwError.message ?? pwError)}
              </span>
            )}
          </div>
        </form>
      </section>

      <ApiKeysSection />
      <section className="surface rounded-lg p-4">
        <h2 className="font-display text-lg">Legacy single API key</h2>
        <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
          Original single-key field. Continues to work for backward
          compatibility; prefer named keys above for new integrations.
        </p>
        <div className="flex items-center gap-2">
          <input
            type={keyVisible ? 'text' : 'password'}
            readOnly
            value={keyResp?.api_key ?? ''}
            placeholder={keyResp?.error ?? 'loading…'}
            className="flex-1 px-3 py-2 text-sm rounded-sm surface-2 outline-hidden font-mono"
            style={{ color: 'var(--color-ink)' }}
            aria-label="Legacy API key"
          />
          <button
            onClick={() => setKeyVisible((v) => !v)}
            className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
          >
            {keyVisible ? 'Hide' : 'Show'}
          </button>
          <button
            onClick={copyKey}
            className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
          >
            Copy
          </button>
          <button
            onClick={rotateKey}
            className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider"
            style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
          >
            Rotate
          </button>
        </div>
      </section>
    </div>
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
        throw new Error(body.detail || 'Could not create key.');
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
      <h2 className="font-display text-lg">Named API keys</h2>
      <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
        One key per integration. The plaintext shows exactly once at
        creation — copy it then. Revoked keys stop authenticating
        immediately; deleted keys are gone for good.
      </p>

      <form onSubmit={create} className="flex items-center gap-2 mb-4">
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="e.g. prowlarr, deluge, monitoring"
          className="flex-1 px-3 py-2 text-sm rounded-sm surface-2 outline-hidden"
          style={{ color: 'var(--color-ink)' }}
          aria-label="Key name"
        />
        <button
          type="submit"
          disabled={creating || !name}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {creating ? '…' : 'Create'}
        </button>
      </form>

      {error && (
        <div className="font-mono text-[10px] mb-3" style={{ color: '#ef4444' }}>
          {String(error.message ?? error)}
        </div>
      )}

      {justCreated && (
        <div className="surface-2 rounded-sm p-3 mb-4" style={{ borderLeft: '3px solid var(--color-accent)' }}>
          <div className="font-mono text-[10px] uppercase tracking-wider mb-1"
               style={{ color: 'var(--color-accent)' }}>
            New key — copy now
          </div>
          <div className="font-mono text-sm break-all">{justCreated.key}</div>
          <button
            onClick={() => navigator.clipboard?.writeText(justCreated.key)}
            className="mt-2 px-2 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface"
          >
            Copy
          </button>
          <button
            onClick={() => setJustCreated(null)}
            className="mt-2 ml-2 px-2 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface"
          >
            I've saved it
          </button>
        </div>
      )}

      {list.length === 0 ? (
        <div className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
          No named keys yet.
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
                          style={{ color: '#ef4444' }}>
                      Revoked
                    </span>
                  )}
                </div>
                <div className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
                  {k.key_prefix}…
                  {' · created '}{new Date(k.created_at).toLocaleDateString()}
                  {k.last_used_at
                    ? ` · last used ${new Date(k.last_used_at).toLocaleString()}`
                    : ' · never used'}
                </div>
              </div>
              <div className="flex gap-2">
                {!k.revoked && (
                  <button
                    onClick={() => revoke(k.id)}
                    className="px-2 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface"
                  >
                    Revoke
                  </button>
                )}
                <button
                  onClick={() => destroy(k.id)}
                  className="px-2 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface"
                >
                  Delete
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
      <h2 className="font-display text-lg mb-1">Recycle bin</h2>
      <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
        When an upgrade replaces a ROM, or Requestarr's Search again takes out a copy reported as
        bad, the old file (with the tracks its .cue / .gdi / .m3u lists) moves here, logged in
        _moves_log.csv. Arcadarr never empties it. Leave empty to keep replaced files where they
        are; a copy taken out by Search again is then deleted.
      </p>
      <div className="max-w-xl">
        <Field label="Folder" value={path} onChange={setPath} placeholder="/recycle/arcadarr" />
      </div>
      <div className="mt-3">
        <button
          onClick={save}
          disabled={saving}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {saving ? 'Saving…' : 'Save'}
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
    <RecycleBinSection />
    <section className="surface rounded-lg p-4 space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="font-display text-lg">Verification dats</h2>
          <p className="font-mono text-xs mt-1" style={{ color: 'var(--color-ink-dim)' }}>
            Drop No-Intro and Redump <code>.dat</code> files into <code>$ARCADARR_DATA_DIR/dats/</code>,
            then refresh. Sub-folders named <code>no-intro</code> or <code>redump</code> classify the
            source explicitly.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <label className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2 cursor-pointer">
            Upload .dat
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
            {refreshing ? 'Refreshing…' : 'Refresh'}
          </button>
        </div>
      </div>

      {loading && (
        <div className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
          Loading…
        </div>
      )}

      {!loading && (dats?.length ?? 0) === 0 && (
        <div className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
          No dat files loaded yet. Drop some into the dats directory and click Refresh.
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
                {items.length} files · {totalEntries.toLocaleString()} entries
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
      <h2 className="font-display text-lg">Post-import trigger file</h2>
      <p className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
        After every successful import, Arcadarr writes a small JSON record to this
        path. Tools that watch a file (Steam ROM Manager, EmuDeck parsers,
        custom rsync hooks) can use the mtime change to re-scan. Leave blank to
        disable. Relative paths resolve under <code>ARCADARR_DATA_DIR</code>.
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
          {saving ? 'Saving…' : 'Save'}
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
      <h2 className="font-display text-lg">EmulationStation gamelist export</h2>
      <p className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
        Per-platform <code>gamelist.xml</code> built from Arcadarr's metadata. Drop
        the file in the same folder as the ROMs and your front-end (ES-DE,
        Batocera, RetroPie) reads it instead of re-scraping.
      </p>
      {enabled.length === 0 ? (
        <p className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
          No platforms with games yet — import a ROM first.
        </p>
      ) : (
        <div className="flex flex-wrap gap-2">
          {enabled.map((p) => (
            <a
              key={p.slug}
              href={`/api/platforms/${p.slug}/gamelist.xml`}
              download
              className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
              title={`${p.game_count} games`}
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
        Update the gamelist after every import
      </label>
      <p className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
        Leave the folder blank to write <code>gamelist.xml</code> next to the ROMs
        (RetroPie, Batocera). For ES-DE, enter its gamelists folder, such as
        <code> ~/ES-DE/gamelists</code>. Existing entries are merged, so play
        counts and favourites are kept. ES-DE shows new games after a restart.
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <input
          value={dir}
          onChange={(e) => setDir(e.target.value)}
          placeholder="Gamelists folder (optional)"
          className="flex-1 min-w-[min(260px,100%)] px-3 py-2 text-sm rounded-sm surface-2 outline-hidden"
          style={{ color: 'var(--color-ink)' }}
        />
        <button
          onClick={save}
          disabled={busy}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          Save
        </button>
        <button
          onClick={writeNow}
          disabled={busy}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2 disabled:opacity-50"
        >
          Write all now
        </button>
      </div>
      {result && (
        <p className="font-mono text-xs" style={{ color: result.error || failed.length ? 'var(--color-danger, #e05555)' : 'var(--color-ink-dim)' }}>
          {result.error
            ? result.error
            : `Wrote ${result.written} gamelist${result.written === 1 ? '' : 's'}.`
              + (failed.length ? ` Failed: ${failed.map((r) => `${r.platform} (${r.error})`).join('; ')}` : '')}
        </p>
      )}
    </div>
  );
}


const IMPORT_LIST_SOURCES = [
  {
    name: 'custom',
    label: 'Custom list (JSON URL)',
    blurb: 'Any URL that returns a JSON array of games, or Arcadarr\'s own export. Each game needs a platform_slug (snes, n64, ps1 …) and a title.',
    fields: [
      { key: 'import_lists.custom.url', label: 'List URL', placeholder: 'https://example.com/my-list.json' },
      { key: 'import_lists.custom.auth_header', label: 'Authorization header (optional)', secret: true, placeholder: 'Bearer …' },
    ],
  },
  {
    name: 'arcadarr',
    label: 'Another Arcadarr',
    blurb: 'Adds the games another Arcadarr has. Use the API key from Settings > Security on that instance.',
    fields: [
      { key: 'import_lists.arcadarr.url', label: 'Arcadarr URL', placeholder: 'http://other-host:6502' },
      { key: 'import_lists.arcadarr.api_key', label: 'API key', secret: true },
      { key: 'import_lists.arcadarr.monitored_only', label: 'Only monitored games (true/false)', placeholder: 'true' },
      { key: 'import_lists.arcadarr.platforms', label: 'Platforms (optional, comma-separated)', placeholder: 'snes, gba' },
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
      const r = await postJSON(`/api/lists/sources/${name}/test`, {});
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
        <h2 className="font-display text-lg">Import lists</h2>
        <p className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
          Lists that Arcadarr checks on a schedule (Settings &gt; Schedules, "import_lists")
          and adds new games from. Games are only ever added, never removed.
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
        Monitor games added from lists, so Arcadarr searches for them
      </label>
      {IMPORT_LIST_SOURCES.map((src) => (
        <div key={src.name} className="space-y-2 pt-3" style={{ borderTop: '1px solid var(--color-line, rgba(127,127,127,0.2))' }}>
          <div className="flex items-center justify-between">
            <h3 className="font-display">{src.label}</h3>
            <span className="font-mono text-[10px] uppercase tracking-wider"
                  style={{ color: configured.get(src.name) ? '#22c55e' : 'var(--color-ink-dim)' }}>
              {configured.get(src.name) ? 'Configured' : 'Not configured'}
            </span>
          </div>
          <p className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>{src.blurb}</p>
          <div className="grid gap-3 max-w-xl">
            {src.fields.map((f) => (
              <label key={f.key} className="block">
                <span className="font-mono text-[10px] uppercase tracking-wider" style={{ color: 'var(--color-ink-dim)' }}>
                  {f.label}
                </span>
                <input
                  type={f.secret ? 'password' : 'text'}
                  value={form[f.key] ?? ''}
                  onChange={(e) => setForm({ ...form, [f.key]: e.target.value })}
                  placeholder={f.secret ? '(unchanged if left as ***)' : (f.placeholder ?? '')}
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
              Save
            </button>
            <button
              onClick={() => test(src.name)}
              disabled={status[src.name]?.loading}
              className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
            >
              {status[src.name]?.loading ? 'Testing…' : 'Test'}
            </button>
            {status[src.name] && !status[src.name].loading && (
              <span className="font-mono text-[10px]" style={{ color: status[src.name].ok ? '#22c55e' : '#ef4444' }}>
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
          Preview sync
        </button>
        <button
          onClick={() => sync(false)}
          disabled={busy}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          Sync now
        </button>
        {syncResult && (
          <span className="font-mono text-xs" style={{ color: syncResult.error || syncResult.errors ? '#ef4444' : 'var(--color-ink-dim)' }}>
            {syncResult.error
              ? syncResult.error
              : syncResult.lists === 0
                ? 'No lists are set up yet.'
                : `${syncResult.dry_run ? 'Would add' : 'Added'} ${syncResult.added} game${syncResult.added === 1 ? '' : 's'}.`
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
      <h2 className="font-display text-lg">Lists import / export</h2>
      <p className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
        Round-trip your library as JSON or CSV. Imports match by
        <code> (platform_slug, slug)</code> then by case-insensitive title; never
        delete. Use <strong>Dry run</strong> to preview without writing.
      </p>

      <div className="flex flex-wrap gap-2">
        <a
          href="/api/lists/export?fmt=json"
          download
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
        >
          Export JSON
        </a>
        <a
          href="/api/lists/export?fmt=csv"
          download
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
        >
          Export CSV
        </a>
        <a
          href="/api/lists/export?fmt=json&monitored_only=true"
          download
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
        >
          Export JSON (monitored only)
        </a>
      </div>

      <div className="pt-2 border-t divider">
        <div className="font-mono text-[10px] uppercase tracking-wider mb-2"
             style={{ color: 'var(--color-ink-dim)' }}>
          Import CSV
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
            Dry run
          </label>
          <label className="text-xs flex items-center gap-1">
            <input type="checkbox" checked={updateExisting} onChange={(e) => setUpdateExisting(e.target.checked)} />
            Update existing
          </label>
          <button
            onClick={importCsv}
            disabled={busy || !csvText.trim()}
            className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider disabled:opacity-50"
            style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
          >
            {busy ? 'Importing…' : 'Import'}
          </button>
        </div>
        {result && (
          <pre className="mt-3 p-2 text-[10px] font-mono rounded-sm surface-2 whitespace-pre-wrap"
               style={{ color: result.error ? '#ef4444' : 'var(--color-ink-dim)' }}>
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
        throw new Error(body.detail || 'Could not add source.');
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
        <h3 className="font-display text-sm">Auto-fetch sources</h3>
        <button
          onClick={runNow}
          disabled={running || list.length === 0}
          className="px-3 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface disabled:opacity-50"
        >
          {running ? 'Fetching…' : 'Fetch all now'}
        </button>
      </div>
      <p className="font-mono text-[10px] mb-3" style={{ color: 'var(--color-ink-dim)' }}>
        URLs the dat fetcher loop pulls daily. Classification routes the file
        into a sub-folder so the verification cache classifies it correctly.
      </p>

      <form onSubmit={add} className="grid gap-2 mb-3 sm:grid-cols-2">
        <input
          value={form.name}
          onChange={(e) => setForm({ ...form, name: e.target.value })}
          placeholder="Name"
          className="px-2 py-1.5 text-xs rounded-sm surface outline-hidden"
          style={{ color: 'var(--color-ink)' }}
          aria-label="Source name"
        />
        <select
          value={form.classification}
          onChange={(e) => setForm({ ...form, classification: e.target.value })}
          className="px-2 py-1.5 text-xs rounded-sm surface outline-hidden"
          style={{ color: 'var(--color-ink)' }}
          aria-label="Classification"
        >
          <option value="unknown">Unclassified</option>
          <option value="nointro">No-Intro</option>
          <option value="redump">Redump</option>
        </select>
        <input
          value={form.url}
          onChange={(e) => setForm({ ...form, url: e.target.value })}
          placeholder="https://example.com/foo.dat"
          className="sm:col-span-2 px-2 py-1.5 text-xs rounded-sm surface outline-hidden font-mono"
          style={{ color: 'var(--color-ink)' }}
          aria-label="URL"
        />
        <input
          value={form.auth_header}
          onChange={(e) => setForm({ ...form, auth_header: e.target.value })}
          placeholder="Authorization header (optional)"
          className="sm:col-span-2 px-2 py-1.5 text-xs rounded-sm surface outline-hidden font-mono"
          style={{ color: 'var(--color-ink)' }}
          aria-label="Authorization header"
        />
        <button
          type="submit"
          disabled={creating || !form.name || !form.url}
          className="sm:col-span-2 px-2 py-1.5 rounded-sm text-[10px] font-mono uppercase tracking-wider disabled:opacity-50"
          style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
        >
          {creating ? '…' : 'Add source'}
        </button>
      </form>

      {error && (
        <div className="font-mono text-[10px] mb-2" style={{ color: '#ef4444' }}>
          {String(error.message ?? error)}
        </div>
      )}

      {list.length === 0 ? (
        <div className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
          No sources yet.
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
                       style={{ color: s.last_status === 'ok' ? '#22c55e' : '#ef4444' }}>
                    Last: {s.last_status}
                    {s.last_size_bytes ? ` · ${(s.last_size_bytes / 1024).toFixed(0)} KB` : ''}
                  </div>
                )}
              </div>
              <button
                onClick={() => remove(s.id)}
                className="px-2 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface"
              >
                Remove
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
      <div className="font-display text-lg mb-1">{label}</div>
      <div className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
        Coming in a later batch.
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
        <h2 className="font-display text-lg mb-1">Monitor rules</h2>
        <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
          When a new game appears in the discovery feed and matches one of these rules,
          it's auto-monitored. Match kinds: <code>developer</code>, <code>publisher</code>,
          <code>genre</code>, <code>franchise</code>.
        </p>

        <form onSubmit={add} className="flex flex-wrap items-center gap-2 mb-3">
          <select
            value={kind} onChange={(e) => setKind(e.target.value)}
            aria-label="Rule type"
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
            {busy ? '…' : 'Add rule'}
          </button>
        </form>

        {list.length === 0 ? (
          <p className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
            No rules yet. Discovery still runs but only auto-monitors games whose existing
            franchise / publisher / etc. is already in your library.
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
                  Remove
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
      const r = await postJSON('/api/retroachievements/test');
      setTest(r);
    } catch (e) {
      setTest({ ok: false, detail: String(e.message ?? e) });
    }
  }

  return (
    <section className="surface rounded-lg p-4">
      <h2 className="font-display text-lg mb-1">RetroAchievements</h2>
      <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
        Operator-supplied API key + username from <code>retroachievements.org</code>. Read-only
        progress overlay; we never post anything back.
      </p>
      <div className="grid gap-3 max-w-xl">
        <Field
          label="Username" placeholder="your-RA-handle"
          value={form['retroachievements.username'] ?? ''}
          onChange={(v) => setForm({ ...form, 'retroachievements.username': v })}
        />
        <Field
          label="API key" secret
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
          {saving ? 'Saving…' : 'Save'}
        </button>
        <button
          onClick={runTest} disabled={test?.loading}
          className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
        >
          Test
        </button>
        {test && !test.loading && (
          <span className="font-mono text-[10px] uppercase tracking-wider"
                style={{ color: test.ok ? '#22c55e' : '#ef4444' }}>
            {test.ok ? '✓ ' : '✗ '}{test.detail}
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
    if (!confirm('Rotate token? Anyone using the old token will start failing immediately.')) return;
    await postJSON(`/api/webhooks/${id}/rotate-token`);
    refetch();
  }

  return (
    <section className="surface rounded-lg p-4">
      <h2 className="font-display text-lg mb-1">Incoming webhooks</h2>
      <p className="font-mono text-xs mb-3" style={{ color: 'var(--color-ink-dim)' }}>
        External systems POST to <code>/api/webhooks/incoming/&lt;name&gt;</code> with the
        token (header <code>X-Webhook-Token</code> or query <code>?token=</code>) to trigger
        an action.
      </p>

      <form onSubmit={create} className="flex flex-wrap items-center gap-2 mb-3">
        <input
          value={name} onChange={(e) => setName(e.target.value)}
          placeholder="hook name (e.g. nightly-grab)"
          className="flex-1 min-w-[min(200px,100%)] px-3 py-1.5 text-sm rounded-sm surface-2 outline-hidden"
          style={{ color: 'var(--color-ink)' }}
        />
        <select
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
          {busy ? '…' : 'Create'}
        </button>
      </form>

      {(hooks ?? []).length === 0 ? (
        <p className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
          No webhook receivers configured.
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
                          style={{ color: h.enabled ? '#22c55e' : 'var(--color-ink-dim)' }}>
                      {h.enabled ? 'enabled' : 'disabled'}
                    </span>
                  </div>
                  <div className="font-mono text-[10px]"
                       style={{ color: 'var(--color-ink-dim)' }}>
                    {h.action} · {h.call_count ?? 0} calls
                    {h.last_called_at && ` · last ${h.last_called_at.slice(0, 10)}`}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <button onClick={() => rotate(h.id)}
                          className="px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm surface">
                    Rotate
                  </button>
                  <button onClick={() => remove(h.id)}
                          className="px-2 py-1 text-[10px] font-mono uppercase tracking-wider rounded-sm"
                          style={{ color: '#ef4444', border: '1px solid var(--color-line)' }}>
                    Delete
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
                  {reveal[h.id] ? 'Hide' : 'Reveal'}
                </button>
                <button onClick={() => navigator.clipboard?.writeText(h.token)}
                        className="text-[10px] font-mono uppercase tracking-wider"
                        style={{ color: 'var(--color-ink-dim)' }}>
                  Copy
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
        <h2 className="font-display text-lg">About this Arcadarr</h2>
        <p className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
          What's running on this box right now. Useful when reporting bugs
          or comparing across instances.
        </p>

        <dl className="grid grid-cols-1 sm:grid-cols-[180px_1fr] gap-y-1 text-sm">
          <Term label="Version">{version?.version ?? '—'}</Term>
          <Term label="Python">{version?.python_version ?? '—'}</Term>
          <Term label="Platform">{version?.platform ?? '—'}</Term>
          <Term label="Hostname">{version?.hostname ?? '—'}</Term>
          <Term label="Started at">{version?.started_at ?? '—'}</Term>
        </dl>
      </section>

      <section className="surface rounded-lg p-4 space-y-3">
        <h2 className="font-display text-lg">Health</h2>
        <p className="font-mono text-xs" style={{ color: 'var(--color-ink-dim)' }}>
          Same payload <code>/api/system/health</code> serves to your
          reverse-proxy / Kubernetes probe.
        </p>
        {!health ? (
          <p className="font-mono text-[10px]" style={{ color: 'var(--color-ink-dim)' }}>
            Loading…
          </p>
        ) : (
          <pre className="text-[11px] font-mono p-3 rounded-sm surface-2 overflow-x-auto"
               style={{ color: 'var(--color-ink-dim)' }}>
            {JSON.stringify(health, null, 2)}
          </pre>
        )}
      </section>

      <section className="surface rounded-lg p-4 space-y-2 text-sm">
        <h2 className="font-display text-lg">Project</h2>
        <ul className="space-y-1">
          <li>
            <a href={REPO_URL}
               target="_blank" rel="noopener noreferrer"
               style={{ color: 'var(--color-accent)' }}>
              GitHub repository
            </a>
          </li>
          <li>
            <a href={`${REPO_URL}/blob/main/CHANGELOG.md`}
               target="_blank" rel="noopener noreferrer"
               style={{ color: 'var(--color-accent)' }}>
              Changelog
            </a>
          </li>
          <li>
            <a href={`${REPO_URL}/issues`}
               target="_blank" rel="noopener noreferrer"
               style={{ color: 'var(--color-accent)' }}>
              File a bug
            </a>
          </li>
        </ul>
        <p className="font-mono text-xs mt-2"
           style={{ color: 'var(--color-ink-dim)' }}>
          Licensed GPL-3.0 — same as Sonarr / Radarr / Prowlarr / Lidarr.
        </p>
      </section>
    </div>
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
