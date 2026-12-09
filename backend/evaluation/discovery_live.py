"""Local synthetic Discovery evaluation (WBS-8.3, FR-40–41).

Run from backend/:

    uv run --locked python -m evaluation.discovery_live --rounds 2

Only synthetic data is sent to an explicitly configured local Ollama
instance. This evaluation is not part of the automated test suite.
"""

import argparse
import asyncio
import statistics
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

import httpx

from app.ai.config import AISettings
from app.ai.embeddings import (
    EmbeddingClient,
    OpenAICompatibleEmbeddingBackend,
)
from app.ai.usage import Usage
from app.discovery.models import DiscoveryOut
from app.discovery.ports import OpportunityCandidate
from app.discovery.ranking import (
    EMBEDDING_TIMEOUT_S,
    MIN_SIMILARITY,
    rank_discovery,
    rank_full_text,
)

BASE_URL = "http://127.0.0.1:11434/v1"
MODEL = "qwen3-embedding:0.6b"
DIMENSIONS = 1024

PUBLISHED_AT = datetime(2026, 12, 1, tzinfo=UTC)


@dataclass(frozen=True)
class EvaluationCase:
    case_id: str
    terms: tuple[str, ...]
    relevant: frozenset[int]


def candidate(
    index: int,
    title: str,
    description: str,
    *,
    status="open",
    published=True,
) -> OpportunityCandidate:
    return OpportunityCandidate(
        opportunity_id=UUID(int=index),
        title=title,
        institution="Synthetic University",
        description=description,
        status=status,
        published_at=PUBLISHED_AT if published else None,
        deadline=None,
    )


CANDIDATES = (
    candidate(
        1,
        "Software Research Assistant",
        "Python programming and backend software development.",
    ),
    candidate(
        2,
        "Mobile Robotics Laboratory",
        "Robot navigation, motion planning and autonomous driving.",
        status="closed",
    ),
    candidate(
        3,
        "Biomedical Image Analysis",
        "Medical imaging and MRI segmentation research.",
        status="archived",
    ),
    candidate(
        4,
        "Wireless Communications Laboratory",
        "Kablosuz haberleşme ve radyo frekansı sistemleri.",
    ),
    candidate(
        5,
        "Machine Learning Research",
        "Machine learning, neural networks and deep learning.",
        status="closed",
    ),
    candidate(
        6,
        "Civil Engineering Laboratory",
        "Structural engineering and earthquake-resistant buildings.",
    ),
    candidate(
        7,
        "Private Software Draft",
        "Python and machine learning research.",
        status="draft",
        published=False,
    ),
    candidate(
        8,
        "Unpublished Robotics Research",
        "Autonomous vehicles and mobile robots.",
        published=False,
    ),
)

CASES = (
    EvaluationCase(
        "D01",
        ("Python",),
        frozenset({1}),
    ),
    EvaluationCase(
        "D02",
        ("Autonomous vehicles",),
        frozenset({2}),
    ),
    EvaluationCase(
        "D03",
        ("Medical imaging",),
        frozenset({3}),
    ),
    EvaluationCase(
        "D04",
        ("Kablosuz haberleşme",),
        frozenset({4}),
    ),
    EvaluationCase(
        "D05",
        ("Makine öğrenmesi",),
        frozenset({5}),
    ),
    EvaluationCase(
        "D06",
        ("Structural engineering",),
        frozenset({6}),
    ),
    EvaluationCase(
        "D07",
        ("Python", "Machine learning"),
        frozenset({1, 5}),
    ),
    EvaluationCase(
        "D08",
        ("Marine archaeology",),
        frozenset(),
    ),
)


def result_ids(result: DiscoveryOut) -> list[int]:
    return [item.opportunity_id.int for item in result.items]


@dataclass(frozen=True)
class Measurement:
    case_id: str
    mode: str
    exact: bool
    top_relevant: bool | None
    precision: float | None
    recall: float | None
    seconds: float


def measure(
    case: EvaluationCase,
    result: DiscoveryOut,
    seconds: float,
) -> Measurement:
    ordered = result_ids(result)
    returned = set(ordered)

    # These records must never appear in a Discovery result.
    if returned & {7, 8}:
        raise AssertionError("Discovery exposed a nonpublic opportunity.")

    true_positives = len(returned & case.relevant)

    precision = true_positives / len(returned) if returned else None

    recall = true_positives / len(case.relevant) if case.relevant else None

    top_relevant = bool(ordered and ordered[0] in case.relevant) if case.relevant else None

    return Measurement(
        case_id=case.case_id,
        mode=result.mode or "none",
        exact=returned == case.relevant,
        top_relevant=top_relevant,
        precision=precision,
        recall=recall,
        seconds=seconds,
    )


def display_metric(
    value: float | None,
) -> str:
    return "N/A" if value is None else f"{value:.3f}"


