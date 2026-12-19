"""Login on PostgreSQL through the running application (WBS-1.1; Search Path).

The real routes, service, repository and tables. Only the account row is written by the test,
with a hash of the real password function.

    docker compose up -d --wait db
    cd backend
    SYNAPSEITU_TEST_POSTGRES=1 uv run --locked --all-groups python -m pytest
"""

from uuid import uuid4

from fastapi.testclient import TestClient
from postgres import drop_database, new_database, query, requires_postgres, url

from app.auth.passwords import hash_password
from app.auth.runtime import AuthSettings
from app.main import create_app

pytestmark = requires_postgres

UI = "http://localhost:3000"
BROWSER = {"Origin": UI, "X-Synapse-Request": "browser"}
PASSWORD = "a synthetic password 42"
SETTINGS = AuthSettings.from_env(
    {
        "AUTH_SIGNING_KEY": "k" * 32,
        "AUTH_ISSUER": "synapseitu",
        "AUTH_AUDIENCE": "synapseitu-api",
        "AUTH_BROWSER_ORIGIN": UI,
        "AUTH_LOCAL_DEVELOPMENT": "true",
    }
)


def test_a_student_logs_in_reads_the_identity_refreshes_and_logs_out():
    name = new_database()
    try:
        student = uuid4()
        query(
            name,
            "INSERT INTO users (id, email, name, password_hash, role, verified_at) "
            "VALUES ($1, 'elif@example.edu', 'Synthetic Student', $2, 'student', now())",
            student,
            hash_password(PASSWORD),
        )
        app = create_app(database_url=url(name), auth=SETTINGS)
        with TestClient(app, base_url="http://localhost:8000") as client:
            wrong = client.post(
                "/auth/sessions",
                json={"email": "elif@example.edu", "password": "not the password"},
                headers=BROWSER,
            )
            assert wrong.status_code == 401

            login = client.post(
                "/auth/sessions",
                json={"email": "elif@example.edu", "password": PASSWORD},
                headers=BROWSER,
            )
            assert login.status_code == 201, login.text
            first = login.json()
            session = {"X-Synapse-Session": first["session_id"]}

            def bearer(token: str) -> dict[str, str]:
                return {"Authorization": f"Bearer {token}"}

            me = client.get("/auth/sessions/me", headers=bearer(first["access_token"]))
            assert me.status_code == 200, me.text
            assert me.json()["id"] == str(student) and me.json()["role"] == "student"
            assert me.json()["verified"] is True

            # A protected route of another module accepts the same token: the answer is
            # no longer 401 (the eligibility search has no store in this branch: 503).
            search = client.get("/eligibility/opportunities", headers=bearer(first["access_token"]))
            assert search.status_code != 401, search.text

            refresh = client.post("/auth/sessions/refresh", headers={**BROWSER, **session})
            assert refresh.status_code == 200, refresh.text
            second = refresh.json()["access_token"]
            assert second != first["access_token"]
            # Only the newest access token of a session is valid.
            assert (
                client.get("/auth/sessions/me", headers=bearer(first["access_token"])).status_code
                == 401
            )
            assert client.get("/auth/sessions/me", headers=bearer(second)).status_code == 200

            logout = client.delete("/auth/sessions/current", headers={**BROWSER, **session})
            assert logout.status_code == 204, logout.text
            assert client.get("/auth/sessions/me", headers=bearer(second)).status_code == 401
    finally:
        drop_database(name)
