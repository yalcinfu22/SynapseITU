"""Contextual qualification grounding regressions (FR-22, FR-23, NFR-23)."""

import json

import pytest

from app.ai.llm import LLMGateway
from app.ai.testing import FakeLLM
from app.cv_adaptor.evidence import build_evidence
from app.cv_adaptor.models import AdaptationDraft
from app.cv_adaptor.preview import build_adaptation_preview
from app.cv_adaptor.service import AdaptationResult, CvAdaptorService
from app.eligibility.models import Requirement


def requirement(rule_type, threshold):
    return Requirement(
        id="req-primary",
        rule_type=rule_type,
        threshold=threshold,
    )


@pytest.mark.parametrize(
    ("cv_text", "rule_type", "threshold"),
    [
        pytest.param(
            "Target job requirements (not my qualifications)\nSkills: Python",
            "skill",
            {"skill": "Python"},
            id="copied-job-requirements",
        ),
        pytest.param(
            "Qualifications I do not possess:\nSkills: SQL",
            "skill",
            {"skill": "SQL"},
            id="multiline-negation",
        ),
        pytest.param(
            "Skills: No experience with Python, SQL",
            "skill",
            {"skill": "SQL"},
            id="ambiguous-list-negation",
        ),
        pytest.param(
            "Example CV:\nSkills: Python",
            "skill",
            {"skill": "Python"},
            id="example-qualification",
        ),
        pytest.param(
            "Target job requirements:\nDegree: master",
            "degree_level",
            {"min": "bachelor"},
            id="copied-degree",
        ),
        pytest.param(
            "Qualifications I do not possess:\nLanguage: en C1",
            "language",
            {"code": "en", "min": "B2"},
            id="negated-language",
        ),
        pytest.param(
            "Third-party profile:\nSkills: Python",
            "skill",
            {"skill": "Python"},
            id="third-party-qualification",
        ),
        pytest.param(
            "Learning goals:\nSkills: Docker",
            "skill",
            {"skill": "Docker"},
            id="ambiguous-learning-goal",
        ),
    ],
)
def test_nonaffirmative_context_has_no_support(
    cv_text,
    rule_type,
    threshold,
):
    evidence = build_evidence(
        cv_text,
        [requirement(rule_type, threshold)],
    )

    assert evidence.requirement_support == {
        "req-primary": {},
    }

    assert evidence.excerpts == {}
    assert evidence.suggestion_permissions == {}
    assert evidence.source_spans == {}
    assert evidence.keyword_additions == {}
    assert evidence.rewordings == {}


@pytest.mark.parametrize(
    ("cv_text", "skill", "expected_status"),
    [
        (
            "Skills: Python, SQL",
            "Python",
            "met",
        ),
        (
            "Learning: Docker",
            "Docker",
            "partly_met",
        ),
        (
            "Skills\nSkills: Python",
            "Python",
            "met",
        ),
    ],
)
def test_affirmative_and_learning_context_remains_supported(
    cv_text,
    skill,
    expected_status,
):
    evidence = build_evidence(
        cv_text,
        [requirement("skill", {"skill": skill})],
    )

    assert list(evidence.requirement_support["req-primary"].values()) == [expected_status]


@pytest.mark.parametrize(
    ("cv_text", "rule_type", "threshold", "operation"),
    [
        pytest.param(
            "Target job requirements:\nSkills: SQL",
            "skill",
            {"skill": "Structured Query Language"},
            "add_keyword",
            id="unsupported-keyword",
        ),
        pytest.param(
            "Example qualifications:\nDegree: master",
            "degree_level",
            {"min": "bachelor"},
            "reword",
            id="unsupported-degree-rewording",
        ),
        pytest.param(
            "Target job requirements:\nLanguage: en C1",
            "language",
            {"code": "en", "min": "B2"},
            "reword",
            id="unsupported-language-rewording",
        ),
    ],
)
def test_nonaffirmative_context_cannot_authorize_edit(
    cv_text,
    rule_type,
    threshold,
    operation,
):
    requirements = [requirement(rule_type, threshold)]

    evidence = build_evidence(
        cv_text,
        requirements,
    )

    assert all(
        operation not in permissions for permissions in evidence.suggestion_permissions.values()
    )

    assert evidence.keyword_additions == {}
    assert evidence.rewordings == {}


