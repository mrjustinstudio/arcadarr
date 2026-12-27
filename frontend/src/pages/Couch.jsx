import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router';
import { useFetch } from '../useFetch.js';
import { del, errorText, patchJSON, postJSON, putJSON } from '../api.js';

// RetroCouch: the Apple TV player. Link a TV with the code it shows, manage
// linked TVs, player profiles (with PINs) and their saves. The TV's QR code
// opens /couch/link?code=ABC-DEF, the one-button page at the bottom.

const BTN = 'px-3 min-h-[36px] text-xs font-mono uppercase tracking-wider rounded-sm disabled:opacity-50';
const ACCENT = { background: 'var(--color-accent)', color: 'var(--color-bg)' };
const DANGER = { color: '#ef4444', border: '1px solid var(--color-line)' };
const DIM = { color: 'var(--color-ink-dim)' };
const INPUT = 'px-2 min-h-[36px] text-sm rounded-sm surface-2 outline-hidden';

function ago(iso) {
  if (!iso) return 'never';
  const secs = Math.max(0, (Date.now() - Date.parse(iso)) / 1000);
  if (secs < 90) return 'just now';
  if (secs < 3600) return `${Math.round(secs / 60)} min ago`;
  if (secs < 86400 * 2) return `${Math.round(secs / 3600)} h ago`;
  return new Date(iso).toLocaleDateString();
}

function size(bytes) {
  if (bytes == null) return '';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function slotLabel(s) {
  if (s.kind === 'sram') return 'Battery save';
  if (s.slot === 99) return 'Auto save';
  return `State slot ${s.slot}`;
}

function Section({ title, hint, children }) {
  return (
    <section className="mb-8" aria-label={title}>
      <h2 className="font-display text-lg tracking-wider">{title}</h2>
      {hint && <p className="font-mono text-xs mt-1 mb-3" style={DIM}>{hint}</p>}
      {children}
    </section>
  );
}

function Note({ children, error = false }) {
  if (!children) return null;
  return (
    <div role={error ? 'alert' : 'status'} className="text-xs mt-2"
         style={{ color: error ? '#ef4444' : 'var(--color-accent)' }}>
      {children}
    </div>
  );
}

function Empty({ children }) {
  return <div className="surface-2 rounded-sm p-3 text-xs" style={DIM}>{children}</div>;
}

// Refetch every few seconds while mounted (TVs waiting to be linked).
function usePolled(path, ms) {
  const res = useFetch(path);
  const { refetch } = res;
  useEffect(() => {
    const id = setInterval(refetch, ms);
    return () => clearInterval(id);
  }, [refetch, ms]);
  return res;
}

// ---------- link a TV ----------

function LinkSection({ onLinked }) {
  const { data: pending, refetch } = usePolled('/api/couch/link/pending', 5000);
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);

  async function act(kind, c) {
    setBusy(true);
    setMsg(null);
    try {
      if (kind === 'approve') {
        const r = await postJSON('/api/couch/link/approve', { code: c });
        setMsg({ text: `Linked ${r.device.name}. The TV will finish on its own in a few seconds.` });
        setCode('');
        onLinked();
      } else {
        await postJSON('/api/couch/link/deny', { code: c });
        setMsg({ text: 'Refused. That TV will show a new code if someone tries again.' });
      }
    } catch (e) {
      setMsg({ text: errorText(e), error: true });
    } finally {
      setBusy(false);
      refetch();
    }
  }

  const list = Array.isArray(pending) ? pending : [];
  return (
    <Section title="Link a TV" hint="Open RetroCouch on the Apple TV, then type the code it shows, or approve it below.">
      <form
        onSubmit={(e) => { e.preventDefault(); if (code.trim()) act('approve', code.trim()); }}
        className="flex flex-wrap items-center gap-2"
      >
        <label htmlFor="couch-code" className="sr-only">Code on the TV</label>
        <input
          id="couch-code"
          value={code}
          onChange={(e) => setCode(e.target.value.toUpperCase())}
          placeholder="ABC-DEF"
          maxLength={9}
          autoCapitalize="characters"
          autoComplete="off"
          spellCheck={false}
          className={`${INPUT} w-36 font-mono tracking-widest`}
          style={{ color: 'var(--color-ink)' }}
        />
        <button type="submit" disabled={busy || !code.trim()} className={BTN} style={ACCENT}>
          Link this TV
        </button>
      </form>
      <Note error={msg?.error}>{msg?.text}</Note>

      <div className="mt-4 space-y-2">
        {list.length === 0 ? (
          <Empty>No TVs are waiting right now.</Empty>
        ) : list.map((p) => (
          <div key={p.code} className="surface-2 rounded-sm p-3 flex flex-wrap items-center gap-3">
            <div className="flex-1 min-w-[180px]">
              <div className="text-sm"><strong>{p.device_name}</strong> is waiting</div>
              <div className="font-mono text-[10px]" style={DIM}>
                Code {p.code} · {Math.ceil(p.expires_in / 60)} min left{p.client_ip ? ` · ${p.client_ip}` : ''}
              </div>
            </div>
            <button type="button" disabled={busy} onClick={() => act('approve', p.code)} className={BTN} style={ACCENT}>
              Approve
            </button>
            <button type="button" disabled={busy} onClick={() => act('deny', p.code)} className={BTN} style={DANGER}>
              Deny
            </button>
          </div>
        ))}
      </div>
    </Section>
  );
}

