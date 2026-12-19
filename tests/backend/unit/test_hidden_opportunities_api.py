"""HTTP behaviour of the hidden opportunities (WBS-7.1, issue #139; ADR-0004).

``POST /eligibility/opportunities/{id}/hide`` and ``.../show`` set and remove the mark. They
are actions under the resource (ADR-0004, section 1), so the shared authenticated request of
the frontend can send them. ``GET /eligibility/hidden-opportunities`` lists the marks, and
``include_hidden`` of the search brings the hidden opportunities back into the list.
"""

from datetime import date
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.auth.current_user import CurrentUser, authenticate
from app.eligibility.api import get_eligibility_service
from app.eligibility.models import Opportunity, Profile, Requirement
from app.eligibility.service import (
    EligibilityService,
    InMemoryHiddenOpportunities,
    InMemoryStore,
)
from app.main import create_app

SEARCH = "/eligibility/opportunities"
HIDDEN = "/eligibility/hidden-opportunities"


def hide(opportunity_id: str) -> str:
    return f"{SEARCH}/{opportunity_id}/hide"


def show(opportunity_id: str) -> str:
    return f"{SEARCH}/{opportunity_id}/show"


TODAY = date(2026, 12, 12)

STUDENT = CurrentUser(id=uuid4(), role="student", verified=True)
OTHER = CurrentUser(id=uuid4(), role="student", verified=True)
UNVERIFIED = CurrentUser(id=uuid4(), role="student", verified=False)
OWNER = CurrentUser(id=uuid4(), role="owner", verified=True)


def opportunity(oid: str, title: str, skill: str, status: str = "open") -> Opportunity:
    return Opportunity(
        id=oid,
        title=title,
        description=f"Work with {skill}.",
        status=status,
        requirements=[Requirement(id="r1", rule_type="skill", threshold={"skill": skill})],
    )


class Session:
    """A test client whose logged-in user can be changed (None = anonymous)."""

    def __init__(self) -> None:
        store = InMemoryStore(
            [
                opportunity("vision", "Vision assistant", "PyTorch"),
                opportunity("nlp", "NLP intern", "Python"),
                opportunity("draft", "Draft position", "Python", "draft"),
            ],
            [
                Profile(student_id=str(u.id), skills=["Python", "PyTorch"])
                for u in (STUDENT, OTHER, UNVERIFIED)
            ],
        )
        self.marks = InMemoryHiddenOpportunities()
        service = EligibilityService(store, today=lambda: TODAY, hidden=self.marks)
        self.app = create_app()
        self.user: CurrentUser | None = STUDENT
        self.app.dependency_overrides[authenticate] = lambda: self.user
        self.app.dependency_overrides[get_eligibility_service] = lambda: service
        self.client = TestClient(self.app, raise_server_exceptions=False)

    def call(self, method: str, url: str, user: CurrentUser | None = STUDENT, **params):
        self.user = user
        return self.client.request(method, url, params=params)

    def search_ids(self, user: CurrentUser = STUDENT, **params) -> list[str]:
        response = self.call("GET", SEARCH, user, **params)
        assert response.status_code == 200, response.text
        return [item["opportunity"]["id"] for item in response.json()["items"]]


@pytest.fixture
def s() -> Session:
    return Session()


def error_code(response) -> str:
    body = response.json()
    assert set(body) == {"error"} and body["error"]["message"]
    return body["error"]["code"]


def test_hide_removes_the_opportunity_from_the_search_and_show_brings_it_back(s):
    response = s.call("POST", hide("vision"))
    assert response.status_code == 204 and response.content == b""
    assert s.call("POST", hide("vision")).status_code == 204  # a second time: no change

    assert s.search_ids() == ["nlp"]
    assert s.search_ids(OTHER) == ["vision", "nlp"]  # the mark is of one student only
    listed = s.call("GET", HIDDEN).json()["items"]
    assert [i["opportunity"]["id"] for i in listed] == ["vision"]
    assert listed[0]["opportunity"]["title"] == "Vision assistant" and listed[0]["hidden_at"]

    assert s.call("POST", show("vision")).status_code == 204
    assert s.call("POST", show("vision")).status_code == 204  # no mark: no error
    assert s.search_ids() == ["vision", "nlp"]
    assert s.call("GET", HIDDEN).json() == {"items": []}


