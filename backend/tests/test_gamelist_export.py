"""GET /api/platforms/{slug}/gamelist.xml — ES-compatible gamelist."""

from __future__ import annotations


def test_gamelist_404_when_platform_unknown(client):
    assert client.get("/api/platforms/zxbogus/gamelist.xml").status_code == 404


def test_gamelist_empty_for_platform_with_no_games(client):
    res = client.get("/api/platforms/snes/gamelist.xml")
    assert res.status_code == 200
    body = res.text
    assert body.startswith('<?xml version="1.0" encoding="UTF-8"?>')
    assert "<gameList>" in body
    assert "</gameList>" in body
    assert "<game>" not in body  # no editions yet


def test_gamelist_includes_games_with_editions(client, session, sample_game):
    from arcadarr.models import Edition, VerificationStatus

    e = Edition(
        game_id=sample_game.id,
        file_path="/library/Nintendo - Super Nintendo Entertainment System/Chrono Trigger.sfc",
        file_size=4_194_304,
        region="USA",
        verification_status=VerificationStatus.UNVERIFIED,
        quality_score=50,
    )
    session.add(e)
    session.commit()

    res = client.get("/api/platforms/snes/gamelist.xml")
    assert res.status_code == 200
    body = res.text
    assert "<name>Chrono Trigger</name>" in body
    assert "<path>./Chrono Trigger.sfc</path>" in body


def test_gamelist_skips_games_without_editions(client, session, sample_platform):
    from arcadarr.models import Game

    g = Game(title="No File", slug="no-file", platform_id=sample_platform.id)
    session.add(g)
    session.commit()

    res = client.get("/api/platforms/snes/gamelist.xml")
    assert res.status_code == 200
    assert "No File" not in res.text


def test_gamelist_xml_safe_escapes_special_chars(client, session, sample_platform):
    from arcadarr.models import Edition, Game, VerificationStatus

    g = Game(
        title="A & B <Test> 'mark'",
        slug="ampersand-game",
        platform_id=sample_platform.id,
        description='Has "quotes" & ampersand & <html-ish>',
    )
    session.add(g)
    session.commit()
    session.add(Edition(
        game_id=g.id,
        file_path="/lib/Nintendo - Super Nintendo Entertainment System/A & B.sfc",
        file_size=1, region="USA",
        verification_status=VerificationStatus.UNVERIFIED, quality_score=10,
    ))
    session.commit()

    res = client.get("/api/platforms/snes/gamelist.xml")
    assert res.status_code == 200
    body = res.text
    # XML must not contain raw & or < within text — should be escaped.
    assert "A &amp; B &lt;Test&gt;" in body
    assert "&amp; ampersand &amp; &lt;html-ish&gt;" in body
    # Path is also escaped.
    assert "A &amp; B.sfc" in body


def test_gamelist_picks_highest_quality_edition_when_multiple(
    client, session, sample_game,
):
    from arcadarr.models import Edition, VerificationStatus

    session.add(Edition(
        game_id=sample_game.id,
        file_path="/lib/.../Chrono Trigger (USA).sfc",
        file_size=1, region="USA",
        verification_status=VerificationStatus.UNVERIFIED, quality_score=10,
    ))
    session.add(Edition(
        game_id=sample_game.id,
        file_path="/lib/.../Chrono Trigger (No-Intro).sfc",
        file_size=1, region="USA",
        verification_status=VerificationStatus.VERIFIED_NOINTRO, quality_score=99,
    ))
    session.commit()

    res = client.get("/api/platforms/snes/gamelist.xml")
    body = res.text
    # The (No-Intro) variant has higher quality_score; that one wins.
    assert "(No-Intro)" in body
    # The lower-scored one is not in the gamelist (one path per game).
    # Quick check: only one <game> entry.
    assert body.count("<game>") == 1
