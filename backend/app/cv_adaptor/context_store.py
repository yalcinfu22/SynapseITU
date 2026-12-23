"""Private CV and opportunity adapters over existing application repositories."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from asyncpg import Connection
from sqlalchemy import text

from app.admin.service import SettingsReader
from app.auth.current_user import CurrentUser
from app.credits.postgres_allowance import PostgresAllowance
from app.credits.profile_runtime import BoundSettings
from app.credits.service import CreditSettings, PostgresCredits
from app.cv_adaptor.api import RecordContext
from app.cv_adaptor.execution import RequestIdentity, RunClaim
from app.cv_adaptor.postgres import RunContext
from app.cv_adaptor.repository import (
    SuggestionDecision,
    decide_suggestion,
    get_adaptation,
)
from app.cv_adaptor.workflow import CvReference, PreflightOutcome
from app.db import Database
from app.eligibility.db_store import eligibility_opportunity
from app.errors import ApiError
from app.opportunities.db_repository import SqlOpportunityRepository
from app.profiles.cv_consent import CvConsentPolicy
from app.profiles.cv_db_repository import SqlCvRepository
from app.profiles.cv_pdf import CvPdfError, PdfTextExtractor
from app.profiles.cv_storage import PrivateCvStorage


class PostgresContextSource:
    def __init__(
        self,
        database: Database,
        storage: PrivateCvStorage,
        extractor: PdfTextExtractor,
        consent: CvConsentPolicy,
    ) -> None:
        self.database = database
        self.storage = storage
        self.extractor = extractor
        self.consent = consent
        self.opportunities = SqlOpportunityRepository(database)

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[Connection]:
        async with self.database.independent_transaction():
            session = self.database.session()
            await session.execute(text("SELECT 1"))
            connection = await session.connection()
            raw = await connection.get_raw_connection()
            yield raw.driver_connection

    def _cv_repository(self) -> SqlCvRepository:
        return SqlCvRepository(self.database.session())

    def _settings(self) -> SettingsReader:
        return SettingsReader(BoundSettings(self.database.session()))

    async def policy(self, connection: Connection) -> CreditSettings:
        await connection.fetch("SELECT key FROM app_settings ORDER BY key FOR SHARE")
        return CreditSettings.model_validate(
            await self._settings().credit_parameters(),
            from_attributes=True,
        )

    async def is_on(self, feature: str) -> bool:
        async with self.transaction():
            return await self._settings().is_on(feature)

    async def current_cv(self, student_id: UUID) -> CvReference | None:
        async with self.transaction():
            repository = self._cv_repository()

            if not await repository.lock_student(student_id):
                return None

            document = await repository.get_current(student_id)

            if document is None:
                return None

            return CvReference(
                document.id,
                document.user_id,
                document.consent_version,
                document.consent_version == self.consent.version,
            )

    async def _visible(self, student_id: UUID, opportunity_id: UUID):
        opportunity = await self.opportunities.get(opportunity_id, for_update=True)

        student = CurrentUser(id=student_id, role="student", verified=True)

        if (
            opportunity is None
            or opportunity.status == "draft"
            or not opportunity.visible_to(student)
        ):
            return None

        return eligibility_opportunity(opportunity, {})

    async def visible_opportunity(self, student_id: UUID, opportunity_id: UUID):
        async with self.transaction():
            return await self._visible(student_id, opportunity_id)

    async def options(self, student_id: str):
        async with self.transaction() as connection:
            credits = PostgresCredits(connection, self._settings())
            allowance = PostgresAllowance(connection, credits.allowance_policy, credits.balance)
            return await allowance.options(student_id)

    async def current(
        self, connection: Connection, identity: RequestIdentity
    ) -> RunContext | PreflightOutcome:
        repository = self._cv_repository()

        if not await repository.lock_student(identity.student_id):
            return PreflightOutcome.NO_CV

        document = await repository.get_current(identity.student_id)

        if document is None:
            return PreflightOutcome.NO_CV

        if document.consent_version != self.consent.version:
            return PreflightOutcome.CONSENT_REQUIRED

        opportunity = await self._visible(identity.student_id, identity.opportunity_id)

        if opportunity is None:
            return PreflightOutcome.OPPORTUNITY_UNAVAILABLE

        return RunContext(
            document.id,
            document.consent_version,
            tuple(opportunity.requirements),
        )

    async def _document_content(
        self,
        student_id: UUID,
        document_id: UUID,
        consent_version: str,
    ) -> bytes | None:
        repository = self._cv_repository()

        if not await repository.lock_student(student_id):
            return None

        document = await repository.get_current(student_id)

        if (
            document is None
            or document.id != document_id
            or document.consent_version != consent_version
            or consent_version != self.consent.version
        ):
            return None

        try:
            content = await asyncio.to_thread(self.storage.read, document.storage_key)
        except OSError:
            raise ApiError(503, "adaptation_unavailable", "Private CV is unavailable.") from None

        if (
            len(content) != document.size_bytes
            or len(content) > 10_000_000
            or not content.startswith(b"%PDF-")
        ):
            raise ApiError(503, "adaptation_unavailable", "Private CV is unavailable.")

        return content

    async def _extract(self, content: bytes) -> str:
        try:
            return await asyncio.to_thread(self.extractor.extract, content)
        except CvPdfError:
            raise ApiError(503, "adaptation_unavailable", "CV extraction is unavailable.") from None

    async def read_text(self, connection: Connection, claim: RunClaim) -> str | None:
        content = await self._document_content(
            claim.identity.student_id,
            claim.cv_document_id,
            claim.consent_version,
        )

        if content is None:
            return None

        return await self._extract(content)

    async def _read_record(
        self,
        connection: Connection,
        student: CurrentUser,
        adaptation_id: UUID,
    ) -> tuple[RecordContext, bytes] | None:
        repository = self._cv_repository()

        if not await repository.lock_student(student.id):
            return None

        if not (await self.policy(connection)).cv_adaptor_enabled:
            raise ApiError(503, "switch_off", "CV Adaptor is disabled.")

        try:
            record = await get_adaptation(connection, student.id, adaptation_id)

            if record is None:
                return None

            identity = RequestIdentity(
                student.id,
                record.credit_run_id,
                record.opportunity_id,
            )

            context = await self.current(connection, identity)

            if (
                isinstance(context, PreflightOutcome)
                or context.document_id != record.cv_document_id
                or context.consent_version != record.consent_version
            ):
                raise ValueError("Adaptation context changed")

            content = await self._document_content(
                student.id,
                record.cv_document_id,
                record.consent_version,
            )

            if content is None:
                return None

            cv_text = await self._extract(content)
            record.restore(cv_text, context.requirements)

            return (
                RecordContext(record, cv_text, context.requirements),
                content,
            )

        except ValueError:
            raise ApiError(409, "adaptation_context_changed", "Create a new adaptation.") from None

    async def read(self, student: CurrentUser, adaptation_id: UUID) -> RecordContext | None:
        async with self.transaction() as connection:
            loaded = await self._read_record(connection, student, adaptation_id)
            return loaded[0] if loaded is not None else None

    async def decide(
        self,
        student: CurrentUser,
        adaptation_id: UUID,
        ordinal: int,
        decision: SuggestionDecision,
    ) -> RecordContext | None:
        async with self.transaction() as connection:
            loaded = await self._read_record(connection, student, adaptation_id)

            if loaded is None:
                return None

            context, _ = loaded
            record = context.record

            if not 0 <= ordinal < len(record.decisions):
                raise ApiError(404, "suggestion_not_found", "Suggestion not found.")

            try:
                updated = await decide_suggestion(
                    connection,
                    student.id,
                    adaptation_id,
                    ordinal,
                    decision,
                    cv_document_id=record.cv_document_id,
                    current_consent_version=self.consent.version,
                    cv_text=context.cv_text,
                    requirements=context.requirements,
                )
            except ValueError:
                raise ApiError(
                    409, "adaptation_context_changed", "Create a new adaptation."
                ) from None

            if updated is None:
                return None

            return RecordContext(updated, context.cv_text, context.requirements)

    async def original_pdf(
        self,
        student: CurrentUser,
        adaptation_id: UUID,
        *,
        document_id: UUID,
        consent_version: str,
        source_digest: str,
    ) -> bytes | None:
        async with self.transaction() as connection:
            loaded = await self._read_record(connection, student, adaptation_id)

            if loaded is None:
                return None

            context, content = loaded
            record = context.record

            if (
                record.cv_document_id != document_id
                or record.consent_version != consent_version
                or record.source_digest != source_digest
                or SuggestionDecision.ACCEPTED in record.decisions
            ):
                return None

            return content
