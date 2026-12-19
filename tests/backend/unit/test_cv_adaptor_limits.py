"""CV Adaptor resource-bound regressions (WBS-4.1, NFR-23)."""

import pytest

from app.ai.llm import LLMGateway
from app.ai.testing import FakeLLM
from app.cv_adaptor import operations
from app.cv_adaptor.evidence import build_evidence
from app.cv_adaptor.service import CvAdaptorService
from app.eligibility.models import Requirement


def requirement(
    skill="Python",
    requirement_id="req-primary",
    label="",
):
    return Requirement(
        id=requirement_id,
        rule_type="skill",
        threshold={"skill": skill},
        label=label,
    )


def oversized_inputs():
    """Independently defined resource-limit fixtures."""

    return [
        pytest.param(
            "X" * 100_001,
            [requirement()],
            "CV text exceeds",
            id="oversized-cv",
        ),
        pytest.param(
            "Skills: Docker\n" * 257,
            [requirement()],
            "Too many CV qualification candidates",
            id="too-many-unmatched-candidates",
        ),
        pytest.param(
            "Skills: Python\n" * 129,
            [requirement()],
            "Too many CV evidence items",
            id="too-many-matching-evidence-items",
        ),
        pytest.param(
            "Skills: Python\n" * 16,
            [
                requirement(
                    requirement_id=f"req-{index}",
                )
                for index in range(33)
            ],
            "Too many requirement evidence associations",
            id="too-many-evidence-associations",
        ),
        pytest.param(
            "Skills: Python",
            [
                requirement(
                    skill="X" * 257,
                )
            ],
            "Requirement threshold exceeds",
            id="oversized-threshold",
        ),
        pytest.param(
            "Skills: Python",
            [
                requirement(
                    requirement_id="X" * 129,
                )
            ],
            "Requirement identifier exceeds",
            id="oversized-identifier",
        ),
        pytest.param(
            "Skills: Python",
            [
                requirement(
                    label="X" * 1025,
                )
            ],
            "Requirement label exceeds",
            id="oversized-local-snapshot-label",
        ),
        pytest.param(
            "Skills: Python",
            [
                requirement(
                    requirement_id=f"req-{index}",
                )
                for index in range(101)
            ],
            "Too many requirements",
            id="too-many-requirements",
        ),
    ]


@pytest.mark.parametrize(
    ("cv_text", "requirements", "message"),
    oversized_inputs(),
)
def test_evidence_builder_rejects_oversized_inputs(
    cv_text,
    requirements,
    message,
):
    with pytest.raises(ValueError, match=message):
        build_evidence(
            cv_text,
            requirements,
        )


@pytest.mark.parametrize(
    ("cv_text", "requirements", "message"),
    oversized_inputs(),
)
async def test_oversized_inputs_prevent_ai_dispatch(
    cv_text,
    requirements,
    message,
):
    fake = FakeLLM([])

    service = CvAdaptorService(
        LLMGateway(
            fake,
            max_retries=0,
        ),
    )

    with pytest.raises(ValueError, match=message):
        await service.generate(
            cv_text,
            requirements,
        )

    assert fake.calls == []


async def test_oversized_prompt_prevents_ai_dispatch():
    requirements = [
        requirement(
            skill="X" * 200,
            requirement_id=(f"req-{index:03d}-" + "a" * 100),
        )
        for index in range(100)
    ]

    fake = FakeLLM([])

    service = CvAdaptorService(
        LLMGateway(
            fake,
            max_retries=0,
        ),
    )

    with pytest.raises(
        ValueError,
        match="CV Adaptor prompt exceeds",
    ):
        await service.generate(
            "Skills: Python",
            requirements,
        )

    assert fake.calls == []


