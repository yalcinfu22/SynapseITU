"""Time of the ranking part of the AI search (WBS-15.5; component evidence for MC-04).

MC-04: the AI search answers within 20 s at the 95th percentile, over at least 30 requests.
This script measures ``Ranker.rank`` of WBS-8.2 with the configured models: the embedding of
the CV summary, the similarity shortlist, the parallel LLM batches and the schema check. It
does not measure HTTP, login, the eligibility check or the database, so its result is not the
MC-04 result. Each query of a labelled set (see ``harness.py``) is one request.

A request that falls back (NFR-17) is fast. Thus the report gives the share of LLM answers
and the percentile of the LLM answers next to the percentile of all requests.

The Ranker keeps the vector of each document text that it embedded. So a request that ranks
a document for the first time in the run also embeds it, and it is slower than a request
with no new document. Each sample has its number of new documents, and the report gives the
times of the two kinds of requests apart.

Usage (settings as in backend/.env.example; the report names the timeouts of the run)::

    uv run python -m evaluation.latency --data evaluation/data/labelled_set_*.json \
        --out latency.json --commit <hash> --machine "<CPU, RAM, GPU>"
"""

import argparse
import asyncio
import json
import math
import platform
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from app.ai import AISettings, build_embedding_client, build_llm_gateway
from app.ai_search.ranking import Ranker
from app.eligibility.models import Opportunity
from evaluation.baselines import Doc
from evaluation.harness import load

MIN_REQUESTS = 30  # MC-04
TARGET_S = 20  # MC-04


@dataclass(frozen=True)
class Sample:
    query_id: str
    seconds: float
    mode: str  # "llm", or the fallback "similarity" or "full_text"
    new_documents: int = 0  # documents that no earlier request of the run ranked


def percentile(values: list[float], p: float) -> float:
    """Nearest rank: the smallest value with at least p percent of the values at or below it."""
    if not values:
        raise ValueError("no values")
    ordered = sorted(values)
    return ordered[max(1, math.ceil(p / 100 * len(ordered))) - 1]


async def measure(
    docs: dict[str, Doc],
    queries: list[dict],
    ranker: Ranker,
    *,
    clock: Callable[[], float] = time.perf_counter,
    seen: set[str] | None = None,
) -> list[Sample]:
    """One request after the other, as one student sends them.

    ``seen`` has the document texts that the earlier requests of the run ranked; a caller
    that measures more than one set with one ranker gives the same set to each call.
    """
    seen = set() if seen is None else seen
    samples = []
    for q in queries:
        candidates = [docs[i] for i in q.get("candidates") or list(docs)]
        pool = [Opportunity(id=d.id, title="", description=d.text) for d in candidates]
        new = {d.text for d in candidates} - seen
        seen |= new
        start = clock()
        ranking = await ranker.rank(q["text"], pool)
        samples.append(Sample(q["id"], clock() - start, ranking.mode.value, len(new)))
    return samples


async def measure_sets(paths: list[Path], ranker: Ranker) -> list[Sample]:
    """All sets in one event loop: the HTTP clients of the models keep their connections, and
    a connection of a closed loop cannot be used again."""
    samples = []
    seen: set[str] = set()  # one ranker, thus one cache of document vectors for all sets
    for path in paths:
        docs, queries = load(path)
        for sample in await measure(docs, queries, ranker, seen=seen):
            samples.append(replace(sample, query_id=f"{path.stem}:{sample.query_id}"))
    return samples


def times(samples: list[Sample]) -> dict | None:
    """The times of one kind of requests; None when the run has no request of that kind."""
    if not samples:
        return None
    seconds = [s.seconds for s in samples]
    return {
        "requests": len(seconds),
        "p50_s": percentile(seconds, 50),
        "p95_s": percentile(seconds, 95),
        "max_s": max(seconds),
    }


def summarize(samples: list[Sample]) -> dict:
    seconds = [s.seconds for s in samples]
    llm = [s.seconds for s in samples if s.mode == "llm"]
    return {
        "requests": len(samples),
        "enough_requests": len(samples) >= MIN_REQUESTS,
        "modes": dict(Counter(s.mode for s in samples)),
        "llm_share": round(len(llm) / len(samples), 4),
        "first_request_s": seconds[0],
        "p50_s": percentile(seconds, 50),
        "p95_s": percentile(seconds, 95),
        "max_s": max(seconds),
        "llm_p95_s": percentile(llm, 95) if llm else None,
        # A request with a new document also embeds it; the other requests use kept vectors.
        "with_new_documents": times([s for s in samples if s.new_documents]),
        "without_new_documents": times([s for s in samples if not s.new_documents]),
        "samples": [vars(s) for s in samples],
    }


def to_markdown(report: dict) -> str:
    s = report.get("settings", {})
    modes = ", ".join(f"{mode} {count}" for mode, count in report["modes"].items())
    llm_p95 = report["llm_p95_s"]
    kinds = [
        ("with new documents", report.get("with_new_documents")),
        ("no new documents", report.get("without_new_documents")),
    ]
    return "\n".join(
        [
            f"### Ranking time of the AI search — {report['requests']} requests"
            " (component evidence, not MC-04)",
            f"LLM `{s.get('llm_model')}`, timeout {s.get('llm_timeout_s')} s; "
            f"embedding `{s.get('embedding_model')}`, timeout {s.get('embedding_timeout_s')} s",
            f"Modes: {modes}",
            "",
            "| Requests | p50 (s) | p95 (s) | max (s) | p95 of the LLM answers (s) | first (s) |",
            "|---|---|---|---|---|---|",
            f"| all | {report['p50_s']:.2f} | {report['p95_s']:.2f} | {report['max_s']:.2f} "
            f"| {'none' if llm_p95 is None else format(llm_p95, '.2f')} "
            f"| {report['first_request_s']:.2f} |",
        ]
        + [
            f"| {name} ({kind['requests']}) | {kind['p50_s']:.2f} | {kind['p95_s']:.2f} "
            f"| {kind['max_s']:.2f} | | |"
            for name, kind in kinds
            if kind
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Time the ranking part of the AI search.")
    parser.add_argument("--data", type=Path, nargs="+", required=True, help="labelled sets")
    parser.add_argument("--out", type=Path, help="write the JSON report here")
    parser.add_argument("--commit", default="", help="commit of the code, for the report")
    parser.add_argument("--machine", default="", help="CPU, RAM and GPU, for the report")
    args = parser.parse_args(argv)

    settings = AISettings.from_env()
    ranker = Ranker(build_embedding_client(settings), build_llm_gateway(settings))
    samples = asyncio.run(measure_sets(args.data, ranker))
    report = summarize(samples)
    report["settings"] = {
        "llm_model": settings.llm_model,
        "llm_timeout_s": settings.llm_timeout_s,
        "llm_max_retries": settings.llm_max_retries,
        "embedding_model": settings.embedding_model,
        "embedding_timeout_s": settings.embedding_timeout_s,
    }
    report["target_s"] = TARGET_S
    report["run"] = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "commit": args.commit,
        "machine": args.machine,
        "platform": platform.platform(),
        "data": [path.name for path in args.data],
    }
    print(to_markdown(report))
    if not report["enough_requests"]:
        print(f"\nFewer than {MIN_REQUESTS} requests: not sufficient for MC-04.")
    if args.out:
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