// ---------- linked TVs ----------

function DeviceRow({ d, onChange }) {
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(d.name);
  const [err, setErr] = useState(null);

  async function rename(e) {
    e.preventDefault();
    try {
      await patchJSON(`/api/couch/devices/${d.id}`, { name: name.trim() });
      setEditing(false);
      setErr(null);
      onChange();
    } catch (ex) { setErr(errorText(ex)); }
  }

  async function unlink() {
    if (!confirm(`Unlink ${d.name}? It stops working right away and needs a new code to come back.`)) return;
    try { await del(`/api/couch/devices/${d.id}`); onChange(); } catch (ex) { setErr(errorText(ex)); }
  }

  return (
    <div className="surface-2 rounded-sm p-3">
      <div className="flex flex-wrap items-center gap-3">
        {editing ? (
          <form onSubmit={rename} className="flex-1 min-w-[180px] flex gap-2">
            <label htmlFor={`dev-${d.id}`} className="sr-only">TV name</label>
            <input id={`dev-${d.id}`} value={name} onChange={(e) => setName(e.target.value)} maxLength={60}
                   autoFocus className={`${INPUT} flex-1`} style={{ color: 'var(--color-ink)' }} />
            <button type="submit" disabled={!name.trim()} className={BTN} style={ACCENT}>Save</button>
            <button type="button" onClick={() => { setEditing(false); setName(d.name); }} className={`${BTN} surface`}>
              Cancel
            </button>
          </form>
        ) : (
          <div className="flex-1 min-w-[180px]">
            <div className="text-sm">{d.name}</div>
            <div className="font-mono text-[10px]" style={DIM}>
              {d.linked ? `Last seen ${ago(d.last_seen_at)}` : 'Approved, waiting for the TV'}
              {d.last_ip ? ` · ${d.last_ip}` : ''} · linked {ago(d.created_at)}
            </div>
          </div>
        )}
        {!editing && (
          <>
            <button type="button" onClick={() => setEditing(true)} className={`${BTN} surface`}>Rename</button>
            <button type="button" onClick={unlink} className={BTN} style={DANGER}>Unlink</button>
          </>
        )}
      </div>
      <Note error>{err}</Note>
    </div>
  );
}

function ServerName() {
  const { data } = useFetch('/api/couch/admin/settings');
  if (!data?.server_name) return null;
  return <ServerNameForm initial={data.server_name} />;
}