@pytest.mark.parametrize(
    "cv_text",
    [
        "Target job requirements (not my qualifications)\nSkills: SQL",
        "Skills: SQL\n\nNot my own qualifications.",
        "Skills: SQL\n\nThe qualifications belong to my colleague.",
        "Skills: SQL\n\nBeceriler bana ait de\u011fil.",
    ],
)
async def test_missing_qualification_cannot_produce_accepted_edit(cv_text):

    requirements = [
        requirement(
            "skill",
            {"skill": "Structured Query Language"},
        ),
    ]

    response = {
        "assessments": [
            {
                "requirement_id": "req-primary",
                "status": "missing",
                "evidence_ids": [],
            },
        ],
        "suggestions": [
            {
                "kind": "add_keyword",
                "evidence_ids": ["ev-1"],
            },
            {
                "kind": "highlight",
                "evidence_ids": ["ev-1"],
            },
        ],
    }

    fake = FakeLLM([json.dumps(response)])

    service = CvAdaptorService(
        LLMGateway(
            fake,
            max_retries=0,
        ),
    )

    result = await service.generate(
        cv_text,
        requirements,
    )

    assert result.draft.assessments[0].status == "missing"
    assert result.draft.suggestions == []
    assert len(fake.calls) == 1

    preview = build_adaptation_preview(
        cv_text,
        requirements,
        result,
        accepted_indices=set(),
    )

    assert "".join(segment.text for segment in preview) == cv_text
    assert not any(segment.highlighted for segment in preview)


@pytest.mark.parametrize(
    "cv_text",
    [
        "Target job requirements:\nSkills: SQL",
        "Skills: SQL\n\nNot my own qualifications.",
        "Skills: SQL\n\nThe qualifications belong to my colleague.",
        "Skills: SQL\n\nBeceriler bana ait de\u011fil.",
    ],
)
def test_preview_rejects_fabricated_qualification(cv_text):

    requirements = [
        requirement(
            "skill",
            {"skill": "Structured Query Language"},
        ),
    ]

    evidence = build_evidence(
        cv_text,
        requirements,
    )

    draft = AdaptationDraft.model_validate(
        {
            "assessments": [
                {
                    "requirement_id": "req-primary",
                    "status": "met",
                    "evidence_ids": ["ev-1"],
                },
            ],
            "suggestions": [
                {
                    "kind": "add_keyword",
                    "evidence_ids": ["ev-1"],
                },
            ],
        },
    )

    result = AdaptationResult(
        draft=draft,
        evidence=evidence,
    )

    with pytest.raises(ValueError):
        build_adaptation_preview(
            cv_text,
            requirements,
            result,
            accepted_indices={0},
        )


@pytest.mark.parametrize(
    "cv_text",
    [
        "Target job requirements:\n\nSkills: Python",
        "Target job requirements:\n\nSkills\nSkills: Python",
        "Unknown heading:\nSkills: Python",
        "Skills: Python\nThese are not my qualifications.",
        "Skills: Python, no experience with SQL",
        "Skills: Planning to learn SQL, Python",
        "Skills: No experience with Python,\nSkills: Python",
        "Hedef iş gereksinimleri:\nSkills: Python",
        "Sahip olmadığım beceriler:\nSkills: Python",
        "Skills: Python, SQL bilmiyorum",
    ],
)
def test_ambiguous_context_fails_closed(cv_text):
    evidence = build_evidence(
        cv_text,
        [requirement("skill", {"skill": "Python"})],
    )

    assert evidence.requirement_support == {
        "req-primary": {},
    }
    assert evidence.suggestion_permissions == {}


def test_explicit_owner_section_restores_affirmative_context():
    cv_text = "Target job requirements:\nSkills: Python\n\nMy qualifications:\nSkills: SQL"

    evidence = build_evidence(
        cv_text,
        [
            Requirement(
                id="req-python",
                rule_type="skill",
                threshold={"skill": "Python"},
            ),
            Requirement(
                id="req-sql",
                rule_type="skill",
                threshold={"skill": "SQL"},
            ),
        ],
    )

    assert evidence.requirement_support["req-python"] == {}
    assert list(evidence.requirement_support["req-sql"].values()) == ["met"]


def test_ambiguous_document_disallows_section_reordering():
    cv_text = (
        "Education\n"
        "Degree: bachelor\n"
        "\n"
        "Skills\n"
        "Skills: Python\n"
        "\n"
        "Projects\n"
        "Target job requirements:\n"
        "Skills: SQL"
    )

    evidence = build_evidence(
        cv_text,
        [requirement("skill", {"skill": "Python"})],
    )

    support = evidence.requirement_support["req-primary"]

    assert list(support.values()) == ["met"]

    evidence_id = next(iter(support))

    assert "highlight" in evidence.suggestion_permissions[evidence_id]
    assert "reorder_section" not in evidence.suggestion_permissions[evidence_id]


