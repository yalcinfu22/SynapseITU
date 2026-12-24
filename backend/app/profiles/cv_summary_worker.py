"""Recoverable CV summary processing using the existing WBS-4.2 core."""

import asyncio
from datetime import timedelta
from typing import Literal
from uuid import UUID, uuid4

from app.ai_search.ports import FeatureSwitch
from app.cv_summary.models import CvSummary, CvSummaryResult, MatchingAnswer
from app.profiles.cv_consent import CvConsentPolicy
from app.profiles.cv_pdf import CvPdfError, PdfTextExtractor
from app.profiles.cv_storage import PrivateCvStorage
from app.profiles.cv_summary_evidence import (
    restrict_summary_to_evidence,
    select_summary_evidence,
    summary_document_denied,
)
from app.profiles.cv_summary_matching import prepare_matching_text, with_matching
from app.profiles.cv_summary_repository import (
    MAX_SUMMARY_ATTEMPTS,
    CvSummaryGenerator,
    SummaryClaim,
    SummaryTransactionFactory,
)

SUMMARY_FEATURE = "cv_summary"

SummaryWorkerOutcome = Literal[
    "idle",
    "disabled",
    "not_configured",
    "ready",
    "retry_scheduled",
    "exhausted",
    "unsupported",
    "stale",
]


