"""Transaction-compatible CV adaptation records."""

import json
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from uuid import UUID, uuid4

from asyncpg import Connection

from app.cv_adaptor.evidence import build_evidence
from app.cv_adaptor.execution import RunClaim
from app.cv_adaptor.models import AdaptationDraft
from app.cv_adaptor.preview import build_adaptation_preview
from app.cv_adaptor.service import AdaptationResult
from app.cv_adaptor.validation import validate_draft
from app.eligibility.models import Requirement


class SuggestionDecision(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"


@dataclass(frozen=True)
class StoredAdaptation:
    id: UUID
    student_id: UUID
    cv_document_id: UUID
    opportunity_id: UUID
    credit_run_id: UUID
    consent_version: str
    source_digest: str
    requirements_digest: str
    draft: AdaptationDraft = field(repr=False)
    decisions: tuple[SuggestionDecision, ...]

    def restore(
        self,
        cv_text: str,
        requirements: Sequence[Requirement],
    ) -> AdaptationResult:
        """Rebuild evidence locally; never trust persisted source excerpts."""

        evidence = build_evidence(cv_text, requirements)

        if (
            evidence.source_digest != self.source_digest
            or evidence.requirements_digest != self.requirements_digest
        ):
            raise ValueError("The adaptation context has changed.")

        validated = validate_draft(
            self.draft,
            requirement_support=evidence.requirement_support,
            suggestion_permissions=evidence.suggestion_permissions,
        )

        if validated != self.draft:
            raise ValueError("Stored adaptation is inconsistent.")

        return AdaptationResult(draft=validated, evidence=evidence)


async def insert_adaptation(
    connection: Connection,
    claim: RunClaim,
    result: AdaptationResult,
) -> UUID | None:
    """Insert into a caller-owned completion transaction.

    The caller must independently revalidate current feature policy,
    consent, requirements and credit ownership, then settle credits
    within this same transaction.
    """

    if not connection.is_in_transaction():
        raise RuntimeError("Adaptation writes require a transaction.")

    if result.evidence.requirements_digest != claim.requirements_digest:
        raise ValueError("Adaptation requirements do not match the claim.")

    validated = validate_draft(
        result.draft,
        requirement_support=result.evidence.requirement_support,
        suggestion_permissions=result.evidence.suggestion_permissions,
    )

    if validated != result.draft:
        raise ValueError("Only validated adaptations may be stored.")

    adaptation_id = uuid4()

    saved_id = await connection.fetchval(
        """
        INSERT INTO cv_adaptations (
            id, student_id, cv_document_id, opportunity_id,
            credit_run_id, consent_version, source_digest,
            requirements_digest, assessments
        )
        SELECT
            $1, u.id, d.id, o.id, r.id, d.consent_version,
            $7, $8, $9::jsonb
        FROM users AS u
        JOIN cv_documents AS d ON d.user_id = u.id
        JOIN credit_cv_runs AS r ON r.user_id = u.id
        JOIN opportunities AS o ON o.id = $5
        WHERE u.id = $2
          AND d.id = $3
          AND r.id = $4
          AND d.consent_version = $6
          AND r.request_key = $10
          AND r.state = 'reserved'
          AND u.role = 'student'
          AND u.verified_at IS NOT NULL
          AND u.suspended_at IS NULL
          AND o.status <> 'draft'
        FOR UPDATE OF u, d, r, o
        RETURNING id
        """,
        adaptation_id,
        claim.identity.student_id,
        claim.cv_document_id,
        claim.run_id,
        claim.identity.opportunity_id,
        claim.consent_version,
        result.evidence.source_digest,
        claim.requirements_digest,
        json.dumps([assessment.model_dump(mode="json") for assessment in validated.assessments]),
        str(claim.identity.key),
    )

    if saved_id is None:
        return None

    if validated.suggestions:
        await connection.executemany(
            """
            INSERT INTO cv_suggestions
                (adaptation_id, ordinal, payload)
            VALUES ($1, $2, $3::jsonb)
            """,
            [
                (saved_id, index, suggestion.model_dump_json())
                for index, suggestion in enumerate(validated.suggestions)
            ],
        )

    return saved_id


async def get_adaptation(
    connection: Connection,
    student_id: UUID,
    adaptation_id: UUID,
) -> StoredAdaptation | None:
    """Read a completed, owner-scoped adaptation in one SQL snapshot."""

    row = await connection.fetchrow(
        """
        SELECT
            a.*, a.assessments::text AS assessments_json,
            COALESCE(
                (
                    SELECT jsonb_agg(
                        jsonb_build_object(
                            'ordinal', s.ordinal,
                            'payload', s.payload,
                            'decision', s.decision
                        ) ORDER BY s.ordinal
                    )
                    FROM cv_suggestions AS s
                    WHERE s.adaptation_id = a.id
                ),
                '[]'::jsonb
            )::text AS suggestions
        FROM cv_adaptations AS a
        JOIN users AS u ON u.id = a.student_id
        JOIN cv_documents AS d ON d.id = a.cv_document_id
        JOIN credit_cv_runs AS r ON r.id = a.credit_run_id
        JOIN opportunities AS o ON o.id = a.opportunity_id
        WHERE a.student_id = $1
          AND a.id = $2
          AND u.role = 'student'
          AND u.verified_at IS NOT NULL
          AND u.suspended_at IS NULL
          AND d.consent_version = a.consent_version
          AND r.state = 'succeeded'
          AND o.status <> 'draft'
        """,
        student_id,
        adaptation_id,
    )

    if row is None:
        return None

    suggestions = json.loads(row["suggestions"])

    if [item["ordinal"] for item in suggestions] != list(range(len(suggestions))):
        raise ValueError("Stored suggestion order is inconsistent.")

    draft = AdaptationDraft.model_validate(
        {
            "assessments": json.loads(row["assessments_json"]),
            "suggestions": [item["payload"] for item in suggestions],
        }
    )

    return StoredAdaptation(
        id=row["id"],
        student_id=row["student_id"],
        cv_document_id=row["cv_document_id"],
        opportunity_id=row["opportunity_id"],
        credit_run_id=row["credit_run_id"],
        consent_version=row["consent_version"],
        source_digest=row["source_digest"],
        requirements_digest=row["requirements_digest"],
        draft=draft,
        decisions=tuple(SuggestionDecision(item["decision"]) for item in suggestions),
    )


async def decide_suggestion(
    connection: Connection,
    student_id: UUID,
    adaptation_id: UUID,
    ordinal: int,
    decision: SuggestionDecision,
    *,
    cv_document_id: UUID,
    current_consent_version: str,
    cv_text: str,
    requirements: Sequence[Requirement],
) -> StoredAdaptation | None:
    """Update one decision under a caller-owned transaction.

    The caller supplies freshly authorized context and checks
    current feature and consent policy before invoking this method.
    """

    if not connection.is_in_transaction():
        raise RuntimeError("Suggestion decisions require a transaction.")

    if type(ordinal) is not int or ordinal < 0:
        raise ValueError("Invalid suggestion index.")

    if not isinstance(decision, SuggestionDecision) or decision not in {
        SuggestionDecision.ACCEPTED,
        SuggestionDecision.REJECTED,
    }:
        raise ValueError("Invalid suggestion decision.")

    # Serialize student mutations with completion and account erasure.
    actor = await connection.fetchval(
        """
        SELECT id FROM users
        WHERE id = $1
          AND role = 'student'
          AND verified_at IS NOT NULL
          AND suspended_at IS NULL
        FOR UPDATE
        """,
        student_id,
    )

    if actor is None:
        return None

    # Lock the parent before reading decisions, so concurrent decisions
    # cannot validate against the same outdated set of accepted edits.
    locked = await connection.fetchval(
        """
        SELECT a.id
        FROM cv_adaptations AS a
        JOIN cv_documents AS d ON d.id = a.cv_document_id
        JOIN credit_cv_runs AS r ON r.id = a.credit_run_id
        JOIN opportunities AS o ON o.id = a.opportunity_id
        WHERE a.id = $1 AND a.student_id = $2
        FOR UPDATE OF a, d, r, o
        """,
        adaptation_id,
        student_id,
    )

    if locked is None:
        return None

    record = await get_adaptation(connection, student_id, adaptation_id)

    if record is None:
        return None

    if record.cv_document_id != cv_document_id or record.consent_version != current_consent_version:
        raise ValueError("The adaptation context has changed.")

    if ordinal >= len(record.decisions):
        raise ValueError("Invalid suggestion index.")

    generated = record.restore(cv_text, requirements)

    decisions = list(record.decisions)
    decisions[ordinal] = decision

    accepted = {
        index for index, value in enumerate(decisions) if value == SuggestionDecision.ACCEPTED
    }

    # Validate the resulting set, including interactions between edits.
    build_adaptation_preview(
        cv_text,
        requirements,
        generated,
        accepted_indices=accepted,
    )

    updated = await connection.fetchval(
        """
        UPDATE cv_suggestions
        SET decision = $3
        WHERE adaptation_id = $1 AND ordinal = $2
        RETURNING ordinal
        """,
        adaptation_id,
        ordinal,
        decision.value,
    )

    if updated is None:
        raise ValueError("Stored suggestion is missing.")

    return replace(record, decisions=tuple(decisions))
