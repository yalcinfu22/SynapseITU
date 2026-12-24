"""PostgreSQL regressions for the CV Adaptor migration candidate."""

import asyncio
import json
import subprocess
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import asyncpg
import pytest
from postgres import drop_database, new_database, requires_postgres, url

from app.ai.llm import LLMGateway
from app.ai.testing import FakeLLM
from app.auth.current_user import CurrentUser
from app.credits.cv_runs import CVRunCredits
from app.credits.ledger import CreditError, InsufficientCredits
from app.credits.service import CreditSettings, PostgresCredits
from app.cv_adaptor.claims import (
    expired_claims,
    mark_dispatched,
    read_claim,
    remove_terminal_claim,
    save_claim,
)
from app.cv_adaptor.context_store import PostgresContextSource
from app.cv_adaptor.evidence import build_evidence
from app.cv_adaptor.execution import (
    AdmissionReply,
    CvAdaptorExecution,
    ExecutionOutcome,
    RequestIdentity,
    RunClaim,
)
from app.cv_adaptor.export import render_adapted_html
from app.cv_adaptor.models import AdaptationDraft
from app.cv_adaptor.postgres import PostgresRunStore, RunContext
from app.cv_adaptor.repository import (
    SuggestionDecision,
    decide_suggestion,
    get_adaptation,
    insert_adaptation,
)
from app.cv_adaptor.service import AdaptationResult, CvAdaptorService
from app.cv_adaptor.workflow import AdaptationRequest, CvAdaptorPreflight, PreflightOutcome
from app.db import Database, create_engine
from app.eligibility.models import Requirement
from app.profiles.cv_consent import CvConsentPolicy
from app.profiles.cv_storage import LocalPrivateCvStorage

pytestmark = requires_postgres

ROOT = Path(__file__).resolve().parents[3]
MIGRATIONS = ROOT / "backend" / "migrations"

CREDITS = "7bcd600bf9a7d5ea9826d8fc1806962a7e091439"
PROFILES = "0acd53c1eecdf1febcc0e1e5abec3e85a5d3adb5"

DIGEST = "a" * 64


def dependency_sql(name, revision):
    path = MIGRATIONS / name

    if path.exists():
        return path.read_text(encoding="utf-8")

    return subprocess.check_output(
        ["git", "show", f"{revision}:backend/migrations/{name}"],
        cwd=ROOT,
    ).decode("utf-8")


@pytest.fixture(scope="module")
def database():
    name = new_database("002")

    async def prepare():
        connection = await asyncpg.connect(url(name))

        try:
            async with connection.transaction():
                for filename, revision in (
                    ("cv_profiles.up.sql", PROFILES),
                    ("admin-settings-audit.up.sql", PROFILES),
                    ("credit_allowance.up.sql", CREDITS),
                    ("allowance_reservation_lease.up.sql", CREDITS),
                    ("credit_ledger.up.sql", CREDITS),
                ):
                    await connection.execute(dependency_sql(filename, revision))

                await connection.execute(
                    (MIGRATIONS / "cv_adaptations.up.sql").read_text(encoding="utf-8")
                )
                # The opportunity repository reads the details of an opportunity (#268).
                await connection.execute(
                    (MIGRATIONS / "opportunity_details.up.sql").read_text(encoding="utf-8")
                )
        finally:
            await connection.close()

    try:
        asyncio.run(prepare())
        yield name
    finally:
        drop_database(name)


@pytest.fixture
async def connection(database):
    conn = await asyncpg.connect(url(database))

    try:
        yield conn
    finally:
        await conn.close()


async def create_student(connection):
    student, document, run = uuid4(), uuid4(), uuid4()

    await connection.execute(
        """
        INSERT INTO users
            (id, email, name, password_hash, role, verified_at)
        VALUES ($1, $2, 'Test Student', 'fixture-hash', 'student', now())
        """,
        student,
        f"{student}@example.test",
    )

    await connection.execute(
        "INSERT INTO student_profiles (user_id) VALUES ($1)",
        student,
    )

    await connection.execute(
        """
        INSERT INTO cv_documents
            (id, user_id, storage_key, size_bytes,
             consent_version, consented_at, uploaded_at)
        VALUES ($1, $2, $3, 1000, $4, now(), now())
        """,
        document,
        student,
        uuid4(),
        DIGEST,
    )

    await connection.execute(
        """
        INSERT INTO credit_cv_runs
            (id, user_id, request_key, cost, state)
        VALUES ($1, $2, $3, 0, 'succeeded')
        """,
        run,
        student,
        str(uuid4()),
    )

    return student, document, run


@pytest.fixture
async def records(connection):
    student, document, run = await create_student(connection)
    institution, opportunity = uuid4(), uuid4()

    await connection.execute(
        "INSERT INTO institutions (id, name) VALUES ($1, 'Test University')",
        institution,
    )

    await connection.execute(
        """
        INSERT INTO opportunities
            (id, institution_id, title, description, deadline, status, published_at)
        VALUES
            ($1, $2, 'Research position', 'Python',
             now() + interval '7 days', 'open', now())
        """,
        opportunity,
        institution,
    )

    return student, document, run, opportunity


