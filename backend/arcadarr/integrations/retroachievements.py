"""RetroAchievements.org integration.

RetroAchievements (RA) tracks user-earned achievements across thousands
of retro titles. This integration is *read-only* and gated on an
operator-supplied API key — Arcadarr never grabs ROMs from RA, never
posts to RA, and never reveals the key to the UI past the first few
characters.

API reference: https://api-docs.retroachievements.org/

Two surfaces:

- :func:`game_summary` — total achievements + the operator's earned
  count for a single RA game id.
- :func:`username_validate` — a cheap "does the API key + username
  combo work" probe used by the Settings → Integrations test button.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

import httpx

from .. import outside_json, runtime_config
from ..services import reach
from ..words import tr

API_KEY_KEY = "retroachievements.api_key"
USERNAME_KEY = "retroachievements.username"
ENABLED_KEY = "retroachievements.enabled"

BASE_URL = "https://retroachievements.org/API"


@dataclass
class RAGameSummary:
    game_id: int
    title: str | None
    total_achievements: int
    earned: int
    earned_hardcore: int
    points_total: int
    points_earned: int


@dataclass
class RAValidation:
    ok: bool
    detail: str
    username: str | None = None


def _client(timeout: float = 10.0) -> httpx.Client:
    return httpx.Client(timeout=timeout, base_url=BASE_URL)


def _credentials() -> tuple[str, str] | None:
    api_key = runtime_config.get_with_fallback(API_KEY_KEY)
    username = runtime_config.get_with_fallback(USERNAME_KEY)
    if not api_key or not username:
        return None
    return str(username), str(api_key)


def is_configured() -> bool:
    return _credentials() is not None


# ---------- Endpoints ----------


def username_validate() -> RAValidation:
    """Lightweight credential check. Calls API_GetUserSummary which
    works on any valid username + API key."""
    creds = _credentials()
    if creds is None:
        return RAValidation(ok=False, detail=tr("API key + username are not configured."))
    username, api_key = creds
    try:
        with _client() as h:
            res = h.get(
                "/API_GetUserSummary.php",
                params={"z": username, "y": api_key, "u": username, "g": 0, "a": 0},
            )
        if res.status_code != 200:
            return RAValidation(
                ok=False,
                detail=tr("HTTP {status_code} from RetroAchievements.", status_code=res.status_code),
            )
        data = outside_json.of(res)
        if isinstance(data, dict) and data.get("Status") and "User" not in data:
            return RAValidation(ok=False, detail=str(data.get("Status")))
        return RAValidation(ok=True, detail=tr("OK"), username=username)
    except (*reach.SEND_ERRORS, json.JSONDecodeError) as e:
        return RAValidation(ok=False, detail=tr("RetroAchievements unreachable: {e}", e=e))


def game_summary(ra_game_id: int) -> RAGameSummary | None:
    """Fetch the operator's progress on ``ra_game_id``.

    Returns None if credentials are missing or the API call fails —
    the caller is expected to skip RA features quietly when this
    returns None.
    """
    creds = _credentials()
    if creds is None:
        return None
    username, api_key = creds
    try:
        with _client() as h:
            res = h.get(
                "/API_GetGameInfoAndUserProgress.php",
                params={"z": username, "y": api_key, "u": username, "g": ra_game_id},
            )
        if res.status_code != 200:
            return None
        data = outside_json.of(res)
    except (*reach.SEND_ERRORS, json.JSONDecodeError):
        return None

    if not isinstance(data, dict):
        return None

    achievements = data.get("Achievements") or {}
    if isinstance(achievements, dict):
        ach_list = list(achievements.values())
    else:
        ach_list = list(achievements)

    earned = sum(1 for a in ach_list if int(a.get("DateEarned") not in (None, "", 0)))
    earned_hardcore = sum(1 for a in ach_list if int(a.get("DateEarnedHardcore") not in (None, "", 0)))
    points_total = sum(int(a.get("Points") or 0) for a in ach_list)
    points_earned = sum(
        int(a.get("Points") or 0) for a in ach_list if a.get("DateEarned") not in (None, "", 0)
    )
    return RAGameSummary(
        game_id=ra_game_id,
        title=data.get("Title"),
        total_achievements=int(data.get("NumAchievements") or len(ach_list)),
        earned=earned,
        earned_hardcore=earned_hardcore,
        points_total=points_total,
        points_earned=points_earned,
    )
