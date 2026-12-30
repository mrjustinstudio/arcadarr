"""Setup-wizard helpers — device-profile presets + completion state.

Device profiles configure ``library.template`` to layouts that match
common end-use devices. Operators can switch any time without
re-running the wizard; the wizard just gives them a guided first step.

The completion flag lives in ``runtime_config`` under
``setup.completed_at`` (an ISO-8601 timestamp string). Frontend reads
it to decide whether to show the first-run banner.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from .. import runtime_config
from ..words import keep

COMPLETED_AT_KEY = "setup.completed_at"


@dataclass
class DeviceProfile:
    id: str
    name: str
    description: str
    template: str


PROFILES: list[DeviceProfile] = [
    DeviceProfile(
        id="no-intro",
        name=keep("No-Intro standard"),
        description=keep(
            "Matches No-Intro filename conventions. Best when you want your "
            "library to round-trip cleanly back into a clrmamepro / Romcenter "
            "workflow."
        ),
        template="{platform_folder}/{title} ({year}) [{region}]{ext}",
    ),
    DeviceProfile(
        id="retroid-pocket",
        name="Retroid Pocket",
        description=keep(
            "Flat platform folders with simple titles — what RP4 Pro / RP5 "
            "front-ends pick up cleanly without renaming."
        ),
        template="{platform_folder}/{title}{ext}",
    ),
    DeviceProfile(
        id="retropie",
        name="RetroPie / EmulationStation",
        description=keep(
            "ES-compatible naming. Same flat layout as Retroid; included as "
            "a separate preset so you can tweak it without nudging Retroid."
        ),
        template="{platform_folder}/{title}{ext}",
    ),
    DeviceProfile(
        id="mister",
        name="MiSTer FPGA",
        description=keep(
            "Per-core folder layout. We keep our default platform folder "
            "names — rename them in Settings → Platforms to match your "
            "specific MiSTer SD card layout."
        ),
        template="{platform_folder}/{title}{ext}",
    ),
    DeviceProfile(
        id="custom",
        name=keep("Custom"),
        description=keep(
            "Don't apply a template — leave whatever you have set. Use the "
            "Library template field in Maintenance to edit by hand."
        ),
        template="",
    ),
]


def get_profile(profile_id: str) -> DeviceProfile | None:
    for p in PROFILES:
        if p.id == profile_id:
            return p
    return None


def is_complete() -> bool:
    return runtime_config.get_with_fallback(COMPLETED_AT_KEY) is not None


def completion_state() -> dict:
    raw = runtime_config.get_with_fallback(COMPLETED_AT_KEY)
    return {
        "completed": bool(raw),
        "completed_at": str(raw) if raw else None,
    }


def mark_complete() -> dict:
    runtime_config.set_value(
        COMPLETED_AT_KEY,
        datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
    return completion_state()


def mark_incomplete() -> dict:
    runtime_config.delete(COMPLETED_AT_KEY)
    return completion_state()