async def save(connection, records, *, assessments=None):
    student, document, run, opportunity = records
    adaptation = uuid4()

    if assessments is None:
        assessments = '[{"requirement_id":"python","status":"met","evidence_ids":["ev-1"]}]'

    await connection.execute(
        """
        INSERT INTO cv_adaptations
            (id, student_id, cv_document_id, opportunity_id,
             credit_run_id, consent_version, source_digest,
             requirements_digest, assessments)
        VALUES ($1, $2, $3, $4, $5, $6, $6, $6, $7::jsonb)
        """,
        adaptation,
        student,
        document,
        opportunity,
        run,
        DIGEST,
        assessments,
    )

    return adaptation


async def add_suggestion(connection, adaptation):
    await connection.execute(
        """
        INSERT INTO cv_suggestions (adaptation_id, ordinal, payload)
        VALUES ($1, 0, '{"kind":"highlight","evidence_ids":["ev-1"]}')
        """,
        adaptation,
    )


async def test_suggestion_decision_defaults_to_pending(connection, records):
    adaptation = await save(connection, records)
    await add_suggestion(connection, adaptation)

    assert (
        await connection.fetchval(
            "SELECT decision FROM cv_suggestions WHERE adaptation_id = $1",
            adaptation,
        )
        == "pending"
    )

    await connection.execute(
        """
        UPDATE cv_suggestions SET decision = 'accepted'
        WHERE adaptation_id = $1 AND ordinal = 0
        """,
        adaptation,
    )

    assert (
        await connection.fetchval(
            "SELECT decision FROM cv_suggestions WHERE adaptation_id = $1",
            adaptation,
        )
        == "accepted"
    )


async def test_cv_cannot_belong_to_another_student(connection, records):
    student, _, run, opportunity = records
    _, foreign_document, _ = await create_student(connection)

    with pytest.raises(asyncpg.ForeignKeyViolationError):
        await save(
            connection,
            (student, foreign_document, run, opportunity),
        )


async def test_credit_run_cannot_belong_to_another_student(connection, records):
    student, document, _, opportunity = records
    _, _, foreign_run = await create_student(connection)

    with pytest.raises(asyncpg.ForeignKeyViolationError):
        async with connection.transaction():
            await save(
                connection,
                (student, document, foreign_run, opportunity),
            )


async def test_credit_run_cannot_create_two_adaptations(connection, records):
    await save(connection, records)

    with pytest.raises(asyncpg.UniqueViolationError):
        await save(connection, records)


@pytest.mark.parametrize("payload", ["{}", "[]", "null", '"invalid"'])
async def test_invalid_assessment_payload(connection, records, payload):
    with pytest.raises(asyncpg.CheckViolationError):
        await save(connection, records, assessments=payload)


async def test_invalid_suggestion_decision(connection, records):
    adaptation = await save(connection, records)
    await add_suggestion(connection, adaptation)

    with pytest.raises(asyncpg.CheckViolationError):
        await connection.execute(
            """
            UPDATE cv_suggestions SET decision = 'invalid'
            WHERE adaptation_id = $1
            """,
            adaptation,
        )


@pytest.mark.parametrize(
    "parent",
    ["cv_documents", "credit_cv_runs", "student_profiles", "opportunities"],
)
async def test_parent_erasure_removes_adaptation_and_suggestions(connection, records, parent):
    adaptation = await save(connection, records)
    await add_suggestion(connection, adaptation)

    student, document, run, opportunity = records

    commands = {
        "cv_documents": ("DELETE FROM cv_documents WHERE id = $1", document),
        "credit_cv_runs": ("DELETE FROM credit_cv_runs WHERE id = $1", run),
        "student_profiles": (
            "DELETE FROM student_profiles WHERE user_id = $1",
            student,
        ),
        "opportunities": ("DELETE FROM opportunities WHERE id = $1", opportunity),
    }

    statement, identity = commands[parent]
    await connection.execute(statement, identity)

    assert (
        await connection.fetchval(
            "SELECT count(*) FROM cv_adaptations WHERE id = $1",
            adaptation,
        )
        == 0
    )

    assert (
        await connection.fetchval(
            "SELECT count(*) FROM cv_suggestions WHERE adaptation_id = $1",
            adaptation,
        )
        == 0
    )


async def test_migration_round_trip(connection):
    transaction = connection.transaction()
    await transaction.start()

    try:
        await connection.execute(
            (MIGRATIONS / "cv_adaptations.down.sql").read_text(encoding="utf-8")
        )

        assert await connection.fetchval("SELECT to_regclass('cv_adaptations')") is None

        assert await connection.fetchval("SELECT to_regclass('cv_suggestions')") is None

        await connection.execute((MIGRATIONS / "cv_adaptations.up.sql").read_text(encoding="utf-8"))

        assert await connection.fetchval("SELECT to_regclass('cv_adaptations') IS NOT NULL")

        assert await connection.fetchval("SELECT to_regclass('cv_suggestions') IS NOT NULL")

    finally:
        await transaction.rollback()


