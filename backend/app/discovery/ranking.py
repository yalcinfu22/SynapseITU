"""Independent Discovery ranking (WBS-8.3, FR-40, FR-41, NFR-17)."""

import asyncio
import logging
import math
import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from app.ai.embeddings import Kind, Vector
from app.ai.errors import AIError, AIResponseError
from app.catalogue import find
from app.discovery.models import DEFAULT_LIMIT, DiscoveryIn, DiscoveryOut
from app.discovery.ports import OpportunityCandidate
from app.discovery.privacy import UnsafeSearchText, prepare_document, prepare_terms

logger = logging.getLogger(__name__)

FEATURE = "discovery"
EMBEDDING_TIMEOUT_S = 4.0
MIN_SIMILARITY = 0.50
MAX_CANDIDATES = 128
MAX_RAW_CANDIDATES = 4096
DOCUMENT_BATCH_SIZE = 16
MAX_EMBEDDING_DIMENSIONS = 4096


class DiscoveryCatalogueTooLarge(ValueError):
    """The standalone catalogue exceeds its processing budget."""


class DiscoveryDispatchUnavailable(RuntimeError):
    """Dispatch authorization could not be established."""


class DiscoveryCatalogueInvalid(ValueError):
    """The source catalogue violates the candidate contract."""


DispatchAuthorization = Callable[[], Awaitable[bool]]


async def _dispatch_is_allowed(
    before_dispatch: DispatchAuthorization | None,
) -> bool:
    if before_dispatch is None:
        # Standalone ranking is also used by synthetic evaluations.
        # Mounted services must supply an authorization callback.
        return True

    try:
        allowed = await before_dispatch()
    except (AIError, TimeoutError) as err:
        # A settings-read failure is not a provider failure and
        # must not authorize an additional request or AI fallback.
        raise DiscoveryDispatchUnavailable("Discovery dispatch authorization unavailable.") from err

    if type(allowed) is not bool:
        raise DiscoveryDispatchUnavailable("Discovery dispatch authorization unavailable.")

    return allowed


class DiscoveryEmbedder(Protocol):
    """Compatible with the shared WBS-14.5 EmbeddingClient."""

    async def embed(
        self,
        texts: Sequence[str],
        *,
        kind: Kind,
        feature: str,
    ) -> list[Vector]: ...


@dataclass(frozen=True)
class _PreparedCandidate:
    """A visible candidate and its minimized matching text."""

    candidate: OpportunityCandidate
    document: str


def _fold(text: str) -> str:
    """Normalize case for English and Turkish lexical matching."""
    return text.replace("İ", "i").casefold().replace("ı", "i")


def _compile_patterns(
    terms: tuple[str, ...],
) -> tuple[re.Pattern[str], ...]:
    """Compile distinct, boundary-aware search patterns."""
    normalized_terms = dict.fromkeys(_fold(term) for term in terms)

    return tuple(
        re.compile(
            rf"(?<![\w+#./]){re.escape(term)}"
            rf"(?![\w+#]|[./]\w)"
        )
        for term in normalized_terms
    )


def _prepare_candidates(
    candidates: Sequence[OpportunityCandidate],
) -> tuple[tuple[_PreparedCandidate, ...], bool]:
    """Prepare safe public documents and report excluded visible coverage."""
    if len(candidates) > MAX_RAW_CANDIDATES:
        raise DiscoveryCatalogueTooLarge("Discovery catalogue exceeds capacity.")

    visible_candidates: list[_PreparedCandidate] = []
    seen: set[UUID] = set()
    excluded = 0

    for candidate in candidates:
        if not candidate.is_visible:
            continue

        if candidate.opportunity_id in seen:
            raise DiscoveryCatalogueInvalid("Duplicate visible opportunity identifiers.")

        seen.add(candidate.opportunity_id)
        if len(seen) > MAX_CANDIDATES:
            raise DiscoveryCatalogueTooLarge("Discovery catalogue exceeds capacity.")

        try:
            document = prepare_document(candidate)
        except UnsafeSearchText:
            # Do not keep the rejected document for either ranking mode.
            # Never log its contents, identifiers or exception details.
            excluded += 1
            continue

        visible_candidates.append(_PreparedCandidate(candidate=candidate, document=document))

    if excluded:
        logger.warning("Discovery excluded unsafe visible documents: %d", excluded)
        if not visible_candidates:
            raise UnsafeSearchText("No visible Discovery document can be safely prepared.")

    return tuple(visible_candidates), bool(excluded)


def _term_names(terms: tuple[str, ...]) -> list[tuple[str, ...]]:
    """Each term with the English and the Turkish name of its catalogue interest: "Computer
    vision" also finds "Bilgisayarlı görü proje asistanı"."""
    groups: dict[str, tuple[str, ...]] = {}
    for term in terms:
        entry = find("interest", term)
        key, names = (_fold(term), ()) if entry is None else (entry.name, (entry.name, entry.tr))
        groups[key] = (*groups.get(key, ()), term, *names)
    return list(groups.values())


