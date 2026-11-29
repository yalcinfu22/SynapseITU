"""Opt-in real-model evaluation of WBS-4.2 on ten synthetic CV texts.

Run from backend: uv run --locked python -m evaluation.cv_summary_eval
No live AI calls are made by pytest. This script is not a PDF-extraction test.
"""

import argparse
import asyncio
import json
from dataclasses import asdict, replace
from pathlib import Path

import httpx

from app.ai import AISettings
from app.ai.llm import LLMGateway, OpenAICompatibleChatBackend
from app.ai.usage import Usage
from app.cv_summary.models import CvSummary
from app.cv_summary.service import CvSummaryService
from app.cv_summary.validation import normalize_phrase

DATA_PATH = Path(__file__).parent / "data" / "cv_summary_samples_v1.json"


def normalized(items: list[str]) -> set[str]:
    return {normalize_phrase(item) for item in items}


async def evaluate(settings: AISettings) -> dict:
    cases = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    if len(cases) != 10 or len({case["id"] for case in cases}) != 10:
        raise ValueError("Expected exactly ten distinct synthetic CVs")
    records: list[Usage] = []
    rows = []
    async with httpx.AsyncClient() as client:
        gateway = LLMGateway(
            OpenAICompatibleChatBackend(settings, client=client),
            timeout_s=settings.llm_timeout_s,
            max_retries=1,
            on_usage=records.append,
        )
        service = CvSummaryService(gateway)
        for case in cases:
            print(f"Evaluating {case['id']}...", flush=True)
            start = len(records)
            result = await service.generate(case["text"])
            actual = result.summary
            expected = CvSummary(skills=case["skills"], interests=case["interests"])
            missing = {}
            unexpected = {}
            for field in ("skills", "interests"):
                found = normalized(getattr(actual, field)) if actual is not None else set()
                wanted = normalized(getattr(expected, field))
                missing[field] = sorted(wanted - found)
                unexpected[field] = sorted(found - wanted)
            exact = (
                actual is not None and not any(missing.values()) and not any(unexpected.values())
            )
            rows.append(
                {
                    "id": case["id"],
                    "status": result.status,
                    "expected": expected.model_dump(),
                    "actual": actual.model_dump() if actual is not None else None,
                    "missing": missing,
                    "unexpected": unexpected,
                    "exact_match": exact,
                    "usage": [asdict(record) for record in records[start:]],
                }
            )
    return {
        "model": settings.llm_model,
        "timeout_seconds": settings.llm_timeout_s,
        "sample_count": len(rows),
        "ready_count": sum(row["status"] == "ready" for row in rows),
        "exact_match_count": sum(row["exact_match"] for row in rows),
        "unexpected_item_count": sum(
            len(items) for row in rows for items in row["unexpected"].values()
        ),
        "missing_item_count": sum(len(items) for row in rows for items in row["missing"].values()),
        "reported_prompt_tokens": sum(record.prompt_tokens for record in records),
        "reported_completion_tokens": sum(record.completion_tokens for record in records),
        "attempts": sum(record.attempts for record in records),
        "all_exact": all(row["exact_match"] for row in rows),
        "cases": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=float, help="Override timeout for this local run only")
    parser.add_argument("--output", type=Path, help="Optional JSON report path")
    args = parser.parse_args()
    settings = AISettings.from_env()
    if args.timeout is not None:
        if args.timeout <= 0:
            parser.error("--timeout must be positive")
        settings = replace(settings, llm_timeout_s=args.timeout)
    report = asyncio.run(evaluate(settings))
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0 if report["all_exact"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
