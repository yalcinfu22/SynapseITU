"""HTTP behaviour of the opportunity endpoints and the unified error format (WBS-5.1, ADR-0004)."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.auth.current_user import CurrentUser, authenticate
from app.main import create_app
from app.opportunities.repository import InMemoryOpportunityRepository
from app.opportunities.service import OpportunityService

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
ITU = uuid4()
OWNER = CurrentUser(id=uuid4(), role="owner", verified=True)
OTHER_OWNER = CurrentUser(id=uuid4(), role="owner", verified=True)
STUDENT = CurrentUser(id=uuid4(), role="student", verified=True)


def in_memory_service():
    return OpportunityService(InMemoryOpportunityRepository(institutions=[ITU]), clock=lambda: NOW)


class Session:
    """A test client whose logged-in user can be changed (None = anonymous).

    It replaces only ``authenticate`` (the part WBS-1.1 implements), so the real
    ``get_current_user`` and ``get_optional_user`` rules still run.
    """

    def __init__(self, service="in-memory"):
        self.app = create_app(
            opportunity_service=in_memory_service() if service == "in-memory" else service
        )
        self.user = OWNER
        self.app.dependency_overrides[authenticate] = lambda: self.user
        self.client = TestClient(self.app)

    def as_(self, user):
        self.user = user
        return self.client


def body(**overrides):
    data = {
        "title": "Research assistant, computer vision lab",
        "description": "Segmentation models for MRI scans.",
        "institution_id": str(ITU),
        "deadline": (NOW + timedelta(days=30)).isoformat(),
        "requirements": [
            {"rule_type": "skill", "threshold": {"skill": "PyTorch"}},
            {"rule_type": "language", "threshold": {"code": "en", "min": "B2"}, "must_have": False},
        ],
    }
    return {**data, **overrides}


@pytest.fixture
def s():
    return Session()


def create(s, **overrides):
    resp = s.as_(OWNER).post("/opportunities", json=body(**overrides))
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_create_returns_201_with_the_stored_opportunity(s):
    o = create(s, publish=True)
    assert o["status"] == "open"
    assert o["owner_id"] == str(OWNER.id)
    assert o["institution_id"] == str(ITU)
    assert [r["rule_type"] for r in o["requirements"]] == ["skill", "language"]
    assert o["requirements"][1] == {
        "id": o["requirements"][1]["id"],
        "rule_type": "language",
        "threshold": {"code": "en", "min": "B2"},
        "must_have": False,
        "weight": 1.0,
    }


def test_without_login_the_real_dependency_answers_401_in_the_unified_format():
    app = create_app(opportunity_service=in_memory_service())  # nobody is logged in
    resp = TestClient(app).post("/opportunities", json=body())
    assert resp.status_code == 401
    assert resp.json() == {"error": {"code": "not_authenticated", "message": "Log in to continue."}}


def test_without_configured_storage_every_endpoint_answers_503():
    """Design Spec, Section 2, R3: the running app has no stand-in data."""
    s = Session(service=None)
    for method, path in [
        ("post", "/opportunities"),
        ("get", "/opportunities/mine"),
        ("get", f"/opportunities/{uuid4()}"),
    ]:
        kwargs = {"json": body()} if method == "post" else {}
        resp = getattr(s.as_(OWNER), method)(path, **kwargs)
        assert resp.status_code == 503, (method, path, resp.text)
        assert resp.json()["error"]["code"] == "not_configured"


def test_a_suspended_account_cannot_act():
    """NFR-03: get_current_user refuses a suspended account for every route."""
    s = Session()
    suspended = CurrentUser(id=OWNER.id, role="owner", verified=True, suspended=True)
    for method, path in [("post", "/opportunities"), ("get", "/opportunities/mine")]:
        kwargs = {"json": body()} if method == "post" else {}
        resp = getattr(s.as_(suspended), method)(path, **kwargs)
        assert resp.status_code == 403, (method, path)
        assert resp.json()["error"]["code"] == "account_suspended"


def test_a_suspended_account_reads_like_a_visitor(s):
    published = create(s, publish=True)
    draft = create(s)
    suspended = CurrentUser(id=OWNER.id, role="owner", verified=True, suspended=True)
    assert s.as_(suspended).get(f"/opportunities/{published['id']}").status_code == 200
    # Its own draft is hidden, as for any visitor.
    assert s.as_(suspended).get(f"/opportunities/{draft['id']}").status_code == 404


def test_validation_errors_name_each_field(s):
    resp = s.as_(OWNER).post(
        "/opportunities",
        json=body(
            title="  ",
            deadline="2026-12-20T23:59:00",  # no time zone
            requirements=[
                {"rule_type": "skill", "threshold": {"skill": "SQL"}},
                {"rule_type": "language", "threshold": {"code": "tr", "min": "native"}},
            ],
        ),
    )
    assert resp.status_code == 422
    error = resp.json()["error"]
    assert error["code"] == "validation_failed"
    fields = {f["field"]: f["code"] for f in error["fields"]}
    assert fields == {
        "title": "string_too_short",
        "deadline": "timezone_aware",
        "requirements.1.threshold": "invalid_threshold",
    }


def test_service_field_errors_use_the_same_format(s):
    resp = s.as_(OWNER).post("/opportunities", json=body(institution_id=str(uuid4())))
    assert resp.status_code == 422
    assert resp.json()["error"]["fields"] == [
        {
            "field": "institution_id",
            "code": "unknown_institution",
            "message": "This institution does not exist.",
        }
    ]


def test_unknown_fields_are_rejected(s):
    resp = s.as_(OWNER).post("/opportunities", json=body(status="open"))
    assert resp.status_code == 422
    assert resp.json()["error"]["fields"][0]["field"] == "status"


def test_a_student_gets_403(s):
    resp = s.as_(STUDENT).post("/opportunities", json=body())
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "forbidden"


def test_get_an_open_opportunity_without_login(s):
    o = create(s, publish=True)
    resp = s.as_(None).get(f"/opportunities/{o['id']}")
    assert resp.status_code == 200
    assert resp.json()["id"] == o["id"]


def test_a_draft_is_404_for_others(s):
    o = create(s)
    assert s.as_(OWNER).get(f"/opportunities/{o['id']}").status_code == 200
    resp = s.as_(STUDENT).get(f"/opportunities/{o['id']}")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "opportunity_not_found"


def test_a_malformed_id_is_a_field_error(s):
    resp = s.as_(None).get("/opportunities/not-a-uuid")
    assert resp.status_code == 422
    assert resp.json()["error"]["fields"][0]["field"] == "opportunity_id"


def test_patch_changes_only_the_sent_fields(s):
    o = create(s)
    resp = s.as_(OWNER).patch(f"/opportunities/{o['id']}", json={"title": "New title"})
    assert resp.status_code == 200
    assert resp.json()["title"] == "New title"
    assert resp.json()["description"] == o["description"]


def test_patch_rejects_null_for_a_required_field(s):
    o = create(s)
    resp = s.as_(OWNER).patch(f"/opportunities/{o['id']}", json={"title": None})
    assert resp.status_code == 422
    assert resp.json()["error"]["fields"][0]["field"] == "title"


def test_patch_by_another_owner_is_403(s):
    o = create(s, publish=True)
    resp = s.as_(OTHER_OWNER).patch(f"/opportunities/{o['id']}", json={"title": "x"})
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "not_owner"


def test_status_actions(s):
    o = create(s)
    for action, status in [
        ("publish", "open"),
        ("close", "closed"),
        ("reopen", "open"),
        ("close", "closed"),
        ("archive", "archived"),
    ]:
        resp = s.as_(OWNER).post(f"/opportunities/{o['id']}/{action}")
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == status


def test_a_status_change_that_is_not_allowed_is_409(s):
    o = create(s)
    resp = s.as_(OWNER).post(f"/opportunities/{o['id']}/close")
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "invalid_status_change"


def test_mine_lists_the_owners_opportunities_with_drafts(s):
    draft = create(s)
    s.as_(OTHER_OWNER).post("/opportunities", json=body())
    resp = s.as_(OWNER).get("/opportunities/mine")
    assert resp.status_code == 200
    assert [o["id"] for o in resp.json()["items"]] == [draft["id"]]


def test_an_unknown_route_uses_the_unified_format(s):
    resp = s.as_(None).get("/no-such-route")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "not_found"


CHANGE = {"401", "403", "404", "409", "422", "503"}


@pytest.mark.parametrize(
    ("method", "path", "errors"),
    [
        ("post", "/opportunities", {"401", "403", "422", "503"}),
        ("get", "/opportunities/mine", {"401", "403", "503"}),
        ("get", "/opportunities/{opportunity_id}", {"404", "422", "503"}),
        ("patch", "/opportunities/{opportunity_id}", CHANGE),
        ("post", "/opportunities/{opportunity_id}/publish", CHANGE),
        ("post", "/opportunities/{opportunity_id}/close", CHANGE),
        ("post", "/opportunities/{opportunity_id}/reopen", CHANGE),
        ("post", "/opportunities/{opportunity_id}/archive", CHANGE),
    ],
)
def test_each_route_documents_only_the_errors_it_returns(s, method, path, errors):
    """The same lists as the Design Specification, Section 6.2."""
    responses = s.client.get("/openapi.json").json()["paths"][path][method]["responses"]
    documented = {code for code in responses if code[0] in "45"}
    assert documented == errors
    for code in documented:
        schema = responses[code]["content"]["application/json"]["schema"]
        assert schema == {"$ref": "#/components/schemas/ErrorBody"}


def test_the_openapi_document_shows_the_error_body(s):
    spec = s.client.get("/openapi.json").json()
    create_op = spec["paths"]["/opportunities"]["post"]
    assert create_op["responses"]["422"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/ErrorBody"
    }


def test_anyone_lists_the_institutions_by_name():
    """FR-25: the owner form chooses an institution by name, not by its id."""
    itu, boun = uuid4(), uuid4()
    repository = InMemoryOpportunityRepository(institutions={itu: "İTÜ", boun: "Boğaziçi"})
    app = create_app(opportunity_service=OpportunityService(repository))
    app.dependency_overrides[authenticate] = lambda: None  # no account needed
    resp = TestClient(app).get("/institutions")
    assert resp.status_code == 200
    assert resp.json() == {
        "items": [
            {"id": str(i), "name": n, "kind": None, "city": None, "website": None, "about": None}
            for i, n in [(boun, "Boğaziçi"), (itu, "İTÜ")]
        ]
    }


def test_institutions_without_storage_is_503():
    resp = TestClient(create_app()).get("/institutions")
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "not_configured"


# --- Details: work time, location, project status, tags and contact ---

DETAILS = {
    "work_time": "part_time",
    "location_type": "hybrid",
    "city": "  İstanbul ",
    "project_status": "ongoing",
    "tags": ["Computer vision", "MRI", "computer VISION", " PyTorch "],
    "contact": {"name": "Dr. Ayşe Kaya", "email": "lab@itu.edu.tr", "phone": "+90 212 285 00 00"},
}


def test_an_opportunity_without_details_has_empty_ones(s):
    o = create(s)
    assert (o["work_time"], o["location_type"], o["city"], o["project_status"]) == (None,) * 4
    assert (o["tags"], o["contact"]) == ([], None)


def test_details_are_stored_cleaned_and_shown_to_anyone(s):
    o = create(s, publish=True, **DETAILS)
    assert (o["work_time"], o["location_type"], o["city"], o["project_status"]) == (
        "part_time",
        "hybrid",
        "İstanbul",
        "ongoing",
    )
    assert o["tags"] == ["Computer vision", "MRI", "PyTorch"]  # each topic once
    assert o["contact"] == DETAILS["contact"]
    public = s.as_(None).get(f"/opportunities/{o['id']}").json()
    assert (public["tags"], public["contact"]) == (o["tags"], o["contact"])


def test_editing_changes_only_the_sent_details_and_null_clears_one(s):
    o = create(s, **DETAILS)
    resp = s.as_(OWNER).patch(f"/opportunities/{o['id']}", json={"project_status": "completed"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["project_status"] == "completed"
    assert resp.json()["tags"] == ["Computer vision", "MRI", "PyTorch"]
    cleared = s.as_(OWNER).patch(
        f"/opportunities/{o['id']}", json={"contact": None, "tags": None, "city": None}
    )
    assert cleared.status_code == 200, cleared.text
    assert (cleared.json()["contact"], cleared.json()["tags"], cleared.json()["city"]) == (
        None,
        [],
        None,
    )


def test_going_remote_drops_the_city(s):
    o = create(s, **DETAILS)
    resp = s.as_(OWNER).patch(f"/opportunities/{o['id']}", json={"location_type": "remote"})
    assert (resp.json()["location_type"], resp.json()["city"]) == ("remote", None)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("work_time", "weekends"),
        ("location_type", "moon"),
        ("project_status", "maybe"),
        ("city", ""),
        ("tags", ["x" * 41]),
        ("tags", [f"t{i}" for i in range(11)]),
        ("contact", {"email": "not-an-address"}),
        ("contact", {"phone": "call me"}),
        ("contact", {"url": "ftp://example.test"}),
        ("contact", {"fax": "123"}),
    ],
)
def test_invalid_details_are_field_errors(s, field, value):
    resp = s.as_(OWNER).post("/opportunities", json=body(**{field: value}))
    assert resp.status_code == 422, resp.text
    assert resp.json()["error"]["fields"][0]["field"].startswith(field)


def test_a_remote_opportunity_has_no_city(s):
    resp = s.as_(OWNER).post("/opportunities", json=body(location_type="remote", city="Ankara"))
    assert resp.status_code == 422


def test_an_empty_contact_is_no_contact(s):
    assert create(s, contact={})["contact"] is None