@pytest.fixture
async def repository_case(connection, records):
    student, document, run, opportunity = records
    key = uuid4()

    await connection.execute(
        """
        UPDATE credit_cv_runs
        SET state = 'reserved', request_key = $2
        WHERE id = $1
        """,
        run,
        str(key),
    )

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

    claim = RunClaim(
        identity=RequestIdentity(student, key, opportunity),
        run_id=run,
        cv_document_id=document,
        consent_version=DIGEST,
        requirements_digest=evidence.requirements_digest,
    )

    return claim, AdaptationResult(draft, evidence), cv_text, requirements


async def complete_record(connection, claim, generated):
    # Synthetic settlement for testing transaction composition only.
    # This is not a production credit-settlement implementation.
    async with connection.transaction():
        adaptation_id = await insert_adaptation(connection, claim, generated)

        assert adaptation_id is not None

        assert await get_adaptation(connection, claim.identity.student_id, adaptation_id) is None

        await connection.execute(
            "UPDATE credit_cv_runs SET state = 'succeeded' WHERE id = $1",
            claim.run_id,
        )

    return adaptation_id


async def test_repository_round_trip(connection, repository_case):
    claim, generated, cv_text, requirements = repository_case

    adaptation_id = await complete_record(connection, claim, generated)

    record = await get_adaptation(connection, claim.identity.student_id, adaptation_id)

    assert record is not None
    assert record.draft == generated.draft
    assert record.decisions == (SuggestionDecision.PENDING,)
    assert record.restore(cv_text, requirements) == generated

    stored = await connection.fetchval(
        "SELECT to_jsonb(a)::text FROM cv_adaptations AS a WHERE id = $1",
        adaptation_id,
    )

    assert "Synthetic Private Person" not in stored
    assert "Skills: Python" not in stored


async def test_repository_rejects_foreign_reader(connection, repository_case):
    claim, generated, _, _ = repository_case
    adaptation_id = await complete_record(connection, claim, generated)

    other_student, _, _ = await create_student(connection)

    assert await get_adaptation(connection, other_student, adaptation_id) is None


async def test_repository_requires_transaction(connection, repository_case):
    claim, generated, _, _ = repository_case

    with pytest.raises(RuntimeError, match="require a transaction"):
        await insert_adaptation(connection, claim, generated)


async def test_repository_rolls_back_with_settlement(connection, repository_case):
    claim, generated, _, _ = repository_case

    with pytest.raises(RuntimeError, match="synthetic settlement failure"):
        async with connection.transaction():
            assert await insert_adaptation(connection, claim, generated)
            raise RuntimeError("synthetic settlement failure")

    assert (
        await connection.fetchval(
            "SELECT count(*) FROM cv_adaptations WHERE credit_run_id = $1",
            claim.run_id,
        )
        == 0
    )

    assert (
        await connection.fetchval(
            "SELECT state FROM credit_cv_runs WHERE id = $1",
            claim.run_id,
        )
        == "reserved"
    )


async def test_repository_refuses_changed_consent(connection, repository_case):
    claim, generated, _, _ = repository_case

    await connection.execute(
        "UPDATE cv_documents SET consent_version = $2 WHERE id = $1",
        claim.cv_document_id,
        "b" * 64,
    )

    async with connection.transaction():
        assert await insert_adaptation(connection, claim, generated) is None


async def test_repository_restore_rejects_changed_cv(connection, repository_case):
    claim, generated, _, requirements = repository_case

    adaptation_id = await complete_record(connection, claim, generated)

    record = await get_adaptation(connection, claim.identity.student_id, adaptation_id)

    assert record is not None

    with pytest.raises(ValueError, match="context has changed"):
        record.restore("Skills: Java", requirements)


async def choose(
    connection,
    claim,
    adaptation_id,
    cv_text,
    requirements,
    *,
    ordinal=0,
    decision=SuggestionDecision.ACCEPTED,
    student_id=None,
):
    async with connection.transaction():
        return await decide_suggestion(
            connection,
            student_id or claim.identity.student_id,
            adaptation_id,
            ordinal,
            decision,
            cv_document_id=claim.cv_document_id,
            current_consent_version=claim.consent_version,
            cv_text=cv_text,
            requirements=requirements,
        )


async def test_decision_accept_and_reject(connection, repository_case):
    claim, generated, cv_text, requirements = repository_case
    adaptation_id = await complete_record(connection, claim, generated)

    accepted = await choose(connection, claim, adaptation_id, cv_text, requirements)

    assert accepted.decisions == (SuggestionDecision.ACCEPTED,)

    rejected = await choose(
        connection,
        claim,
        adaptation_id,
        cv_text,
        requirements,
        decision=SuggestionDecision.REJECTED,
    )

    assert rejected.decisions == (SuggestionDecision.REJECTED,)

    stored = await get_adaptation(connection, claim.identity.student_id, adaptation_id)

    assert stored.decisions == (SuggestionDecision.REJECTED,)


