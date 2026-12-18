"""Owner-scoped CV Adaptor HTTP contract."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Annotated, Literal, Protocol
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Response
from pydantic import BaseModel, ConfigDict

from app.auth.current_user import CurrentUser, get_current_user
from app.cv_adaptor.execution import CvAdaptorExecution, ExecutionOutcome
from app.cv_adaptor.export import render_adapted_html
from app.cv_adaptor.models import RequirementAssessment, SuggestionKind
from app.cv_adaptor.repository import StoredAdaptation, SuggestionDecision
from app.cv_adaptor.workflow import (
    AdaptationRequest,
    CvAdaptorPreflight,
    PreflightOutcome,
    require_verified_actor,
)
from app.eligibility.models import Requirement
from app.errors import ApiError, error_responses


class PreflightOut(BaseModel):
    outcome: PreflightOutcome
    remaining_runs: int | None = None
    credit_balance: int | None = None
    extra_run_cost: int | None = None


class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["accepted", "rejected"]


class SuggestionOut(BaseModel):
    id: int
    kind: SuggestionKind
    evidence_ids: list[str]
    decision: SuggestionDecision
    replacement: str | None = None


class AdaptationOut(BaseModel):
    id: UUID
    cv_document_id: UUID
    opportunity_id: UUID
    assessments: list[RequirementAssessment]
    suggestions: list[SuggestionOut]
    evidence: dict[str, str]


@dataclass(frozen=True)
class RecordContext:
    record: StoredAdaptation = field(repr=False)
    cv_text: str = field(repr=False)
    requirements: Sequence[Requirement] = field(repr=False)


class RecordAccess(Protocol):
    async def read(self, student: CurrentUser, adaptation_id: UUID) -> RecordContext | None: ...

    async def decide(
        self,
        student: CurrentUser,
        adaptation_id: UUID,
        ordinal: int,
        decision: SuggestionDecision,
    ) -> RecordContext | None: ...

    async def original_pdf(
        self,
        student: CurrentUser,
        adaptation_id: UUID,
        *,
        document_id: UUID,
        consent_version: str,
        source_digest: str,
    ) -> bytes | None:
        """Recheck ownership, current consent and exact document identity."""
        ...


async def require_student(
    student: Annotated[CurrentUser, Depends(get_current_user)],
) -> CurrentUser:
    return require_verified_actor(student)


Student = Annotated[CurrentUser, Depends(require_student)]


def present(
    context: RecordContext | None,
    student: CurrentUser,
    adaptation_id: UUID,
) -> AdaptationOut:
    if (
        context is None
        or context.record.student_id != student.id
        or context.record.id != adaptation_id
    ):
        raise ApiError(404, "adaptation_not_found", "Adaptation not found.")

    record = context.record

    try:
        result = record.restore(context.cv_text, context.requirements)
    except ValueError:
        raise ApiError(409, "adaptation_context_changed", "Create a new adaptation.") from None

    evidence = result.evidence
    referenced = {
        evidence_id
        for item in (*result.draft.assessments, *result.draft.suggestions)
        for evidence_id in item.evidence_ids
    }

    suggestions = []

    for index, suggestion in enumerate(result.draft.suggestions):
        replacement = None

        if suggestion.kind == "add_keyword":
            replacement = evidence.keyword_additions[suggestion.evidence_ids[0]]
        elif suggestion.kind == "reword":
            replacement = evidence.rewordings[suggestion.evidence_ids[0]]

        suggestions.append(
            SuggestionOut(
                id=index,
                kind=suggestion.kind,
                evidence_ids=suggestion.evidence_ids,
                decision=record.decisions[index],
                replacement=replacement,
            )
        )

    return AdaptationOut(
        id=record.id,
        cv_document_id=record.cv_document_id,
        opportunity_id=record.opportunity_id,
        assessments=result.draft.assessments,
        suggestions=suggestions,
        evidence={key: evidence.excerpts[key] for key in sorted(referenced)},
    )


def create_cv_adaptor_router(
    *,
    preflight: CvAdaptorPreflight,
    execution: CvAdaptorExecution,
    records: RecordAccess,
) -> APIRouter:
    router = APIRouter(prefix="/cv-adaptations", tags=["cv-adaptor"])

    @router.post(
        "/preflight",
        response_model=PreflightOut,
        responses=error_responses(401, 403, 422, 503),
    )
    async def check(
        request: AdaptationRequest,
        student: Student,
        response: Response,
    ) -> PreflightOut:
        result = await preflight.check(student, request)
        response.headers["Cache-Control"] = "no-store"

        return PreflightOut(
            outcome=result.outcome,
            remaining_runs=result.remaining_runs,
            credit_balance=result.credit_balance,
            extra_run_cost=result.extra_run_cost,
        )

    @router.post(
        "",
        status_code=201,
        response_model=AdaptationOut,
        responses=error_responses(401, 403, 404, 409, 422, 503),
    )
    async def generate(
        request: AdaptationRequest,
        student: Student,
        response: Response,
    ) -> AdaptationOut:
        result = await execution.run(student, request)

        if result.outcome == ExecutionOutcome.NOT_ADMITTED:
            if result.preflight is None:
                raise ApiError(503, "adaptation_unavailable", "CV Adaptor is unavailable.")

            reason = result.preflight.outcome
            status = 409

            if reason == PreflightOutcome.OPPORTUNITY_UNAVAILABLE:
                status = 404
            elif reason == PreflightOutcome.SWITCH_OFF:
                status = 503

            raise ApiError(status, reason.value, "CV adaptation cannot start.")

        if result.outcome == ExecutionOutcome.IN_PROGRESS:
            raise ApiError(409, "adaptation_in_progress", "An adaptation is already running.")

        if result.outcome == ExecutionOutcome.CONTEXT_CHANGED:
            raise ApiError(409, "adaptation_context_changed", "Create a new adaptation.")

        if result.outcome != ExecutionOutcome.COMPLETED or result.adaptation_id is None:
            raise ApiError(503, "adaptation_unavailable", "CV Adaptor is unavailable.")

        context = await records.read(student, result.adaptation_id)
        response.headers["Cache-Control"] = "no-store"

        return present(context, student, result.adaptation_id)

    @router.get(
        "/{adaptation_id}",
        response_model=AdaptationOut,
        responses=error_responses(401, 403, 404, 409, 422, 503),
    )
    async def read(
        adaptation_id: UUID,
        student: Student,
        response: Response,
    ) -> AdaptationOut:
        context = await records.read(student, adaptation_id)
        response.headers["Cache-Control"] = "no-store"

        return present(context, student, adaptation_id)

    @router.patch(
        "/{adaptation_id}/suggestions/{suggestion_id}",
        response_model=SuggestionOut,
        responses=error_responses(401, 403, 404, 409, 422, 503),
    )
    async def decide(
        adaptation_id: UUID,
        suggestion_id: Annotated[int, Path(ge=0, le=99)],
        request: DecisionIn,
        student: Student,
        response: Response,
    ) -> SuggestionOut:
        context = await records.decide(
            student,
            adaptation_id,
            suggestion_id,
            SuggestionDecision(request.decision),
        )

        adaptation = present(context, student, adaptation_id)

        if suggestion_id >= len(adaptation.suggestions):
            raise ApiError(404, "suggestion_not_found", "Suggestion not found.")

        response.headers["Cache-Control"] = "no-store"

        return adaptation.suggestions[suggestion_id]

    @router.get(
        "/{adaptation_id}/export",
        response_class=Response,
        responses={
            **error_responses(401, 403, 404, 409, 422, 503),
            200: {
                "content": {
                    "application/pdf": {"schema": {"type": "string", "format": "binary"}},
                    "text/html": {"schema": {"type": "string"}},
                }
            },
        },
    )
    async def export(
        adaptation_id: UUID,
        student: Student,
    ) -> Response:
        context = await records.read(student, adaptation_id)

        if (
            context is None
            or context.record.student_id != student.id
            or context.record.id != adaptation_id
        ):
            raise ApiError(404, "adaptation_not_found", "Adaptation not found.")

        try:
            content = render_adapted_html(
                context.record,
                context.cv_text,
                context.requirements,
            )
        except ValueError:
            raise ApiError(409, "adaptation_context_changed", "Create a new adaptation.") from None

        headers = {
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        }

        if content is not None:
            headers["Content-Disposition"] = 'attachment; filename="adapted-cv.html"'

            return Response(
                content,
                media_type="text/html",
                headers=headers,
            )

        record = context.record

        original = await records.original_pdf(
            student,
            adaptation_id,
            document_id=record.cv_document_id,
            consent_version=record.consent_version,
            source_digest=record.source_digest,
        )

        if original is None:
            raise ApiError(409, "adaptation_context_changed", "Create a new adaptation.")

        if (
            not isinstance(original, bytes)
            or not original.startswith(b"%PDF-")
            or len(original) > 10_000_000
        ):
            raise ApiError(503, "cv_export_unavailable", "CV export is unavailable.")

        headers["Content-Disposition"] = 'attachment; filename="original-cv.pdf"'

        return Response(
            original,
            media_type="application/pdf",
            headers=headers,
        )

    return router