def test_repeated_evidence_does_not_reparse_document(
    monkeypatch,
):
    cv_text = "Education\nDegree: bachelor\n\nSkills\n" + "\n".join(
        "Skills: Python" for _ in range(12)
    )

    parse_calls = 0

    original_parse = operations._parse_sections

    def counted_parse(text):
        nonlocal parse_calls

        parse_calls += 1

        return original_parse(text)

    monkeypatch.setattr(
        operations,
        "_parse_sections",
        counted_parse,
    )

    evidence = build_evidence(
        cv_text,
        [requirement()],
    )

    support = evidence.requirement_support["req-primary"]

    assert len(support) == 12

    assert all(
        "reorder_section" in evidence.suggestion_permissions[evidence_id] for evidence_id in support
    )

    assert parse_calls == 1


def test_candidate_limit_accepts_exact_boundary():
    evidence = build_evidence(
        "Skills: Docker\n" * 256,
        [requirement()],
    )

    assert evidence.requirement_support == {
        "req-primary": {},
    }


def test_evidence_limit_accepts_exact_boundary():
    evidence = build_evidence(
        "Skills: Python\n" * 128,
        [requirement()],
    )

    assert len(evidence.excerpts) == 128

    assert len(evidence.requirement_support["req-primary"]) == 128


def test_association_limit_accepts_exact_boundary():
    evidence = build_evidence(
        "Skills: Python\n" * 16,
        [
            requirement(
                requirement_id=f"req-{index}",
            )
            for index in range(32)
        ],
    )

    association_count = sum(len(support) for support in evidence.requirement_support.values())

    assert association_count == 512


def test_cv_text_limit_accepts_exact_boundary():
    evidence = build_evidence(
        "X" * 100_000,
        [requirement()],
    )

    assert evidence.requirement_support == {
        "req-primary": {},
    }


def test_small_cv_preserves_normal_operations():
    evidence = build_evidence(
        "Education\nDegree: bachelor\n\nSkills\nSkills: SQL",
        [
            requirement(
                skill="Structured Query Language",
            )
        ],
    )

    support = evidence.requirement_support["req-primary"]

    assert list(support.values()) == ["met"]

    evidence_id = next(iter(support))

    assert evidence.keyword_additions == {
        evidence_id: "Structured Query Language",
    }

    assert evidence.suggestion_permissions[evidence_id] == {
        "highlight",
        "reorder_section",
        "add_keyword",
    }


@pytest.mark.parametrize(
    ("threshold", "message"),
    [
        pytest.param(
            {"fields": ["Computer Engineering"] * 65},
            "Requirement threshold exceeds",
            id="oversized-nested-collection",
        ),
        pytest.param(
            {
                "fields": ["Computer Engineering"],
                "extra": [[[[[[[[[["value"]]]]]]]]]],
            },
            "Requirement threshold exceeds",
            id="excessive-nesting-depth",
        ),
    ],
)
async def test_nested_threshold_limits_prevent_dispatch(
    threshold,
    message,
):
    requirements = [
        Requirement(
            id="req-field",
            rule_type="field_of_study",
            threshold=threshold,
        ),
    ]

    fake = FakeLLM([])

    service = CvAdaptorService(
        LLMGateway(
            fake,
            max_retries=0,
        ),
    )

    with pytest.raises(ValueError, match=message):
        await service.generate(
            "Field: Computer Engineering",
            requirements,
        )

    assert fake.calls == []


async def test_aggregate_requirement_snapshot_limit():
    requirements = [
        requirement(
            requirement_id=f"req-{index}",
            label="X" * 1024,
        )
        for index in range(70)
    ]

    fake = FakeLLM([])

    service = CvAdaptorService(
        LLMGateway(
            fake,
            max_retries=0,
        ),
    )

    with pytest.raises(
        ValueError,
        match="Requirement snapshot exceeds",
    ):
        await service.generate(
            "Skills: Python",
            requirements,
        )

    assert fake.calls == []


def test_prompt_limit_counts_utf8_bytes():
    from app.cv_adaptor.limits import validate_prompt_size

    # Each character occupies two UTF-8 bytes.
    validate_prompt_size("é" * 12_000)

    with pytest.raises(
        ValueError,
        match="CV Adaptor prompt exceeds",
    ):
        validate_prompt_size("é" * 12_001)