@pytest.mark.parametrize("opportunity_id", ["no-such-id", "draft"])
def test_hide_of_an_opportunity_the_student_cannot_see_gives_404(s, opportunity_id):
    response = s.call("POST", hide(opportunity_id))

    assert response.status_code == 404 and error_code(response) == "opportunity_not_found"
    assert s.call("GET", HIDDEN).json() == {"items": []}


@pytest.mark.parametrize(
    ("user", "status", "code"),
    [(None, 401, "not_authenticated"), (OWNER, 403, "forbidden")],
)
def test_only_a_student_reaches_the_three_routes(s, user, status, code):
    for method, url in (
        ("POST", hide("vision")),
        ("POST", show("vision")),
        ("GET", HIDDEN),
    ):
        response = s.call(method, url, user)
        assert response.status_code == status and error_code(response) == code
    assert s.search_ids() == ["vision", "nlp"]


def test_an_unverified_student_reads_but_does_not_change_marks(s):
    for url in (hide("vision"), show("vision")):
        response = s.call("POST", url, UNVERIFIED)
        assert response.status_code == 403 and error_code(response) == "not_verified"

    assert s.call("GET", HIDDEN, UNVERIFIED).json() == {"items": []}
    assert s.search_ids(UNVERIFIED) == ["vision", "nlp"]


def test_include_hidden_lists_the_hidden_opportunity_with_its_mark(s):
    s.call("POST", hide("vision"))

    response = s.call("GET", SEARCH, include_hidden="true")

    assert response.status_code == 200, response.text
    assert [(i["opportunity"]["id"], i["hidden"]) for i in response.json()["items"]] == [
        ("vision", True),
        ("nlp", False),
    ]
    default = s.call("GET", SEARCH).json()["items"]
    assert [(i["opportunity"]["id"], i["hidden"]) for i in default] == [("nlp", False)]


# --- The API document (WBS-16.6: API docs in the same PR) ------------------------------------


def test_the_api_document_names_the_error_codes_and_describes_the_new_fields(s):
    spec = s.app.openapi()
    # The methods of ADR-0004, section 1: reads are GET and the two actions are POST.
    methods = {p: set(ops) for p, ops in spec["paths"].items() if p.startswith("/eligibility")}
    assert methods == {
        SEARCH: {"get"},
        HIDDEN: {"get"},
        hide("{opportunity_id}"): {"post"},
        show("{opportunity_id}"): {"post"},
    }

    login = {"not_authenticated", "forbidden", "account_suspended", "not_configured"}
    write = login | {"not_verified", "validation_failed"}
    codes = {
        ("get", HIDDEN): login,
        ("post", hide("{opportunity_id}")): write | {"opportunity_not_found"},
        ("post", show("{opportunity_id}")): write,
    }
    for (method, path), expected in codes.items():
        text = spec["paths"][path][method]["description"]
        documented = {code for code in write | {"opportunity_not_found"} if f"`{code}`" in text}
        assert documented == expected, (method, path)

    for path in (hide("{opportunity_id}"), show("{opportunity_id}")):
        (parameter,) = spec["paths"][path]["post"]["parameters"]
        assert parameter["name"] == "opportunity_id" and parameter["description"]
    search = {p["name"]: p for p in spec["paths"][SEARCH]["get"]["parameters"]}
    assert search["include_hidden"]["description"]

    schemas = spec["components"]["schemas"]
    for schema, field in (
        ("SearchItemOut", "hidden"),
        ("HiddenItemOut", "hidden_at"),
        ("HiddenListOut", "items"),
        ("RunOut", "hidden_eligible"),
    ):
        assert schemas[schema]["properties"][field]["description"], (schema, field)


def test_a_service_with_no_marks_store_answers_503_not_500(s):
    # An application that is connected only in part must say "not configured" (R3).
    service = EligibilityService(
        s.app.dependency_overrides[get_eligibility_service]()._store, today=lambda: TODAY
    )
    s.app.dependency_overrides[get_eligibility_service] = lambda: service
    for path in (hide("vision"), show("vision")):
        response = s.call("POST", path)
        assert response.status_code == 503 and error_code(response) == "not_configured"