function ServerNameForm({ initial }) {
  const [name, setName] = useState(initial);
  const [msg, setMsg] = useState(null);

  async function save(e) {
    e.preventDefault();
    try {
      const r = await putJSON('/api/couch/admin/settings', { server_name: name.trim() });
      setName(r.server_name);
      setMsg({ text: 'Saved.' });
    } catch (ex) { setMsg({ text: errorText(ex), error: true }); }
  }

  return (
    <form onSubmit={save} className="mt-3 flex flex-wrap items-center gap-2">
      <label htmlFor="couch-server-name" className="text-xs" style={DIM}>TVs call this server</label>
      <input id="couch-server-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={60}
             className={`${INPUT} w-48`} style={{ color: 'var(--color-ink)' }} />
      <button type="submit" disabled={!name.trim()} className={`${BTN} surface`}>Save</button>
      <Note error={msg?.error}>{msg?.text}</Note>
    </form>
  );
}

function DevicesSection({ devices, refetch }) {
  const list = Array.isArray(devices) ? devices : [];
  return (
    <Section title="Linked TVs" hint="Each TV has its own key. It only opens RetroCouch, nothing else in Arcadarr.">
      <div className="space-y-2">
        {list.length === 0
          ? <Empty>No TVs linked yet.</Empty>
          : list.map((d) => <DeviceRow key={d.id} d={d} onChange={refetch} />)}
      </div>
      <ServerName />
    </Section>
  );
}

// ---------- profiles and saves ----------

function SavesPanel({ profile, onChange }) {
  const { data, refetch } = useFetch(`/api/couch/admin/profiles/${profile.id}/saves`);
  const [err, setErr] = useState(null);
  const saves = Array.isArray(data) ? data : [];

  async function remove(s) {
    if (!confirm(`Delete ${profile.name}'s ${slotLabel(s).toLowerCase()} for ${s.game_title}? This can't be undone.`)) return;
    try {
      await del(`/api/couch/admin/profiles/${profile.id}/games/${s.game_id}/saves/${s.kind}/${s.slot}`);
      refetch();
      onChange();
    } catch (ex) { setErr(errorText(ex)); }
  }

  return (
    <div className="mt-3 space-y-2">
      {data && saves.length === 0 && <Empty>No saves yet.</Empty>}
      {saves.map((s) => (
        <div key={`${s.game_id}-${s.kind}-${s.slot}`} className="surface rounded-sm p-2 flex items-center gap-3">
          {s.screenshot ? (
            <img src={s.screenshot} alt="" className="w-16 h-12 object-cover rounded-xs shrink-0" style={{ imageRendering: 'pixelated' }} />
          ) : (
            <div className="w-16 h-12 rounded-xs shrink-0 surface-2" aria-hidden="true" />
          )}
          <div className="flex-1 min-w-0">
            <div className="text-sm truncate">{s.game_title}</div>
            <div className="font-mono text-[10px]" style={DIM}>
              {(s.system || '').toUpperCase()} · {slotLabel(s)} · {size(s.size)} · {ago(s.updated_at)}
            </div>
          </div>
          <button type="button" onClick={() => remove(s)} className={BTN} style={DANGER}
                  aria-label={`Delete ${slotLabel(s)} for ${s.game_title}`}>
            Delete
          </button>
        </div>
      ))}
      <Note error>{err}</Note>
    </div>
  );
}