async def test_shared_line_decisions_persist_and_export_independently(connection, repository_case):
    claim, generated, _, requirements = repository_case
    cv_text = "Skills: Python, SQL"
    requirements = [
        *requirements,
        Requirement(id="sql", rule_type="skill", threshold={"skill": "SQL"}),
    ]
    evidence = build_evidence(cv_text, requirements)
    claim = replace(claim, requirements_digest=evidence.requirements_digest)
    data = generated.draft.model_dump()
    data["assessments"].append({"requirement_id": "sql", "status": "met", "evidence_ids": ["ev-2"]})
    data["suggestions"].append({"kind": "highlight", "evidence_ids": ["ev-2"]})
    result = AdaptationResult(AdaptationDraft.model_validate(data), evidence)
    adaptation_id = await complete_record(connection, claim, result)

    first = await choose(connection, claim, adaptation_id, cv_text, requirements)
    assert first.decisions == (SuggestionDecision.ACCEPTED, SuggestionDecision.PENDING)
    await choose(
        connection,
        claim,
        adaptation_id,
        cv_text,
        requirements,
        ordinal=1,
        decision=SuggestionDecision.REJECTED,
    )
    saved = await get_adaptation(connection, claim.identity.student_id, adaptation_id)
    assert saved.decisions == (SuggestionDecision.ACCEPTED, SuggestionDecision.REJECTED)
    assert b"Skills: <mark>Python</mark>, SQL" in render_adapted_html(saved, cv_text, requirements)

    both = await choose(connection, claim, adaptation_id, cv_text, requirements, ordinal=1)
    assert b"<mark>Skills: Python, SQL</mark>" in render_adapted_html(both, cv_text, requirements)


async def test_decision_refuses_foreign_student(connection, repository_case):
    claim, generated, cv_text, requirements = repository_case
    adaptation_id = await complete_record(connection, claim, generated)

    other_student, _, _ = await create_student(connection)

    assert (
        await choose(
            connection,
            claim,
            adaptation_id,
            cv_text,
            requirements,
            student_id=other_student,
        )
        is None
    )

    stored = await get_adaptation(connection, claim.identity.student_id, adaptation_id)

    assert stored.decisions == (SuggestionDecision.PENDING,)


@pytest.mark.parametrize("ordinal", [-1, 1, True])
async def test_decision_rejects_invalid_ordinal(connection, repository_case, ordinal):
    claim, generated, cv_text, requirements = repository_case
    adaptation_id = await complete_record(connection, claim, generated)

    with pytest.raises(ValueError, match="Invalid suggestion index"):
        await choose(
            connection,
            claim,
            adaptation_id,
            cv_text,
            requirements,
            ordinal=ordinal,
        )


async def test_decision_refuses_changed_source(connection, repository_case):
    claim, generated, _, requirements = repository_case
    adaptation_id = await complete_record(connection, claim, generated)

    with pytest.raises(ValueError, match="context has changed"):
        await choose(
            connection,
            claim,
            adaptation_id,
            "Skills: Java",
            requirements,
        )

    stored = await get_adaptation(connection, claim.identity.student_id, adaptation_id)

    assert stored.decisions == (SuggestionDecision.PENDING,)


async def test_decision_refuses_pending_reset(connection, repository_case):
    claim, generated, cv_text, requirements = repository_case
    adaptation_id = await complete_record(connection, claim, generated)

    with pytest.raises(ValueError, match="Invalid suggestion decision"):
        await choose(
            connection,
            claim,
            adaptation_id,
            cv_text,
            requirements,
            decision=SuggestionDecision.PENDING,
        )


async def test_decision_rollback(connection, repository_case):
    claim, generated, cv_text, requirements = repository_case
    adaptation_id = await complete_record(connection, claim, generated)

    with pytest.raises(RuntimeError, match="synthetic rollback"):
        async with connection.transaction():
            await choose(connection, claim, adaptation_id, cv_text, requirements)

            raise RuntimeError("synthetic rollback")

    stored = await get_adaptation(connection, claim.identity.student_id, adaptation_id)

    assert stored.decisions == (SuggestionDecision.PENDING,)


