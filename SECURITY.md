# Security policy

## Supported versions

| Version | Supported          |
|---------|--------------------|
| 0.11.x  | ✅ |
| < 0.11  | ❌ Please upgrade   |

Security fixes land on `main` first and ship as a patch release of the
current minor (e.g. v0.11.x). Operators should track the latest minor.

## Reporting a vulnerability

**Please do not open a public GitHub issue for security reports.**

Use GitHub's private vulnerability reporting:

> https://github.com/mrjustinstudio/arcadarr/security/advisories/new

Or, if you can't use GitHub's flow, email
**hello@mrjustin.studio** with:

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
- SSRF via metadata-provider URLs, federation registry URLs, or webhook
  URLs
- Secret exposure in error messages, logs, or HTTP responses (especially
  `/api/settings` masking)
- Pre-auth XSS or open redirects in the SPA shell
- Injection in dat-file parsing (XXE in particular — we reject DTDs)
- Stored credential weakness (PBKDF2 iteration count, AES-GCM nonce
  reuse, session-cookie HMAC)

## Disclosure

We prefer **coordinated disclosure**. After a fix ships:

1. We publish a GitHub Security Advisory with CVE if applicable.
2. We credit the reporter (unless they prefer to stay anonymous).
3. The advisory links to the patch commit and the fixed version.
