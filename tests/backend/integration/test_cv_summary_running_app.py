"""From an uploaded CV to Most Fitting in the running application (WBS-3.1, 4.2, 8.2).

The real parts on PostgreSQL: profile write, consent, upload, private storage, the summary
worker, the stored switches, the summary reader and the AI search. Scripted: the model
answers and the PDF text (the PDF parser has its own tests).
"""

import json
import time
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from postgres import add_user, drop_database, new_database, query, requires_postgres, url
from sqlalchemy import make_url
from test_cv_db_repository import PDF, SyntheticExtractor

from app.ai.config import AISettings
from app.ai.llm import LLMGateway
from app.auth.current_user import CurrentUser, authenticate
from app.credits.profile_runtime import bind_profile_reward
from app.cv_summary.local_backend import LOCAL_CV_BASE_URL, LocalCvChatBackend
from app.cv_summary.local_runtime import local_cv_summary_from_env
from app.cv_summary.service import CvSummaryService
from app.db import async_database_url
from app.main import create_app
from app.profiles.cv_consent import CvConsentPolicy
from app.profiles.cv_storage import STORAGE_ID_FILENAME
from app.profiles.runtime_config import ProfileRuntimeConfig

SUMMARY = {"skills": ["Python"], "interests": ["computer engineering"]}
PROFILE = {
    "education": [
        {
            "institution": "Synthetic University",
            "degree_level": "bachelor_student",
            "field": "Computer Engineering",
            "start_date": "2024-09-01",
        }
    ],
    "skills": ["Python"],
    "projects": [{"title": "Synthetic project", "description": "A PostgreSQL application"}],
    "interests": ["Software engineering"],
}


def setting(database, key, value):
    query(
        database,
        "INSERT INTO app_settings (key, value, updated_at) VALUES ($1, $2::jsonb, now()) "
        "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
        key,
        value,
    )


def local_model(seen: list[httpx.Request]) -> CvSummaryService:
    """The local-only generator with an offline transport in place of the model server."""

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        message = {"role": "assistant", "content": json.dumps(SUMMARY)}
        return httpx.Response(200, json={"choices": [{"message": message}], "usage": {}})

    settings = AISettings(llm_base_url=LOCAL_CV_BASE_URL, llm_model="local-model", llm_api_key="")
    backend = LocalCvChatBackend(settings, transport=httpx.MockTransport(answer))
    return CvSummaryService(LLMGateway(backend, timeout_s=10, max_retries=1))


@requires_postgres
def test_an_uploaded_cv_gets_a_summary_and_most_fitting_ranks_with_it(tmp_path, make_ranker):
    database = new_database()
    try:
        owner = CurrentUser(id=uuid4(), role="owner", verified=True)
        student = CurrentUser(id=uuid4(), role="student", verified=True)
        for user in (owner, student):
            add_user(database, user.id, user.role)
            query(database, "UPDATE users SET verified_at = now() WHERE id = $1", user.id)
        institution = uuid4()
        query(database, "INSERT INTO institutions (id, name) VALUES ($1, 'Demo')", institution)
        storage = tmp_path / "private-cv"
        storage.mkdir(mode=0o700)
        storage_id = uuid4()
        (storage / STORAGE_ID_FILENAME).write_bytes(str(storage_id).encode("ascii"))
        policy = CvConsentPolicy(revision="running-app-test", external_services=())
        requests: list[httpx.Request] = []
        app = create_app(
            database_url=url(database),
            profile_config=ProfileRuntimeConfig(
                database_url=make_url(async_database_url(url(database))),
                storage_root=storage,
                storage_id=storage_id,
                consent_policy=policy,
            ),
            profile_reward_factory=bind_profile_reward,
            cv_generator=local_model(requests),  # no cv_switches: the stored switches decide
            cv_extractor=SyntheticExtractor(),
            ai_ranker=make_ranker().ranker,
        )
        current = {"user": owner}
        app.dependency_overrides[authenticate] = lambda: current["user"]
        with TestClient(app) as client:
            created = client.post(
                "/opportunities",
                json={
                    "title": "Vision",
                    "description": "Lab work.",
                    "institution_id": str(institution),
                    "deadline": (datetime.now(UTC) + timedelta(days=9)).isoformat(),
                    "publish": True,
                },
            )
            assert created.status_code == 201, created.text
            current["user"] = student
            assert client.patch("/profiles/me", json=PROFILE).status_code == 200
            setting(database, "ai_feature.ai_search", "true")

            uploaded = client.post(
                "/profiles/me/cv",
                files={"file": ("synthetic-cv.pdf", PDF, "application/pdf")},
                data={"accepted": "true", "consent_version": policy.version},
            )
            assert uploaded.status_code == 201, uploaded.text
            # The summary switch is off: the worker sends nothing and the search has no summary.
            time.sleep(2)
            assert client.get("/profiles/me/cv/summary").json()["status"] == "pending"
            assert requests == []
            run = client.post("/ai-search/runs", json={"key": str(uuid4())})
            assert run.json()["outcome"] == "no_cv_summary"

            setting(database, "ai_feature.cv_summary", "true")
            deadline = time.monotonic() + 60
            body = client.get("/profiles/me/cv/summary").json()
            while body["status"] != "ready" and time.monotonic() < deadline:
                time.sleep(0.5)
                body = client.get("/profiles/me/cv/summary").json()
            assert body == {"status": "ready", "summary": SUMMARY}
            assert [str(r.url) for r in requests] == [LOCAL_CV_BASE_URL + "/chat/completions"]
            assert "authorization" not in requests[0].headers

            run = client.post("/ai-search/runs", json={"key": str(uuid4())}).json()
            assert run["outcome"] == "ok"
            assert [item["opportunity"]["title"] for item in run["items"]] == ["Vision"]
    finally:
        drop_database(database)


def test_no_generator_without_a_model_name():
    assert local_cv_summary_from_env({}) is None
    assert local_cv_summary_from_env({"CV_SUMMARY_MODEL": "  "}) is None


@pytest.mark.parametrize("services", [(), ("hosted-llm",)])
def test_the_generator_is_local_also_when_the_other_features_use_a_hosted_model(services):
    env = {
        "CV_SUMMARY_MODEL": "local-model",
        "CV_SUMMARY_TIMEOUT_SECONDS": "45",
        "LLM_BASE_URL": "https://hosted.example/v1",
        "LLM_API_KEY": "secret",
        "LLM_MODEL": "hosted-model",
    }
    service = local_cv_summary_from_env(env)
    settings = service.gateway.backend.settings

    assert type(service.gateway.backend) is LocalCvChatBackend
    assert (settings.llm_base_url, settings.llm_api_key) == (LOCAL_CV_BASE_URL, "")
    assert (settings.llm_model, settings.llm_timeout_s) == ("local-model", 45)
    assert service.allows_cv_processing(external_services=services) is (services == ())
