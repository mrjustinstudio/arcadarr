"""Platform definitions: folder name, ROM extensions, region defaults,
and category. Seed data loaded into the ``Platform`` table on first run.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class PlatformDef:
    slug: str
    name: str
    short_name: str
    manufacturer: str
    year_released: int | None
    rom_extensions: list[str]
    folder_name: str
    category: str  # "home_console" | "handheld" | "arcade" | "pc" | "computer" | "other"
    region_priority: list[str] = field(default_factory=lambda: ["USA", "Europe", "Japan", "World"])


PLATFORMS: list[PlatformDef] = [
    PlatformDef(
        "nes",
        "Nintendo Entertainment System",
        "NES",
        "Nintendo",
        1983,
        [".nes", ".unf"],
        "Nintendo - Nintendo Entertainment System",
        "home_console",
    ),
    PlatformDef(
        "snes",
        "Super Nintendo Entertainment System",
        "SNES",
        "Nintendo",
        1990,
        [".sfc", ".smc"],
        "Nintendo - Super Nintendo Entertainment System",
        "home_console",
    ),
    PlatformDef(
        "n64",
        "Nintendo 64",
        "N64",
        "Nintendo",
        1996,
        [".n64", ".v64", ".z64"],
        "Nintendo - Nintendo 64",
        "home_console",
    ),
    PlatformDef("gb", "Game Boy", "GB", "Nintendo", 1989, [".gb"], "Nintendo - Game Boy", "handheld"),
    PlatformDef(
        "gbc", "Game Boy Color", "GBC", "Nintendo", 1998, [".gbc"], "Nintendo - Game Boy Color", "handheld"
    ),
    PlatformDef(
        "gba",
        "Game Boy Advance",
        "GBA",
        "Nintendo",
        2001,
        [".gba"],
        "Nintendo - Game Boy Advance",
        "handheld",
    ),
    PlatformDef(
        "nds", "Nintendo DS", "NDS", "Nintendo", 2004, [".nds"], "Nintendo - Nintendo DS", "handheld"
    ),
    PlatformDef(
        "ps1",
        "PlayStation",
        "PS1",
        "Sony",
        1994,
        [".bin", ".cue", ".chd", ".pbp"],
        "Sony - PlayStation",
        "home_console",
    ),
    PlatformDef(
        "ps2", "PlayStation 2", "PS2", "Sony", 2000, [".iso", ".chd"], "Sony - PlayStation 2", "home_console"
    ),
    PlatformDef(
        "psp",
        "PlayStation Portable",
        "PSP",
        "Sony",
        2004,
        [".iso", ".cso"],
        "Sony - PlayStation Portable",
        "handheld",
    ),
    PlatformDef(
        "md",
        "Mega Drive / Genesis",
        "MD",
        "Sega",
        1988,
        [".md", ".gen", ".bin"],
        "Sega - Mega Drive - Genesis",
        "home_console",
    ),
    PlatformDef("saturn", "Saturn", "SAT", "Sega", 1994, [".chd", ".cue"], "Sega - Saturn", "home_console"),
    PlatformDef(
        "dreamcast",
        "Dreamcast",
        "DC",
        "Sega",
        1998,
        [".chd", ".gdi", ".cdi"],
        "Sega - Dreamcast",
        "home_console",
    ),
    PlatformDef(
        "a2600", "Atari 2600", "2600", "Atari", 1977, [".a26", ".bin"], "Atari - 2600", "home_console"
    ),
    PlatformDef("arcade", "Arcade (MAME)", "MAME", "Various", None, [".zip", ".chd"], "MAME", "arcade"),
    # ----- Atari (more) -----
    PlatformDef(
        "a5200", "Atari 5200", "5200", "Atari", 1982, [".a52", ".bin"], "Atari - 5200", "home_console"
    ),
    PlatformDef(
        "a7800", "Atari 7800", "7800", "Atari", 1986, [".a78", ".bin"], "Atari - 7800", "home_console"
    ),
    PlatformDef("lynx", "Atari Lynx", "Lynx", "Atari", 1989, [".lnx", ".lyx"], "Atari - Lynx", "handheld"),
    PlatformDef(
        "jaguar", "Atari Jaguar", "Jaguar", "Atari", 1993, [".j64", ".jag"], "Atari - Jaguar", "home_console"
    ),
    # ----- Sega (more) -----
    PlatformDef(
        "sms",
        "Master System",
        "SMS",
        "Sega",
        1985,
        [".sms"],
        "Sega - Master System - Mark III",
        "home_console",
    ),
    PlatformDef("gg", "Game Gear", "GG", "Sega", 1990, [".gg"], "Sega - Game Gear", "handheld"),
    PlatformDef(
        "megacd",
        "Mega-CD / Sega CD",
        "CD",
        "Sega",
        1991,
        [".chd", ".cue"],
        "Sega - Mega-CD - Sega CD",
        "home_console",
    ),
    PlatformDef("sg1000", "SG-1000", "SG", "Sega", 1983, [".sg"], "Sega - SG-1000", "home_console"),
    # ----- NEC -----
    PlatformDef(
        "pcengine",
        "TurboGrafx-16 / PC Engine",
        "TG16",
        "NEC",
        1987,
        [".pce"],
        "NEC - PC Engine - TurboGrafx 16",
        "home_console",
    ),
    PlatformDef(
        "pcecd",
        "PC Engine CD / TurboGrafx-CD",
        "TGCD",
        "NEC",
        1988,
        [".chd", ".cue"],
        "NEC - PC Engine CD - TurboGrafx-CD",
        "home_console",
    ),
    PlatformDef("pcfx", "PC-FX", "PCFX", "NEC", 1994, [".chd", ".cue"], "NEC - PC-FX", "home_console"),
    # ----- SNK -----
    PlatformDef("neogeo", "Neo Geo AES / MVS", "NEO", "SNK", 1990, [".zip"], "SNK - Neo Geo", "home_console"),
    PlatformDef(
        "neogeocd", "Neo Geo CD", "NGCD", "SNK", 1994, [".chd", ".cue"], "SNK - Neo Geo CD", "home_console"
    ),
    PlatformDef("ngp", "Neo Geo Pocket", "NGP", "SNK", 1998, [".ngp"], "SNK - Neo Geo Pocket", "handheld"),
    PlatformDef(
        "ngpc",
        "Neo Geo Pocket Color",
        "NGPC",
        "SNK",
        1999,
        [".ngc"],
        "SNK - Neo Geo Pocket Color",
        "handheld",
    ),
    # ----- Bandai / WonderSwan -----
    PlatformDef("ws", "WonderSwan", "WS", "Bandai", 1999, [".ws"], "Bandai - WonderSwan", "handheld"),
    PlatformDef(
        "wsc", "WonderSwan Color", "WSC", "Bandai", 2000, [".wsc"], "Bandai - WonderSwan Color", "handheld"
    ),
    # ----- Nintendo (more) -----
    PlatformDef("vboy", "Virtual Boy", "VB", "Nintendo", 1995, [".vb"], "Nintendo - Virtual Boy", "handheld"),
    PlatformDef(
        "gamecube",
        "GameCube",
        "GC",
        "Nintendo",
        2001,
        [".gcm", ".iso", ".rvz"],
        "Nintendo - GameCube",
        "home_console",
    ),
    PlatformDef(
        "wii", "Wii", "Wii", "Nintendo", 2006, [".iso", ".wbfs", ".rvz"], "Nintendo - Wii", "home_console"
    ),
    PlatformDef(
        "3ds",
        "Nintendo 3DS",
        "3DS",
        "Nintendo",
        2011,
        [".3ds", ".cia"],
        "Nintendo - Nintendo 3DS",
        "handheld",
    ),
    PlatformDef(
        "famicom_fds",
        "Famicom Disk System",
        "FDS",
        "Nintendo",
        1986,
        [".fds"],
        "Nintendo - Family Computer Disk System",
        "home_console",
    ),
    # ----- Coleco / Mattel / Magnavox -----
    PlatformDef(
        "coleco", "ColecoVision", "CV", "Coleco", 1982, [".col"], "Coleco - ColecoVision", "home_console"
    ),
    PlatformDef(
        "intellivision",
        "Intellivision",
        "INTV",
        "Mattel",
        1979,
        [".int"],
        "Mattel - Intellivision",
        "home_console",
    ),
    PlatformDef(
        "odyssey2",
        "Magnavox Odyssey 2",
        "O2",
        "Magnavox",
        1978,
        [".bin"],
        "Magnavox - Odyssey 2",
        "home_console",
    ),
    # ----- 8/16-bit micros -----
    PlatformDef(
        "c64",
        "Commodore 64",
        "C64",
        "Commodore",
        1982,
        [".d64", ".t64", ".prg"],
        "Commodore - 64",
        "computer",
    ),
    PlatformDef(
        "amiga", "Amiga", "AMIGA", "Commodore", 1985, [".adf", ".ipf"], "Commodore - Amiga", "computer"
    ),
    PlatformDef(
        "zx",
        "ZX Spectrum",
        "ZX",
        "Sinclair",
        1982,
        [".tap", ".tzx", ".sna"],
        "Sinclair - ZX Spectrum",
        "computer",
    ),
    PlatformDef("msx", "MSX", "MSX", "Microsoft / ASCII", 1983, [".rom", ".dsk"], "MSX - MSX", "computer"),
    PlatformDef("appleii", "Apple II", "A2", "Apple", 1977, [".dsk", ".woz"], "Apple - II", "computer"),
    # ----- DOS / 3DO -----
    PlatformDef("dos", "DOS", "DOS", "Various", 1981, [".zip", ".exe"], "DOS", "pc"),
    PlatformDef(
        "3do",
        "3DO",
        "3DO",
        "3DO",
        1993,
        [".iso", ".chd", ".cue"],
        "Panasonic - 3DO Interactive Multiplayer",
        "home_console",
    ),
    # ----- More systems EmulationStation libraries keep -----
    PlatformDef("32x", "Sega 32X", "32X", "Sega", 1994, [".32x"], "Sega - 32X", "home_console"),
    PlatformDef(
        "vectrex", "Vectrex", "VECTREX", "GCE", 1982, [".vec", ".gam"], "GCE - Vectrex", "home_console"
    ),
    PlatformDef(
        "gameandwatch",
        "Game & Watch",
        "G&W",
        "Nintendo",
        1980,
        [".mgw"],
        "Nintendo - Game & Watch",
        "handheld",
    ),
    PlatformDef(
        "atari800",
        "Atari 8-bit",
        "A800",
        "Atari",
        1979,
        [".atr", ".atx", ".xex", ".xfd", ".cas", ".car", ".bas"],
        "Atari - 8-bit Family",
        "computer",
    ),
    PlatformDef(
        "atarist", "Atari ST", "ST", "Atari", 1985, [".st", ".stx", ".msa", ".ipf"], "Atari - ST", "computer"
    ),
    PlatformDef(
        "switch",
        "Nintendo Switch",
        "SWITCH",
        "Nintendo",
        2017,
        [".nsp", ".xci", ".nsz", ".xcz"],
        "Nintendo - Nintendo Switch",
        "home_console",
    ),
    PlatformDef(
        "wiiu",
        "Wii U",
        "WIIU",
        "Nintendo",
        2012,
        [".wud", ".wux", ".wua"],
        "Nintendo - Wii U",
        "home_console",
    ),
    # ScummVM keeps one small .scummvm launcher file per game, named for the game.
    PlatformDef("scummvm", "ScummVM", "SCUMMVM", "ScummVM", None, [".scummvm"], "ScummVM", "pc"),
]

# Names No-Intro and Redump give these systems' dat files where they differ
# from our folder name. dat_catalog.dats_for() accepts any of them, alone or
# followed by " (" or " - " like the folder name ("Commodore - Commodore 64
# (Tapes)").
DAT_NAMES: dict[str, list[str]] = {
    "c64": ["Commodore - Commodore 64"],
    "msx": ["Microsoft - MSX"],
    "pcengine": ["NEC - PC Engine - TurboGrafx-16"],
    "pcecd": ["NEC - PC Engine CD & TurboGrafx CD"],
    "pcfx": ["NEC - PC-FX & PC-FXGA"],
    "ngp": ["SNK - NeoGeo Pocket"],
    "ngpc": ["SNK - NeoGeo Pocket Color"],
    "zx": ["Sinclair - ZX Spectrum +3"],
    "megacd": ["Sega - Mega CD & Sega CD"],
}
