# RetroCouch API

RetroCouch is the Apple TV player. It lists the library's games, downloads
one ROM at a time to play on the box, and keeps each player's saves on the
Arcadarr server. It plays NES, SNES, Mega Drive / Genesis, Master System,
Game Gear, Game Boy, Game Boy Color, Game Boy Advance, PC Engine /
TurboGrafx-16 and Atari 2600 (`COUCH_SYSTEMS` in
`backend/arcadarr/api/couch.py`; adding a system is one entry there plus a
core in the TV app).

## Authentication

Every endpoint under `/api/couch` needs a key or a signed-in session,
**even when sign-in is turned off** for the rest of Arcadarr, except the two
linking calls (`/link/start` and `/link/poll`) a TV makes before it has a
key. Send the key as `X-Api-Key: <key>` on every request, image requests
included (`?api_key=` works too). Missing or wrong key: `401`.

Keys that work:

- **A linked TV's key** (preferred): the TV gets it by linking with a code
  (below). It works on `/api/couch/*` only, never on the rest of Arcadarr,
  and not on the couch admin calls (approving codes, the TV list, the web
  page's profile tools). Unlinking the TV on the RetroCouch page stops it at
  once.
- **A named key** from Settings > Security, or the main API key (the old way;
  still works).

## Finding the server

`GET /api/system/health` needs no key and answers, among other things:

```json
{"status": "ok", "app": "arcadarr", "couch": true, "server_name": "Arcadarr", "instance": "3f9c2a7d01b84e65", "version": "0.0.1", "database": "ok", ...}
```

A TV scanning the network looks for `"app": "arcadarr"` with `"couch": true`
and shows `server_name` (set on the RetroCouch page; `Arcadarr` until then).
`instance` is a random value made each time the server starts: two addresses
that answer with the same one are the same server (a NAS on two networks), so
list it once. It changes on a restart and says nothing else about the server.
Port 6502 by default.

## Linking a TV with a code

| Method | Path | Body | Answer |
|---|---|---|---|
| POST | `/link/start` | `{device_name, platform}` | `200 {link_id, code, poll_secret, expires_in, interval, link_path}` |
| POST | `/link/poll` | `{link_id, poll_secret}` | `202 {"status": "pending"}`, `200 {"status": "approved", api_key, device_id, server_name}`, or `410 {"status": "expired" or "denied"}` |

1. The TV calls `start` with its name (1-60 characters) and `"platform":
   "tvos"` (lower-case letters, digits, `-`, `_`, up to 16; default `tvos`).
2. It shows `code` (`"ABC-DEF"`: six characters from
   `ABCDEFGHJKMNPQRSTUVWXYZ23456789`, so no 0/O or 1/I/L) and a QR code for
   `<server>` + `link_path` (`/couch/link?code=ABC-DEF`). The code lasts
   `expires_in` seconds (600).
3. Someone signed in to Arcadarr opens that page (or the RetroCouch page)
   and presses **Link this TV**, or **Deny**.
4. The TV polls every `interval` seconds (3). After the approval, the next
   poll answers `200` with the TV's own `api_key`. That happens **once**:
   any later poll of the same link gets `410 {"status": "expired"}`. Keep
   the key in the Keychain.
5. `410 {"status": "denied"}`: refused on the web page (or unlinked before
   the TV picked its key up). `410 {"status": "expired"}`: the code ran out;
   call `start` again for a new one. After an approval the TV has at least
   two minutes to pick its key up, even if the code was about to run out.

- The server keeps only SHA-256 hashes of `poll_secret` and of the key.
- Unknown `link_id` or wrong `poll_secret`: `404`.
- Limits (`429` with `Retry-After`): 10 `start`s an hour per address; 50
  codes waiting at once in all; polling one link more than once a second;
  20 bad polls (unknown link or wrong secret) per address in 10 minutes.
  These come on top of the server's general limit of about 60 requests a
  minute per address.

### For the web page (admin)

These need what Arcadarr's other admin pages need: with sign-in on, a
signed-in session or a named API key (never a TV's key); with sign-in off,
nothing, as with Settings > Security.

| Method | Path | Body | Answer |
|---|---|---|---|
| GET | `/link/pending` | | `[{code, device_name, platform, created_at, expires_at, expires_in, client_ip}]`, newest first |
| POST | `/link/approve` | `{code, device_name?}` | `{ok, device}`; `404` unknown or expired code |
| POST | `/link/deny` | `{code}` | `{ok}`; `404` unknown or expired code |
| GET | `/devices` | | `[device]` |
| PATCH | `/devices/{id}` | `{name}` | device |
| DELETE | `/devices/{id}` | | `204`; its key stops working at once |
| GET | `/admin/settings` | | `{server_name}` |
| PUT | `/admin/settings` | `{server_name}` | `{server_name}` (1-60 characters) |
| GET | `/admin/profiles` | | `[profile]` with `save_count` |
| POST | `/admin/profiles` | as `POST /profiles` | profile |
| PATCH | `/admin/profiles/{id}` | as `PATCH /profiles/{id}` | profile (`"pin": null` clears the PIN) |
| DELETE | `/admin/profiles/{id}` | | `204`, saves and play history too |
| GET | `/admin/profiles/{id}/saves` | | `[save]` with `game_title` and `system`, newest first |
| GET | `/admin/profiles/{pid}/games/{gid}/saves/{kind}/{slot}/screenshot` | | `image/png` |
| DELETE | `/admin/profiles/{pid}/games/{gid}/saves/{kind}/{slot}` | | `204` |

- Codes are accepted with or without the dash, in any case.
- A device is `{id, name, platform, linked, created_at, last_seen_at,
  last_ip}`. `linked` is `false` between Approve and the TV's next poll.
  `last_seen_at` is updated at most once a minute.
- 10 wrong codes from one address in 10 minutes: `429` for a while.

## Conventions

- Times are UTC, ISO 8601 with a `Z` (`2026-12-13T18:04:05.123456Z`).
- Errors are JSON `{"detail": "..."}`.
- `ETag` values are quoted SHA-1 hex (`"3f78..."`), as HTTP requires. Strip
  the quotes to compare with a `sha1` field. `If-None-Match` gets a `304`.
- The server allows about 60 requests a minute per address. Cover images
  don't count.
- When the server runs under a URL base (e.g. `/arcadarr`, Settings >
  General), every path here is under it (`/arcadarr/api/couch/...`), and
  the `cover` and `screenshot` paths in responses already include it. Join
  them to the server's scheme and host, not to its base URL.

## Systems and games

| Method | Path | Answer |
|---|---|---|
| GET | `/systems` | `[{slug, name, short_name, game_count}]`: supported systems with at least one playable game |
| GET | `/systems/{slug}/games?q=&page=1&size=100` | `{items: [{id, title, year, cover, size}], total}` |
| GET | `/systems/{slug}/top` | `{items: [...]}`: the hand-picked top 10 the library has, in list order |
| GET | `/games/{id}` | `{id, title, year, system, description, developer, publisher, genres, players, cover, file: {name, size, sha1}}` |
| GET | `/games/{id}/rom` | the ROM's bytes |
| GET | `/games/{id}/cover` | the box art (image), `404` if none |

- Slugs, in list order: `nes`, `snes`, `md`, `sms`, `gg`, `gb`, `gbc`,
  `gba`, `pcengine`, `a2600`.
- A game is listed when it has a file whose extension the system uses (the
  platform's ROM extensions: `.nes`/`.unf`, `.sfc`/`.smc`,
  `.md`/`.gen`/`.bin`, `.sms`, `.gg`, `.gb`, `.gbc`, `.gba`, `.pce`,
  `.a26`/`.bin`) or a `.zip` (`.7z` too when the server has `py7zr`). Sorted by title, ignoring case. `q` matches anywhere in the
  title. `size` is 1-500.
- `cover` is `/api/couch/games/{id}/cover` or `null`. `year` and `players`
  may be `null` (`players` is always `null` for now).
- `size` in the list is the ROM's size once the server has measured it
  (after a detail or download), until then the file's size on disk (for a
  zip, the zip's).
- `system` in the detail is the system slug.
- `/rom` sends `application/octet-stream` with `Content-Length`, `ETag` and
  `Content-Disposition` (the ROM's file name). For a zip, the first file
  inside with the system's extension is sent, not the zip. `file.size` and
  `file.sha1` in the detail always describe exactly these bytes.
- `/rom` and the detail answer `403` when the game's file lies outside the
  library folder, `404` when it's gone, `422` when an archive holds no ROM
  for the system or can't be read.

## Profiles

| Method | Path | Body | Answer |
|---|---|---|---|
| GET | `/profiles` | | `[profile]`, oldest first |
| POST | `/profiles` | `{name, color, avatar?, pin?}` | `201` profile; `409` name taken |
| PATCH | `/profiles/{id}` | any of `{name, color, avatar, pin}` | profile; `"pin": null` removes the PIN |
| DELETE | `/profiles/{id}` | | `204`; its saves (files too) and play history go with it |
| POST | `/profiles/{id}/unlock` | `{pin}` | `200 {"ok": true}` or `403`; always `200` for a profile without a PIN |

A profile is `{id, name, color, avatar, has_pin, created_at}`. Names are
unique ignoring case (1-64 characters). `color` is `#rgb` or `#rrggbb`
(stored lower case). `avatar` is a short string (up to 64), may be empty.
The PIN is stored as a PBKDF2 hash and never returned. The PIN is a lock in
the TV app; the server doesn't ask for it on other calls.

## Saves

`kind` is `sram` (slot always `0`) or `state` (slots `0`-`3`, and `99` for
the auto save). Anything else: `422`.

| Method | Path | Answer |
|---|---|---|
| GET | `/profiles/{pid}/games/{gid}/saves` | `[save]` |
| PUT | `/profiles/{pid}/games/{gid}/saves/{kind}/{slot}` | raw body, at most 16 MB; answers the save |
| GET | `/profiles/{pid}/games/{gid}/saves/{kind}/{slot}` | the bytes, with `ETag` |
| GET | `.../saves/{kind}/{slot}/screenshot` | `image/png`, `404` if none |
| PUT | `.../saves/{kind}/{slot}/screenshot` | raw PNG body, at most 512 KB; answers the save |
| DELETE | `.../saves/{kind}/{slot}` | `204` |

- A save is `{profile_id, game_id, kind, slot, size, sha1, updated_at,
  has_screenshot, screenshot}` (`screenshot` is the picture's path or `null`).
- `PUT` may carry the picture in an `X-Screenshot` header: base64 of a PNG,
  at most 512 KB once decoded. Reverse proxies often refuse headers bigger
  than 8 KB, so the TV app should send the picture with the separate
  `PUT .../screenshot` right after the save instead.
- A `PUT` without `X-Screenshot` removes the slot's old picture.
- Too big: `413`. Empty body: `400`. Not a PNG: `400`. Unknown profile or
  game: `404`.
- Files are written to a temporary file and renamed into place, under
  `<data dir>/couch/saves/<profile id>/<game id>/<kind>-<slot>.bin` (and
  `.png`).

## Recently played

| Method | Path | Body | Answer |
|---|---|---|---|
| POST | `/profiles/{pid}/played` | `{game_id, seconds}` | `{profile_id, game_id, last_played_at, play_count, seconds_played}` |
| GET | `/profiles/{pid}/recent?limit=10` (add `system=nes` for one system) | | `{items, total}`, newest first |

`played` adds one to the play count and `seconds` (0 to 7 days) to the time
played. `recent` items have the game list's shape plus `last_played_at`,
`play_count` and `seconds_played`; `limit` is 1-100. Games no longer
playable are left out.

## Two-player lobbies

Two Apple TVs play one game together, in the same house (LAN) or in two
places (WAN): lightweight lockstep netplay, relayed through Arcadarr. Both
TVs run the same core and ROM; Arcadarr only passes messages between them
and never runs a game. Lobbies live in Arcadarr's memory (a restart forgets
them).

Each TV talks to the server address it was linked with: on the LAN
`http://<nas>:6502`, over the internet Arcadarr's HTTPS address behind the
reverse proxy (which must pass WebSocket upgrades through). The socket
address follows it: `http` becomes `ws`, `https` becomes `wss`.

| Method | Path | Body | Answer |
|---|---|---|---|
| GET | `/lobbies` | | lobbies waiting for a player 2, oldest first |
| POST | `/lobbies` | `{game_id, profile_id}` | `201 {lobby_id, role: "p1", seat_token, lobby}` |
| GET | `/lobbies/{id}` | | the lobby |
| POST | `/lobbies/{id}/join` | `{profile_id}` | `200 {lobby_id, role: "p2", seat_token, lobby}` |
| POST | `/lobbies/{id}/leave` | `{seat_token}` | `204` |

A lobby:

```json
{
  "id": "xRJ67bvq",
  "status": "waiting",
  "game": {"id": 12, "title": "Contra", "system": "nes", "system_name": "NES",
           "cover": "/api/couch/games/12/cover",
           "file": {"name": "Contra (USA).nes", "size": 131088, "sha1": "..."}},
  "host": {"profile_id": 1, "name": "Alex", "color": "#3366ff", "avatar": ""},
  "guest": null,
  "created_at": "2026-12-13T23:00:00.000000Z"
}
```

- **Create** (the host picks a game): makes player 1. `404` for a game that
  isn't playable on RetroCouch or an unknown profile; `429` when 50 lobbies
  are open.
- **List** shows `status: "waiting"` lobbies only. Show title, system,
  cover and host name.
- **Join** makes player 2 and turns the lobby `"full"`. `409` if someone
  already joined, `404` if it's gone.
- `seat_token` is handed out once, by create or join. It's the TV's seat:
  the WebSocket and `leave` need it. Keep it in memory only and never show
  or log it.
- `game.file.sha1` is the SHA-1 of what `/games/{id}/rom` sends. Player 2
  downloads the ROM (or uses its cached copy) and checks the SHA-1 before
  connecting, so both TVs run the very same file.
- **Leave** with the seat token: either player leaving closes the lobby, and
  the other TV is told on its socket. Leaving a lobby that's already gone is
  `204` too; a token from another lobby is `403`.

A lobby closes, and both sockets get `lobby_closed`, when:

- either player leaves (`leave`, or its socket drops);
- the host hasn't opened its socket within 60 seconds of creating it;
- nothing was relayed for 10 minutes (a host waiting 10 minutes with nobody
  joining counts).

## Netplay protocol

### Connecting

1. Open a WebSocket to `ws://<server>/api/couch/lobbies/{id}/ws`. Put the
   key in the `X-Api-Key` header (`URLSessionWebSocketTask` made from a
   `URLRequest` sends headers). **Never put the key or seat token in the
   URL**: the server log records WebSocket URLs.
2. Within 10 seconds send the first message, as text:
   `{"type": "hello", "seat_token": "...", "api_key": "..."}`. `api_key` is
   only needed when the header couldn't be set.
3. The server answers:
   `{"type": "welcome", "role": "p1" or "p2", "lobby": {...}, "peer_connected": bool, "limits": {"max_binary": 65792, "max_text": 8192}}`.
4. As soon as both players are connected, **both** get
   `{"type": "peer_joined", "role": "<the other's role>", "player": {profile_id, name, color, avatar}}`
   (the host when player 2 arrives, player 2 right after its welcome). Don't
   send game messages before `peer_joined`: anything sent while the other
   seat is empty is dropped.

The host opens its socket right after creating the lobby and waits there
("Waiting for player 2..."). Player 2 opens its socket right after joining.

### What the server does with messages

Every message, binary or text, is handed to the other player unchanged,
in order (one TCP connection each way), with these exceptions:

- Text must be a JSON object with a string `type`, else the sender gets
  `{"type": "error", "code": "bad_message", ...}` and it's dropped.
- `{"type": "ping", "t": <anything>}` is answered with
  `{"type": "pong", "t": <the same>}` by the server (round-trip time to
  Arcadarr), not relayed.
- Types the server uses itself (`welcome`, `peer_joined`, `peer_left`,
  `lobby_closed`, `pong`, `error`, `hello`) can't be sent:
  `{"type": "error", "code": "reserved"}`.
- Size: binary up to 65,792 bytes, text up to 8,192 bytes. Bigger closes the
  socket with 4413.
- Rate, per socket: about 300 messages a second (600 burst) and 4 MB a
  second (8 MB burst). Over that closes the socket with 4429. Normal play is
  60 to 120 messages a second.

Server events:

| Message | When |
|---|---|
| `{"type": "peer_left", "role": "p1" or "p2", "reason": "left" / "disconnected" / ...}` | the other player went; `lobby_closed` follows |
| `{"type": "lobby_closed", "reason": "host_left" / "guest_left" / "expired" / "host_never_connected"}` | the lobby is gone; the server closes the socket (1000) right after |

Close codes: 1000 normal, 4400 first message wasn't a valid `hello`, 4401
bad or missing key, 4404 no such lobby or the seat token isn't for it,
4408 no `hello` within 10 seconds, 4409 that seat already has a socket,
4413 message too big, 4429 too many messages. The server sends
`{"type": "error", "code": <close code>, "message": "..."}` before closing
when it can.

### Binary messages (TV to TV)

All numbers are big-endian (network order).

| Type byte | Name | Layout | Size |
|---|---|---|---|
| `0x01` | INPUT | `type u8, frame u32, mask u16` | 7 bytes |
| `0x02` | CHECKSUM | `type u8, frame u32, crc32 u32` | 9 bytes |
| `0x10` | STATE_CHUNK | `type u8, transfer_id u16, index u16, count u16, payload` | 7 + up to 65,536 bytes |

- **INPUT** `mask` is the sender's pad: bit *n* is libretro's
  `RETRO_DEVICE_ID_JOYPAD_*` id *n* (B=0, Y=1, SELECT=2, START=3, UP=4,
  DOWN=5, LEFT=6, RIGHT=7, A=8, X=9, L=10, R=11, L2=12, R2=13, L3=14,
  R3=15). `frame` is the frame it applies to (see Lockstep).
- **CHECKSUM** `crc32` (IEEE, as zlib's) of the core's `retro_serialize`
  output taken **before** running `frame`.
- **STATE_CHUNK** carries a savestate split into `count` pieces of 65,536
  bytes (the last one shorter), `index` 0 to `count - 1`, in order. States
  run about 100-400 KB, so 2-7 chunks. `transfer_id` matches the
  `state_begin` text message.

### Text messages (TV to TV)

| Message | Sent by | Meaning |
|---|---|---|
| `{"type": "ready"}` | p2 | ROM downloaded, SHA-1 checked, core loaded; send me the state |
| `{"type": "peer_ping", "seq": n}` | either | round-trip probe through Arcadarr (not the server's own `ping`) |
| `{"type": "peer_pong", "seq": n}` | either | answer to `peer_ping`, sent at once with the same `seq` |
| `{"type": "state_begin", "transfer_id": n, "frame": F, "size": bytes, "chunks": k, "crc32": c}` | p1 | a savestate for frame `F` follows in `k` STATE_CHUNKs |
| `{"type": "state_ok", "transfer_id": n}` | p2 | loaded it (size and CRC-32 matched) |
| `{"type": "state_bad", "transfer_id": n}` | p2 | size or CRC-32 didn't match, or the core refused it; p1 sends it again |
| `{"type": "start", "frame": F, "delay": D}` | p1 | both start emulating at frame `F` with input delay `D` |
| `{"type": "resync", "frame": F}` | p2 | checksums differed at `F`; please send your state |
| `{"type": "pause", "frame": F}` / `{"type": "resume", "frame": F}` | either | stop before running `F` (menu open) / carry on from `F` |
| `{"type": "quit"}` | either | leaving on purpose; then call `leave` and close |

Other `type`s are relayed too, so new messages can be added later without a
server change; ignore types you don't know.

### Session start

1. p1: creates the lobby, opens its socket, loads the core and ROM, waits.
2. p2: joins, downloads the ROM (check `game.file.sha1`), loads the core,
   opens its socket, sends `ready` after `peer_joined`.
3. Both measure the round trip: 10 `peer_ping`s one at a time (the next
   when the `peer_pong` arrives, or after 1 second without one), at most 3
   seconds in all. Both show it on the waiting screen: Great (median under
   40 ms), OK (under 100 ms), Laggy.
4. p1 picks the input delay from its median round trip:
   `D = clamp(ceil((median / 2 + 8 ms) / 16.7 ms) + 1, 2, 8)` frames (8 if
   no pong came back). In the house that is 2-3; over the internet 3-8.
5. p1: `retro_serialize` at frame 0 (right after loading, before running
   any frame), sends `state_begin` then the chunks. Chunks are the same over
   `wss`.
6. p2: puts the chunks together, checks `size` and `crc32`,
   `retro_unserialize`, sends `state_ok` (or `state_bad`).
7. p1, on `state_ok`: sends `start {"frame": 0, "delay": D}` and starts.
   p2 starts when `start` arrives and uses that `D`.

### Lockstep

- Frame numbers count from the `start` frame. Each TV keeps an input table
  per player per frame.
- Before running frame `f`, a TV reads its own pad and sends INPUT for
  frame `f + D` (D = `delay` from `start`, 2 frames = about 33 ms). Frames `F` to
  `F + D - 1` after `start` use mask 0 for both players.
- A TV runs frame `f` only when it has **both** masks for `f`: p1's mask on
  libretro port 0, p2's on port 1, on both TVs. Without the other's mask it
  waits (still sending nothing new: its own INPUT for `f + D` already went
  out). After about
  250 ms of waiting show "Waiting for player 2..." (or player 1) over the
  game, and keep the audio quiet.
- Keep inputs (both players') from the last checksum onward; older ones
  can go.

### Checksums and resync

- Every 60 frames (`f % 60 == 0`, not the start frame), each TV sends
  CHECKSUM for `f` before running `f`, and compares with the other's when
  it arrives.
- On a mismatch p2 sends `resync {"frame": f}`. p1, on `resync` (or its own
  mismatch), picks the next frame `R` it is about to run, stops before it,
  serializes, and sends `state_begin {"frame": R, ...}` plus the chunks.
- p2, on `state_begin`, stops (it can't be more than `D` frames past `R`),
  loads the state, rewinds its frame counter to `R`, and sends `state_ok`.
  Both keep the input tables from `R` on: those inputs were already sent
  and are still right, so nothing is lost. p1 resumes on `state_ok`, p2
  right after loading.
- If a core's savestate isn't deterministic (checksums always differ),
  checksum the core's system RAM (`retro_get_memory_data(RETRO_MEMORY_SYSTEM_RAM)`)
  instead. Use the same choice on both TVs.

### Pause, quit, disconnect

- Pause: the TV opening its menu sends `pause {"frame": F}` with the next
  frame it would run, and stops. The other stops before `F` too and shows
  "Player 1 paused". `resume {"frame": F}` carries on.
- Quit: send `quit`, call `leave`, close the socket.
- `peer_left` or `lobby_closed` (or the socket dropping): stop the game and
  say "Player 2 left" (or "Lost the connection to Arcadarr"). There's no
  reconnecting to a closed lobby; start a new one.
- No word from the other TV for 10 seconds while playing (and it hasn't
  paused) or while getting in step: stop with a clear message, as above.
- Keepalive: send a WebSocket ping every 20 seconds, so a reverse proxy
  doesn't drop a quiet connection (a host waiting, a pause menu). Uvicorn
  answers them; they don't count as lobby activity.
- Saves: netplay sessions don't write SRAM or auto-states to the server for
  player 2. Player 1 may keep its usual saves.

### Later: rollback

Lockstep with a measured delay is the lightweight version: over a slow
internet line every press waits `D` frames. Rollback netcode (run with a
guess of the other player's pad, then rewind and replay when the real one
arrives) would hide that delay. It needs fast save/load states on every
frame and more logic on the TV; the relay and this protocol wouldn't change
much (INPUT messages stay as they are).
