"""What students read about an institution on its opportunities, and who can change it."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.auth.current_user import CurrentUser, authenticate
from app.main import create_app
from app.opportunities.repository import InMemoryOpportunityRepository
from app.opportunities.service import OpportunityService

ITU, BOUN = uuid4(), uuid4()
OWNER = CurrentUser(id=uuid4(), role="owner", verified=True)
UNVERIFIED = CurrentUser(id=uuid4(), role="owner", verified=False)
OTHER_OWNER = CurrentUser(id=uuid4(), role="owner", verified=True)
STUDENT = CurrentUser(id=uuid4(), role="student", verified=True)
ADMIN = CurrentUser(id=uuid4(), role="admin", verified=True)
INFO = {
    "kind": "university",
    "city": " İstanbul ",
    "website": "https://www.itu.edu.tr",
    "about": "A public technical university.",
}


class Session:
    def __init__(self):
        repository = InMemoryOpportunityRepository(
            institutions={ITU: "İTÜ", BOUN: "Boğaziçi"},
            accounts={OWNER.id: ITU, UNVERIFIED.id: ITU, OTHER_OWNER.id: BOUN, STUDENT.id: ITU},
        )
        self.app = create_app(opportunity_service=OpportunityService(repository))
        self.user: CurrentUser | None = OWNER
        self.app.dependency_overrides[authenticate] = lambda: self.user
        self.client = TestClient(self.app)

    def as_(self, user):
        self.user = user
        return self.client


@pytest.fixture
def s():
    return Session()


def test_an_owner_describes_the_institution_that_verified_them(s):
    resp = s.as_(OWNER).patch(f"/institutions/{ITU}", json=INFO)
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"id": str(ITU), "name": "İTÜ", **INFO, "city": "İstanbul"}
    # Anyone reads it, on its own and in the list every opportunity page uses.
    read = s.as_(None).get(f"/institutions/{ITU}").json()
    assert read["kind"] == "university" and read["about"] == INFO["about"]
    listed = {i["id"]: i for i in s.as_(None).get("/institutions").json()["items"]}
    assert listed[str(ITU)]["city"] == "İstanbul"
    assert listed[str(BOUN)]["kind"] is None


def test_only_the_fields_sent_change_and_null_or_blank_clears_one(s):
    s.as_(OWNER).patch(f"/institutions/{ITU}", json=INFO)
    resp = s.as_(OWNER).patch(f"/institutions/{ITU}", json={"city": None, "about": "  "})
    assert resp.status_code == 200
    got = resp.json()
    assert got["city"] is None and got["about"] is None
    assert got["kind"] == "university" and got["website"] == INFO["website"]


def test_an_owner_reads_their_own_institution(s):
    mine = s.as_(OWNER).get("/institutions/mine")
    assert mine.status_code == 200 and mine.json()["id"] == str(ITU)
    nobody = CurrentUser(id=uuid4(), role="owner", verified=True)
    assert s.as_(nobody).get("/institutions/mine").json() is None
    assert s.as_(None).get("/institutions/mine").status_code == 401


@pytest.mark.parametrize(
    ("user", "status", "code"),
    [
        (None, 401, "not_authenticated"),
        (STUDENT, 403, "forbidden"),
        (UNVERIFIED, 403, "not_verified"),
        (OTHER_OWNER, 403, "not_institution_member"),
    ],
)
def test_others_cannot_change_an_institution(s, user, status, code):
    resp = s.as_(user).patch(f"/institutions/{ITU}", json=INFO)
    assert resp.status_code == status
    assert resp.json()["error"]["code"] == code
    assert s.as_(None).get(f"/institutions/{ITU}").json()["kind"] is None


def test_an_administrator_changes_any_institution(s):
    resp = s.as_(ADMIN).patch(f"/institutions/{BOUN}", json={"kind": "research_center"})
    assert resp.status_code == 200 and resp.json()["kind"] == "research_center"


@pytest.mark.parametrize(
    "change",
    [
        {"kind": "castle"},
        {"website": "javascript:alert(1)"},
        {"website": "itu.edu.tr"},
        {"city": "x" * 81},
        {"about": "x" * 1001},
        {"name": "Renamed"},
    ],
)
def test_invalid_information_is_422(s, change):
    resp = s.as_(OWNER).patch(f"/institutions/{ITU}", json=change)
    assert resp.status_code == 422, change


def test_an_unknown_institution_is_404(s):
    assert s.as_(None).get(f"/institutions/{uuid4()}").status_code == 404
    resp = s.as_(ADMIN).patch(f"/institutions/{uuid4()}", json={"kind": "other"})
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "institution_not_found"
