# Security policy

## Supported versions

| Version | Supported          |
|---------|--------------------|
| 0.12.0 pre-releases (beta, rc) | For testing only; fixes go in the next pre-release |
| 0.11.1 and later 0.11.x | ✅ |
| 0.11.0 | ❌ Upgrade to 0.11.1 (see the notices below) |
| < 0.11  | ❌ Please upgrade   |

Security fixes land on `main` first and ship as a patch release of the
current minor (e.g. v0.11.x). Operators should track the latest minor.

## Reporting a vulnerability

**Please do not open a public GitHub issue for security reports.**

Report it privately, in either of two ways:

1. On GitHub: the repository's **Security** tab > **Report a vulnerability**
   (https://github.com/mrjustinstudio/arcadarr/security/advisories/new).
   Only the maintainers see it.
2. By email to **hello@mrjustin.studio**.

Either way, please include:

- A description of the issue
- Reproduction steps (or a proof-of-concept)
- Affected version(s)
- Your suggested severity

We aim to acknowledge reports within **72 hours** and have a fix or
mitigation plan within **14 days** for high-severity issues.

## Scope

In scope:

- The Arcadarr backend (`backend/arcadarr/`) and frontend bundle
  (`backend/arcadarr/static/` after build)
- Auth flows (forms login, API key, named API keys, session cookies)
- Webhook receivers (`/api/webhooks/incoming/{name}`)
- Any default config that ships with the project (`docker-compose.yml`,
  `Dockerfile`, Helm chart values, Umbrel/CasaOS/Unraid manifests)

Out of scope (please don't report):

- Anything that requires the operator to deliberately misconfigure (e.g.
  expose `:6502` to the internet without auth, set
  `ARCADARR_DATABASE_URL` to a public DSN, store the API key in a
  client-side bookmarklet)
- Issues in **upstream dependencies** (Prowlarr, qBittorrent, etc.) —
  report to those projects directly
- Attacks that require local code execution on the host
- Rate limit bypass via IP rotation (we rate-limit per API key, not per
  IP)

## What we look for

These are the threat models we actively defend against. Reports here
will be taken seriously:

- Unauthenticated access to operator data (library, settings, secrets)
- Authenticated cross-tenant access (a Reader API key reading something
  it shouldn't)
- Path traversal in the importer, archive extractor, federation
  installer, or companion-file storage
- SSRF via metadata-provider URLs, federation registry URLs, webhook
  URLs, or the cover proxy (`GET /api/covers`, which fetches only from
  public addresses, checks every redirect and returns only real pictures)
- A saved key or password sent to an address it wasn't saved for (a changed
  address needs its key typed again)
- Secret exposure in error messages, logs, or HTTP responses (especially
  `/api/settings` masking)
- Pre-auth XSS or open redirects in the SPA shell
- Injection in dat-file parsing (XXE in particular — we reject DTDs)
- Stored credential weakness (PBKDF2 iteration count, AES-GCM nonce
  reuse, session-cookie HMAC)

## How we check

- Every change: the test suite, lint, and the API description kept in step.
- In the public repository (`.github/workflows/quality.yml`): a secret scan
  of the whole history, Semgrep, an image scan with Trivy, every route
  signed out and as a User, an API fuzzer (Schemathesis), ZAP, browser
  journeys with axe, and Lighthouse, against a throwaway copy with made-up
  data that can't reach the internet.
- Weekly (`.github/workflows/security.yml`): CodeQL for Python and
  JavaScript, npm audit and pip-audit.
- The pages allow no inline scripts or styles and load pictures only from
  Arcadarr itself.

## Published notices

| Notice | What | Fixed in |
|---|---|---|
| [GHSA-xrcw-mjgf-h298](https://github.com/mrjustinstudio/arcadarr/security/advisories/GHSA-xrcw-mjgf-h298) | Sign-in could turn itself off at a restart | 0.11.1 |
| [GHSA-rc8c-jh92-3r9q](https://github.com/mrjustinstudio/arcadarr/security/advisories/GHSA-rc8c-jh92-3r9q) | Requests of any size were read, even before sign-in | 0.11.1 |
| [GHSA-gp5x-xxgx-ppg4](https://github.com/mrjustinstudio/arcadarr/security/advisories/GHSA-gp5x-xxgx-ppg4) | Files could end up outside the folders they belong in | 0.11.1 |

All notices: https://github.com/mrjustinstudio/arcadarr/security/advisories

## Disclosure

We prefer **coordinated disclosure**. After a fix ships:

1. We publish a GitHub Security Advisory with CVE if applicable.
2. We credit the reporter (unless they prefer to stay anonymous).
3. The advisory links to the patch commit and the fixed version.