def _full_text_result(
    terms: tuple[str, ...],
    candidates: tuple[_PreparedCandidate, ...],
    *,
    limit: int,
    coverage_degraded: bool,
) -> DiscoveryOut:
    """Rank prepared candidates by distinct lexical term matches."""
    # One group of patterns for each term: two names of one interest count once.
    groups = [_compile_patterns(names) for names in _term_names(terms)]
    scored: list[tuple[int, int, OpportunityCandidate]] = []

    for prepared in candidates:
        fields = tuple(_fold(field) for field in prepared.document.splitlines())

        title = fields[0]

        total_matches = sum(
            any(pattern.search(field) for pattern in group for field in fields) for group in groups
        )

        if total_matches == 0:
            continue

        title_matches = sum(any(pattern.search(title) for pattern in group) for group in groups)

        scored.append((total_matches, title_matches, prepared.candidate))

    scored.sort(
        key=lambda entry: (
            -entry[0],
            -entry[1],
            entry[2].opportunity_id,
        )
    )

    items = [candidate.to_item() for _, _, candidate in scored[:limit]]

    return DiscoveryOut(
        outcome="ok" if items else "empty",
        mode="full_text",
        items=items,
        coverage_degraded=coverage_degraded,
    )


def rank_full_text(
    terms: Sequence[str],
    candidates: Sequence[OpportunityCandidate],
    *,
    limit: int = DEFAULT_LIMIT,
) -> DiscoveryOut:
    """Run deterministic matching without an external AI provider."""
    request = DiscoveryIn(limit=limit)
    prepared_terms = prepare_terms(terms)

    if not prepared_terms:
        raise ValueError("Discovery ranking requires at least one search term.")

    prepared_candidates, coverage_degraded = _prepare_candidates(candidates)

    return _full_text_result(
        prepared_terms,
        prepared_candidates,
        limit=request.limit,
        coverage_degraded=coverage_degraded,
    )


def _normalize_vector(
    vector: Vector,
) -> tuple[float, ...]:
    """Validate and normalize an embedding vector."""
    if not isinstance(vector, list) or not vector:
        raise AIResponseError("Embedding vector is empty or malformed.")

    if len(vector) > MAX_EMBEDDING_DIMENSIONS:
        raise AIResponseError("Embedding dimensions exceed the Discovery limit.")

    values: list[float] = []

    for value in vector:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise AIResponseError("Embedding vector contains an invalid value.")

        try:
            number = float(value)
        except OverflowError as err:
            raise AIResponseError("Embedding vector exceeds numeric bounds.") from err

        if not math.isfinite(number):
            raise AIResponseError("Embedding vector contains a non-finite value.")

        values.append(number)

    scale = max(abs(value) for value in values)

    if scale == 0:
        raise AIResponseError("Embedding vector has zero magnitude.")

    scaled = [value / scale for value in values]
    magnitude = math.hypot(*scaled)

    return tuple(value / magnitude for value in scaled)


def _validate_vectors(
    vectors: list[Vector],
    *,
    expected_count: int,
    dimensions: int | None = None,
) -> tuple[tuple[float, ...], ...]:
    """Validate vector count, dimensions and numeric contents."""
    if not isinstance(vectors, list) or len(vectors) != expected_count:
        raise AIResponseError("Unexpected embedding vector count.")

    normalized: list[tuple[float, ...]] = []

    for vector in vectors:
        unit_vector = _normalize_vector(vector)

        if dimensions is not None and len(unit_vector) != dimensions:
            raise AIResponseError("Embedding dimensions do not match.")

        normalized.append(unit_vector)

    return tuple(normalized)


def _cosine(
    query: tuple[float, ...],
    document: tuple[float, ...],
) -> float:
    """Calculate cosine similarity between normalized vectors."""
    similarity = math.fsum(left * right for left, right in zip(query, document, strict=True))

    return max(-1.0, min(1.0, similarity))