async def test_decision_conflicting_reorders(connection, repository_case):
    claim, _, _, _ = repository_case

    cv_text = (
        "Name: Synthetic Student\n\n"
        "Education\nDegree: bachelor\n\n"
        "Skills\nSkills: Python\n\n"
        "Languages\nLanguage: en B2"
    )

    requirements = [
        Requirement(
            id="req-python",
            rule_type="skill",
            threshold={"skill": "Python"},
        ),
        Requirement(
            id="req-english",
            rule_type="language",
            threshold={"code": "en", "min": "B2"},
            must_have=False,
        ),
    ]

    evidence = build_evidence(cv_text, requirements)

    generated = AdaptationResult(
        AdaptationDraft.model_validate(
            {
                "assessments": [
                    {
                        "requirement_id": "req-python",
                        "status": "met",
                        "evidence_ids": ["ev-2"],
                    },
                    {
                        "requirement_id": "req-english",
                        "status": "met",
                        "evidence_ids": ["ev-3"],
                    },
                ],
                "suggestions": [
                    {
                        "kind": "reorder_section",
                        "evidence_ids": ["ev-2"],
                    },
                    {
                        "kind": "reorder_section",
                        "evidence_ids": ["ev-3"],
                    },
                ],
            }
        ),
        evidence,
    )

    claim = RunClaim(
        identity=claim.identity,
        run_id=claim.run_id,
        cv_document_id=claim.cv_document_id,
        consent_version=claim.consent_version,
        requirements_digest=evidence.requirements_digest,
    )

    adaptation_id = await complete_record(connection, claim, generated)

    await choose(connection, claim, adaptation_id, cv_text, requirements)

    with pytest.raises(ValueError, match="Conflicting section"):
        await choose(
            connection,
            claim,
            adaptation_id,
            cv_text,
            requirements,
            ordinal=1,
        )

    stored = await get_adaptation(connection, claim.identity.student_id, adaptation_id)

    assert stored.decisions == (
        SuggestionDecision.ACCEPTED,
        SuggestionDecision.PENDING,
    )


async def real_credit_claim(connection, repository_case, *, monthly_limit=0):
    claim, generated, _, _ = repository_case

    policy = CreditSettings(monthly_limit=monthly_limit)

    credits = PostgresCredits(
        connection,
        SimpleNamespace(credit_parameters=AsyncMock(return_value=policy)),
    )

    runs = CVRunCredits(credits)
    identity = replace(claim.identity, key=uuid4())

    async with connection.transaction():
        await credits.reward_profile(
            connection,
            policy=policy,
            user_id=identity.student_id,
        )

        run_id = await runs.reserve_in_transaction(
            connection,
            identity.student_id,
            str(identity.key),
            settings=policy,
            confirmed_cost=10,
        )

    return (
        runs,
        credits,
        replace(claim, identity=identity, run_id=run_id),
        generated,
    )


async def test_real_paid_adaptation_settles_atomically(connection, repository_case):
    runs, credits, claim, generated = await real_credit_claim(connection, repository_case)

    assert await credits.balance(str(claim.identity.student_id)) == 0

    async with connection.transaction():
        adaptation_id = await insert_adaptation(connection, claim, generated)

        assert adaptation_id is not None

        assert (
            await runs.finish_in_transaction(connection, claim.run_id, succeeded=True)
            == "succeeded"
        )

    assert await get_adaptation(connection, claim.identity.student_id, adaptation_id) is not None

    assert (
        await connection.fetchval(
            "SELECT state FROM credit_cv_runs WHERE id = $1",
            claim.run_id,
        )
        == "succeeded"
    )

    assert (
        await connection.fetchval(
            """
        SELECT count(*) FROM credit_transactions
        WHERE event_key = $1 AND kind = 'cv_charge'
        """,
            f"cv-finish:{claim.run_id}",
        )
        == 1
    )


async def test_real_paid_settlement_rolls_back_with_adaptation(connection, repository_case):
    runs, credits, claim, generated = await real_credit_claim(connection, repository_case)

    with pytest.raises(RuntimeError, match="synthetic completion failure"):
        async with connection.transaction():
            assert await insert_adaptation(connection, claim, generated)

            assert (
                await runs.finish_in_transaction(connection, claim.run_id, succeeded=True)
                == "succeeded"
            )

            raise RuntimeError("synthetic completion failure")

    assert (
        await connection.fetchval(
            "SELECT state FROM credit_cv_runs WHERE id = $1",
            claim.run_id,
        )
        == "reserved"
    )

    assert (
        await connection.fetchval(
            "SELECT count(*) FROM cv_adaptations WHERE credit_run_id = $1",
            claim.run_id,
        )
        == 0
    )

    assert (
        await connection.fetchval(
            "SELECT count(*) FROM credit_transactions WHERE event_key = $1",
            f"cv-finish:{claim.run_id}",
        )
        == 0
    )

    async with connection.transaction():
        for _ in range(2):
            assert (
                await runs.finish_in_transaction(connection, claim.run_id, succeeded=False)
                == "failed"
            )

    assert await credits.balance(str(claim.identity.student_id)) == 10

    assert (
        await connection.fetchval(
            """
        SELECT count(*) FROM credit_transactions
        WHERE event_key = $1 AND kind = 'cv_refund'
        """,
            f"cv-finish:{claim.run_id}",
        )
        == 1
    )


