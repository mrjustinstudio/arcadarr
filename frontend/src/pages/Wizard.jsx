import { CircleCheck, CircleX } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router';
import { useFetch } from '../useFetch.js';
import { getJSON, postJSON, putJSON, patchJSON } from '../api.js';
import { N, t, tp } from '../i18n.js';

const STEPS = [
  N('Welcome'),
  N('Device profile'),
  N('Library root'),
  N('Dat files'),
  N('Metadata'),
  N('Indexers'),
  N('Download client'),
  N('Platforms'),
  N('Quality'),
  N('Done'),
];

export default function Wizard() {
  const navigate = useNavigate();
  const [step, setStep] = useState(0);
  const [profileId, setProfileId] = useState('no-intro');
  const [libraryRoot, setLibraryRoot] = useState('/library');

  const { data: presets } = useFetch('/api/system/wizard/presets');
  const { data: providers, refetch: refetchProviders } = useFetch('/api/metadata/providers');
  const { data: indexers, refetch: refetchIndexers } = useFetch('/api/indexers');
  const { data: clients, refetch: refetchClients } = useFetch('/api/download-clients');
  const { data: profiles } = useFetch('/api/quality');
  const { data: dats, refetch: refetchDats } = useFetch('/api/system/dats');
  const { data: libraryDir } = useFetch('/api/system/library-dir');

  // The server's folder wins: show it once it's known (state adjusted
  // during render, React's pattern for following a changed value).
  const [seenServerPath, setSeenServerPath] = useState(null);
  if (libraryDir?.path && libraryDir.path !== seenServerPath) {
    setSeenServerPath(libraryDir.path);
    setLibraryRoot(libraryDir.path);
  }

  const metadataCount = (providers ?? []).filter(p => p.configured).length;
  const indexerCount = (indexers ?? []).filter(i => i.configured).length;

  function next() { setStep((s) => Math.min(s + 1, STEPS.length - 1)); }
  function back() { setStep((s) => Math.max(s - 1, 0)); }

  async function finish() {
    await postJSON('/api/system/wizard/complete', {
      profile_id: profileId,
      library_root: libraryRoot,
    });
    navigate('/');
  }

  return (
    <div className="max-w-3xl mx-auto">
      <h1 className="font-display text-2xl tracking-wider mb-2">{t('Setup wizard')}</h1>

      <div className="flex items-center gap-2 mb-6 overflow-x-auto">
        {STEPS.map((label, i) => (
          <button
            key={label}
            onClick={() => setStep(i)}
            className="px-2 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider whitespace-nowrap"
            style={{
              background: i === step ? 'var(--color-accent)' : 'transparent',
              color: i === step ? 'var(--color-bg)' : 'var(--color-ink-dim)',
              border: '1px solid var(--color-line)',
            }}
          >
            {i + 1}. {t(label)}
          </button>
        ))}
      </div>

      <div className="surface rounded-lg p-6">
        {step === 0 && (
          <Section
            title={t('Welcome to Arcadarr')}
            blurb={t('A few quick questions to set up your library. You can revisit any of these later in Settings.')}
          >
            <p className="text-sm" style={{ color: 'var(--color-ink-dim)' }}>
              {t('Click {next} to begin. Most steps offer a Skip button — the wizard is here to help, not nag.', {
                next: <strong>{t('Next')}</strong>,
              })}
            </p>
          </Section>
        )}

        {step === 1 && (
          <Section
            title={t('Device profile')}
            blurb={t("Pick a folder layout that matches the device you'll consume the library on. This sets `library.template` for ROM organization.")}
          >
            <div className="grid gap-2">
              {(presets ?? []).map((p) => (
                <label key={p.id} className="flex items-start gap-3 p-3 rounded-sm surface-2 cursor-pointer">
                  <input
                    type="radio"
                    name="profile"
                    checked={profileId === p.id}
                    onChange={() => setProfileId(p.id)}
                    className="mt-1"
                  />
                  <div>
                    <div className="font-display text-sm">{p.name}</div>
                    <div className="font-mono text-[10px] mt-0.5"
                         style={{ color: 'var(--color-ink-dim)' }}>
                      {p.description}
                    </div>
                    {p.template && (
                      <code className="font-mono text-[10px] mt-1 block"
                            style={{ color: 'var(--color-accent)' }}>
                        {p.template}
                      </code>
                    )}
                  </div>
                </label>
              ))}
            </div>
          </Section>
        )}

        {step === 2 && (
          <Section
            title={t('Library root')}
            blurb={t('Where Arcadarr should organize ROMs. Hardlinks land here; the source torrent stays where your download client put it.')}
          >
            {libraryDir?.source === 'env' ? (
              <p className="text-sm" style={{ color: 'var(--color-ink)' }}>
                {t('Set by {setting}: {path}', {
                  setting: <code>ARCADARR_LIBRARY_DIR</code>,
                  path: <code>{libraryDir.path}</code>,
                })}
              </p>
            ) : (
              <input
                value={libraryRoot}
                onChange={(e) => setLibraryRoot(e.target.value)}
                placeholder="/library"
                aria-label={t('Library folder')}
                className="block w-full px-3 py-2 text-sm rounded-sm surface-2 outline-hidden"
                style={{ color: 'var(--color-ink)' }}
              />
            )}
            <LibraryCheck status={libraryDir} />
          </Section>
        )}

        {step === 3 && (
          <Section
            title={t('Verification dat files')}
            blurb={t('Drop No-Intro and Redump .dat files into $ARCADARR_DATA_DIR/dats/. Sub-folders named no-intro / redump explicitly classify the source.')}
          >
            <Stat label={t('Loaded dat files')} value={(dats ?? []).length} />
            <Stat
              label={t('Total entries')}
              value={(dats ?? []).reduce((s, d) => s + (d.entry_count ?? 0), 0).toLocaleString()}
            />
            <button
              onClick={async () => {
                await postJSON('/api/system/dats/refresh');
                refetchDats();
              }}
              className="mt-3 px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2"
            >
              {t('Refresh')}
            </button>
          </Section>
        )}

        {step === 4 && (
          <MetadataStep providers={providers} refetchProviders={refetchProviders} />
        )}

        {step === 5 && (
          <IndexersStep indexers={indexers} refetchIndexers={refetchIndexers} />
        )}

        {step === 6 && (
          <DownloadClientStep clients={clients} refetchClients={refetchClients} />
        )}

        {step === 7 && (
          <PlatformsStep />
        )}

        {step === 8 && (
          <Section
            title={t('Quality profiles')}
            blurb={t('The Default profile applies to any platform without a more specific profile. Tune region preferences and verified-only in Settings → Quality.')}
          >
            <ul className="rounded-sm surface-2 divide-y divider">
              {(profiles ?? []).map((p) => (
                <li key={p.id} className="px-3 py-2 flex items-center justify-between text-sm">
                  <span className="font-display">{p.name}</span>
                  <span className="font-mono text-[10px]"
                        style={{ color: 'var(--color-ink-dim)' }}>
                    {(p.region_order || []).join(' › ')}
                  </span>
                </li>
              ))}
            </ul>
          </Section>
        )}

        {step === 9 && (
          <Section
            title={t('All set')}
            blurb={t('The wizard is complete. You can revisit any step from Settings → Setup Wizard.')}
          >
            <ul className="text-sm space-y-1">
              <li>• <strong>{t('Profile:')}</strong> {profileId}</li>
              <li>• <strong>{t('Library root:')}</strong> {libraryRoot}</li>
              <li>• <strong>{t('Dat files loaded:')}</strong> {(dats ?? []).length}</li>
              <li>• <strong>{t('Metadata:')}</strong> {tp(metadataCount, '{n} configured', '{n} configured')}</li>
              <li>• <strong>{t('Indexers:')}</strong> {tp(indexerCount, '{n} configured', '{n} configured')}</li>
              <li>• <strong>{t('Download client:')}</strong> {(clients ?? []).find(c => c.active)?.name ?? t('none')}</li>
            </ul>
          </Section>
        )}

        <div className="flex items-center justify-between mt-6">
          <button
            onClick={back}
            disabled={step === 0}
            className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider surface-2 disabled:opacity-50"
          >
            {t('Back')}
          </button>
          {step < STEPS.length - 1 ? (
            <button
              onClick={next}
              className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider"
              style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
            >
              {t('Next')}
            </button>
          ) : (
            <button
              onClick={finish}
              className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider"
              style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
            >
              {t('Finish')}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}


// ---------- Reusable bits ----------


function Section({ title, blurb, children }) {
  return (
    <div>
      <div className="font-display text-lg mb-1">{title}</div>
      <p className="font-mono text-xs mb-4" style={{ color: 'var(--color-ink-dim)' }}>
        {blurb}
      </p>
      {children}
    </div>
  );
}

function LibraryCheck({ status }) {
  if (!status) return null;
  let text;
  let ok = false;
  if (status.source === 'none') {
    text = t('No library folder yet. Type the folder above; it must already exist. In Docker, mount your ROM folder at /library.');
  } else if (!status.exists) {
    text = t("{path} doesn't exist. Create it, or mount your ROM folder there.", { path: status.path });
  } else if (!status.writable) {
    text = t("Arcadarr can't write to {path}. Check the folder's permissions (PUID/PGID in Docker).", { path: status.path });
  } else {
    ok = true;
    text = t('{path} is ready: imported ROMs are filed here.', { path: status.path });
  }
  return (
    <p role="status" className="font-mono text-[10px] mt-2"
       style={{ color: ok ? 'var(--color-ok, var(--color-ink-dim))' : 'var(--color-warn, var(--color-accent))' }}>
      {text}
    </p>
  );
}

function Stat({ label, value }) {
  return (
    <div className="flex items-center justify-between py-1 text-sm">
      <span style={{ color: 'var(--color-ink-dim)' }}>{label}</span>
      <span className="font-mono">{value}</span>
    </div>
  );
}

function Field({ label, value, onChange, secret = false, placeholder = '' }) {
  return (
    <label className="block mb-2">
      <span className="font-mono text-[10px] uppercase tracking-wider"
            style={{ color: 'var(--color-ink-dim)' }}>
        {label}
      </span>
      <input
        type={secret ? 'password' : 'text'}
        value={value ?? ''}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        autoComplete={secret ? 'new-password' : 'off'}
        className="block w-full mt-1 px-3 py-2 text-sm rounded-sm surface-2 outline-hidden"
        style={{ color: 'var(--color-ink)' }}
      />
    </label>
  );
}

function ResultBadge({ result }) {
  if (!result) return null;
  return (
    <span className="font-mono text-[10px] uppercase tracking-wider"
          style={{ color: result.ok ? 'var(--color-ok)' : 'var(--color-bad)' }}>
      {result.ok ? <CircleCheck size={12} className="inline mr-1" aria-label={t('Passed:')} role="img" /> : <CircleX size={12} className="inline mr-1" aria-label={t('Failed:')} role="img" />}{result.detail || (result.ok ? t('OK') : t('Failed'))}
    </span>
  );
}

async function loadSettingsValues() {
  try {
    const data = await getJSON('/api/settings');
    return data?.values ?? {};
  } catch {
    return {};
  }
}

async function saveSettingsValues(values) {
  return putJSON('/api/settings', { values });
}


// ---------- Metadata step ----------


const METADATA_PROVIDERS = [
  {
    provider: 'igdb',
    label: 'IGDB',
    blurb: N('Primary source. Free key at api.igdb.com (Twitch).'),
    fields: [
      { key: 'metadata.igdb.client_id',     label: N('Client ID'),     secret: false },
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
    blurb: N('Best for arcade / MAME. Developer creds required, optional user creds raise rate limits.'),
    fields: [
      { key: 'metadata.screenscraper.dev_id',       label: N('Developer ID'),       secret: false },
      { key: 'metadata.screenscraper.dev_password', label: N('Developer password'), secret: true },
    ],
  },
];

function MetadataStep({ providers, refetchProviders }) {
  const [form, setForm] = useState({});
  const [results, setResults] = useState({});
  const [saving, setSaving] = useState(false);

  useEffect(() => { loadSettingsValues().then(setForm); }, []);

  async function save() {
    setSaving(true);
    try {
      const subset = {};
      for (const p of METADATA_PROVIDERS) {
        for (const f of p.fields) subset[f.key] = form[f.key] ?? '';
      }
      await saveSettingsValues(subset);
      refetchProviders();
    } finally { setSaving(false); }
  }

  async function test(provider) {
    setResults((r) => ({ ...r, [provider]: { ok: null, detail: t('Testing…') } }));
    try {
      const r = await postJSON(`/api/metadata/test/${provider}`, { values: form });
      setResults((s) => ({ ...s, [provider]: r }));
    } catch (e) {
      setResults((s) => ({ ...s, [provider]: { ok: false, detail: String(e) } }));
    }
  }

  return (
    <Section
      title={t('Metadata providers')}
      blurb={t('At least one is recommended. The library functions without any (titles only), but cover art and rich descriptions need a key.')}
    >
      <div className="space-y-3">
        {METADATA_PROVIDERS.map((p) => {
          const configured = (providers ?? []).find((x) => x.name === p.provider)?.configured;
          return (
            <div key={p.provider} className="rounded-sm surface-2 p-3">
              <div className="flex items-center justify-between mb-1">
                <div className="font-display text-sm">
                  {p.label}{' '}
                  <span className="font-mono text-[10px]"
                        style={{ color: configured ? 'var(--color-ok)' : 'var(--color-ink-dim)' }}>
                    {configured ? t('Configured') : t('Not set')}
                  </span>
                </div>
                <ResultBadge result={results[p.provider]} />
              </div>
              <p className="font-mono text-[10px] mb-2"
                 style={{ color: 'var(--color-ink-dim)' }}>{t(p.blurb)}</p>
              {p.fields.map((f) => (
                <Field
                  key={f.key} label={t(f.label)} secret={f.secret}
                  value={form[f.key]}
                  onChange={(v) => setForm({ ...form, [f.key]: v })}
                />
              ))}
              <button
                onClick={() => test(p.provider)}
                className="px-3 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface mt-1"
              >
                {t('Test')}
              </button>
            </div>
          );
        })}
        <div className="flex justify-end">
          <button
            onClick={save}
            disabled={saving}
            className="px-3 py-1.5 rounded-sm text-xs font-mono uppercase tracking-wider"
            style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
          >
            {saving ? t('Saving…') : t('Save metadata keys')}
          </button>
        </div>
      </div>
    </Section>
  );
}


// ---------- Indexers step ----------


function IndexersStep({ indexers, refetchIndexers }) {
  const [form, setForm] = useState({});
  const [result, setResult] = useState(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => { loadSettingsValues().then(setForm); }, []);

  const configured = (indexers ?? []).some((x) => x.name === 'Prowlarr' && x.configured);

  async function save() {
    setSaving(true);
    try {
      await saveSettingsValues({
        'indexers.prowlarr.url': form['indexers.prowlarr.url'] ?? '',
        'indexers.prowlarr.api_key': form['indexers.prowlarr.api_key'] ?? '',
      });
      refetchIndexers();
    } finally { setSaving(false); }
  }

  async function test() {
    setResult({ ok: null, detail: t('Testing…') });
    try {
      const r = await postJSON('/api/indexers/test/prowlarr', { values: form });
      setResult(r);
    } catch (e) {
      setResult({ ok: false, detail: String(e) });
    }
  }

  return (
    <Section
      title={t('Indexers')}
      blurb={t('Prowlarr is the primary indexer source — same as Sonarr/Radarr. Cardigann YAML files in $ARCADARR_DATA_DIR/indexers/ extend the registry.')}
    >
      <div className="rounded-sm surface-2 p-3">
        <div className="flex items-center justify-between mb-2">
          <div className="font-display text-sm">
            Prowlarr{' '}
            <span className="font-mono text-[10px]"
                  style={{ color: configured ? 'var(--color-ok)' : 'var(--color-ink-dim)' }}>
              {configured ? t('Configured') : t('Not set')}
            </span>
          </div>
          <ResultBadge result={result} />
        </div>
        <Field
          label={t('URL')} placeholder="http://prowlarr.local:9696"
          value={form['indexers.prowlarr.url']}
          onChange={(v) => setForm({ ...form, 'indexers.prowlarr.url': v })}
        />
        <Field
          label={t('API key')} secret
          value={form['indexers.prowlarr.api_key']}
          onChange={(v) => setForm({ ...form, 'indexers.prowlarr.api_key': v })}
        />
        <div className="flex items-center gap-2 mt-2">
          <button
            onClick={test}
            className="px-3 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface"
          >
            {t('Test')}
          </button>
          <button
            onClick={save}
            disabled={saving}
            className="px-3 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider"
            style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
          >
            {saving ? t('Saving…') : t('Save')}
          </button>
        </div>
      </div>
    </Section>
  );
}


// ---------- Download client step ----------


const DOWNLOAD_CLIENTS = [
  {
    name: 'qbittorrent', label: 'qBittorrent',
    blurb: N('Most popular torrent client. Default port :8080.'),
    fields: [
      { key: 'download_clients.qbittorrent.url',      label: N('URL'),      placeholder: 'http://qbittorrent:8080' },
      { key: 'download_clients.qbittorrent.username', label: N('Username'), placeholder: 'admin' },
      { key: 'download_clients.qbittorrent.password', label: N('Password'), secret: true },
    ],
  },
  {
    name: 'deluge', label: 'Deluge',
    blurb: N('Deluge Web UI. Default port :8112.'),
    fields: [
      { key: 'download_clients.deluge.url',      label: N('URL'),      placeholder: 'http://deluge:8112' },
      { key: 'download_clients.deluge.password', label: N('Password'), secret: true },
    ],
  },
  {
    name: 'transmission', label: 'Transmission',
    blurb: N('Transmission RPC. Default port :9091.'),
    fields: [
      { key: 'download_clients.transmission.url',      label: N('URL'),      placeholder: 'http://transmission:9091' },
      { key: 'download_clients.transmission.username', label: N('Username (optional)') },
      { key: 'download_clients.transmission.password', label: N('Password (optional)'), secret: true },
    ],
  },
  {
    name: 'sabnzbd', label: 'SABnzbd',
    blurb: N('Usenet (NZB) downloader. Default port :8080.'),
    fields: [
      { key: 'download_clients.sabnzbd.url',     label: N('URL'),     placeholder: 'http://sabnzbd:8080' },
      { key: 'download_clients.sabnzbd.api_key', label: N('API key'), secret: true },
    ],
  },
];

function DownloadClientStep({ clients, refetchClients }) {
  const [form, setForm] = useState({});
  const [result, setResult] = useState({});
  const [saving, setSaving] = useState(false);
  const [picked, setPicked] = useState('qbittorrent');

  useEffect(() => {
    loadSettingsValues().then((v) => {
      setForm(v);
      if (v['download_clients.primary']) setPicked(v['download_clients.primary']);
    });
  }, []);

  const target = DOWNLOAD_CLIENTS.find((c) => c.name === picked);
  const active = (clients ?? []).find((c) => c.active);

  async function save() {
    setSaving(true);
    try {
      const subset = { 'download_clients.primary': picked };
      for (const f of target.fields) subset[f.key] = form[f.key] ?? '';
      await saveSettingsValues(subset);
      refetchClients();
    } finally { setSaving(false); }
  }

  async function test() {
    setResult({ ok: null, detail: t('Testing…') });
    try {
      const r = await postJSON(`/api/download-clients/test/${picked}`, { values: form });
      setResult(r);
    } catch (e) {
      setResult({ ok: false, detail: String(e) });
    }
  }

  return (
    <Section
      title={t('Download client')}
      blurb={t('Auto-grab routes through whichever client is marked primary. You can change it later in Settings → Download Clients.')}
    >
      <div className="grid grid-cols-2 md:grid-cols-4 gap-2 mb-3">
        {DOWNLOAD_CLIENTS.map((c) => (
          <button
            key={c.name}
            onClick={() => setPicked(c.name)}
            className="px-3 py-2 rounded-sm text-xs font-mono uppercase tracking-wider"
            style={{
              background: picked === c.name ? 'var(--color-accent)' : 'transparent',
              color: picked === c.name ? 'var(--color-bg)' : 'var(--color-ink)',
              border: '1px solid var(--color-line)',
            }}
          >
            {c.label}
          </button>
        ))}
      </div>

      <div className="rounded-sm surface-2 p-3">
        <div className="flex items-center justify-between mb-2">
          <div className="font-display text-sm">
            {target.label}{' '}
            {active?.name === picked && (
              <span className="font-mono text-[10px]"
                    style={{ color: 'var(--color-accent)' }}>{t('Active')}</span>
            )}
          </div>
          <ResultBadge result={result} />
        </div>
        <p className="font-mono text-[10px] mb-2"
           style={{ color: 'var(--color-ink-dim)' }}>{t(target.blurb)}</p>
        {target.fields.map((f) => (
          <Field
            key={f.key} label={t(f.label)} secret={f.secret} placeholder={f.placeholder}
            value={form[f.key]}
            onChange={(v) => setForm({ ...form, [f.key]: v })}
          />
        ))}
        <div className="flex items-center gap-2 mt-2">
          <button
            onClick={test}
            className="px-3 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface"
          >
            {t('Test')}
          </button>
          <button
            onClick={save}
            disabled={saving}
            className="px-3 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider"
            style={{ background: 'var(--color-accent)', color: 'var(--color-bg)' }}
          >
            {saving ? t('Saving…') : t('Save & set primary')}
          </button>
        </div>
      </div>
    </Section>
  );
}


// ---------- Platforms step ----------


function PlatformsStep() {
  const { data, refetch } = useFetch('/api/platforms');
  const [pending, setPending] = useState(new Set());

  const platforms = data ?? [];

  async function toggle(p, value) {
    setPending((s) => new Set(s).add(p.slug));
    try {
      await patchJSON(`/api/platforms/${p.slug}`, { enabled: value });
      refetch();
    } finally {
      setPending((s) => { const n = new Set(s); n.delete(p.slug); return n; });
    }
  }

  async function bulkSet(filter, value) {
    const targets = platforms.filter(filter);
    for (const p of targets) await toggle(p, value);
  }

  const byManufacturer = platforms.reduce((acc, p) => {
    const k = p.manufacturer || t('Other');
    (acc[k] ??= []).push(p);
    return acc;
  }, {});

  return (
    <Section
      title={t('Platforms you own')}
      blurb={t("Toggle off the consoles you don't have. Auto-grab and discovery only run for monitored platforms — leaving everything on is fine, but unchecking saves on indexer load.")}
    >
      <div className="flex flex-wrap gap-2 mb-3">
        <button
          onClick={() => bulkSet(() => true, true)}
          className="px-3 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface"
        >
          {t('All')}
        </button>
        <button
          onClick={() => bulkSet(() => true, false)}
          className="px-3 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface"
        >
          {t('None')}
        </button>
        <button
          onClick={() => bulkSet((p) => p.manufacturer === 'Nintendo', true)}
          className="px-3 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface"
        >
          {t('Nintendo only')}
        </button>
        <button
          onClick={() => bulkSet((p) => ['Nintendo', 'Sega'].includes(p.manufacturer), true)}
          className="px-3 py-1 rounded-sm text-[10px] font-mono uppercase tracking-wider surface"
        >
          Nintendo + Sega
        </button>
      </div>

      <div className="space-y-3 max-h-[420px] overflow-y-auto pr-1">
        {Object.entries(byManufacturer).map(([brand, list]) => (
          <div key={brand}>
            <div className="font-display text-xs uppercase tracking-wider mb-1"
                 style={{ color: 'var(--color-ink-dim)' }}>
              {brand}
            </div>
            <div className="grid grid-cols-2 md:grid-cols-3 gap-1">
              {list.map((p) => (
                <label key={p.slug}
                       className="flex items-center gap-2 px-2 py-1 rounded-sm surface-2 cursor-pointer text-xs">
                  <input
                    type="checkbox"
                    checked={p.enabled !== false}
                    disabled={pending.has(p.slug)}
                    onChange={(e) => toggle(p, e.target.checked)}
                  />
                  <span className="font-display">{p.short_name || p.name}</span>
                  <span className="font-mono text-[10px] ml-auto"
                        style={{ color: 'var(--color-ink-dim)' }}>
                    {p.year_released ?? ''}
                  </span>
                </label>
              ))}
            </div>
          </div>
        ))}
      </div>
    </Section>
  );
}
