"""The eligibility store over PostgreSQL (WBS-7.1, #46): mapping, SQL text and wiring.

The opportunities come through the service of WBS-5.1 and the profile from the table
``student_profiles`` of the baseline. These tests need no database: the two SQL reads of the
store are replaced, and their text is checked against the baseline SQL. The integration test
with PostgreSQL is in ``tests/backend/integration/test_eligibility_storage.py``.
"""

from datetime import UTC, date, datetime
from pathlib import Path
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.auth.current_user import CurrentUser, authenticate
from app.eligibility.db_store import (
    INSTITUTION_NAMES,
    PROFILE,
    SqlEligibilityStore,
    eligibility_opportunity,
    eligibility_profile,
)
from app.eligibility.service import EligibilityService
from app.main import create_app
from app.opportunities import models as stored

BASELINE = Path(__file__).resolve().parents[3] / "backend" / "migrations" / "001_baseline.up.sql"
LANGUAGES = BASELINE.with_name("profile_languages.up.sql")
ITU, STUDENT = uuid4(), uuid4()
NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)


def stored_opportunity(
    title: str, *requirements: stored.Requirement, **fields
) -> stored.Opportunity:
    values = {
        "id": uuid4(),
        "owner_id": uuid4(),
        "institution_id": ITU,
        "title": title,
        "description": f"Work on {title}.",
        "deadline": datetime(2026, 12, 31, 20, 59, tzinfo=UTC),
        "status": "open",
        "created_at": NOW,
        "updated_at": NOW,
        "published_at": NOW,
        "requirements": list(requirements),
    }
    return stored.Opportunity(**{**values, **fields})


def requirement(rule_type: str, must_have: bool = True, **threshold) -> stored.Requirement:
    return stored.Requirement(uuid4(), rule_type, threshold, must_have, 1.0)


class Opportunities:
    """The part of OpportunityService (WBS-5.1) that the store uses."""

    def __init__(self, items: list[stored.Opportunity]) -> None:
        self.items = items

    async def list_open(self) -> list[stored.Opportunity]:
        return [o for o in self.items if o.status == "open"]


class Store(SqlEligibilityStore):
    """The store with its two SQL reads replaced."""

    def __init__(self, opportunities: list[stored.Opportunity], profiles: dict) -> None:
        super().__init__(database=None, opportunities=Opportunities(opportunities))
        self.profiles = profiles
        self.reads: list[str] = []

    async def _institution_names(self, ids: set[UUID]) -> dict[UUID, str]:
        self.reads.append("institutions")
        return {ITU: "ITU"} if ITU in ids else {}

    async def _institution_kinds(self, ids: set[UUID]) -> dict[UUID, str]:
        return {ITU: "university"} if ITU in ids else {}

    async def _profile_sections(self, user_id: UUID) -> tuple[list, list] | None:
        self.reads.append("profile")
        return self.profiles.get(user_id)


def test_an_opportunity_of_the_store_becomes_the_record_that_the_rules_read():
    skill = requirement("skill", skill="PyTorch")
    plus = requirement("language", must_have=False, code="en", min="B2")
    record = stored_opportunity("Vision assistant", skill, plus)

    result = eligibility_opportunity(record, {ITU: "ITU"})

    assert (result.id, result.title, result.institution) == (str(record.id), record.title, "ITU")
    assert result.status == "open" and result.description == record.description
    assert result.deadline == date(2026, 12, 31)  # the calendar day of the deadline in UTC
    assert [(r.id, r.rule_type, r.threshold, r.must_have) for r in result.requirements] == [
        (str(skill.id), "skill", {"skill": "PyTorch"}, True),
        (str(plus.id), "language", {"code": "en", "min": "B2"}, False),
    ]
    assert eligibility_opportunity(record, {}).institution is None  # a name that is not found


def test_the_profile_sections_become_the_profile_and_a_bad_entry_is_not_used():
    education = [
        {
            "institution": "ITU",
            "degree_level": "bachelor",
            "field": "Computer Engineering",
            "start_date": "2022-09-01",
            "grade": 3.4,
            "grade_scale": 4.0,
        },
        {
            "institution": "ITU",
            "degree_level": "master_student",
            "field": "AI",
            "start_date": "2026-09-01",
        },
        "not an object",
        {"degree_level": 7},
    ]

    languages = [{"code": "en", "level": "C1"}, "not an object", {"code": "de"}, {"level": 7}]

    profile = eligibility_profile(
        STUDENT, education, ["Python", " PyTorch ", 5, ""], "full_time", languages
    )

    assert profile.student_id == str(STUDENT)
    assert [(e.degree_level, e.field, e.grade, e.grade_scale) for e in profile.education] == [
        ("bachelor", "Computer Engineering", 3.4, 4.0),
        ("master_student", "AI", None, None),
    ]
    assert profile.skills == ["Python", "PyTorch"]
    assert [(e.code, e.level) for e in profile.languages] == [("en", "C1")]
    assert profile.work_time == "full_time"


