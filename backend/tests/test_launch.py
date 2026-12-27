"""Launch-command resolution + GET /api/editions/{id}/launch-command."""

from __future__ import annotations


# ---------- service ----------


def test_render_template_substitutes_known_tokens():
    from arcadarr.services.launch import render_template

    out = render_template("retroarch -L cores/mesen.so {file}", {"file": "/lib/Mario.nes"})
    assert out == "retroarch -L cores/mesen.so /lib/Mario.nes"


def test_render_template_leaves_unknown_tokens_literal():
    from arcadarr.services.launch import render_template

    out = render_template("emu {file} {bogus}", {"file": "/x"})
    # Missing tokens stay verbatim so operators can spot them.
    assert out == "emu /x {bogus}"


def test_render_template_handles_empty_template():
    from arcadarr.services.launch import render_template

    assert render_template("", {"file": "/x"}) == ""


def test_context_for_pulls_expected_fields(session, sample_game):
    from pathlib import Path

    from arcadarr.models import Edition, Platform, VerificationStatus
    from arcadarr.services.launch import context_for

    e = Edition(
        game_id=sample_game.id,
        file_path="/library/snes/Chrono Trigger.sfc",
        file_size=1, region="USA",
        verification_status=VerificationStatus.UNVERIFIED, quality_score=10,
    )
    session.add(e); session.commit()

    p = session.get(Platform, sample_game.platform_id)
    ctx = context_for(e, sample_game, p)
    assert ctx["file"] == "/library/snes/Chrono Trigger.sfc"
    assert ctx["filename"] == "Chrono Trigger.sfc"
    assert ctx["file_dir"] == "/library/snes"
    assert ctx["title"] == sample_game.title
    assert ctx["platform_slug"] == "snes"
    # Quoted variant is shell-safe.
    assert "Chrono Trigger.sfc" in ctx["file_quoted"]


# ---------- endpoint ----------


def test_launch_command_404_when_edition_missing(client):
    r = client.get("/api/editions/99999/launch-command")
    assert r.status_code == 404


def test_launch_command_400_when_platform_unconfigured(client, session, sample_game):
    from arcadarr.models import Edition, VerificationStatus

    e = Edition(
        game_id=sample_game.id, file_path="/lib/x.sfc", file_size=1,
        region="USA", verification_status=VerificationStatus.UNVERIFIED,
        quality_score=10,
    )
    session.add(e); session.commit()

    r = client.get(f"/api/editions/{e.id}/launch-command")
    assert r.status_code == 400
    assert "No launch command" in r.json()["detail"]


def test_launch_command_renders_template(client, session, sample_game):
    from arcadarr.models import Edition, Platform, VerificationStatus
    from sqlalchemy import select

    e = Edition(
        game_id=sample_game.id,
        file_path="/library/snes/Chrono Trigger.sfc",
        file_size=1, region="USA",
        verification_status=VerificationStatus.UNVERIFIED, quality_score=10,
    )
    session.add(e); session.commit()

    p = session.scalar(select(Platform).where(Platform.slug == "snes"))
    p.launch_command = "retroarch -L cores/snes9x.so {file_quoted}"
    session.commit()

    r = client.get(f"/api/editions/{e.id}/launch-command")
    assert r.status_code == 200
    body = r.json()
    assert body["template"] == "retroarch -L cores/snes9x.so {file_quoted}"
    assert "retroarch" in body["command"]
    assert "Chrono Trigger.sfc" in body["command"]
    # Tokens dict is exposed for the UI's "what's available" hint.
    assert body["tokens"]["title"] == sample_game.title


def test_platform_patch_can_set_and_clear_launch_command(client):
    # Initially unset.
    res = client.get("/api/platforms/snes").json()
    assert res.get("launch_command") in (None, "")

    # Set.
    res = client.patch(
        "/api/platforms/snes",
        json={"launch_command": "retroarch -L snes9x.so {file}"},
    ).json()
    assert res["launch_command"] == "retroarch -L snes9x.so {file}"

    # Clear via empty string sentinel.
    res = client.patch("/api/platforms/snes", json={"launch_command": ""}).json()
    assert res["launch_command"] == ""

    # Omitting the key leaves the previous value alone.
    client.patch("/api/platforms/snes", json={"launch_command": "x {file}"})
    res = client.patch("/api/platforms/snes", json={"short_name": "S"}).json()
    assert res["launch_command"] == "x {file}"
