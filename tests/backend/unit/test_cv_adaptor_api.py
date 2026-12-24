"""HTTP contract regressions for the unmounted CV Adaptor router."""

from dataclasses import replace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.current_user import CurrentUser, authenticate
from app.cv_adaptor.api import RecordContext, create_cv_adaptor_router
from app.cv_adaptor.evidence import build_evidence
from app.cv_adaptor.execution import ExecutionOutcome, ExecutionResult
from app.cv_adaptor.models import AdaptationDraft
from app.cv_adaptor.repository import StoredAdaptation, SuggestionDecision
from app.cv_adaptor.workflow import PreflightOutcome, PreflightResult
from app.eligibility.models import Requirement
from app.errors import install_error_handlers


class FakeWorkflow:
    def __init__(self, context):
        self.context = context
        self.calls = []
        self.pdf_content = b"%PDF-1.7 synthetic fixture"
        self.result = ExecutionResult(
            ExecutionOutcome.COMPLETED,
            adaptation_id=context.record.id,
        )

    async def check(self, student, request):
        self.calls.append("check")
        return PreflightResult(
            PreflightOutcome.CONFIRMATION_REQUIRED,
            extra_run_cost=10,
            remaining_runs=0,
            credit_balance=20,
        )

    async def run(self, student, request):
        self.calls.append("run")
        return self.result

    async def read(self, student, adaptation_id):
        self.calls.append("read")
        return self.context

    async def decide(self, student, adaptation_id, ordinal, decision):
        self.calls.append("decide")

        self.context = replace(
            self.context,
            record=replace(
                self.context.record,
                decisions=(decision,),
            ),
        )

        return self.context

    async def original_pdf(
        self,
        student,
        adaptation_id,
        *,
        document_id,
        consent_version,
        source_digest,
    ):
        self.calls.append("original_pdf")

        assert student.id == self.context.record.student_id
        assert adaptation_id == self.context.record.id
        assert document_id == self.context.record.cv_document_id
        assert consent_version == self.context.record.consent_version
        assert source_digest == self.context.record.source_digest

        return self.pdf_content


@pytest.fixture
def case():
    student = CurrentUser(id=uuid4(), role="student", verified=True)
    cv_text = "Name: Synthetic Private Person\nSkills: Python\n"

    requirements = [
        Requirement(
            id="python",
            rule_type="skill",
            threshold={"skill": "Python"},
        )
    ]

    evidence = build_evidence(cv_text, requirements)

    draft = AdaptationDraft.model_validate(
        {
            "assessments": [
                {
                    "requirement_id": "python",
                    "status": "met",
                    "evidence_ids": ["ev-1"],
                }
            ],
            "suggestions": [
                {
                    "kind": "highlight",
                    "evidence_ids": ["ev-1"],
                }
            ],
        }
    )

    record = StoredAdaptation(
        id=uuid4(),
        student_id=student.id,
        cv_document_id=uuid4(),
        opportunity_id=uuid4(),
        credit_run_id=uuid4(),
        consent_version="a" * 64,
        source_digest=evidence.source_digest,
        requirements_digest=evidence.requirements_digest,
        draft=draft,
        decisions=(SuggestionDecision.PENDING,),
    )

    fake = FakeWorkflow(RecordContext(record, cv_text, requirements))

    app = FastAPI()
    install_error_handlers(app)

    app.dependency_overrides[authenticate] = lambda: student

    app.include_router(
        create_cv_adaptor_router(
            preflight=fake,
            execution=fake,
            records=fake,
        )
    )

    return app, TestClient(app), fake, student, record


def body(record):
    return {
        "opportunity_id": str(record.opportunity_id),
        "key": str(uuid4()),
    }


def test_preflight_does_not_generate(case):
    _, client, fake, _, record = case

    response = client.post("/cv-adaptations/preflight", json=body(record))

    assert response.status_code == 200
    assert response.json()["outcome"] == "confirmation_required"
    assert response.json()["extra_run_cost"] == 10
    assert fake.calls == ["check"]


def test_generate_returns_validated_record(case):
    _, client, fake, _, record = case

    response = client.post("/cv-adaptations", json=body(record))

    assert response.status_code == 201
    assert response.json()["id"] == str(record.id)
    assert response.headers["cache-control"] == "no-store"
    assert fake.calls == ["run", "read"]


def test_read_does_not_expose_internal_data(case):
    _, client, _, _, record = case

    response = client.get(f"/cv-adaptations/{record.id}")

    assert response.status_code == 200
    assert response.json()["evidence"] == {"ev-1": "Skills: Python"}

    assert "Synthetic Private Person" not in response.text
    assert "credit_run_id" not in response.json()
    assert "source_digest" not in response.json()
    assert "consent_version" not in response.json()


@pytest.mark.parametrize(
    "role,verified,suspended,status",
    [
        ("student", False, False, 403),
        ("student", True, True, 403),
        ("owner", True, False, 403),
        ("admin", True, False, 403),
    ],
)
def test_unauthorized_actor_never_dispatches(case, role, verified, suspended, status):
    app, client, fake, student, record = case

    app.dependency_overrides[authenticate] = lambda: replace(
        student,
        role=role,
        verified=verified,
        suspended=suspended,
    )

    assert client.post("/cv-adaptations", json=body(record)).status_code == status

    assert fake.calls == []