async def test_the_store_reads_open_opportunities_with_one_name_lookup():
    closed = stored_opportunity("Closed position", status="closed")
    store = Store(
        [stored_opportunity("Vision assistant"), stored_opportunity("NLP intern"), closed], {}
    )

    found = await store.open_opportunities()

    assert [(o.title, o.institution) for o in found] == [
        ("Vision assistant", "ITU"),
        ("NLP intern", "ITU"),
    ]
    assert store.reads == ["institutions"]
    store.reads.clear()
    assert await Store([], {}).open_opportunities() == []


async def test_a_student_with_no_profile_row_or_an_id_that_is_no_uuid_has_no_profile():
    store = Store([], {STUDENT: ([], ["Python"])})

    assert (await store.profile(str(STUDENT))).skills == ["Python"]
    assert await store.profile(str(uuid4())) is None
    store.reads.clear()
    assert await store.profile("not-a-uuid") is None and store.reads == []


async def test_the_profile_is_read_for_a_uuid_too():
    # The applications give the user id as a UUID, the search as the text of the token.
    store = Store([], {STUDENT: ([], ["Python"])})

    assert (await store.profile(STUDENT)).skills == ["Python"]
    assert (await store.profile(STUDENT)).student_id == str(STUDENT)


async def test_the_search_gives_verdicts_from_the_stored_records():
    vision = stored_opportunity("Vision assistant", requirement("skill", skill="PyTorch"))
    english = stored_opportunity("English tutor", requirement("language", code="en", min="B2"))
    store = Store([vision, english], {STUDENT: ([], ["Python", "PyTorch"])})
    service = EligibilityService(store, today=lambda: date(2026, 12, 18))

    result = await service.search(str(STUDENT))

    verdicts = {e.opportunity.title: e.verdict for e in result.items}
    assert verdicts == {"Vision assistant": "eligible", "English tutor": "cannot_check"}
    [reason] = [r.reason for e in result.items for r in e.cannot_check]
    assert reason == "missing_profile_data"  # the student gave no language


def test_the_two_sql_reads_name_tables_and_columns_of_the_baseline():
    baseline = " ".join(BASELINE.read_text(encoding="utf-8").split())
    institutions = baseline.split("CREATE TABLE institutions (")[1].split(");")[0]
    profiles = baseline.split("CREATE TABLE student_profiles (")[1].split(");")[0]

    assert str(INSTITUTION_NAMES) == "SELECT id, name FROM institutions WHERE id = ANY(:ids)"
    assert "id uuid PRIMARY KEY" in institutions and "name text" in institutions
    assert str(PROFILE) == (
        "SELECT education, skills, preferences->>'work_time' AS work_time, languages "
        "FROM student_profiles WHERE user_id = :user_id"
    )
    for column in (
        "user_id uuid PRIMARY KEY",
        "education jsonb",
        "skills jsonb",
        "preferences jsonb",
    ):
        assert column in profiles
    assert "ADD COLUMN languages jsonb" in LANGUAGES.read_text(encoding="utf-8")


def test_with_a_database_url_the_route_gets_the_store_and_without_one_it_answers_503():
    student = CurrentUser(id=STUDENT, role="student", verified=True)

    connected = create_app(database_url="postgresql://user:password@127.0.0.1:1/none")
    service = connected.state.eligibility_service
    assert isinstance(service, EligibilityService) and isinstance(
        service._store, SqlEligibilityStore
    )

    # The route uses the service of the application.
    app = create_app()
    app.dependency_overrides[authenticate] = lambda: student
    client = TestClient(app, raise_server_exceptions=False)
    assert client.get("/eligibility/opportunities").json()["error"]["code"] == "not_configured"
    app.state.eligibility_service = EligibilityService(
        Store([stored_opportunity("Vision assistant")], {STUDENT: ([], [])}),
        today=lambda: date(2026, 12, 18),
    )
    response = client.get("/eligibility/opportunities")
    assert response.status_code == 200, response.text
    assert [i["opportunity"]["title"] for i in response.json()["items"]] == ["Vision assistant"]


def test_the_service_of_the_application_compares_deadlines_with_the_utc_date(monkeypatch):
    # The store gives each deadline as its calendar day in UTC, so "today" must be the UTC
    # date too. At 22:00 UTC on 1 January the local date east of UTC is already 2 January.
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2030, 1, 1, 22, 0, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr("app.main.datetime", Clock, raising=False)
    app = create_app(database_url="postgresql://user:password@127.0.0.1:1/none")

    assert app.state.eligibility_service._today() == date(2030, 1, 1)
