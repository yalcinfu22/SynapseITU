"""The candidate ranking of the running application on PostgreSQL (WBS-8.4, UC-11, FR-43).

``create_app`` builds the ranking from the real parts: the opportunity with its requirements
(WBS-5.1), the open applications (WBS-6.1), the switch in ``app_settings`` (WBS-2.2) and the
CV summary reader of the profile runtime (WBS-4.2). Only the model and the summaries are
scripted here.

    docker compose up -d --wait db
    cd backend
    SYNAPSEITU_TEST_POSTGRES=1 uv run --locked --all-groups python -m pytest
"""

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from ai_search_fakes import FakeSummaries
from fastapi.testclient import TestClient
from postgres import add_user, drop_database, new_database, query, requires_postgres, url

from app.ai import LLMGateway
from app.ai.config import LOOPBACK_OLLAMA_URL
from app.ai.llm import ChatReply
from app.auth.current_user import CurrentUser, authenticate
from app.main import create_app

pytestmark = requires_postgres

NOW = datetime.now(UTC)


class RankingLLM:
    """Scores each candidate by the skill in its summary, with that skill as evidence."""

    model = "fake-llm"

    def __init__(self, requirement_id: str) -> None:
        self.requirement_id = requirement_id
        self.prompts: list[str] = []

    async def complete(self, messages, schema) -> ChatReply:
        prompt = next(m["content"] for m in messages if m["role"] == "user")
        self.prompts.append(prompt)
        rankings = []
        for c in json.loads(prompt.split("Candidates:\n", 1)[1]):
            if "Python" in c["summary"]:
                evidence = [{"requirement_id": self.requirement_id, "phrase": "Python"}]
                rankings.append({"alias": c["alias"], "score": 90, "evidence": evidence})
            else:
                evidence = [{"requirement_id": "general", "phrase": "Java"}]
                rankings.append({"alias": c["alias"], "score": 20, "evidence": evidence})
        return ChatReply(json.dumps({"rankings": rankings}), 10, 5)


def person(database, role):
    user = CurrentUser(id=uuid4(), role=role, verified=True)
    add_user(database, user.id, role)
    query(database, "UPDATE users SET verified_at = now() WHERE id = $1", user.id)
    return user


def switch(database, on: bool):
    query(
        database,
        "INSERT INTO app_settings (key, value, updated_at) VALUES "
        "('ai_feature.candidate_ranking', $1::jsonb, now()) "
        "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
        json.dumps(on),
    )


def apply(database, opportunity, student, status, minutes_ago):
    application = uuid4()
    query(
        database,
        "INSERT INTO applications (id, opportunity_id, student_id, status, created_at, "
        "updated_at) VALUES ($1, $2, $3, $4, $5, $5)",
        application,
        opportunity,
        student.id,
        status,
        NOW - timedelta(minutes=minutes_ago),
    )
    return str(application)