function ProfileRow({ p, onChange }) {
  const [mode, setMode] = useState(null); // 'rename' | 'pin' | null
  const [value, setValue] = useState('');
  const [showSaves, setShowSaves] = useState(false);
  const [err, setErr] = useState(null);

  async function submit(e) {
    e.preventDefault();
    const v = value.trim();
    if (!v) return;
    try {
      await patchJSON(`/api/couch/admin/profiles/${p.id}`, mode === 'pin' ? { pin: v } : { name: v });
      setMode(null);
      setErr(null);
      onChange();
    } catch (ex) { setErr(errorText(ex)); }
  }

  async function clearPin() {
    try { await patchJSON(`/api/couch/admin/profiles/${p.id}`, { pin: null }); onChange(); }
    catch (ex) { setErr(errorText(ex)); }
  }

  async function remove() {
    if (!confirm(`Delete the profile ${p.name}? Its saves and play history go with it. This can't be undone.`)) return;
    try { await del(`/api/couch/admin/profiles/${p.id}`); onChange(); } catch (ex) { setErr(errorText(ex)); }
  }

  return (
    <div className="surface-2 rounded-sm p-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="w-4 h-4 rounded-full shrink-0" style={{ background: p.color }} aria-hidden="true" />
        <div className="flex-1 min-w-[140px]">
          <div className="text-sm">{p.name}</div>
          <div className="font-mono text-[10px]" style={DIM}>
            {p.has_pin ? 'PIN set' : 'No PIN'} · {p.save_count} save{p.save_count === 1 ? '' : 's'}
          </div>
        </div>
        <button type="button" onClick={() => setShowSaves((v) => !v)} aria-expanded={showSaves} className={`${BTN} surface`}>
          Saves
        </button>
        <button type="button" onClick={() => { setMode('rename'); setValue(p.name); }} className={`${BTN} surface`}>
          Rename
        </button>
        <button type="button" onClick={() => { setMode('pin'); setValue(''); }} className={`${BTN} surface`}>
          {p.has_pin ? 'Change PIN' : 'Set PIN'}
        </button>
        {p.has_pin && (
          <button type="button" onClick={clearPin} className={`${BTN} surface`}>Clear PIN</button>
        )}
        <button type="button" onClick={remove} className={BTN} style={DANGER}>Delete</button>
      </div>
      {mode && (
        <form onSubmit={submit} className="mt-2 flex flex-wrap gap-2">
          <label htmlFor={`prof-${p.id}`} className="sr-only">{mode === 'pin' ? 'New PIN' : 'Profile name'}</label>
          <input
            id={`prof-${p.id}`}
            value={value}
            onChange={(e) => setValue(e.target.value)}
            type={mode === 'pin' ? 'password' : 'text'}
            inputMode={mode === 'pin' ? 'numeric' : undefined}
            autoComplete={mode === 'pin' ? 'new-password' : 'off'}
            placeholder={mode === 'pin' ? 'New PIN' : 'Name'}
            maxLength={64}
            autoFocus
            className={`${INPUT} flex-1 min-w-[140px]`}
            style={{ color: 'var(--color-ink)' }}
          />
          <button type="submit" disabled={!value.trim()} className={BTN} style={ACCENT}>Save</button>
          <button type="button" onClick={() => setMode(null)} className={`${BTN} surface`}>Cancel</button>
        </form>
      )}
      <Note error>{err}</Note>
      {showSaves && <SavesPanel profile={p} onChange={onChange} />}
    </div>
  );
}

function ProfilesSection() {
  const { data, refetch } = useFetch('/api/couch/admin/profiles');
  const [name, setName] = useState('');
  const [color, setColor] = useState('#3366ff');
  const [err, setErr] = useState(null);
  const list = Array.isArray(data) ? data : [];

  async function create(e) {
    e.preventDefault();
    if (!name.trim()) return;
    try {
      await postJSON('/api/couch/admin/profiles', { name: name.trim(), color });
      setName('');
      setErr(null);
      refetch();
    } catch (ex) { setErr(errorText(ex)); }
  }

  return (
    <Section title="Profiles" hint="Players on the TV. A PIN keeps a profile's saves from little hands.">
      <form onSubmit={create} className="flex flex-wrap items-center gap-2 mb-3">
        <label htmlFor="couch-new-profile" className="sr-only">New profile name</label>
        <input id="couch-new-profile" value={name} onChange={(e) => setName(e.target.value)} maxLength={64}
               placeholder="New profile name" className={`${INPUT} flex-1 min-w-[160px]`} style={{ color: 'var(--color-ink)' }} />
        <label htmlFor="couch-new-color" className="sr-only">Colour</label>
        <input id="couch-new-color" type="color" value={color} onChange={(e) => setColor(e.target.value)}
               className="w-10 h-9 rounded-sm surface-2 cursor-pointer" />
        <button type="submit" disabled={!name.trim()} className={BTN} style={ACCENT}>Add</button>
      </form>
      <Note error>{err}</Note>
      <div className="space-y-2">
        {data && list.length === 0 && <Empty>No profiles yet. The TV can make them too.</Empty>}
        {list.map((p) => <ProfileRow key={p.id} p={p} onChange={refetch} />)}
      </div>
    </Section>
  );
}