async def test_real_ordinary_adaptation_settles_quota(connection, repository_case):
    runs, credits, claim, generated = await real_credit_claim(
        connection, repository_case, monthly_limit=1
    )

    assert await credits.balance(str(claim.identity.student_id)) == 10

    async with connection.transaction():
        assert await insert_adaptation(connection, claim, generated)

        assert (
            await runs.finish_in_transaction(connection, claim.run_id, succeeded=True)
            == "succeeded"
        )

    assert (
        await connection.fetchval(
            "SELECT used_count FROM ai_monthly_usage WHERE user_id = $1",
            claim.identity.student_id,
        )
        == 1
    )

    assert (
        await connection.fetchval(
            "SELECT reserved_count FROM ai_monthly_usage WHERE user_id = $1",
            claim.identity.student_id,
        )
        == 0
    )

    assert await credits.balance(str(claim.identity.student_id)) == 10


async def test_real_reservation_failure_leaves_no_partial_writes(connection, repository_case):
    claim, _, _, _ = repository_case
    policy = CreditSettings(monthly_limit=0)
    key = str(uuid4())

    credits = PostgresCredits(
        connection,
        SimpleNamespace(credit_parameters=AsyncMock(return_value=policy)),
    )

    runs = CVRunCredits(credits)

    async with connection.transaction():
        with pytest.raises(InsufficientCredits):
            await runs.reserve_in_transaction(
                connection,
                claim.identity.student_id,
                key,
                settings=policy,
                confirmed_cost=10,
            )

        assert (
            await connection.fetchval(
                "SELECT count(*) FROM credit_cv_runs WHERE request_key = $1",
                key,
            )
            == 0
        )

        assert (
            await connection.fetchval(
                "SELECT count(*) FROM credit_accounts WHERE user_id = $1",
                claim.identity.student_id,
            )
            == 0
        )


async def test_real_credit_writes_require_transaction(connection, repository_case):
    claim, _, _, _ = repository_case
    policy = CreditSettings()

    credits = PostgresCredits(
        connection,
        SimpleNamespace(credit_parameters=AsyncMock(return_value=policy)),
    )

    runs = CVRunCredits(credits)

    with pytest.raises(CreditError, match="requires a transaction"):
        await runs.reserve_in_transaction(
            connection,
            claim.identity.student_id,
            str(uuid4()),
            settings=policy,
            confirmed_cost=None,
        )

    with pytest.raises(CreditError, match="requires a transaction"):
        await runs.finish_in_transaction(
            connection,
            claim.run_id,
            succeeded=True,
        )


async def test_durable_claim_round_trip(connection, repository_case):
    claim, _, _, _ = repository_case

    async with connection.transaction():
        assert await save_claim(connection, claim)
        assert not await save_claim(connection, claim)

    snapshot = await read_claim(connection, claim.run_id)

    assert snapshot is not None
    assert snapshot.claim == claim
    assert not snapshot.dispatched
    assert not snapshot.expired


async def test_durable_claim_dispatches_only_once(connection, repository_case):
    claim, _, _, _ = repository_case

    async with connection.transaction():
        assert await save_claim(connection, claim)
        assert await mark_dispatched(connection, claim)
        assert not await mark_dispatched(connection, claim)

    snapshot = await read_claim(connection, claim.run_id)

    assert snapshot.dispatched


async def test_mismatched_claim_cannot_dispatch(connection, repository_case):
    claim, _, _, _ = repository_case

    async with connection.transaction():
        assert await save_claim(connection, claim)

        wrong = replace(claim, requirements_digest="b" * 64)

        assert not await mark_dispatched(connection, wrong)

    assert not (await read_claim(connection, claim.run_id)).dispatched


async def test_expired_claim_cannot_dispatch(connection, repository_case):
    claim, _, _, _ = repository_case

    async with connection.transaction():
        assert await save_claim(connection, claim)

        await connection.execute(
            """
            UPDATE cv_adaptor_claims
            SET admitted_at = now() - interval '10 minutes',
                lease_until = now() - interval '1 minute'
            WHERE run_id = $1
            """,
            claim.run_id,
        )

        assert not await mark_dispatched(connection, claim)

    assert (await read_claim(connection, claim.run_id)).expired
    assert claim.run_id in await expired_claims(connection)


async def test_reserved_claim_cannot_be_discarded(connection, repository_case):
    claim, _, _, _ = repository_case

    async with connection.transaction():
        assert await save_claim(connection, claim)
        assert not await remove_terminal_claim(connection, claim.run_id)

    assert await read_claim(connection, claim.run_id) is not None


async def test_claim_survives_cv_deletion_until_real_refund(connection, repository_case):
    runs, credits, claim, _ = await real_credit_claim(connection, repository_case)

    async with connection.transaction():
        assert await save_claim(connection, claim)

    await connection.execute(
        "DELETE FROM cv_documents WHERE id = $1",
        claim.cv_document_id,
    )

    assert await read_claim(connection, claim.run_id) is not None

    async with connection.transaction():
        assert (
            await runs.finish_in_transaction(connection, claim.run_id, succeeded=False) == "failed"
        )

        assert await remove_terminal_claim(connection, claim.run_id)

    assert await read_claim(connection, claim.run_id) is None
    assert await credits.balance(str(claim.identity.student_id)) == 10


