"""Validate the synthetic CV fixture and evaluation report without real AI calls."""

import json

import pytest

from app.ai import AISettings
from app.ai.testing import FakeLLM
from app.cv_summary.models import CvSummary
from app.cv_summary.privacy import minimize_cv_text
from app.cv_summary.validation import validate_summary
from evaluation import cv_summary_eval


def test_ten_synthetic_cv_labels_are_grounded():
    cases = json.loads(cv_summary_eval.DATA_PATH.read_text(encoding="utf-8"))
    assert len(cases) == len({case["id"] for case in cases}) == 10
    for case in cases:
        expected = CvSummary(skills=case["skills"], interests=case["interests"])
        assert expected.skills or expected.interests
        assert validate_summary(expected, minimize_cv_text(case["text"])) == expected


@pytest.mark.parametrize("broken", [False, True])
async def test_evaluation_report_detects_empty_and_pending_results(monkeypatch, broken):
    cases = json.loads(cv_summary_eval.DATA_PATH.read_text(encoding="utf-8"))
    answers = [
        json.dumps({"skills": case["skills"], "interests": case["interests"]}) for case in cases
    ]
    if broken:
        answers[:2] = ['{"skills": [], "interests": []}', "invalid", "invalid"]
    fake = FakeLLM(answers)
    monkeypatch.setattr(cv_summary_eval, "OpenAICompatibleChatBackend", lambda *a, **kw: fake)
    report = await cv_summary_eval.evaluate(AISettings())
    assert report["sample_count"] == 10
    assert report["ready_count"] == (9 if broken else 10)
    assert report["exact_match_count"] == (8 if broken else 10)
    assert report["all_exact"] is not broken
    assert report["unexpected_item_count"] == 0
    assert (report["missing_item_count"] > 0) is broken
    assert report["attempts"] == (11 if broken else 10)
    assert report["reported_prompt_tokens"] == 10 * report["attempts"]
