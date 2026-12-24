"""Time of the ranking part of the AI search (WBS-15.5; component evidence for MC-04).

MC-04: the AI search answers within 20 s at the 95th percentile, over at least 30 requests.
This script measures ``Ranker.rank`` of WBS-8.2 with the configured models: the embedding of
the CV summary, the similarity shortlist, the parallel LLM batches and the schema check. It
does not measure HTTP, login, the eligibility check or the database, so its result is not the
MC-04 result. Each query of a labelled set (see ``harness.py``) is one request.

A request that falls back (NFR-17) is fast. Thus the report gives the share of LLM answers
and the percentile of the LLM answers next to the percentile of all requests.

The Ranker keeps the vector of each document text that it embedded with success. A request
sends to the embedding server only the document texts that the Ranker does not have: the
texts of a first request, of a request after an embedding failure, and the texts that left
the Ranker's cache. Each sample has ``embedded_documents``: the number of document texts that
the request sent to the embedding server, also when that call then failed. The script counts
them at the embedding client of the Ranker, so the number is what the Ranker did, not a
guess. The report gives the times of the requests with and without such texts apart.

The run uses the model settings of the Most Fitting ranker of the application
(``AI_SEARCH_LLM_*`` when ``AI_SEARCH_LLM_BASE_URL`` is set, else ``LLM_*``). The report names
the settings that it used, the model, the host and the timeout of each server, and the
reasoning effort and the temperature of the LLM. The script does not start the keep-warm loop
of the application: with a cold embedding model, the first request also has the load time.

Usage (settings as in backend/.env.example; the report names the timeouts of the run)::

    uv run python -m evaluation.latency --data evaluation/data/labelled_set_*.json \
        --out latency.json --commit <hash> --machine "<CPU, RAM, GPU>"
"""

import argparse
import asyncio
import json
import math
import os
import platform
import time
from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

import httpx

from app.ai import AISettings, build_embedding_client, build_llm_gateway
from app.ai_search.ranking import Ranker
from app.ai_search.runtime import RANKER_PREFIX, ranker_settings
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
    embedded_documents: int = 0  # document texts that the request sent to the embedder


def percentile(values: list[float], p: float) -> float:
    """Nearest rank: the smallest value with at least p percent of the values at or below it."""
    if not values:
        raise ValueError("no values")
    ordered = sorted(values)
    return ordered[max(1, math.ceil(p / 100 * len(ordered))) - 1]


@contextmanager
def document_count(ranker: Ranker) -> Iterator[list[int]]:
    """Counts the document texts that the Ranker sends to its embedding client.

    The Ranker asks for the vectors of only the texts that are not in its cache, so the
    number is the number of its cache misses, with the texts of a call that failed.
    """
    embed = ranker.embedder.embed
    sent = [0]

    async def counted(texts, *, kind, **options):
        if kind == "document":
            sent[0] += len(texts)
        return await embed(texts, kind=kind, **options)

    ranker.embedder.embed = counted
    try:
        yield sent
    finally:
        ranker.embedder.embed = embed


async def measure(
    docs: dict[str, Doc],
    queries: list[dict],
    ranker: Ranker,
    *,
    clock: Callable[[], float] = time.perf_counter,
) -> list[Sample]:
    """One request after the other, as one student sends them."""
    samples = []
    with document_count(ranker) as sent:
        for q in queries:
            candidates = [docs[i] for i in q.get("candidates") or list(docs)]
            pool = [Opportunity(id=d.id, title="", description=d.text) for d in candidates]
            before = sent[0]
            start = clock()
            ranking = await ranker.rank(q["text"], pool)
            seconds = clock() - start
            samples.append(Sample(q["id"], seconds, ranking.mode.value, sent[0] - before))
    return samples


async def measure_sets(paths: list[Path], ranker: Ranker) -> list[Sample]:
    """All sets in one event loop: the HTTP clients of the models keep their connections, and
    a connection of a closed loop cannot be used again. One Ranker for all sets, so a text of
    an earlier set is not embedded again."""
    samples = []
    for path in paths:
        docs, queries = load(path)
        for sample in await measure(docs, queries, ranker):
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
        # By what the Ranker sent: a request with no document text for the embedding server
        # used only vectors that the Ranker had.
        "with_document_embedding": times([s for s in samples if s.embedded_documents]),
        "without_document_embedding": times([s for s in samples if not s.embedded_documents]),
        "samples": [vars(s) for s in samples],
    }


def to_markdown(report: dict) -> str:
    s = report.get("settings", {})
    modes = ", ".join(f"{mode} {count}" for mode, count in report["modes"].items())
    llm_p95 = report["llm_p95_s"]
    kinds = [
        ("with document embedding", report.get("with_document_embedding")),
        ("no document embedding", report.get("without_document_embedding")),
    ]
    return "\n".join(
        [
            f"### Ranking time of the AI search — {report['requests']} requests"
            " (component evidence, not MC-04)",
            f"LLM `{s.get('llm_model')}` at `{s.get('llm_host')}` (`{s.get('llm_settings')}`), "
            f"reasoning effort {s.get('llm_reasoning_effort')}, "
            f"temperature {none_or(s.get('llm_temperature'))}, "
            f"timeout {s.get('llm_timeout_s')} s; "
            f"embedding `{s.get('embedding_model')}` at `{s.get('embedding_host')}`, "
            f"timeout {s.get('embedding_timeout_s')} s",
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


def none_or(value: object) -> object:
    return "none" if value is None else value


def model_settings(env: Mapping[str, str] | None = None) -> AISettings:
    """The model settings of the Most Fitting ranker of the application: its own settings
    (``AI_SEARCH_LLM_*``) when ``AI_SEARCH_LLM_BASE_URL`` is set, else the ``LLM_*`` settings."""
    return ranker_settings(env)


def settings_report(settings: AISettings, env: Mapping[str, str] | None = None) -> dict:
    """The settings of the run for the report. A key and a full address are never in it."""
    env = os.environ if env is None else env
    own = bool(env.get(RANKER_PREFIX + "BASE_URL", "").strip())
    return {
        "llm_settings": RANKER_PREFIX + "*" if own else "LLM_*",
        "llm_model": settings.llm_model,
        "llm_host": host_of(settings.llm_base_url),
        "llm_timeout_s": settings.llm_timeout_s,
        "llm_max_retries": settings.llm_max_retries,
        "llm_reasoning_effort": settings.llm_reasoning_effort,
        "llm_temperature": settings.llm_temperature,
        "embedding_model": settings.embedding_model,
        "embedding_host": host_of(settings.embedding_base_url),
        "embedding_timeout_s": settings.embedding_timeout_s,
    }


def host_of(base_url: str) -> str:
    """The host only: an address can carry a key."""
    try:
        return httpx.URL(base_url).host
    except httpx.InvalidURL:
        return ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Time the ranking part of the AI search.")
    parser.add_argument("--data", type=Path, nargs="+", required=True, help="labelled sets")
    parser.add_argument("--out", type=Path, help="write the JSON report here")
    parser.add_argument("--commit", default="", help="commit of the code, for the report")
    parser.add_argument("--machine", default="", help="CPU, RAM and GPU, for the report")
    args = parser.parse_args(argv)

    settings = model_settings()
    ranker = Ranker(build_embedding_client(settings), build_llm_gateway(settings))
    samples = asyncio.run(measure_sets(args.data, ranker))
    report = summarize(samples)
    report["settings"] = settings_report(settings)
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
