"""Made-up games for the throwaway copy the quality checks start
(.github/workflows/quality.yml). Runs inside the image, beside the running
server: `docker exec arcadarr python /ci/ci_seed.py`.

The copy has no way out to the internet and nothing set up, so it never
reads a real game list. The built-in systems are already there (the server
adds them at start); this adds a few dozen invented games on two of them,
enough for the journeys, the page checks and the fuzzer to have something to
open. One title is HTML, to show pages print names as text.
"""

from __future__ import annotations

from arcadarr.db import SessionLocal
from arcadarr.models import Game, Platform
from arcadarr.services.game_status import recompute
from sqlalchemy import func, select

WORDS = (
    "Star Lancer",
    "Moss Knight",
    "Copper Comet",
    "Tidal Run",
    "Lantern Keep",
    "Sky Orchard",
    "Pebble Quest",
    "Iron Meadow",
    "Night Ferry",
    "Glass Harbor",
    "Ember Trail",
    "Frost Circuit",
    "Paper Rocket",
    "Velvet Maze",
    "Thunder Garden",
    "Quiet Planet",
    "Rust Racer",
    "Cloud Atlas Rally",
    "Hollow Peak",
    "Bright Burrow",
)
# Shown as text everywhere, never run: the journeys check no dialog opens.
ODD = '<img src=x onerror="alert(1)"> Script Kitty'


def main() -> None:
    with SessionLocal() as s:
        if s.scalar(select(func.count()).select_from(Game).where(Game.slug.like("ci-%"))):
            print("Made-up games are already there")
            return
        added = 0
        for slug, titles in (("nes", [*WORDS, ODD]), ("snes", list(WORDS[:10]))):
            platform = s.scalar(select(Platform).where(Platform.slug == slug))
            if platform is None:
                raise SystemExit(f"No {slug} system in the copy")
            for n, title in enumerate(titles):
                game = Game(
                    title=title,
                    slug=f"ci-{slug}-{n}",
                    platform_id=platform.id,
                    monitored=n % 2 == 0,
                    description=f"A made-up game for the quality checks ({n}).",
                )
                s.add(game)
                s.flush()
                recompute(game, session=s)
                added += 1
        s.commit()
    print(f"Added {added} made-up games")


if __name__ == "__main__":
    main()
