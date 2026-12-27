# Prowlarr app sync — research

Status: research only. Nothing here is built yet; it needs a decision by the
maintainers first.

## The question

Radarr and Sonarr don't search Prowlarr directly. Instead, Prowlarr *pushes*
each of its indexers into them ("Apps" in Prowlarr: Settings > Apps). Could
Arcadarr be one of those apps?

## How Arcadarr talks to Prowlarr today

`indexers/prowlarr.py` works the other way round. The operator gives
Arcadarr Prowlarr's URL and API key, and each search calls
`GET /api/v1/search` on Prowlarr with the ROM categories. Prowlarr fans that
out to every indexer it has and sends back one merged list.

This already gives Arcadarr every indexer in Prowlarr, with no copy of the
indexer list to keep in sync. What it doesn't give:

- per-indexer settings in Arcadarr (priority, minimum seeders, enabling one
  indexer at a time);
- Prowlarr's Apps page listing Arcadarr next to Radarr and Sonarr;
- a setup where adding an indexer in Prowlarr makes it appear in Arcadarr on
  its own. (The aggregate search gets the same result, though.)

Arcadarr also has no generic Torznab/Newznab indexer type yet. Its only
indexers are Prowlarr (aggregate) and Cardigann YAML. Any sync design needs
one, because a sync creates one Torznab/Newznab indexer per Prowlarr indexer.

## How Prowlarr's app sync works

Source: `src/NzbDrone.Core/Applications/` on Prowlarr's `develop` branch,
read in December 2026.

**App types are built in.** Prowlarr supports LazyLibrarian, Lidarr, Mylar,
Radarr, Readarr, Sonarr and Whisparr. Each is a C# class deriving from
`ApplicationBase<TSettings>`. There is no generic, custom or webhook app type
and no plugin mechanism, so a real "Arcadarr" app type means a pull request
to Prowlarr.

**The Radarr app** (`Radarr/RadarrV3Proxy.cs`, `Radarr/Radarr.cs`):

| Call | Purpose |
|---|---|
| `GET /api/v3/indexer` | list what's there |
| `GET /api/v3/indexer/{id}` | read one (404 means gone) |
| `GET /api/v3/indexer/schema` | field templates, cached 7 days |
| `POST /api/v3/indexer` | add (retries with `?forceSave=true` on 400) |
| `PUT /api/v3/indexer/{id}` | update (same retry) |
| `DELETE /api/v3/indexer/{id}` | remove |
| `POST /api/v3/indexer/test` | Prowlarr's "Test" button |

- **Auth:** an `X-Api-Key` header (basic auth too, if set).
- **Version check:** the test reads the `X-Application-Version` response
  header and fails if it is missing or older than 3.1.1 / 4.0.4. Nothing
  checks the app's name.
- **Payload:** `Name` is "`<indexer> (Prowlarr)`". `Implementation` is
  `Torznab` or `Newznab`. The fields are:
  - `baseUrl` = `<prowlarr>/<indexerId>/`
  - `apiPath` = `/api`
  - `apiKey` = Prowlarr's own key
  - `categories`
  - the torrent fields `minimumSeeders`, `seedCriteria.*` and
    `rejectBlocklistedTorrentHashesWhileGrabbing`.
- **Ownership:** Prowlarr treats a remote indexer as its own if its
  `baseUrl` starts with the Prowlarr URL or its `apiKey` is Prowlarr's key.
  It then reads the indexer id from the end of `baseUrl`.
- **Categories:** filtered by the app's "Sync Categories". An indexer with
  no matching category isn't sent.

**Mylar and LazyLibrarian** use the older all-GET API:
`GET <app>/api?cmd=…&apikey=…`.

- Mylar: `getVersion`, `listProviders`, `addProvider`, `changeProvider`,
  `delProvider`.
- LazyLibrarian: the same, except `listNabProviders` replaces
  `listProviders`.
- Both pass `host = <prowlarr>/<indexerId>/api` and the API key as
  parameters.

## Options

### A. Keep the aggregate search (today)

- **Work:** none.
- **Pros:** already works, with one place to manage indexers.
- **Cons:** no per-indexer control, and Arcadarr isn't on Prowlarr's Apps
  page.

### B. Accept Prowlarr's Radarr calls

Arcadarr would answer the seven `/api/v3/indexer*` calls above and send an
`X-Application-Version` header. The operator then adds a "Radarr" app in
Prowlarr that points at Arcadarr, with Sync Categories set to the Games
categories (4000s).

- **Work:**
  - a Torznab/Newznab indexer type in Arcadarr (needed anyway for C and D);
  - a small `/api/v3/indexer` compatibility router;
  - storage for the pushed indexers;
  - search fan-out across them;
  - tests built on recorded Prowlarr payloads.

  Roughly the size of task 3a.
- **Pros:** works with today's Prowlarr, with no upstream change.
- **Cons:**
  - Prowlarr calls it "Radarr" everywhere (logs, health checks, Apps page),
    which confuses operators.
  - The version check means claiming a Radarr version number.
  - It breaks if Prowlarr adds an app-name check or starts calling other
    Radarr endpoints.
  - The Radarr defaults (movie categories) must be changed by hand, or
    nothing syncs.
  - Fragile to support.

### C. Accept Prowlarr's Mylar or LazyLibrarian calls

This is the same idea with the simpler all-GET API.

- **Pros:** smaller to build than B.
- **Cons:** the same as B. Also, those apps' settings forms in Prowlarr ask
  for comic/book-specific fields, and their categories are even further from
  games.

### D. Add an "Arcadarr" app to Prowlarr upstream

Copy Prowlarr's Radarr app class as an `Arcadarr` class that talks to an
`/api/v1/indexer` surface on Arcadarr, shaped like Radarr's. Default Sync
Categories would be the ROM categories (4320, 4340, 4380, 4400, 4450).

- **Work:**
  - Arcadarr side: as in B, but on Arcadarr's own path and version.
  - Prowlarr side: a C# pull request of roughly 4 files, mostly a copy of
    the Radarr app.
- **Pros:** the honest, supportable version, the way every other *arr does
  it.
- **Cons:** depends on Prowlarr's maintainers accepting a new app type for a
  small project. It may wait for Arcadarr to have users. Release timing is
  theirs.

## Suggestion

1. Stay with **A** for now. It covers what operators need: every Prowlarr
   indexer is searched.
2. If per-indexer control is wanted, first build the generic Torznab/Newznab
   indexer type. It is useful on its own: operators can add Jackett or a
   single tracker without Prowlarr.
3. Then build the Arcadarr side of **D** behind `/api/v1/indexer`, shaped
   like Radarr's v3 indexer API so the Prowlarr pull request stays a near
   copy.
4. Open the Prowlarr pull request once Arcadarr is public.
5. Only if the pull request stalls, consider **B** as a stopgap: it reuses
   the same router under a second path. Document clearly that Prowlarr will
   show Arcadarr as "Radarr".

## Open questions

1. Is per-indexer control worth the work, given that the aggregate search
   already reaches every indexer?
2. Should we ask Prowlarr upstream for an app type (option D)?
3. Is the Radarr stopgap (B) acceptable at all, given how confusing it looks
   in Prowlarr?
