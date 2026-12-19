"""The AI search of the running application on PostgreSQL (WBS-8.2, FR-37 to FR-39).

``create_app`` builds the search from the real parts: the eligibility service, the feature
switch and the credit parameters in ``app_settings`` (WBS-2.2), the monthly allowance
(WBS-11.1) and the CV summary reader of the profile runtime (WBS-3.1, WBS-4.2). Only the
models are scripted here.
"""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from ai_search_fakes import FakeSummaries
from fastapi.testclient import TestClient
from postgres import add_user, drop_database, new_database, query, requires_postgres, url

from app.ai_search.runtime import RuntimeCvSummaries
from app.auth.current_user import CurrentUser, authenticate
from app.main import create_app

pytestmark = requires_postgres

URL = "/ai-search/runs"
SUMMARY = '{"skills":["Python","PyTorch"],"interests":["computer vision"]}'


@pytest.fixture
def database():
    name = new_database()
    yield name
    drop_database(name)


def person(database, role):
    user = CurrentUser(id=uuid4(), role=role, verified=True)
    add_user(database, user.id, role)
    query(database, "UPDATE users SET verified_at = now() WHERE id = $1", user.id)
    return user


def setting(database, key, value):
    query(
        database,
        "INSERT INTO app_settings (key, value, updated_at) VALUES ($1, $2::jsonb, now()) "
        "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
        key,
        value,
    )


@pytest.fixture
def world(database, make_ranker):
    """A running app with an owner, a student with a profile and two open opportunities."""
    owner, student = person(database, "owner"), person(database, "student")
    institution = uuid4()
    query(database, "INSERT INTO institutions (id, name) VALUES ($1, 'Demo')", institution)
    query(database, "INSERT INTO student_profiles (user_id) VALUES ($1)", student.id)
    scripted = make_ranker()
    app = create_app(database_url=url(database), ai_ranker=scripted.ranker)
    current = {"user": owner}
    app.dependency_overrides[authenticate] = lambda: current["user"]
    with TestClient(app) as client:
        ids = [
            client.post(
                "/opportunities",
                json={
                    "title": title,
                    "description": "Lab work.",
                    "institution_id": str(institution),
                    "deadline": (datetime.now(UTC) + timedelta(days=9)).isoformat(),
                    "publish": True,
                },
            ).json()["id"]
            for title in ("Vision", "Robotics")
        ]
        scripted.llm.scores = {ids[0]: 40, ids[1]: 90}
        current["user"] = student
        yield SimpleNamespace(
            app=app, client=client, student=student, ids=ids, database=database, llm=scripted.llm
        )


def give_summary(world, text=SUMMARY):
    """The profile runtime is the source of the summary; here it has a scripted reader."""
    world.app.state.profile_runtime = SimpleNamespace(
        summary_reader=FakeSummaries({str(world.student.id): text})
    )


def run(world):
    return world.client.post(URL, json={"key": str(uuid4())})


def test_the_search_is_off_until_the_stored_switch_is_true(world):
    give_summary(world)
    assert run(world).json()["outcome"] == "switch_off"

    setting(world.database, "ai_feature.ai_search", "true")
    assert run(world).json()["outcome"] == "ok"


def test_without_a_profile_runtime_or_a_summary_the_answer_is_no_cv_summary(world):
    setting(world.database, "ai_feature.ai_search", "true")
    assert run(world).json()["outcome"] == "no_cv_summary"  # the runtime is off

    give_summary(world, text=None)
    assert run(world).json()["outcome"] == "no_cv_summary"
    assert world.client.get("/credits/ai-allowance").json()["remaining_runs"] > 0


def test_a_run_ranks_the_open_opportunities_and_uses_one_run_of_the_stored_limit(world):
    setting(world.database, "ai_feature.ai_search", "true")
    setting(world.database, "monthly_limit", "2")
    give_summary(world)

    body = run(world).json()
    assert body["outcome"] == "ok" and body["mode"] == "llm"
    assert [item["opportunity"]["id"] for item in body["items"]] == [world.ids[1], world.ids[0]]
    assert world.client.get("/credits/ai-allowance").json()["remaining_runs"] == 1
    used = query(
        world.database,
        "SELECT used_count FROM ai_monthly_usage WHERE user_id = $1",
        world.student.id,
    )
    assert [row["used_count"] for row in used] == [1]

    assert run(world).json()["outcome"] == "ok"
    assert run(world).json()["outcome"] == "limit_reached"


async def test_runtime_cv_summaries_reads_the_reader_of_the_running_profile_runtime():
    # The ids of students are UUIDs; the reader gives no summary for another text.
    student, other = str(uuid4()), str(uuid4())
    state = SimpleNamespace(profile_runtime=None)
    summaries = RuntimeCvSummaries(state)
    assert await summaries.text(student) is None

    state.profile_runtime = SimpleNamespace(summary_reader=FakeSummaries({student: SUMMARY}))
    assert await summaries.text(student) == SUMMARY
    assert await summaries.text(other) is None
