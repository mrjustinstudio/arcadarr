// Mock data — used by pages while real APIs are not yet wired.

export const MOCK_GAMES = [
  { id: 1, title: 'Super Mario 64',         platform: 'N64',    year: 1996, region: 'USA',    monitored: true,  verification: 'verified_nointro', publisher: 'Nintendo' },
  { id: 2, title: 'The Legend of Zelda: OoT', platform: 'N64',  year: 1998, region: 'USA',    monitored: true,  verification: 'verified_nointro', publisher: 'Nintendo' },
  { id: 3, title: 'Chrono Trigger',         platform: 'SNES',   year: 1995, region: 'USA',    monitored: true,  verification: 'verified_nointro', publisher: 'Square' },
  { id: 4, title: 'Final Fantasy VII',      platform: 'PS1',    year: 1997, region: 'USA',    monitored: true,  verification: 'verified_redump',  publisher: 'Square' },
  { id: 5, title: 'Metroid Prime',          platform: 'GC',     year: 2002, region: 'USA',    monitored: false, verification: 'unverified',       publisher: 'Nintendo' },
  { id: 6, title: 'Castlevania: SotN',      platform: 'PS1',    year: 1997, region: 'USA',    monitored: true,  verification: 'verified_redump',  publisher: 'Konami' },
  { id: 7, title: 'Super Metroid',          platform: 'SNES',   year: 1994, region: 'USA',    monitored: true,  verification: 'verified_nointro', publisher: 'Nintendo' },
  { id: 8, title: 'EarthBound',             platform: 'SNES',   year: 1995, region: 'USA',    monitored: true,  verification: 'verified_nointro', publisher: 'Nintendo' },
  { id: 9, title: 'Adventure',              platform: '2600',   year: 1980, region: 'USA',    monitored: true,  verification: 'verified_nointro', publisher: 'Atari' },
  { id: 10,title: 'Sonic the Hedgehog',     platform: 'Genesis',year: 1991, region: 'USA',    monitored: true,  verification: 'verified_nointro', publisher: 'Sega' },
  { id: 11,title: 'Pokémon Crystal',        platform: 'GBC',    year: 2000, region: 'USA',    monitored: true,  verification: 'verified_nointro', publisher: 'Nintendo' },
  { id: 12,title: 'Metal Slug 3',           platform: 'Arcade', year: 2000, region: 'World',  monitored: true,  verification: 'unverified',       publisher: 'SNK' },
];

export const MOCK_PLATFORMS = [
  { slug: 'nes',     name: 'Nintendo Entertainment System', short: 'NES',     count: 24, manufacturer: 'Nintendo' },
  { slug: 'snes',    name: 'Super Nintendo',                short: 'SNES',    count: 31, manufacturer: 'Nintendo' },
  { slug: 'n64',     name: 'Nintendo 64',                   short: 'N64',     count: 18, manufacturer: 'Nintendo' },
  { slug: 'gb',      name: 'Game Boy',                      short: 'GB',      count: 14, manufacturer: 'Nintendo' },
  { slug: 'gba',     name: 'Game Boy Advance',              short: 'GBA',     count: 22, manufacturer: 'Nintendo' },
  { slug: 'ps1',     name: 'PlayStation',                   short: 'PS1',     count: 27, manufacturer: 'Sony' },
  { slug: 'genesis', name: 'Mega Drive / Genesis',          short: 'MD',      count: 19, manufacturer: 'Sega' },
  { slug: '2600',    name: 'Atari 2600',                    short: '2600',    count: 11, manufacturer: 'Atari' },
  { slug: 'arcade',  name: 'Arcade (MAME)',                 short: 'MAME',    count: 38, manufacturer: 'Various' },
];

export const MOCK_HISTORY = [
  { id: 1, ts: '2026-05-07 10:14', game: 'Super Mario 64',  event: 'imported', detail: 'Verified No-Intro · USA' },
  { id: 2, ts: '2026-05-07 10:08', game: 'Super Mario 64',  event: 'grabbed',  detail: 'Prowlarr/RetroSeed · 8.2 MB' },
  { id: 3, ts: '2026-05-06 22:31', game: 'Chrono Trigger',  event: 'imported', detail: 'Verified No-Intro · USA' },
  { id: 4, ts: '2026-05-06 22:22', game: 'Chrono Trigger',  event: 'grabbed',  detail: 'Prowlarr/Romulus · 4.0 MB' },
  { id: 5, ts: '2026-05-05 18:02', game: 'Castlevania: SotN', event: 'imported', detail: 'Verified Redump · USA' },
];

export const MOCK_QUEUE = [
  { id: 1, game: 'Final Fantasy IX',     pct: 64, eta: '2m', client: 'qBittorrent', size: '410 MB' },
  { id: 2, game: 'Metal Gear Solid',     pct: 27, eta: '6m', client: 'qBittorrent', size: '380 MB' },
  { id: 3, game: 'Tony Hawk Pro Skater 2', pct: 8,  eta: '14m', client: 'qBittorrent', size: '290 MB' },
];

export const MOCK_CALENDAR = [
  { date: '2026-05-09', title: 'Eternights',                 platform: 'PC' },
  { date: '2026-05-15', title: 'Senua\'s Saga: Hellblade II',platform: 'XSX' },
  { date: '2026-05-23', title: 'Paper Mario: TYY remaster',  platform: 'Switch' },
];
