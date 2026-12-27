"""Per-edition quality scoring + the ``QualityProfile`` dataclass.

``score_edition`` is a pure function: feed it an Edition + the active
profile and you get a deterministic integer score. The score is what
the import pipeline writes to ``Edition.quality_score`` and what the
upgrade gate compares against.

Scoring breakdown (max ~150):

    Verification:
       verified_nointro / verified_redump  +60
       unverified                          +0
       bad_dump                            -100  (effectively disqualifies)

    Region (matched against profile.region_order):
       Slot 0  +50
       Slot 1  +35
       Slot 2  +20
       Slot 3  +10
       no match +5

    Revision:
       contains "Rev"  +5  (a revision is usually a fixed/improved dump)
       contains "v1.1" or higher  +5

These weights are deliberately tunable but stable for now — operators
can already shape outcomes via region order and reject/prefer regex
in the profile.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..models import VerificationStatus

VERIFICATION_BONUS: dict[str, int] = {
    VerificationStatus.VERIFIED_NOINTRO.value: 60,
    VerificationStatus.VERIFIED_REDUMP.value: 60,
    VerificationStatus.UNVERIFIED.value: 0,
    VerificationStatus.BAD_DUMP.value: -100,
}


@dataclass
class QualityProfile:
    """Runtime view of a stored profile. Mostly for older callers and
    tests — most code passes ORM rows directly since they expose the
    same attribute names."""

    name: str = "Default"
    region_order: list[str] = field(default_factory=lambda: ["USA", "Europe", "Japan", "World"])
    min_size_bytes: int | None = None
    max_size_bytes: int | None = None
    require_verified: bool = False
    cutoff: int = 0
    reject_regex: list[str] = field(default_factory=list)
    prefer_regex: list[str] = field(default_factory=list)


def _region_score(region: str | None, order: list[str]) -> int:
    if not region:
        return 5
    region_lc = region.casefold()
    for rank, want in enumerate(order or []):
        if region_lc == (want or "").casefold():
            if rank == 0:
                return 50
            if rank == 1:
                return 35
            if rank == 2:
                return 20
            return 10
    return 5


def _revision_score(revision: str | None) -> int:
    if not revision:
        return 0
    rev_lc = revision.casefold()
    score = 0
    if "rev " in rev_lc or rev_lc.startswith("rev"):
        score += 5
    if "v1." in rev_lc or "v2." in rev_lc:
        score += 5
    return score


def score_edition(edition, profile) -> int:
    """Combine verification, region rank, and revision marker into one
    score. The same edition will always score the same against the
    same profile."""
    status_value = getattr(edition, "verification_status", None)
    if status_value is not None and hasattr(status_value, "value"):
        status_value = status_value.value
    bonus = VERIFICATION_BONUS.get(status_value or "", 0)

    region = getattr(edition, "region", None)
    region_order = list(getattr(profile, "region_order", None) or [])

    revision = getattr(edition, "revision", None)

    return bonus + _region_score(region, region_order) + _revision_score(revision)