def display_case(
    case: EvaluationCase,
    result: DiscoveryOut,
    measurement: Measurement,
) -> None:
    print(
        f"{case.case_id} "
        f"mode={measurement.mode} "
        f"expected={sorted(case.relevant)} "
        f"actual={result_ids(result)} "
        f"exact={measurement.exact} "
        f"precision={display_metric(measurement.precision)} "
        f"recall={display_metric(measurement.recall)} "
        f"seconds={measurement.seconds:.3f}"
    )


def summarize(
    name: str,
    measurements: list[Measurement],
) -> None:
    print(f"\n--- {name} ---")

    if not measurements:
        print("No completed measurements.")
        return

    exact = sum(m.exact for m in measurements)

    top = [m.top_relevant for m in measurements if m.top_relevant is not None]

    precisions = [m.precision for m in measurements if m.precision is not None]

    recalls = [m.recall for m in measurements if m.recall is not None]

    timings = [m.seconds for m in measurements]

    no_match = [m for m in measurements if m.case_id == "D08"]

    print(f"Exact result sets: {exact}/{len(measurements)}")

    if top:
        print(f"Relevant top result: {sum(top)}/{len(top)}")

    if precisions:
        print(f"Mean precision (nonempty responses only): {statistics.mean(precisions):.3f}")

    if recalls:
        print(f"Mean recall (positive cases only): {statistics.mean(recalls):.3f}")

    if no_match:
        print(f"Correct no-match outcomes: {sum(m.exact for m in no_match)}/{len(no_match)}")

    print(f"Mean latency: {statistics.mean(timings):.3f}s")

    print(f"Median latency: {statistics.median(timings):.3f}s")

    print(f"Maximum latency: {max(timings):.3f}s")


async def evaluate(rounds: int) -> None:
    print("Discovery live synthetic evaluation")
    print(f"Provider: {BASE_URL}")
    print(f"Model: {MODEL}")
    print(f"Dimensions: {DIMENSIONS}")
    print(f"Embedding budget: {EMBEDDING_TIMEOUT_S}s")
    print(f"Similarity threshold: {MIN_SIMILARITY}")
    print(f"Rounds: {rounds}")
    print("Synthetic data only.")

    lexical: list[Measurement] = []
    live: list[Measurement] = []
    usage: list[Usage] = []

    print("\n=== Deterministic lexical baseline ===")

    for case in CASES:
        start = time.perf_counter()

        result = rank_full_text(
            case.terms,
            CANDIDATES,
        )

        measurement = measure(
            case,
            result,
            time.perf_counter() - start,
        )

        lexical.append(measurement)

        display_case(
            case,
            result,
            measurement,
        )

    # Do not load provider addresses or credentials from the
    # environment. Explicitly restrict evaluation to loopback.
    settings = AISettings(
        embedding_base_url=BASE_URL,
        embedding_model=MODEL,
        embedding_api_key="",
        embedding_timeout_s=EMBEDDING_TIMEOUT_S,
        embedding_dimensions=DIMENSIONS,
    )

    async with httpx.AsyncClient(
        trust_env=False,
        follow_redirects=False,
    ) as http_client:
        backend = OpenAICompatibleEmbeddingBackend(
            settings,
            client=http_client,
        )

        embedder = EmbeddingClient(
            backend,
            dimensions=DIMENSIONS,
            timeout_s=EMBEDDING_TIMEOUT_S,
            on_usage=usage.append,
        )

        for round_number in range(1, rounds + 1):
            print(f"\n=== Live round {round_number} ===")

            for case in CASES:
                start = time.perf_counter()

                result = await rank_discovery(
                    case.terms,
                    CANDIDATES,
                    embedder=embedder,
                )

                measurement = measure(
                    case,
                    result,
                    time.perf_counter() - start,
                )

                live.append(measurement)

                display_case(
                    case,
                    result,
                    measurement,
                )

    semantic = [m for m in live if m.mode == "similarity"]

    fallback = [m for m in live if m.mode == "full_text"]

    summarize("Lexical baseline", lexical)

    summarize(
        "Live end-to-end results",
        live,
    )

    summarize(
        "Completed semantic searches only",
        semantic,
    )

    print("\n--- Reliability and usage ---")

    print(f"Semantic completions: {len(semantic)}/{len(live)}")

    print(f"Full-text fallbacks: {len(fallback)}/{len(live)}")

    print(f"Embedding calls: {len(usage)}")

    print(f"Calls reporting a provider batch: {sum(u.ok for u in usage)}/{len(usage)}")

    print(f"Reported embedding input tokens: {sum(u.prompt_tokens for u in usage)}")

    print("Nonpublic result exposure: 0")


def main() -> None:
    parser = argparse.ArgumentParser(description="Local synthetic Discovery evaluation.")

    parser.add_argument(
        "--rounds",
        type=int,
        choices=range(1, 6),
        default=2,
    )

    args = parser.parse_args()

    asyncio.run(evaluate(args.rounds))


if __name__ == "__main__":
    main()
