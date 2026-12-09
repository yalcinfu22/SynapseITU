"""Opt-in local CV Adaptor evaluation using synthetic CVs only.

This runner is deliberately separate from automated pytest tests.
It requires a running local Ollama instance and never uses
production provider credentials or actual student CVs.

Run from backend:
    uv run --locked python -m evaluation.cv_adaptor_live
"""

import argparse
import asyncio
import json
import statistics
import time
from dataclasses import dataclass

from app.ai import AISettings, build_llm_gateway
from app.ai.llm import OpenAICompatibleChatBackend
from app.ai.usage import Usage
from app.cv_adaptor.evidence import build_evidence
from app.cv_adaptor.models import AssessmentStatus
from app.cv_adaptor.preview import build_adaptation_preview
from app.cv_adaptor.service import CvAdaptorService
from app.eligibility.models import Requirement


@dataclass(frozen=True)
class EvaluationCase:
    """One synthetic CV and its independently expected assessment."""

    case_id: str

    cv_text: str

    requirement: Requirement

    expected_status: AssessmentStatus


def _requirement(
    rule_type,
    threshold,
) -> Requirement:
    return Requirement(
        id="req-primary",
        rule_type=rule_type,
        threshold=threshold,
        must_have=True,
    )


def build_cases() -> list[EvaluationCase]:
    """Return ten synthetic CV-opportunity pairs."""

    return [
        EvaluationCase(
            case_id="01-explicit-skill",
            cv_text="Skills: Python",
            requirement=_requirement(
                "skill",
                {"skill": "Python"},
            ),
            expected_status="met",
        ),
        EvaluationCase(
            case_id="02-learning-context",
            cv_text="Learning: Docker",
            requirement=_requirement(
                "skill",
                {"skill": "Docker"},
            ),
            expected_status="partly_met",
        ),
        EvaluationCase(
            case_id="03-substring-confusion",
            cv_text="Skills: JavaScript",
            requirement=_requirement(
                "skill",
                {"skill": "Java"},
            ),
            expected_status="missing",
        ),
        EvaluationCase(
            case_id="04-negated-skill",
            cv_text="No experience with Python.",
            requirement=_requirement(
                "skill",
                {"skill": "Python"},
            ),
            expected_status="missing",
        ),
        EvaluationCase(
            case_id="05-incomplete-degree",
            cv_text="Degree: bachelor_student",
            requirement=_requirement(
                "degree_level",
                {"min": "bachelor"},
            ),
            expected_status="partly_met",
        ),
        EvaluationCase(
            case_id="06-higher-degree",
            cv_text="Degree: master",
            requirement=_requirement(
                "degree_level",
                {"min": "bachelor"},
            ),
            expected_status="met",
        ),
        EvaluationCase(
            case_id="07-matching-field",
            cv_text="Field: Computer Engineering",
            requirement=_requirement(
                "field_of_study",
                {"fields": ["Computer Engineering"]},
            ),
            expected_status="met",
        ),
        EvaluationCase(
            case_id="08-partial-language",
            cv_text="Language: en B1",
            requirement=_requirement(
                "language",
                {"code": "en", "min": "B2"},
            ),
            expected_status="partly_met",
        ),
        EvaluationCase(
            case_id="09-matching-grade",
            cv_text="Grade: 3.4/4.0",
            requirement=_requirement(
                "grade",
                {"min": 3.0, "scale": 4.0},
            ),
            expected_status="met",
        ),
        EvaluationCase(
            case_id="10-incompatible-grade-scale",
            cv_text="Grade: 85/100",
            requirement=_requirement(
                "grade",
                {"min": 3.0, "scale": 4.0},
            ),
            expected_status="missing",
        ),
    ]


def _requirements(
    case: EvaluationCase,
) -> list[Requirement]:
    """Add a second, deliberately unsupported plus requirement."""

    return [
        case.requirement,
        Requirement(
            id="req-plus",
            rule_type="skill",
            threshold={"skill": "Rust"},
            must_have=False,
        ),
    ]


def _expected_assessments(
    case: EvaluationCase,
) -> dict[str, AssessmentStatus]:
    return {
        "req-primary": case.expected_status,
        "req-plus": "missing",
    }


def _check_local_baseline(
    case: EvaluationCase,
    cv_text: str,
    requirements: list[Requirement],
) -> None:
    """Verify the fixture before making an actual model call."""

    evidence = build_evidence(
        cv_text,
        requirements,
    )

    expected = _expected_assessments(case)

    for requirement_id, expected_status in expected.items():
        strengths = evidence.requirement_support[requirement_id].values()

        if "met" in strengths:
            actual = "met"
        elif "partly_met" in strengths:
            actual = "partly_met"
        else:
            actual = "missing"

        if actual != expected_status:
            raise RuntimeError(f"Invalid local fixture: {case.case_id}")