async def test_claim_writes_require_transaction(connection, repository_case):
    claim, _, _, _ = repository_case

    with pytest.raises(RuntimeError, match="require a transaction"):
        await save_claim(connection, claim)


@pytest.fixture
async def execution_store(connection, repository_case):
    original, generated, cv_text, requirements = repository_case
    policy = CreditSettings(monthly_limit=0)

    credits = PostgresCredits(
        connection,
        SimpleNamespace(credit_parameters=AsyncMock(return_value=policy)),
    )

    async with connection.transaction():
        await credits.reward_profile(
            connection, policy=policy, user_id=original.identity.student_id
        )

    @asynccontextmanager
    async def transaction():
        async with connection.transaction():
            yield connection

    context = RunContext(
        original.cv_document_id,
        original.consent_version,
        tuple(requirements),
    )

    contexts = SimpleNamespace(
        policy=AsyncMock(return_value=policy),
        current=AsyncMock(return_value=context),
        read_text=AsyncMock(return_value=cv_text),
    )

    store = PostgresRunStore(transaction, contexts, CVRunCredits(credits))

    return (
        store,
        contexts,
        credits,
        replace(original.identity, key=uuid4()),
        generated,
    )


async def test_transactional_execution_and_replay(execution_store):
    store, _, credits, identity, generated = execution_store

    provider = FakeLLM([generated.draft.model_dump_json()])
    service = CvAdaptorExecution(
        store=store,
        generator=CvAdaptorService(LLMGateway(provider, max_retries=0)),
    )
    student = CurrentUser(id=identity.student_id, role="student", verified=True)
    request = AdaptationRequest(
        opportunity_id=identity.opportunity_id,
        key=identity.key,
        confirmed_cost=10,
    )

    first = await service.run(student, request)
    assert first.outcome == ExecutionOutcome.COMPLETED
    assert first.adaptation_id is not None
    assert await credits.balance(str(identity.student_id)) == 0

    assert await service.run(student, request) == first
    assert len(provider.calls) == 1
    assert await credits.balance(str(identity.student_id)) == 0


async def test_execution_store_requires_exact_paid_confirmation(execution_store):
    store, _, credits, identity, _ = execution_store

    admission = await store.admit(identity, confirmed_cost=9)

    assert isinstance(admission, AdmissionReply)
    assert admission.result.preflight.outcome == PreflightOutcome.CONFIRMATION_REQUIRED
    assert admission.result.preflight.extra_run_cost == 10
    assert await credits.balance(str(identity.student_id)) == 10


async def test_execution_store_rejects_insufficient_balance(execution_store):
    store, contexts, credits, identity, _ = execution_store

    contexts.policy.return_value = CreditSettings(monthly_limit=0, extra_cv_adaptor_run_cost=20)

    admission = await store.admit(identity, confirmed_cost=20)

    assert isinstance(admission, AdmissionReply)
    assert admission.result.preflight.outcome == PreflightOutcome.INSUFFICIENT_CREDITS
    assert await credits.balance(str(identity.student_id)) == 10


async def test_execution_store_claims_only_once(execution_store):
    store, _, credits, identity, _ = execution_store

    claim = await store.admit(identity, confirmed_cost=10)
    assert isinstance(claim, RunClaim)

    replay = await store.admit(identity, confirmed_cost=10)
    assert replay.result.outcome == ExecutionOutcome.IN_PROGRESS

    assert await store.authorize_dispatch(claim)
    assert not await store.authorize_dispatch(claim)
    assert await credits.balance(str(identity.student_id)) == 0


async def test_execution_store_refunds_before_dispatch(execution_store):
    store, contexts, credits, identity, _ = execution_store

    claim = await store.admit(identity, confirmed_cost=10)
    assert isinstance(claim, RunClaim)

    contexts.current.return_value = PreflightOutcome.CONSENT_REQUIRED
    assert not await store.authorize_dispatch(claim)

    await store.abort(claim)
    await store.abort(claim)

    assert await credits.balance(str(identity.student_id)) == 10


async def test_execution_store_refuses_stale_completion(execution_store):
    store, contexts, credits, identity, generated = execution_store

    claim = await store.admit(identity, confirmed_cost=10)
    assert isinstance(claim, RunClaim)
    assert await store.authorize_dispatch(claim)

    contexts.current.return_value = PreflightOutcome.NO_CV

    assert await store.complete(claim, generated) is None
    assert await credits.balance(str(identity.student_id)) == 10


async def test_execution_store_recovers_expired_dispatch(connection, execution_store):
    store, _, credits, identity, _ = execution_store

    claim = await store.admit(identity, confirmed_cost=10)
    assert isinstance(claim, RunClaim)
    assert await store.authorize_dispatch(claim)

    await store.abort(claim)

    assert await credits.balance(str(identity.student_id)) == 0

    await connection.execute(
        """
        UPDATE cv_adaptor_claims
        SET admitted_at = clock_timestamp() - interval '10 minutes',
            dispatched_at = clock_timestamp() - interval '9 minutes',
            lease_until = clock_timestamp() - interval '4 minutes'
        WHERE run_id = $1
        """,
        claim.run_id,
    )

    assert await store.recover_expired() >= 1
    assert await read_claim(connection, claim.run_id) is None
    assert await credits.balance(str(identity.student_id)) == 10
    await store.recover_expired()
    assert await credits.balance(str(identity.student_id)) == 10


