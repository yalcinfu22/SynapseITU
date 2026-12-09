"""Independent Discovery ranking (WBS-8.3, FR-40, FR-41, NFR-17)."""

import asyncio
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from app.ai.embeddings import Kind, Vector
from app.ai.errors import AIError, AIResponseError
from app.discovery.models import DEFAULT_LIMIT, DiscoveryIn, DiscoveryOut
from app.discovery.ports import OpportunityCandidate
from app.discovery.privacy import prepare_document, prepare_terms

FEATURE = "discovery"
EMBEDDING_TIMEOUT_S = 4.0
MIN_SIMILARITY = 0.50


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
) -> tuple[_PreparedCandidate, ...]:
    """Filter private records and prepare visible matching documents."""
    visible_candidates: list[_PreparedCandidate] = []
    seen: set[UUID] = set()

    for candidate in candidates:
        if not candidate.is_visible:
            continue

        if candidate.opportunity_id in seen:
            raise ValueError("Duplicate visible opportunity identifiers.")

        seen.add(candidate.opportunity_id)

        visible_candidates.append(
            _PreparedCandidate(
                candidate=candidate,
                document=prepare_document(candidate),
            )
        )

    return tuple(visible_candidates)


def _full_text_result(
    terms: tuple[str, ...],
    candidates: tuple[_PreparedCandidate, ...],
    *,
    limit: int,
) -> DiscoveryOut:
    """Rank prepared candidates by distinct lexical term matches."""
    patterns = _compile_patterns(terms)
    scored: list[tuple[int, int, OpportunityCandidate]] = []

    for prepared in candidates:
        fields = tuple(_fold(field) for field in prepared.document.splitlines())

        title = fields[0]

        total_matches = sum(any(pattern.search(field) for field in fields) for pattern in patterns)

        if total_matches == 0:
            continue

        title_matches = sum(pattern.search(title) is not None for pattern in patterns)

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

    prepared_candidates = _prepare_candidates(candidates)

    return _full_text_result(
        prepared_terms,
        prepared_candidates,
        limit=request.limit,
    )


def _normalize_vector(
    vector: Vector,
) -> tuple[float, ...]:
    """Validate and normalize an embedding vector."""
    if not isinstance(vector, list) or not vector:
        raise AIResponseError("Embedding vector is empty or malformed.")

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
) -> DiscoveryOut:
    """Perform semantic ranking within a shared embedding time budget."""
    query_text = "\n".join(terms)
    document_texts = [prepared.document for prepared in candidates]

    async with asyncio.timeout(EMBEDDING_TIMEOUT_S):
        query_vectors = await embedder.embed(
            [query_text],
            kind="query",
            feature=FEATURE,
        )

        (query_vector,) = _validate_vectors(
            query_vectors,
            expected_count=1,
        )

        document_vectors = await embedder.embed(
            document_texts,
            kind="document",
            feature=FEATURE,
        )

        normalized_documents = _validate_vectors(
            document_vectors,
            expected_count=len(candidates),
            dimensions=len(query_vector),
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
    )


async def rank_discovery(
    terms: Sequence[str],
    candidates: Sequence[OpportunityCandidate],
    *,
    embedder: DiscoveryEmbedder | None,
    limit: int = DEFAULT_LIMIT,
) -> DiscoveryOut:
    """Prefer semantic matching and fall back on expected AI failures.

    Privacy and visibility checks happen before any provider call.
    Unexpected programming errors and request cancellation propagate.
    """
    request = DiscoveryIn(limit=limit)
    prepared_terms = prepare_terms(terms)

    if not prepared_terms:
        raise ValueError("Discovery ranking requires at least one search term.")

    prepared_candidates = _prepare_candidates(candidates)

    if embedder is None or not prepared_candidates:
        return _full_text_result(
            prepared_terms,
            prepared_candidates,
            limit=request.limit,
        )

    try:
        return await _similarity_result(
            prepared_terms,
            prepared_candidates,
            embedder=embedder,
            limit=request.limit,
        )
    except (AIError, TimeoutError):
        return _full_text_result(
            prepared_terms,
            prepared_candidates,
            limit=request.limit,
        )