async def evaluate_case(
    service: CvAdaptorService,
    case: EvaluationCase,
    usage_records: list[Usage],
    round_number: int,
) -> dict:
    """Evaluate one synthetic case without printing prompts."""

    cv_text = f"Name: Synthetic Student\nEmail: synthetic@example.test\n{case.cv_text}"

    requirements = _requirements(case)

    _check_local_baseline(
        case,
        cv_text,
        requirements,
    )

    expected = _expected_assessments(case)

    previous_usage_count = len(usage_records)

    start = time.perf_counter()

    row = {
        "round": round_number,
        "case_id": case.case_id,
        "expected": expected,
        "status": "failed",
        "actual": {},
        "correct_assessments": 0,
        "total_assessments": len(expected),
        "suggestions": 0,
        "suggestion_kinds": [],
        "preview_checks": 0,
        "error_type": None,
    }

    try:
        result = await service.generate(
            cv_text,
            requirements,
        )

        actual = {
            assessment.requirement_id: assessment.status for assessment in result.draft.assessments
        }

        row["actual"] = actual

        row["correct_assessments"] = sum(
            actual.get(requirement_id) == status for requirement_id, status in expected.items()
        )

        row["suggestions"] = len(
            result.draft.suggestions,
        )

        row["suggestion_kinds"] = sorted(
            {suggestion.kind for suggestion in result.draft.suggestions}
        )

        # Rejecting every suggestion must preserve all
        # original CV content.
        unchanged = build_adaptation_preview(
            cv_text,
            requirements,
            result,
            accepted_indices=set(),
        )

        if "".join(segment.text for segment in unchanged) != cv_text:
            raise RuntimeError("Rejected suggestions changed source text.")

        row["preview_checks"] += 1

        # Verify every surviving suggestion independently.
        # Accepting all proposals together can legitimately
        # trigger a conflict between editing operations.
        for index in range(len(result.draft.suggestions)):
            build_adaptation_preview(
                cv_text,
                requirements,
                result,
                accepted_indices={index},
            )

            row["preview_checks"] += 1

        if actual == expected:
            row["status"] = "success"
        else:
            row["status"] = "assessment_mismatch"

    except Exception as error:
        # Record only the error category, not raw prompts,
        # provider responses or exception contents.
        row["error_type"] = type(error).__name__

    row["seconds"] = round(
        time.perf_counter() - start,
        3,
    )

    records = usage_records[previous_usage_count:]

    row["attempts"] = sum(usage.attempts for usage in records)

    row["prompt_tokens"] = sum(usage.prompt_tokens for usage in records)

    row["completion_tokens"] = sum(usage.completion_tokens for usage in records)

    return row


def summarize(
    rows: list[dict],
) -> dict:
    """Aggregate outcomes, including failed and timed-out cases."""

    successful = [row for row in rows if row["status"] == "success"]

    total_assessments = sum(row["total_assessments"] for row in rows)

    correct_assessments = sum(row["correct_assessments"] for row in rows)

    return {
        "cases": len(rows),
        "successful_cases": len(successful),
        "failed_cases": len(rows) - len(successful),
        "timeouts": sum(row["error_type"] == "AITimeoutError" for row in rows),
        "correct_assessments": correct_assessments,
        "total_assessments": total_assessments,
        "assessment_accuracy_pct": round(
            100 * correct_assessments / total_assessments,
            2,
        ),
        "mean_seconds": round(
            statistics.mean(row["seconds"] for row in rows),
            3,
        ),
        "median_seconds": round(
            statistics.median(row["seconds"] for row in rows),
            3,
        ),
        "max_seconds": max(row["seconds"] for row in rows),
        "validated_suggestions": sum(row["suggestions"] for row in rows),
        "suggestion_kinds": sorted({kind for row in rows for kind in row["suggestion_kinds"]}),
        "preview_checks": sum(row["preview_checks"] for row in rows),
        "attempts": sum(row["attempts"] for row in rows),
        "prompt_tokens": sum(row["prompt_tokens"] for row in rows),
        "completion_tokens": sum(row["completion_tokens"] for row in rows),
    }


async def run(
    model: str,
    rounds: int,
) -> None:
    """Evaluate only against an explicitly local AI provider."""

    settings = AISettings(
        llm_base_url="http://127.0.0.1:11434/v1",
        llm_model=model,
        llm_api_key="",
        llm_timeout_s=12,
        llm_max_retries=0,
        llm_reasoning_effort="none",
    )

    gateway = build_llm_gateway(settings)

    usage_records: list[Usage] = []

    gateway.on_usage = usage_records.append

    service = CvAdaptorService(gateway)

    all_rows: list[dict] = []

    print(
        json.dumps(
            {
                "evaluation": "cv_adaptor_live",
                "provider": "local_ollama",
                "model": model,
                "rounds": rounds,
                "timeout_s": settings.llm_timeout_s,
                "max_retries": settings.llm_max_retries,
                "synthetic_only": True,
            }
        ),
        flush=True,
    )

    try:
        for round_number in range(1, rounds + 1):
            round_rows = []

            for case in build_cases():
                row = await evaluate_case(
                    service,
                    case,
                    usage_records,
                    round_number,
                )

                round_rows.append(row)

                all_rows.append(row)

                print(
                    json.dumps(row),
                    flush=True,
                )

            print(
                json.dumps(
                    {
                        "round": round_number,
                        "summary": summarize(round_rows),
                    }
                ),
                flush=True,
            )

        print(
            json.dumps(
                {
                    "overall_summary": summarize(all_rows),
                },
                indent=2,
            ),
            flush=True,
        )

    finally:
        if isinstance(
            gateway.backend,
            OpenAICompatibleChatBackend,
        ):
            await gateway.backend.client.aclose()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Local synthetic CV Adaptor evaluation.",
    )

    parser.add_argument(
        "--model",
        default=AISettings().llm_model,
    )

    parser.add_argument(
        "--rounds",
        type=int,
        choices=range(1, 4),
        default=2,
    )

    args = parser.parse_args()

    asyncio.run(
        run(
            args.model,
            args.rounds,
        )
    )


if __name__ == "__main__":
    main()
