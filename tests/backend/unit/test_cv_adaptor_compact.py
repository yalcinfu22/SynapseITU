"""Offline compact provider contract, including the normal grounding checks."""

import json

import pytest

from app.ai.errors import AIResponseError
from app.ai.llm import LLMGateway
from app.ai.testing import FakeLLM
from app.cv_adaptor.compact import CompactDraft
from app.cv_adaptor.service import CvAdaptorService
from app.eligibility.models import Requirement
from evaluation.cv_adaptor_live import build_cases, evaluate_case


def service(assessments, suggestions=()):
    answer = json.dumps({"assessments": assessments, "suggestions": suggestions})
    fake = FakeLLM([answer])
    return CvAdaptorService(LLMGateway(fake, max_retries=0), compact_ids=True), fake


REQUIREMENTS = [
    Requirement(id="original-A", rule_type="skill", threshold={"skill": "Python"}),
    Requirement(id="original-B", rule_type="skill", threshold={"skill": "Rust"}),
]
SOURCE = "Name: Hidden Student\nSkills: Docker, Python"
MET = {"id": 1, "status": "met", "refs": [2]}
MISSING = {"id": 2, "status": "missing", "refs": []}


async def test_sparse_evidence_and_reversed_requirement_order():
    model, fake = service(
        [MISSING, MET],
        [
            {"kind": "highlight", "refs": [2]},
            {"kind": "reword", "refs": [1]},
            {"kind": "highlight", "refs": [99]},
        ],
    )
    result = await model.generate(SOURCE, REQUIREMENTS)
    assert len(fake.calls) == 1
    call = fake.calls[0]
    assert call["schema"] is CompactDraft
    prompt = call["messages"][-1]["content"]
    assert "original-" not in prompt and "Hidden" not in prompt and "Docker" not in prompt
    payload = json.loads(prompt)
    assert [item["id"] for item in payload["requirements"]] == [1, 2]
    assert payload["excerpts"] == {"2": "Skills: Python"}
    assert payload["support"] == {"1": {"2": "met"}, "2": {}}
    assert "highlight" in payload["permissions"]["2"]
    assert [(r.requirement_id, r.status, r.evidence_ids) for r in result.draft.assessments] == [
        ("original-B", "missing", []),
        ("original-A", "met", ["ev-2"]),
    ]
    assert [s.model_dump() for s in result.draft.suggestions] == [
        {"kind": "highlight", "evidence_ids": ["ev-2"]}
    ]


@pytest.mark.parametrize(
    "rows",
    [
        [MET],
        [MET, MET],
        [MET, MISSING | {"id": 3}],
        [MET | {"refs": [1]}, MISSING],
        [MET | {"refs": [2, 2]}, MISSING],
        [MET, MISSING | {"refs": [2], "status": "met"}],
        [MET | {"status": "missing", "refs": []}, MISSING],
    ],
)
async def test_compact_responses_still_require_full_grounding(rows):
    model, _ = service(rows)
    with pytest.raises(ValueError):
        await model.generate(SOURCE, REQUIREMENTS)


@pytest.mark.parametrize(
    "change",
    [
        {"id": 0},
        {"id": True},
        {"refs": ["2"]},
        {"refs": [0]},
        {"refs": [257]},
        {"extra": "unrestricted"},
        {"status": "probably"},
    ],
)
async def test_invalid_wire_data_fails_without_retry(change):
    model, fake = service([MET | change, MISSING])
    with pytest.raises(AIResponseError):
        await model.generate(SOURCE, REQUIREMENTS)
    assert len(fake.calls) == 1


async def test_empty_proposals_offer_only_the_cited_and_permitted_highlights():
    model, fake = service([MET, MISSING])
    result = await model.generate(SOURCE, REQUIREMENTS)
    assert len(fake.calls) == 1
    assert [s.model_dump() for s in result.draft.suggestions] == [
        {"kind": "highlight", "evidence_ids": ["ev-2"]}
    ]


@pytest.mark.parametrize(
    "cv_text",
    [
        "Skills: Java",
        # A denied skill, or one after an untrusted scope, in a row of a table.
        "SKILLS Java, Docker, no prior Python experience.",
        "EXPERIENCE\nBuilt a tool\nSKILLS Java, Docker, Python bilgim yok.",
        "EXPERIENCE\nBuilt a tool\nSKILLS Java, Docker\n- Worked with a colleague\n"
        "TECHNICAL SKILLS\nPython, SQL",
    ],
)
async def test_missing_evidence_never_produces_an_edit(cv_text):
    model, _ = service([MISSING | {"id": 1}, MISSING])
    result = await model.generate(cv_text, REQUIREMENTS)
    assert result.draft.suggestions == []


async def test_cited_shared_line_items_are_independent_and_deduplicated():
    reqs = [
        Requirement(id=key, rule_type="skill", threshold={"skill": name})
        for key, name in (("first", "Python"), ("second", "SQL"), ("third", "Python"))
    ]
    model, _ = service([MET | {"refs": [1]}, MET | {"id": 2}, MET | {"id": 3, "refs": [1]}])
    result = await model.generate("Skills: Python, SQL", reqs)
    assert [s.evidence_ids for s in result.draft.suggestions] == [["ev-1"], ["ev-2"]]


@pytest.mark.parametrize("case", build_cases("original"), ids=lambda item: item.case_id)
async def test_timed_suite_when_the_model_only_returns_assessments(case):
    status = case.expected_status
    primary = {"id": 1, "status": status, "refs": [] if status == "missing" else [1]}
    model, fake = service([primary, MISSING])
    outcome = await evaluate_case(model, case, [], 1)
    assert len(fake.calls) == 1
    assert outcome["status"] == "success"
    assert outcome["suggestion_kinds"] == ([] if status == "missing" else ["highlight"])
    assert outcome["preview_checks"] == (1 if status == "missing" else 2)


async def test_preserve_authorized_model_edit_without_adding_a_highlight():
    req = Requirement(id="degree", rule_type="degree_level", threshold={"min": "bachelor"})
    model, _ = service([MET | {"refs": [1]}], [{"kind": "reword", "refs": [1]}])
    result = await model.generate("Degree: master", [req])
    assert [s.kind for s in result.draft.suggestions] == ["reword"]