@pytest.fixture
def world(monkeypatch):
    """An owner's open opportunity (skill Python) with four applications."""
    monkeypatch.setenv("LLM_BASE_URL", LOOPBACK_OLLAMA_URL)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    database = new_database()
    try:
        owner, other_owner = person(database, "owner"), person(database, "owner")
        python, java, no_cv, gone = (person(database, "student") for _ in range(4))
        institution, opportunity, requirement = uuid4(), uuid4(), uuid4()
        query(database, "INSERT INTO institutions (id, name) VALUES ($1, 'ITU')", institution)
        query(
            database,
            "INSERT INTO opportunities (id, owner_id, institution_id, title, description, "
            "deadline, status, created_at, published_at) "
            "VALUES ($1, $2, $3, 'Vision intern', 'Image work.', $4, 'open', $5, $5)",
            opportunity,
            owner.id,
            institution,
            NOW + timedelta(days=9),
            NOW,
        )
        query(
            database,
            "INSERT INTO opportunity_requirements (id, opportunity_id, position, rule_type, "
            "threshold) VALUES ($1, $2, 0, 'skill', $3::jsonb)",
            requirement,
            opportunity,
            json.dumps({"skill": "Python"}),
        )
        apps = {
            "java": apply(database, opportunity, java, "submitted", 30),
            "python": apply(database, opportunity, python, "under_review", 20),
            "no_cv": apply(database, opportunity, no_cv, "submitted", 10),
            "gone": apply(database, opportunity, gone, "withdrawn", 5),
        }
        app = create_app(database_url=url(database))
        llm = RankingLLM(str(requirement))
        app.state.candidate_ranking_service.gateway = LLMGateway(llm)
        current = {"user": owner}
        app.dependency_overrides[authenticate] = lambda: current["user"]
        with TestClient(app) as client:
            app.state.profile_runtime = SimpleNamespace(
                summary_reader=FakeSummaries(
                    {
                        str(python.id): '{"skills":["Python","PyTorch"],"interests":[]}',
                        str(java.id): '{"skills":["Java"],"interests":["web"]}',
                        str(gone.id): '{"skills":["Python"],"interests":[]}',
                    }
                )
            )
            yield SimpleNamespace(
                client=client,
                database=database,
                url=f"/opportunities/{opportunity}/candidate-ranking",
                apps=apps,
                llm=llm,
                current=current,
                other_owner=other_owner,
                owner=owner,
                python=python,
            )
    finally:
        drop_database(database)


def statuses(world):
    rows = query(world.database, "SELECT id, status FROM applications ORDER BY created_at")
    return [(str(r["id"]), r["status"]) for r in rows]


def test_the_owner_ranks_the_open_applications_without_changing_them(world):
    switch(world.database, True)
    before = statuses(world)

    response = world.client.post(world.url)

    assert response.status_code == 200
    body = response.json()
    assert (body["outcome"], body["mode"]) == ("ok", "llm")
    ranked = [(c["application_id"], c["score"], c["not_ranked"]) for c in body["candidates"]]
    # The withdrawn application is not ranked; the one without a CV summary is listed last.
    assert ranked == [
        (world.apps["python"], 90, None),
        (world.apps["java"], 20, None),
        (world.apps["no_cv"], None, "no_summary"),
    ]
    assert body["candidates"][0]["evidence"][0]["phrase"] == "Python"
    # The model got the summaries under aliases, never the ids.
    assert all(world.apps["python"] not in prompt for prompt in world.llm.prompts)
    assert statuses(world) == before


def test_the_switch_is_off_until_the_admin_turns_it_on(world):
    response = world.client.post(world.url)
    assert response.status_code == 200
    assert response.json()["outcome"] == "switch_off"
    assert world.llm.prompts == []


def test_only_the_owner_of_the_opportunity_ranks(world):
    switch(world.database, True)
    world.current["user"] = world.other_owner
    response = world.client.post(world.url)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "not_owner"


def test_an_unknown_opportunity_is_not_found(world):
    switch(world.database, True)
    response = world.client.post(f"/opportunities/{uuid4()}/candidate-ranking")
    assert response.status_code == 404
    response = world.client.post("/opportunities/not-a-uuid/candidate-ranking")
    assert response.status_code == 404


def test_with_a_model_that_is_not_local_nothing_is_sent(world, monkeypatch):
    # The switch is on and a summary is ready, but the CV summaries may go only to a local
    # model (WBS-4.2): the app does not build the ranking and answers 503.
    switch(world.database, True)
    monkeypatch.setenv("LLM_BASE_URL", "https://api.example.com/v1")
    app = create_app(database_url=url(world.database))
    assert app.state.candidate_ranking_service is None
    app.dependency_overrides[authenticate] = lambda: world.owner
    with TestClient(app) as client:
        app.state.profile_runtime = SimpleNamespace(
            summary_reader=FakeSummaries({str(world.python.id): '{"skills":["Python"]}'})
        )
        response = client.post(world.url)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "not_configured"
    assert world.llm.prompts == []
