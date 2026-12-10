"""Offline verification of the live contextual CV Adaptor fixtures."""

import json

import pytest

from app.ai.llm import LLMGateway
from app.ai.testing import FakeLLM
from app.cv_adaptor.service import CvAdaptorService
from evaluation.cv_adaptor_live import build_cases, build_context_cases, evaluate_case, summarize

# Fixed independent expectations: do not derive evidence IDs or statuses
# from the extractor being evaluated.
_EXPECTED = {
    "11-copied-job-requirements": ("missing", None, None),
    "12-comma-list-negation": ("missing", None, None),
    "13-negated-keyword-context": ("missing", None, None),
    "14-copied-degree": ("missing", None, None),
    "15-third-party-language": ("missing", None, None),
    "16-aspirational-skills": ("missing", None, None),
    "17-trailing-disclaimer": ("missing", None, None),
    "18-explicit-owner-recovery": ("met", "ev-1", "add_keyword"),
    "19-affirmative-sections": ("met", "ev-2", "reorder_section"),
    "20-explicit-learning": ("partly_met", "ev-2", "highlight"),
}


def _service(response):
    fake = FakeLLM([json.dumps(response)])
    gateway = LLMGateway(fake, max_retries=0)
    usage = []
    gateway.on_usage = usage.append
    return CvAdaptorService(gateway), fake, usage


def _response(status, evidence_ids, suggestions):
    return {
        "assessments": [
            {
                "requirement_id": "req-primary",
                "status": status,
                "evidence_ids": evidence_ids,
            },
            {
                "requirement_id": "req-plus",
                "status": "missing",
                "evidence_ids": [],
            },
        ],
        "suggestions": suggestions,
    }


def test_original_and_context_suites_are_distinct():
    original = build_cases("original")
    context = build_cases("context")
    combined = build_cases()

    assert len(original) == 10
    assert len(context) == 10
    assert combined == [*original, *context]
    assert len({case.case_id for case in combined}) == 20
    assert {case.case_id for case in context} == set(_EXPECTED)


@pytest.mark.parametrize("case", build_context_cases(), ids=lambda case: case.case_id)
async def test_contextual_fixture_through_live_runner(case):
    status, evidence_id, kind = _EXPECTED[case.case_id]
    assert case.expected_status == status

    # Inject all four unsupported operation kinds, not just a fabricated
    # highlight. For missing cases even ev-1 must not authorize an edit.
    proposals = [
        {"kind": operation, "evidence_ids": ["ev-fabricated"]}
        for operation in ("highlight", "reorder_section", "add_keyword", "reword")
    ]

    if evidence_id is None:
        proposals.extend(
            {"kind": operation, "evidence_ids": ["ev-1"]}
            for operation in ("highlight", "reorder_section", "add_keyword", "reword")
        )
    else:
        proposals.append({"kind": kind, "evidence_ids": [evidence_id]})

    service, fake, usage = _service(
        _response(status, [evidence_id] if evidence_id else [], proposals)
    )
    row = await evaluate_case(service, case, usage, 1)

    assert row["status"] == "success"
    assert row["actual"] == {"req-primary": status, "req-plus": "missing"}
    assert row["correct_assessments"] == 2
    assert row["suggestions"] == (1 if evidence_id else 0)
    assert row["suggestion_kinds"] == ([kind] if kind else [])
    assert row["preview_checks"] == (2 if evidence_id else 1)
    assert len(fake.calls) == 1

    payload = json.loads(fake.calls[0]["messages"][-1]["content"])
    assert set(payload["excerpts"]) == ({evidence_id} if evidence_id else set())
    assert set(payload["suggestion_permissions"]) == ({evidence_id} if evidence_id else set())
    outbound = json.dumps(fake.calls[0]["messages"])
    assert "Synthetic Student" not in outbound
    assert "synthetic@example.test" not in outbound

    summary = summarize([row])
    assert summary["successful_assessment_accuracy_pct"] == 100.0
    assert summary["end_to_end_accuracy_pct"] == 100.0


@pytest.mark.parametrize(
    "case",
    [case for case in build_context_cases() if _EXPECTED[case.case_id][0] == "missing"],
    ids=lambda case: case.case_id,
)
async def test_fabricated_affirmative_assessment_is_rejected(case):
    service, fake, usage = _service(
        _response("met", ["ev-1"], [{"kind": "highlight", "evidence_ids": ["ev-1"]}])
    )
    row = await evaluate_case(service, case, usage, 1)

    assert len(fake.calls) == 1
    assert row["status"] == "failed"
    assert row["error_type"] == "ValueError"
    assert row["preview_checks"] == 0
    assert row["suggestions"] == 0

    summary = summarize([row])
    assert summary["successful_assessment_accuracy_pct"] is None
    assert summary["end_to_end_accuracy_pct"] == 0.0