@pytest.mark.parametrize(
    "cv_text",
    [
        "Skills: Python\n\nThese are not my qualifications.",
        "Skills: Python\n\nThe above qualifications belong to another person.",
        "Skills: Python\n\nNot my qualifications.",
        "Skills: Python\n\nNot my own qualifications.",
        "Skills: Python\n\nThe qualifications belong to my colleague.",
        "Skills: Python\n\nBeceriler bana ait de\u011fil.",
        "Skills: Python\n\nNot my own skills.",
        "Skills: Python\n\nThe skills are not mine.",
        "Skills: Python\n\nBeceriler bana ait degil.",
    ],
)
def test_retrospective_disclaimer_invalidates_previous_evidence(
    cv_text,
):
    evidence = build_evidence(
        cv_text,
        [requirement("skill", {"skill": "Python"})],
    )

    assert evidence.requirement_support == {
        "req-primary": {},
    }
    assert evidence.excerpts == {}
    assert evidence.suggestion_permissions == {}
    assert evidence.source_spans == {}


@pytest.mark.parametrize(
    ("cv_text", "skill", "expected_status"),
    [
        (
            "Skills: Machine Learning",
            "Machine Learning",
            "met",
        ),
        (
            "Skills: Deep Learning",
            "Deep Learning",
            "met",
        ),
        (
            "Skills: Machine-Learning",
            "Machine-Learning",
            "met",
        ),
        (
            "Learning: Deep Learning",
            "Deep Learning",
            "partly_met",
        ),
    ],
)
def test_learning_in_technical_skill_name(
    cv_text,
    skill,
    expected_status,
):
    evidence = build_evidence(
        cv_text,
        [requirement("skill", {"skill": skill})],
    )

    assert list(evidence.requirement_support["req-primary"].values()) == [expected_status]


@pytest.mark.parametrize(
    "cv_text",
    [
        "Skills: learning Python, SQL",
        "Skills: Python (learning), SQL",
    ],
)
def test_ambiguous_learning_annotation_remains_unsupported(
    cv_text,
):
    evidence = build_evidence(
        cv_text,
        [requirement("skill", {"skill": "SQL"})],
    )

    assert evidence.requirement_support == {
        "req-primary": {},
    }
    assert evidence.suggestion_permissions == {}


def test_new_job_section_preserves_prior_affirmative_evidence():
    cv_text = "Skills: SQL\n\nTarget job requirements (not my qualifications)\nSkills: Python"

    evidence = build_evidence(
        cv_text,
        [
            Requirement(
                id="req-sql",
                rule_type="skill",
                threshold={"skill": "SQL"},
            ),
            Requirement(
                id="req-python",
                rule_type="skill",
                threshold={"skill": "Python"},
            ),
        ],
    )

    assert list(evidence.requirement_support["req-sql"].values()) == ["met"]

    assert evidence.requirement_support["req-python"] == {}


# A real CV starts with the name of the student, and often a one-line headline, before its
# first label or heading. These lines are not a context of the qualifications below them.


@pytest.mark.parametrize(
    "cv_text",
    [
        "Arda Yilmaz\nComputer Engineering student\nSkills: Python, SQL, React",
        "Arda Yilmaz\n\nSkills\nSkills: Python, SQL, React",
    ],
)
def test_the_name_and_headline_at_the_top_of_a_cv_keep_its_skills(cv_text):
    evidence = build_evidence(
        cv_text,
        [requirement("skill", {"skill": "Python"})],
    )

    assert list(evidence.requirement_support["req-primary"].values()) == ["met"]


@pytest.mark.parametrize(
    "cv_text",
    [
        "Arda Yilmaz\nTarget job requirements\nSkills: Python",
        "Arda Yilmaz\nHedef iş gereksinimleri\nSkills: Python",
        "Arda Yilmaz\nUnknown heading:\nSkills: Python",
        "Arda Yilmaz\nInterested in learning Python\nSkills: Python",
        "Arda Yilmaz\nI have no Python experience\nSkills: Python",
        "Arda Yilmaz\nI want to learn Python\nSkills: Python",
        "Arda Yilmaz\nSkills: SQL\nSome text of another person\nSkills: Python",
        "Arda Yilmaz\nSkills: SQL\nA line of unknown prose\nSkills: Python",
    ],
)
def test_a_name_line_does_not_open_a_context_that_fails_closed(cv_text):
    evidence = build_evidence(
        cv_text,
        [requirement("skill", {"skill": "Python"})],
    )

    assert evidence.requirement_support == {"req-primary": {}}
