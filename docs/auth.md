# Auth

One or more people sign in, each with a name, a password and a role:

| Role | What they can do |
|---|---|
| **Admin** | Everything. |
| **User** | Browse the library, Wanted, History, the calendar and the Dashboard counts. Change nothing; no live events; no file paths, folder paths, indexer addresses or download links in any answer (a game's file is shown by its name). |

People are added in Settings → Users. The middleware decides from one
table (`arcadarr/users.py`: `allowed()`), and `tests/test_users.py`
lists every route with its role, so a new route fails the tests until
someone decides who may use it. A User's JSON answers pass through
`users.scrub()`, which drops path, address and link fields.

The last admin can't be removed or made a User. Changing a person's role
or password signs them out everywhere. Each change is recorded with who
made it (Settings → Users → Recent changes).

## Sign-in

Sign-in is **on by default**. A new install opens on a "Create your
admin account" screen, and until that account exists every API call
answers 401 (only the web app's shell, `/api/system/health`, the
sign-in endpoints and the TV link-code endpoints stay open).

Sign-in stays on until an admin turns it off in Settings → Security.
Making the admin account saves it as on.

Coming from 0.11.0: the first start of 0.11.1 or later turns sign-in back
on once, whatever 0.11.0 had saved. If you had turned it off on purpose,
turn it off again in Settings → Security; it then stays off.

### The admin account (browser)

```
First visit → Create your admin account → choose a password (8+ characters)
```

That account is named **admin**. While it's the only one, the sign-in
page asks for the password only; once a second person is added it asks
for the name too. Change your own password from the person icon → My
account.

Upgrading from a version without roles: the existing password becomes
user 1, "admin", an Admin (migration 4). Sessions from before keep
working until that password changes.

Behind the scenes:

- Password hashed with **PBKDF2-SHA256**, 200 000 iterations, random
  16-byte salt.
- Session cookie is HMAC-signed with `security.session_secret`
  (auto-generated on first use, rotated only via the reset CLI).
- Cookie carries `HttpOnly`, `SameSite=Lax`, and `Secure` when the
  request arrived over HTTPS (directly, or through a proxy listed in
  `ARCADARR_TRUSTED_PROXIES`).

### Not required for local addresses (optional)

Settings → Security → "Not required for local addresses" lets browsers
on your home network in without signing in. It is **off** by default and
needs the admin account first. "Local" means loopback, the private
ranges (10/8, 172.16/12, 192.168/16, fc00::/7) and link-local.

Someone who isn't signed in counts as an Admin then. A person who **is**
signed in keeps their own role at home. With two or more people this
gives a warning on System → Status and Settings → Users (with a button to
turn it off), because anyone at home could act as an Admin.

> **Warning: reverse proxies.** A proxy connects to Arcadarr from its
> own address, and in Docker that address is private (often
> `172.17.0.1` or a `172.18.x.x` network). If Arcadarr believed it,
> every internet visitor coming through the proxy would look local.
>
> Arcadarr protects against this: a request that carries
> `X-Forwarded-For`, `Forwarded` or `X-Real-IP` gets the opt-out only
> when it came from an address listed in `ARCADARR_TRUSTED_PROXIES`, and
> then the opt-out judges the visitor's address from `X-Forwarded-For`.
> With `ARCADARR_TRUSTED_PROXIES=*` the opt-out never applies through a
> proxy, because anyone could claim a home address.
>
> So, behind a proxy: leave the opt-out off, or set
> `ARCADARR_TRUSTED_PROXIES` to exactly your proxy's address (not a
> whole Docker range other containers share, and never `*`). A proxy that
> sends no forwarding header at all can't be told apart from a home
> browser, so don't use the opt-out with one.

### Named API keys (clients)

Anything that isn't a browser uses an API key. Multiple keys are
supported, each named, each individually rate-limited.

```
Settings → Security → API keys → New key → name it → copy
```

Send via either:

- Header: `X-Api-Key: <key>`
- Query string: `?api_key=<key>` (for clients that can't set headers
  — Prowlarr's webhook config, ICS calendar pulls, etc.)

An API key works whether or not anyone is signed in in a browser.
External integrations (Prowlarr, download clients, Requestarr and other
companion apps) always use keys.

The main API key (Settings → Security) is shown only to a signed-in
caller. Named keys are shown once, when you make them.

## WebSocket auth

`/ws/events` accepts the same two credential types — session cookie
or API key (header or query). Connections without valid creds are
closed with code 1008 (policy violation). The local-address opt-out
doesn't apply here; the web app falls back to polling.

## Rate limiting

- Every client address gets a bucket of 60 requests that refills at one
  per second. Past that: HTTP 429 with `Retry-After`. Cover art,
  screenshots, health, `/metrics` and the web app's files don't count.
- Sign-in: 5 wrong passwords in 15 minutes locks that address out for
  15 minutes, and 20 wrong passwords from everyone together closes
  sign-in for everybody for 15 minutes. A correct password clears that
  address's count.
- Per name: after 3 wrong passwords for one name, its next tries wait a
  little longer each time (half a second, doubling, at most 8 seconds).
  A name is never locked, so a stranger guessing can't keep its owner
  out. A name that doesn't exist costs the same password work as a wrong
  password, and both answer "Wrong name or password.".

The client address is the connecting address, or, through a proxy listed
in `ARCADARR_TRUSTED_PROXIES`, the visitor's address from
`X-Forwarded-For`. A forwarded address from anyone else is ignored.

## Reverse proxy / TLS

Arcadarr does not terminate TLS. Run behind Traefik, Caddy, nginx,
or your reverse proxy of choice.

A minimal Caddy config:

```
arcadarr.example.com {
    reverse_proxy localhost:6502
}
```

### Under a sub-path (URL base)

To serve Arcadarr at `https://example.com/arcadarr` instead of its own
host name:

1. Open **Settings > General** and set **URL base** to `/arcadarr`, or set
   the environment variable `ARCADARR_URL_BASE=/arcadarr` (it wins over
   the setting).
2. Restart Arcadarr.
3. Point the proxy at Arcadarr **without stripping the prefix**, for
   example in Caddy:

   ```
   example.com {
       reverse_proxy /arcadarr* localhost:6502
   }
   ```

   or in nginx: `location /arcadarr/ { proxy_pass http://localhost:6502; }`
   (no path after the port, so the prefix is passed on), plus the usual
   WebSocket upgrade headers.
4. Open `https://example.com/arcadarr`.

Everything moves with the base: the web app, the API
(`/arcadarr/api/...`), `/arcadarr/docs`, `/arcadarr/metrics`, the live
updates socket (`/arcadarr/ws/events`), the calendar feed and RetroCouch
(`/arcadarr/api/couch`, whose cover and screenshot links include the
base). Update anything that calls the API (Prowlarr, Homepage widgets,
monitors, RetroCouch TVs) to the new address. A request for `/` is
redirected to the base. The default is empty: Arcadarr at the root, as
before.

A few notes:

- **Set `ARCADARR_TRUSTED_PROXIES`** to the address your proxy connects
  from (default `127.0.0.1`; a comma-separated list, CIDR ranges allowed).
  Only then does Arcadarr believe the proxy's `X-Forwarded-For` (the
  visitor's address, for the sign-in limit and the rate limit) and
  `X-Forwarded-Proto` (HTTPS, for the `Secure` cookie). A proxy in front
  of a Docker container usually connects from the bridge gateway
  (`172.17.0.1`) or its Docker network's gateway. See the warning under
  "Not required for local addresses" before turning that on.
- **WebSockets** — most reverse proxies handle the upgrade
  automatically. If you see WS reconnect-storm logs in the SPA's
  console, check your proxy's WebSocket config.
- **HSTS / CSP** — Arcadarr emits a baseline CSP via the
  `SecurityHeadersMiddleware`. The reverse proxy can add HSTS on
  top.

## Recovery

Forgot the password?

```
docker exec -it arcadarr arcadarr reset-auth
docker exec -it arcadarr arcadarr reset-auth --name NAME
```

(Or `arcadarr reset-auth` if running bare-metal.) Without `--name` it
resets the first admin.

This:
- Clears that admin's password and signs them out. Everyone else keeps
  their password and can still sign in. The sign-in page then says "New
  password for NAME"; the first person to open it sets it, so do this
  when you can set it straight away.
- Clears the main API key (a new one is made when you next need it).
  Named API keys are kept; delete them in Settings → Security if they
  may have leaked.
- Turns the local-address opt-out off.
- Keeps sign-in required, even after a restart.

## Threat model — what's covered

- ✅ A casual visitor who finds your `:6502` port can't read
  anything without creds.
- ✅ Stolen browser cookie is HMAC-signed; can't be forged without
  the session secret.
- ✅ Brute-force login is rate-limited.
- ✅ A forged `X-Forwarded-For` can't pick a visitor's address (for the
  limits or the local-address opt-out) unless it comes from a trusted
  proxy.
- ✅ API key in a `?api_key=` URL is logged by your reverse proxy
  but not by Arcadarr's access log (it logs the path without the query).
- ✅ Settings → Security never shows a password (one-way hash), and a
  named API key only once.

## Threat model — what's not covered

- ❌ Filesystem access on the host. Anyone with read access to
  `$ARCADARR_DATA_DIR/arcadarr.db` can extract every Setting value
  including secrets. Encrypt the underlying volume.
- ❌ Local code execution on the host. `arcadarr reset-auth` is
  available to anyone with shell access.
- ❌ HTTP MITM if you run without TLS on a non-trusted network.
- ❌ Multi-user privilege separation — there's no concept of "read-
  only viewer" vs. "operator".

## Cross-references

- [`backup.md`](backup.md) — encrypted backups stop a stolen backup
  file from leaking secrets even when the on-disk DB is plaintext.
- [`architecture.md`](architecture.md) — middleware order, Setting
  K/V store.
