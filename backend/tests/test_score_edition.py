"""score_edition — pure scorer covering verification, region, revision."""

from __future__ import annotations

from dataclasses import dataclass

from arcadarr.models import VerificationStatus
from arcadarr.services.quality import score_edition


@dataclass
class FakeEdition:
    verification_status: str | None
    region: str | None = None
    revision: str | None = None


@dataclass
class FakeProfile:
    region_order: list[str]


def test_verified_nointro_outscores_unverified():
    profile = FakeProfile(region_order=["USA"])
    a = FakeEdition(verification_status=VerificationStatus.VERIFIED_NOINTRO.value, region="USA")
    b = FakeEdition(verification_status=VerificationStatus.UNVERIFIED.value, region="USA")
    assert score_edition(a, profile) > score_edition(b, profile)


def test_verified_redump_same_weight_as_nointro():
    profile = FakeProfile(region_order=["USA"])
    a = FakeEdition(verification_status=VerificationStatus.VERIFIED_NOINTRO.value, region="USA")
    b = FakeEdition(verification_status=VerificationStatus.VERIFIED_REDUMP.value, region="USA")
    assert score_edition(a, profile) == score_edition(b, profile)


def test_bad_dump_negative_score():
    profile = FakeProfile(region_order=["USA"])
    e = FakeEdition(verification_status=VerificationStatus.BAD_DUMP.value, region="USA")
    assert score_edition(e, profile) < 0


def test_first_region_in_order_scores_highest():
    profile = FakeProfile(region_order=["USA", "Europe", "Japan"])
    usa = FakeEdition(verification_status=VerificationStatus.UNVERIFIED.value, region="USA")
    eur = FakeEdition(verification_status=VerificationStatus.UNVERIFIED.value, region="Europe")
    jpn = FakeEdition(verification_status=VerificationStatus.UNVERIFIED.value, region="Japan")
    assert score_edition(usa, profile) > score_edition(eur, profile)
    assert score_edition(eur, profile) > score_edition(jpn, profile)


def test_unknown_region_low_baseline():
    profile = FakeProfile(region_order=["USA"])
    e = FakeEdition(verification_status=VerificationStatus.UNVERIFIED.value, region="Foreign")
    score = score_edition(e, profile)
    assert 0 < score < 20  # baseline non-match


def test_revision_adds_bonus():
    profile = FakeProfile(region_order=["USA"])
    plain = FakeEdition(verification_status=VerificationStatus.UNVERIFIED.value, region="USA")
    revised = FakeEdition(
        verification_status=VerificationStatus.UNVERIFIED.value,
        region="USA",
        revision="Rev A",
    )
    assert score_edition(revised, profile) > score_edition(plain, profile)


def test_v_revision_marker_adds_bonus():
    profile = FakeProfile(region_order=["USA"])
    plain = FakeEdition(verification_status=VerificationStatus.UNVERIFIED.value, region="USA")
    revised = FakeEdition(
        verification_status=VerificationStatus.UNVERIFIED.value,
        region="USA",
        revision="v1.1",
    )
    assert score_edition(revised, profile) > score_edition(plain, profile)


def test_orm_edition_with_enum_value_works():
    """Hardened against passing an Edition whose status is the enum
    member rather than its raw string."""
    @dataclass
    class WithEnum:
        verification_status: VerificationStatus
        region: str

    profile = FakeProfile(region_order=["USA"])
    e = WithEnum(verification_status=VerificationStatus.VERIFIED_NOINTRO, region="USA")
    assert score_edition(e, profile) > 0