async def _similarity_result(
    terms: tuple[str, ...],
    candidates: tuple[_PreparedCandidate, ...],
    *,
    embedder: DiscoveryEmbedder,
    limit: int,
    before_dispatch: DispatchAuthorization | None,
    coverage_degraded: bool,
) -> DiscoveryOut:
    """Perform semantic ranking within a shared embedding time budget."""
    query_text = "\n".join(terms)

    deadline = asyncio.get_running_loop().time() + EMBEDDING_TIMEOUT_S

    async def dispatch(texts: Sequence[str], *, kind: Kind) -> list[Vector] | None:
        # Authorization has its own timeout. An embedding deadline
        # must not cancel the switch or processing-policy read.
        if not await _dispatch_is_allowed(before_dispatch):
            return None

        # The same wall-clock deadline still governs new dispatches.
        # No further provider request may start after expiration.
        if asyncio.get_running_loop().time() >= deadline:
            raise TimeoutError("Discovery embedding budget expired.")

        async with asyncio.timeout_at(deadline):
            return await embedder.embed(texts, kind=kind, feature=FEATURE)

    query_vectors = await dispatch([query_text], kind="query")
    if query_vectors is None:
        return DiscoveryOut(outcome="switch_off")

    (query_vector,) = _validate_vectors(query_vectors, expected_count=1)

    normalized_documents: list[tuple[float, ...]] = []
    for start in range(0, len(candidates), DOCUMENT_BATCH_SIZE):
        batch = candidates[start : start + DOCUMENT_BATCH_SIZE]
        document_vectors = await dispatch(
            [prepared.document for prepared in batch],
            kind="document",
        )
        if document_vectors is None:
            return DiscoveryOut(outcome="switch_off")

        normalized_documents.extend(
            _validate_vectors(
                document_vectors,
                expected_count=len(batch),
                dimensions=len(query_vector),
            )
        )

    scored: list[tuple[float, OpportunityCandidate]] = []

    for prepared, document_vector in zip(
        candidates,
        normalized_documents,
        strict=True,
    ):
        similarity = _cosine(query_vector, document_vector)

        if similarity >= MIN_SIMILARITY:
            scored.append((similarity, prepared.candidate))

    scored.sort(
        key=lambda entry: (
            -entry[0],
            entry[1].opportunity_id,
        )
    )

    items = [candidate.to_item() for _, candidate in scored[:limit]]

    return DiscoveryOut(
        outcome="ok" if items else "empty",
        mode="similarity",
        items=items,
        coverage_degraded=coverage_degraded,
    )


def _with_named_documents(
    semantic: DiscoveryOut,
    terms: tuple[str, ...],
    candidates: tuple[_PreparedCandidate, ...],
    *,
    limit: int,
) -> DiscoveryOut:
    """The semantic matches first, then each document that names an interest and is not in
    the result yet. The similarity of a short Turkish text and an English interest is often
    under MIN_SIMILARITY. The mode stays "similarity": the similarity step ran."""
    if semantic.outcome == "switch_off":
        return semantic
    named = _full_text_result(
        terms, candidates, limit=limit, coverage_degraded=semantic.coverage_degraded
    )
    found = {item.opportunity_id for item in semantic.items}
    items = [
        *semantic.items,
        *(item for item in named.items if item.opportunity_id not in found),
    ][:limit]
    return semantic.model_copy(update={"outcome": "ok" if items else "empty", "items": items})


async def rank_discovery(
    terms: Sequence[str],
    candidates: Sequence[OpportunityCandidate],
    *,
    embedder: DiscoveryEmbedder | None,
    limit: int = DEFAULT_LIMIT,
    before_dispatch: DispatchAuthorization | None = None,
    before_fallback: DispatchAuthorization | None = None,
) -> DiscoveryOut:
    """Prefer semantic matching and fall back on expected AI failures.

    Privacy and visibility checks happen before any provider call.
    Unsafe visible documents are excluded with explicit degraded coverage.
    A wholly unsafe visible catalogue remains unavailable.
    A supplied authorization callback is checked before each embedding
    dispatch. Explicit denial returns switch_off without lexical fallback.
    Mounted services also supply a fresh policy check before provider fallback.
    Unexpected programming errors and request cancellation propagate.
    """
    request = DiscoveryIn(limit=limit)
    prepared_terms = prepare_terms(terms)

    if not prepared_terms:
        raise ValueError("Discovery ranking requires at least one search term.")

    prepared_candidates, coverage_degraded = _prepare_candidates(candidates)

    if embedder is None or not prepared_candidates:
        return _full_text_result(
            prepared_terms,
            prepared_candidates,
            limit=request.limit,
            coverage_degraded=coverage_degraded,
        )

    try:
        semantic = await _similarity_result(
            prepared_terms,
            prepared_candidates,
            embedder=embedder,
            limit=request.limit,
            before_dispatch=before_dispatch,
            coverage_degraded=coverage_degraded,
        )
    except (AIError, TimeoutError):
        # An expected provider failure is not authorization to continue
        # processing a revoked source or an unapproved recipient path.
        if not await _dispatch_is_allowed(before_fallback):
            return DiscoveryOut(outcome="switch_off")
        return _full_text_result(
            prepared_terms,
            prepared_candidates,
            limit=request.limit,
            coverage_degraded=coverage_degraded,
        )

    return _with_named_documents(semantic, prepared_terms, prepared_candidates, limit=request.limit)
