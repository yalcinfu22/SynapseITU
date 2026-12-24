"""The search filters on the details of an opportunity: work time, where it happens, the
city, a topic and the type of its institution."""

from datetime import date
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.auth.current_user import CurrentUser, authenticate
from app.eligibility.api import get_eligibility_service
from app.eligibility.models import Opportunity, Profile
from app.eligibility.service import EligibilityService, InMemoryStore
from app.main import create_app

STUDENT = CurrentUser(id=uuid4(), role="student", verified=True)
TODAY = date(2026, 12, 1)


def opportunity(id_: str, **details) -> Opportunity:
    return Opportunity(id=id_, title=id_, description="Lab work.", institution="İTÜ", **details)


OPPORTUNITIES = [
    opportunity(
        "full",
        work_time="full_time",
        location_type="on_site",
        city="İstanbul",
        tags=["Computer vision", "MRI"],
        institution_kind="university",
    ),
    opportunity(
        "part",
        work_time="part_time",
        location_type="hybrid",
        city="Ankara",
        tags=["NLP"],
        institution_kind="hospital",
    ),
    opportunity("either", work_time="flexible", location_type="remote", tags=["Doğal dil"]),
    opportunity("unknown"),
]


@pytest.fixture
def get():
    app = create_app()
    app.dependency_overrides[authenticate] = lambda: STUDENT
    service = EligibilityService(
        InMemoryStore(OPPORTUNITIES, [Profile(student_id=str(STUDENT.id))]), today=lambda: TODAY
    )
    app.dependency_overrides[get_eligibility_service] = lambda: service
    client = TestClient(app)

    def ids(**params):
        resp = client.get("/eligibility/opportunities", params=params)
        assert resp.status_code == 200, resp.text
        return sorted(item["opportunity"]["id"] for item in resp.json()["items"])

    return ids


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({}, ["either", "full", "part", "unknown"]),
        # A flexible opportunity can be done full-time or part-time.
        ({"work_time": "full_time"}, ["either", "full"]),
        ({"work_time": "part_time"}, ["either", "part"]),
        ({"work_time": "flexible"}, ["either"]),
        ({"location_type": "remote"}, ["either"]),
        ({"city": "istanbul"}, ["full"]),  # any case, with or without the Turkish letters
        ({"city": "ank"}, ["part"]),
        ({"tag": "mri"}, ["full"]),
        ({"tag": "dogal"}, ["either"]),
        ({"institution_kind": "hospital"}, ["part"]),
        ({"work_time": "part_time", "location_type": "hybrid", "city": "Ankara"}, ["part"]),
        ({"city": "  "}, ["either", "full", "part", "unknown"]),  # empty text is no filter
    ],
)
def test_each_filter_keeps_the_matching_opportunities(get, params, expected):
    assert get(**params) == expected


def test_a_topic_is_found_by_the_keyword_search_too(get):
    assert get(q="segmentation MRI") == ["full"]


def test_no_match_asks_to_relax_the_filters():
    app = create_app()
    app.dependency_overrides[authenticate] = lambda: STUDENT
    service = EligibilityService(
        InMemoryStore(OPPORTUNITIES, [Profile(student_id=str(STUDENT.id))]), today=lambda: TODAY
    )
    app.dependency_overrides[get_eligibility_service] = lambda: service
    resp = TestClient(app).get(
        "/eligibility/opportunities", params={"institution_kind": "ngo", "city": "İzmir"}
    )
    assert resp.json() == {"items": [], "hint": "relax_filters", "work_time_preference": None}


def test_the_answer_has_the_working_time_of_the_profile():
    app = create_app()
    app.dependency_overrides[authenticate] = lambda: STUDENT
    profile = Profile(student_id=str(STUDENT.id), work_time="part_time")
    service = EligibilityService(InMemoryStore(OPPORTUNITIES, [profile]), today=lambda: TODAY)
    app.dependency_overrides[get_eligibility_service] = lambda: service
    resp = TestClient(app).get("/eligibility/opportunities")
    assert resp.json()["work_time_preference"] == "part_time"
    assert len(resp.json()["items"]) == 4  # it filters nothing


def test_the_result_shows_the_details(get):
    app = create_app()
    app.dependency_overrides[authenticate] = lambda: STUDENT
    service = EligibilityService(
        InMemoryStore(OPPORTUNITIES[:1], [Profile(student_id=str(STUDENT.id))]), today=lambda: TODAY
    )
    app.dependency_overrides[get_eligibility_service] = lambda: service
    [item] = TestClient(app).get("/eligibility/opportunities").json()["items"]
    assert {
        k: item["opportunity"][k] for k in ("work_time", "city", "tags", "institution_kind")
    } == {
        "work_time": "full_time",
        "city": "İstanbul",
        "tags": ["Computer vision", "MRI"],
        "institution_kind": "university",
    }


@pytest.mark.parametrize(
    "params",
    [
        {"work_time": "weekends"},
        {"location_type": "moon"},
        {"institution_kind": "castle"},
        {"city": "x" * 81},
        {"tag": "x" * 41},
    ],
)
def test_an_unknown_filter_value_is_422(params):
    app = create_app()
    app.dependency_overrides[authenticate] = lambda: STUDENT
    app.dependency_overrides[get_eligibility_service] = lambda: EligibilityService(
        InMemoryStore([], [])
    )
    assert TestClient(app).get("/eligibility/opportunities", params=params).status_code == 422