export default function Couch() {
  const { data: devices, refetch: refetchDevices } = usePolled('/api/couch/devices', 15000);
  return (
    <div className="max-w-3xl">
      <div className="mb-6">
        <h1 className="font-display text-2xl tracking-wider">RetroCouch</h1>
        <p className="font-mono text-xs mt-1" style={DIM}>
          Retro games on the Apple TV, from this library. Saves stay here on the server.
        </p>
        <p role="note" className="text-xs mt-3 px-3 py-2 rounded-sm surface-2">
          Needs the RetroCouch Apple TV app (coming soon).{' '}
          <a href="https://retrocouch.app" target="_blank" rel="noopener noreferrer"
             style={{ color: 'var(--color-accent)' }}>
            retrocouch.app
          </a>
        </p>
      </div>
      <LinkSection onLinked={refetchDevices} />
      <DevicesSection devices={devices} refetch={refetchDevices} />
      <ProfilesSection />
    </div>
  );
}

// ---------- /couch/link?code=ABC-DEF (the TV's QR code) ----------

export function CouchLinkPage() {
  const [params] = useSearchParams();
  const [code, setCode] = useState((params.get('code') || '').toUpperCase().slice(0, 9));
  const { data: pending } = useFetch('/api/couch/link/pending');
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(null);
  const [err, setErr] = useState(null);

  const bare = code.replace(/[\s-]/g, '');
  const match = (Array.isArray(pending) ? pending : []).find((p) => p.code.replace('-', '') === bare);

  async function link(e) {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      const r = await postJSON('/api/couch/link/approve', { code });
      setDone(r.device.name);
    } catch (ex) { setErr(errorText(ex)); }
    finally { setBusy(false); }
  }

  return (
    <div className="max-w-md mx-auto pt-4">
      <h1 className="font-display text-2xl tracking-wider mb-2">Link a TV</h1>
      {done ? (
        <div role="status" className="surface-2 rounded-sm p-4">
          <p className="text-sm"><strong>{done}</strong> is linked. The TV finishes on its own in a few seconds.</p>
          <Link to="/couch" className="inline-block mt-3 text-xs font-mono uppercase tracking-wider" style={{ color: 'var(--color-accent)' }}>
            Manage RetroCouch
          </Link>
        </div>
      ) : (
        <form onSubmit={link} className="surface-2 rounded-sm p-4">
          <p className="text-sm mb-3" style={DIM}>
            {match
              ? <><strong style={{ color: 'var(--color-ink)' }}>{match.device_name}</strong> wants to play games from this library.</>
              : 'Check the code matches the one on the TV.'}
          </p>
          <label htmlFor="couch-link-code" className="block text-xs mb-1" style={DIM}>Code on the TV</label>
          <input
            id="couch-link-code"
            value={code}
            onChange={(e) => setCode(e.target.value.toUpperCase())}
            placeholder="ABC-DEF"
            maxLength={9}
            autoCapitalize="characters"
            autoComplete="off"
            spellCheck={false}
            className={`${INPUT} w-full font-mono text-lg tracking-widest mb-3`}
            style={{ color: 'var(--color-ink)' }}
          />
          <button type="submit" disabled={busy || !bare} className={`${BTN} w-full min-h-[44px]`} style={ACCENT}>
            {busy ? 'Linking…' : 'Link this TV'}
          </button>
          <Note error>{err}</Note>
        </form>
      )}
    </div>
  );
}
