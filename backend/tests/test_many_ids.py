"""A whole big library at once. SQLite takes at most 32,766 values in one
query, and these used to put every id in one: selecting all and
monitoring, a collection of every game, Wanted > Cutoff Unmet and
searching every wanted game."""

from __future__ import annotations

from sqlalchemy import func, insert, select

from arcadarr.batches import chunks
from arcadarr.models import Collection, Edition, Game, collection_game

MANY = 40_000


def _games(session, platform, *, monitored=False, with_files=False) -> list[int]:
    session.execute(
        insert(Game),
        [
            {"title": f"Game {i}", "slug": f"game-{i}", "platform_id": platform.id, "monitored": monitored}
            for i in range(MANY)
        ],
    )
    ids = list(session.scalars(select(Game.id).order_by(Game.id)))
    if with_files:
        session.execute(
            insert(Edition),
            [{"game_id": gid, "file_path": f"/roms/{gid}.sfc", "quality_score": 1} for gid in ids],
        )
    session.commit()
    return ids


def test_chunks():
    assert list(chunks([1, 2, 2, 3, 4, 5], size=2)) == [[1, 2], [3, 4], [5]]
    assert list(chunks([])) == []


def test_monitor_a_whole_library(client, session, sample_platform):
    ids = _games(session, sample_platform)
    r = client.post("/api/games/bulk", json={"ids": ids, "action": "monitor"})
    assert r.status_code == 200, r.text
    assert r.json()["affected"] == MANY
    session.expire_all()
    assert session.scalar(select(func.count()).where(Game.monitored.is_(True))) == MANY


def test_a_collection_of_every_game(client, session, sample_platform):
    ids = _games(session, sample_platform)
    c = Collection(slug="everything", name="Everything")
    session.add(c)
    session.flush()
    session.execute(insert(collection_game), [{"collection_id": c.id, "game_id": gid} for gid in ids])
    session.commit()
    r = client.get(f"/api/collections/{c.id}/games")
    assert r.status_code == 200, r.text
    assert len(r.json()["games"]) == MANY
    r = client.post(f"/api/collections/{c.id}/monitor", json={"monitored": True})
    assert r.status_code == 200, r.text
    assert r.json()["affected"] == MANY


def test_cutoff_unmet_on_a_big_library(session, sample_platform):
    from arcadarr.api.wanted import cutoff_unmet

    _games(session, sample_platform, monitored=True, with_files=True)
    # No profile means no cutoff, so nothing is below it; the point is
    # that it answers at all.
    assert cutoff_unmet(session) == []


def test_searching_every_wanted_game(session, sample_platform):
    from arcadarr.services.grab_sweep import _eligible_games

    ids = _games(session, sample_platform, monitored=True)
    games = _eligible_games(session, cap=MANY, only=ids)
    assert [g.id for g in games][:3] == ids[:3]
