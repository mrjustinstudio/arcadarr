# Moving over from ES-DE, LaunchBox or RomM

Games > Import > **Move from another app** brings what you built up in another
app into Arcadarr: your games, their files, favourites, collections and play
counts. Only admins can use it.

Nothing is moved, renamed or deleted, and nothing is saved until you click
**Confirm**. Confirm makes a database backup first. Running it again is safe:
what's already there is left alone, and play counts take the higher number
rather than adding up.

## Steps

1. Open Games > Import and find **Move from another app**.
2. Pick the app you're coming from.
3. Give Arcadarr its files (see below), and your ROM folder as Arcadarr sees
   it. Leave the ROM folder empty to use the main library folder.
4. Click **Read and preview**. Arcadarr reads and matches, and shows what
   will happen to each game:
   - **Already there**: the file is already in Arcadarr.
   - **Matched**: the same game was found (by checksum, or by system and name).
   - **Choose one**: more than one game has that name. Pick one, add it as a
     new game, or skip it.
   - **Will be added**: a new game.
   - **System not known**: Arcadarr doesn't have that system, so it's listed
     as not brought.
5. Tick **Monitor what's added** if Arcadarr should search for games added
   without a file. It's off unless you tick it.
6. If the app kept play counts, pick the RetroCouch player they go to.
7. Click **Confirm**. When it's done, save the list of what didn't come
   across (CSV) if you want it.

A file is only recorded when Arcadarr can see it and it's inside one of your
library folders. Everything else is in the "didn't come across" list.

## What each app gives

| | ES-DE | LaunchBox | RomM |
|---|---|---|---|
| How | A zip of its folder, or the folder | A zip of its Data folder, or the folder | Its address and a client token |
| Games and files | gamelist.xml | Platforms/*.xml | its ROM list |
| Favourites | yes | yes | its Favourites collection |
| Collections | custom collections | playlists | collections |
| Play counts | count and last played | count, time played and last played | last played only |
| Listed, not brought | rating, hidden, kid game, completed, broken, sort name, other emulator | star rating, notes, completed, hidden, broken, status | rating, hidden, difficulty, completion, status, backlog, now playing |

Ratings aren't brought: Arcadarr has nowhere for your own ratings. They're in
the "didn't come across" list with their values.

### Paths

- **ES-DE**: paths like `./Game.sfc` are read against your ROM folder and the
  system's folder. `%ROMPATH%` is your ROM folder.
- **LaunchBox**: paths like `Games\NES\Game.nes` are read against LaunchBox's
  folder. If you upload a zip, give LaunchBox's folder as Arcadarr sees it.
- **Full paths** (`D:\ROMs\…` or `/home/you/ROMs/…`): give your ROM folder as
  the other app saw it, and Arcadarr swaps it for your ROM folder.
- **RomM**: give RomM's library folder as Arcadarr sees it.

### RomM's token

In RomM, make a client token (your profile > Client tokens) with read access
to ROMs, platforms and collections. Arcadarr uses it for this one read only.
It's never saved, written to the log or shown, and it's taken out of any
error message.

## Safety

- An uploaded zip can be up to 2 GB. Only the files the importer reads come
  out (no pictures or videos), up to 2 GB unpacked and 50,000 files. A path
  that climbs out of the folder, an absolute path or a link is refused.
- XML files with a DOCTYPE or entities are refused.
- The uploaded copy is deleted when the read is done, on Cancel, and at the
  next start if Arcadarr stopped in the middle.
- One move runs at a time.

## Leaving Arcadarr

The same panel has **JSON** and **CSV** links that save your games, files,
collections and play counts. The CSV starts with `platform, name, mark,
region, igdb_id`, the columns The Vault reads.