def test_anonymous_actor_never_dispatches(case):
    app, client, fake, _, record = case

    app.dependency_overrides[authenticate] = lambda: None

    assert client.post("/cv-adaptations", json=body(record)).status_code == 401

    assert fake.calls == []


def test_client_cannot_supply_cv_text(case):
    _, client, fake, _, record = case

    response = client.post(
        "/cv-adaptations",
        json={**body(record), "cv_text": "untrusted input"},
    )

    assert response.status_code == 422
    assert fake.calls == []


def test_confirmation_required_is_conflict(case):
    _, client, fake, _, record = case

    fake.result = ExecutionResult(
        ExecutionOutcome.NOT_ADMITTED,
        preflight=PreflightResult(
            PreflightOutcome.CONFIRMATION_REQUIRED,
            extra_run_cost=10,
        ),
    )

    response = client.post("/cv-adaptations", json=body(record))

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "confirmation_required"
    assert fake.calls == ["run"]


@pytest.mark.parametrize(
    "outcome",
    [ExecutionOutcome.IN_PROGRESS, ExecutionOutcome.CONTEXT_CHANGED],
)
def test_incomplete_execution_returns_conflict(case, outcome):
    _, client, fake, _, record = case

    fake.result = ExecutionResult(outcome)

    assert client.post("/cv-adaptations", json=body(record)).status_code == 409

    assert fake.calls == ["run"]


def test_foreign_record_is_not_returned(case):
    _, client, fake, _, record = case

    fake.context = replace(
        fake.context,
        record=replace(record, student_id=uuid4()),
    )

    response = client.get(f"/cv-adaptations/{record.id}")

    assert response.status_code == 404


def test_stale_record_is_not_returned(case):
    _, client, fake, _, record = case

    fake.context = replace(fake.context, cv_text="Skills: Java")

    response = client.get(f"/cv-adaptations/{record.id}")

    assert response.status_code == 409


def test_accept_suggestion(case):
    _, client, fake, _, record = case

    response = client.patch(
        f"/cv-adaptations/{record.id}/suggestions/0",
        json={"decision": "accepted"},
    )

    assert response.status_code == 200
    assert response.json()["decision"] == "accepted"
    assert fake.calls == ["decide"]


def test_invalid_decision_never_mutates(case):
    _, client, fake, _, record = case

    response = client.patch(
        f"/cv-adaptations/{record.id}/suggestions/0",
        json={"decision": "pending"},
    )

    assert response.status_code == 422
    assert fake.calls == []


@pytest.mark.parametrize(
    "decision",
    [SuggestionDecision.PENDING, SuggestionDecision.REJECTED],
)
def test_export_returns_unchanged_pdf(case, decision):
    _, client, fake, _, record = case

    fake.context = replace(
        fake.context,
        record=replace(record, decisions=(decision,)),
    )

    response = client.get(f"/cv-adaptations/{record.id}/export")

    assert response.status_code == 200
    assert response.content == fake.pdf_content
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["cache-control"] == "no-store"
    assert "original-cv.pdf" in response.headers["content-disposition"]
    assert fake.calls == ["read", "original_pdf"]


def test_accepted_export_preserves_highlight_and_escapes_content(case):
    _, client, fake, _, record = case

    cv_text = fake.context.cv_text + "\n<script>alert(1)</script>"

    evidence = build_evidence(cv_text, fake.context.requirements)

    fake.context = replace(
        fake.context,
        cv_text=cv_text,
        record=replace(
            record,
            source_digest=evidence.source_digest,
            decisions=(SuggestionDecision.ACCEPTED,),
        ),
    )

    response = client.get(f"/cv-adaptations/{record.id}/export")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "adapted-cv.html" in response.headers["content-disposition"]
    assert "<mark>Skills: Python</mark>" in response.text
    assert "<script>" not in response.text
    assert "&lt;script&gt;" in response.text
    assert fake.calls == ["read"]


@pytest.mark.parametrize(
    "original,status",
    [(None, 409), (b"invalid PDF", 503)],
)
def test_export_refuses_unavailable_original(case, original, status):
    _, client, fake, _, record = case

    fake.pdf_content = original

    response = client.get(f"/cv-adaptations/{record.id}/export")

    assert response.status_code == status


def test_export_refuses_foreign_record(case):
    _, client, fake, _, record = case

    fake.context = replace(
        fake.context,
        record=replace(record, student_id=uuid4()),
    )

    response = client.get(f"/cv-adaptations/{record.id}/export")

    assert response.status_code == 404
    assert fake.calls == ["read"]


def test_export_refuses_changed_context(case):
    _, client, fake, _, record = case

    fake.context = replace(fake.context, cv_text="Skills: Java")

    response = client.get(f"/cv-adaptations/{record.id}/export")

    assert response.status_code == 409
    assert fake.calls == ["read"]


def test_export_requires_authentication(case):
    app, client, fake, _, record = case

    app.dependency_overrides[authenticate] = lambda: None

    response = client.get(f"/cv-adaptations/{record.id}/export")

    assert response.status_code == 401
    assert fake.calls == []