class CvSummaryWorker:
    """Claim and process one current CV summary per iteration.

    No database transaction remains open during PDF extraction
    or an external AI request.

    A durable claim token protects against concurrent workers,
    abandoned jobs and stale AI results.
    """

    def __init__(
        self,
        *,
        transactions: SummaryTransactionFactory,
        storage: PrivateCvStorage,
        extractor: PdfTextExtractor,
        generator: CvSummaryGenerator,
        switches: FeatureSwitch,
        consent_policy: CvConsentPolicy | None,
        lease_duration: timedelta,
        retry_delay: timedelta,
    ) -> None:
        if lease_duration <= timedelta(0):
            raise ValueError("Summary lease duration must be positive.")

        if retry_delay <= timedelta(0):
            raise ValueError("Summary retry delay must be positive.")

        self._transactions = transactions
        self._storage = storage
        self._extractor = extractor
        self._generator = generator
        self._switches = switches
        self._consent_policy = consent_policy
        self._lease_duration = lease_duration
        self._retry_delay = retry_delay

    async def _is_current(
        self,
        claim: SummaryClaim,
    ) -> bool:
        async with self._transactions() as repository:
            return await repository.is_current(claim)

    def _extract(
        self,
        claim: SummaryClaim,
    ) -> str:
        """Read only the claimed document and extract its text."""

        content = self._storage.read(
            claim.storage_key,
        )

        return self._extractor.extract(content)

    async def _finish(
        self,
        claim: SummaryClaim,
        result: CvSummaryResult,
    ) -> SummaryWorkerOutcome:
        async with self._transactions() as repository:
            saved = await repository.finish(
                claim,
                result,
                retry_delay=self._retry_delay,
            )

        if not saved:
            return "stale"

        if result.status == "ready":
            return "ready"

        if result.status == "unsupported":
            return "unsupported"

        if claim.attempt_count >= MAX_SUMMARY_ATTEMPTS:
            return "exhausted"

        return "retry_scheduled"

    async def _release_unused_claim(
        self,
        claim: SummaryClaim,
        *,
        outcome: Literal["disabled", "not_configured"] = "disabled",
    ) -> SummaryWorkerOutcome:
        async with self._transactions() as repository:
            released = await repository.release_unused_claim(
                claim,
                retry_delay=self._retry_delay,
            )

        return outcome if released else "stale"

    def _recipient_authorized(self) -> bool:
        if self._consent_policy is None or self._consent_policy.external_services:
            return False
        check = getattr(self._generator, "allows_cv_processing", None)
        return (
            callable(check)
            and check(external_services=self._consent_policy.external_services) is True
        )

    def _policy_matches(self, claim: SummaryClaim) -> bool:
        policy = self._consent_policy
        return policy is not None and policy.version == claim.consent_version

    async def _authorize_dispatch(self, claim: SummaryClaim) -> bool:
        if not self._policy_matches(claim):
            return False
        async with self._transactions() as repository:
            allowed = await repository.authorize_dispatch(claim)
        # Do not invoke the generator inside the transaction. A concurrent
        # invalidation after admission may overlap an already admitted request.
        return allowed and self._policy_matches(claim)

    async def run_once(self) -> SummaryWorkerOutcome:
        """Process at most one eligible summary.

        Configuration failures and observed pre-generation feature disables
        do not consume attempts when the current claim can be released.
        Extraction failures, started generation and abandoned claims retain
        their attempt charge to preserve bounded crash/retry recovery.

        Expected processing failures retain the pending state.
        Unexpected failures leave a recoverable, expiring claim.
        """

        if self._consent_policy is None or not self._recipient_authorized():
            return "not_configured"

        if not await self._switches.is_on(SUMMARY_FEATURE):
            return "disabled"

        # Commit the claim before any expensive or external work.
        async with self._transactions() as repository:
            claim = await repository.claim_next(
                consent_version=self._consent_policy.version,
                lease_duration=self._lease_duration,
            )

        if claim is None:
            return "idle"

        # The document or account may have changed immediately
        # after the claim transaction committed.
        if not await self._is_current(claim):
            return "stale"

        if not await self._switches.is_on(SUMMARY_FEATURE):
            return await self._release_unused_claim(claim)

        try:
            cv_text = await asyncio.to_thread(
                self._extract,
                claim,
            )

        except (OSError, CvPdfError):
            # Do not expose raw filesystem or PDF error details.
            return await self._finish(
                claim,
                CvSummaryResult(status="pending"),
            )

        # Recheck before submitting extracted text to the AI core.
        if not await self._is_current(claim):
            return "stale"

        if not await self._switches.is_on(SUMMARY_FEATURE):
            return await self._release_unused_claim(claim)

        evidence = select_summary_evidence(cv_text)
        # The second call makes the paragraph and the inferred interests. It does not need
        # the lists, but a denied document gets no call at all. A generator that does not
        # have the call gives the lists alone.
        generate_matching = getattr(self._generator, "generate_matching", None)
        wants_matching = callable(generate_matching) and not summary_document_denied(cv_text)
        if not evidence and not wants_matching:
            # The immutable document failed local evidence selection. Retrying
            # the identical text cannot help and must never dispatch it.
            return await self._finish(claim, CvSummaryResult(status="unsupported"))

        if not self._recipient_authorized():
            return await self._release_unused_claim(claim, outcome="not_configured")

        # Close the gap between the last ordinary current check and the
        # generator boundary using the lifecycle's transactional lock order.
        if not await self._authorize_dispatch(claim):
            return "stale"

        admitted = False
        admissions = 0
        active_dispatch: UUID | None = None
        denial: Literal["disabled", "not_configured", "stale"] | None = None

        async def before_attempt() -> bool:
            nonlocal admitted, admissions, denial, active_dispatch
            if not await self._switches.is_on(SUMMARY_FEATURE):
                denial = "disabled"
                return False
            if not self._recipient_authorized():
                denial = "not_configured"
                return False
            if not self._policy_matches(claim):
                denial = "stale"
                return False
            dispatch_id = uuid4()
            async with self._transactions() as repository:
                allowed = await repository.record_dispatch(claim, dispatch_id)
            if not allowed:
                denial = "stale"
                return False
            # Record is now committed. If a previous request failed ambiguously,
            # its receipt stays in the database even when a new attempt starts.
            active_dispatch = dispatch_id
            if not self._policy_matches(claim) or not self._recipient_authorized():
                # We know this invocation has not started; settle only its receipt.
                await after_attempt()
                denial = "stale" if not self._policy_matches(claim) else "not_configured"
                return False
            # Only an admitted attempt may enter the backend. Keep the
            # durable attempt charge if any request has been admitted.
            admitted = True
            admissions += 1
            return True

        async def after_attempt() -> None:
            nonlocal active_dispatch
            if active_dispatch is None:
                raise RuntimeError("No admitted CV summary dispatch to settle.")
            async with self._transactions() as repository:
                if not await repository.settle_dispatch(claim, active_dispatch):
                    raise RuntimeError("CV summary dispatch receipt is missing.")
            active_dispatch = None

        if evidence:
            # The trusted adapter must invoke the guard before each attempt and
            # settle only after known completion. Exceptions leave receipts intact.
            result = await self._generator.generate(
                evidence, before_attempt=before_attempt, after_attempt=after_attempt
            )
            if denial == "stale" or not self._policy_matches(claim):
                return "stale"
            if denial is not None:
                if not admitted:
                    return await self._release_unused_claim(claim, outcome=denial)
                result = CvSummaryResult(status="pending")
            elif not admitted:
                # Fail closed if a trusted adapter violates its admission contract.
                result = CvSummaryResult(status="pending")
            result = restrict_summary_to_evidence(result, evidence)
        else:
            # The person's own CV with no supported list: the lists are empty.
            result = CvSummaryResult(status="ready", summary=CvSummary(skills=[], interests=[]))

        # The second call: the CV text without contact data and names. It has the same
        # admission as the first call: the recipient, the switch, the policy and a receipt
        # before each attempt.
        if result.summary is not None and wants_matching:
            source = prepare_matching_text(cv_text, claim.account_name)
            before_call = admissions
            answer = await generate_matching(
                source, before_attempt=before_attempt, after_attempt=after_attempt
            )
            if denial == "stale" or not self._policy_matches(claim):
                return "stale"
            if denial is not None:
                if not admitted:
                    return await self._release_unused_claim(claim, outcome=denial)
                result = CvSummaryResult(status="pending")
            elif answer is not None:
                if admissions == before_call:
                    # No attempt was admitted, so nothing here came through the guard: a
                    # text with too little to read, or an adapter that broke its contract.
                    answer = MatchingAnswer(highlights="", interests=[])
                result = CvSummaryResult(
                    status="ready",
                    summary=with_matching(result.summary, answer, source, claim.account_name),
                )
            elif claim.attempt_count < MAX_SUMMARY_ATTEMPTS or not evidence:
                # The call failed and a later attempt can help. The last attempt keeps the
                # lists, so a failure of the model does not take them from the student. With
                # no list there is nothing to keep: the attempts end as exhausted.
                result = CvSummaryResult(status="pending")

        if (
            not evidence
            and result.summary is not None
            and not (result.summary.highlights or result.summary.inferred_interests)
        ):
            # No list, and nothing of the answer passed the checks. The same text gives the
            # same answer, so there is no next attempt.
            result = CvSummaryResult(status="unsupported")

        # Do not publish an in-flight result if the feature was
        # disabled while generation was running.
        if not await self._switches.is_on(SUMMARY_FEATURE):
            result = CvSummaryResult(status="pending")

        return await self._finish(
            claim,
            result,
        )