@pytest.fixture
async def live_context(database, connection, records, tmp_path):
    student_id, document_id, _, opportunity_id = records

    consent = CvConsentPolicy(
        revision="synthetic-local-test",
        external_services=(),
    )

    pdf = b"%PDF-" + b"x" * 995

    storage_key = await connection.fetchval(
        "SELECT storage_key FROM cv_documents WHERE id = $1",
        document_id,
    )

    await connection.execute(
        "UPDATE cv_documents SET consent_version = $2 WHERE id = $1",
        document_id,
        consent.version,
    )

    requirement_id = uuid4()

    await connection.execute(
        """
        INSERT INTO opportunity_requirements
            (id, opportunity_id, position, rule_type, threshold)
        VALUES ($1, $2, 0, 'skill', '{"skill":"Python"}'::jsonb)
        """,
        requirement_id,
        opportunity_id,
    )

    await connection.execute(
        """
        INSERT INTO app_settings (key, value, updated_at)
        VALUES ('ai_feature.cv_adaptor', 'true'::jsonb, now())
        ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
        """
    )

    storage = LocalPrivateCvStorage(tmp_path)
    storage.store(storage_key, pdf)

    extractor = SimpleNamespace(extract=lambda content: "Skills: Python")
    engine = create_engine(url(database))

    try:
        source = PostgresContextSource(Database(engine), storage, extractor, consent)

        student = CurrentUser(id=student_id, role="student", verified=True)

        request = AdaptationRequest(opportunity_id=opportunity_id, key=uuid4())

        yield source, student, request, requirement_id, pdf

    finally:
        await engine.dispose()


async def test_live_context_preflight(live_context):
    source, student, request, _, _ = live_context

    preflight = CvAdaptorPreflight(
        switch=source,
        cvs=source,
        opportunities=source,
        credits=source,
    )

    result = await preflight.check(student, request)
    assert result.outcome == PreflightOutcome.READY_ORDINARY


async def test_live_context_rejects_unpublished_archive(connection, live_context):
    source, student, request, _, _ = live_context

    await connection.execute(
        """
        UPDATE opportunities
        SET status = 'archived', published_at = NULL
        WHERE id = $1
        """,
        request.opportunity_id,
    )

    assert await source.visible_opportunity(student.id, request.opportunity_id) is None


async def test_live_context_requires_current_consent(connection, live_context):
    source, student, request, _, _ = live_context

    await connection.execute(
        "UPDATE cv_documents SET consent_version = $2 WHERE user_id = $1",
        student.id,
        "b" * 64,
    )

    identity = RequestIdentity(student.id, request.key, request.opportunity_id)

    async with source.transaction() as transaction:
        assert await source.current(transaction, identity) == PreflightOutcome.CONSENT_REQUIRED


async def test_live_context_complete_read_decide_and_export(connection, live_context):
    source, student, request, requirement_id, pdf = live_context

    credits = PostgresCredits(
        connection,
        SimpleNamespace(credit_parameters=AsyncMock(return_value=CreditSettings())),
    )

    store = PostgresRunStore(source.transaction, source, CVRunCredits(credits))

    provider = FakeLLM(
        [
            json.dumps(
                {
                    "assessments": [
                        {
                            "requirement_id": str(requirement_id),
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
        ]
    )

    execution = CvAdaptorExecution(
        store=store,
        generator=CvAdaptorService(LLMGateway(provider, max_retries=0)),
    )

    result = await execution.run(student, request)

    assert result.outcome == ExecutionOutcome.COMPLETED
    assert result.adaptation_id is not None

    context = await source.read(student, result.adaptation_id)
    assert context is not None
    assert context.record.decisions == (SuggestionDecision.PENDING,)

    original = await source.original_pdf(
        student,
        result.adaptation_id,
        document_id=context.record.cv_document_id,
        consent_version=context.record.consent_version,
        source_digest=context.record.source_digest,
    )

    assert original == pdf

    updated = await source.decide(
        student,
        result.adaptation_id,
        0,
        SuggestionDecision.ACCEPTED,
    )

    assert updated.record.decisions == (SuggestionDecision.ACCEPTED,)

    assert (
        await source.original_pdf(
            student,
            result.adaptation_id,
            document_id=context.record.cv_document_id,
            consent_version=context.record.consent_version,
            source_digest=context.record.source_digest,
        )
        is None
    )

    other = CurrentUser(id=uuid4(), role="student", verified=True)

    assert await source.read(other, result.adaptation_id) is None
    assert len(provider.calls) == 1
