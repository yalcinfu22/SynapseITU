"""The institution filter of the eligibility search (WBS-7.1, FR-35).

A student types a part of the name, in any case, with or without the Turkish letters. The
filter finds each opportunity whose institution name has that text.
"""

from datetime import date

import pytest

from app.eligibility.models import Opportunity, Profile
from app.eligibility.service import EligibilityService

STUDENT = "student-1"
ITU = "İstanbul Teknik Üniversitesi"
BOGAZICI = "Boğaziçi Üniversitesi"
IZTECH = "Izmir Institute of Technology"


class Store:
    def __init__(self) -> None:
        self.items = [
            Opportunity(id="itu", title="Vision", description="Lab.", institution=ITU),
            Opportunity(id="bogazici", title="NLP", description="Lab.", institution=BOGAZICI),
            Opportunity(id="iztech", title="Robotics", description="Lab.", institution=IZTECH),
            Opportunity(id="unknown", title="Chemistry", description="Lab.", institution=None),
        ]

    async def open_opportunities(self) -> list[Opportunity]:
        return list(self.items)

    async def profile(self, student_id: str) -> Profile | None:
        return Profile(student_id=student_id)


async def found(institution: str | None) -> list[str]:
    service = EligibilityService(Store(), today=lambda: date(2026, 12, 19))
    filters = None if institution is None else {"institution": institution}
    result = await service.search(STUDENT, filters=filters)
    return sorted(e.opportunity.id for e in result.items)


@pytest.mark.parametrize(
    "text",
    [
        ITU,  # the whole name, as before
        "teknik",
        "TEKNİK",
        "TEKNIK",
        "ISTANBUL",
        "ıstanbul",
        "istanbul teknik universitesi",  # without the Turkish letters
        "  Teknik   Üniversitesi  ",  # spaces at the ends and more than one in the middle
        "nik Üni",  # a part that starts and ends inside words
    ],
)
async def test_a_part_of_the_name_in_any_case_finds_the_institution(text):
    assert await found(text) == ["itu"]


async def test_one_text_can_find_more_than_one_institution():
    assert await found("üniversitesi") == ["bogazici", "itu"]
    assert await found("UNIVERSITESI") == ["bogazici", "itu"]
    assert await found("i") == ["bogazici", "itu", "iztech"]


@pytest.mark.parametrize("text", ["bogazici", "BOĞAZİÇİ", "Boğaz"])
async def test_the_turkish_letters_match_with_and_without_their_marks(text):
    assert await found(text) == ["bogazici"]


async def test_the_dotless_and_the_dotted_i_of_a_name_match_each_other():
    assert await found("izmir") == ["iztech"]
    assert await found("İzmir") == ["iztech"]
    assert await found("IZMIR") == ["iztech"]
    assert await found("ızmır") == ["iztech"]


@pytest.mark.parametrize("text", [None, "", "   ", "\t"])
async def test_an_empty_text_is_no_filter(text):
    assert await found(text) == ["bogazici", "itu", "iztech", "unknown"]


async def test_a_text_that_no_name_has_finds_nothing_and_gives_the_hint():
    service = EligibilityService(Store(), today=lambda: date(2026, 12, 19))
    result = await service.search(STUDENT, filters={"institution": "Ankara"})

    assert result.items == [] and result.hint == "relax_filters"
    # Words of the name in another order, or with a part missing in the middle, are not found.
    assert await found("Üniversitesi Teknik") == []
    assert await found("İstanbul Üniversitesi") == []


async def test_an_opportunity_with_no_institution_name_is_not_found_by_a_filter():
    assert "unknown" not in await found("lab")
    assert "unknown" not in await found("u")
