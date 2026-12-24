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


# The text of a PDF CV has no blank lines: its section headings are the only boundaries.
# Under a skills heading, a line with a sub-label ("Frontend: React") is a list of skills.
# Prose or a doubt in another section (education, experience) does not take them away.

CV_IN_SECTIONS = """Deniz Aydin
Computer Engineering student building backend and AI tools
EDUCATION
Istanbul Technical University - B.Sc. Computer Engineering, 2023 - present
TECHNICAL SKILLS
Languages: Python, Java, C++
Backend & AI: FastAPI, Flask, Docker
Frontend: React, TypeScript
Data & tools: SQL, Pandas, Git
EXPERIENCE
Software intern, Example Robotics Ltd., Summer 2025
Rewrote a test service in FastAPI; the old one did not meet the latency requirements.
SELECTED PROJECTS
Campus robot: path planner in Python and C++ with a React dashboard
INTERESTS: Robotics, Computer vision"""


@pytest.mark.parametrize(
    ("skill", "source_line"),
    [
        ("TypeScript", "Frontend: React, TypeScript"),
        ("Python", "Languages: Python, Java, C++"),
        ("SQL", "Data & tools: SQL, Pandas, Git"),
    ],
)
def test_the_sub_labels_of_a_skills_section_are_evidence_in_a_cv_with_sections(skill, source_line):
    evidence = build_evidence(CV_IN_SECTIONS, [requirement("skill", {"skill": skill})])

    support = evidence.requirement_support["req-primary"]
    assert list(support.values()) == ["met"]
    [evidence_id] = support
    assert CV_IN_SECTIONS[slice(*evidence.source_spans[evidence_id])] == source_line


@pytest.mark.parametrize(
    "cv_text",
    [
        # A sub-label outside a skills section is not a list of skills.
        "Deniz Aydin\nFrontend: React, TypeScript",
        "Deniz Aydin\nEXPERIENCE\nFrontend: React, TypeScript",
        # A doubt in the skills section takes the whole section away.
        "TECHNICAL SKILLS\nFrontend: React, TypeScript\nNo experience with TypeScript",
        "TECHNICAL SKILLS\nFrontend: React\nNot used: TypeScript",
        "TECHNICAL SKILLS\nFrontend: React, TypeScript\nI did not use TypeScript, only React.",
        "TECHNICAL SKILLS\nFrontend: React, TypeScript\nBackend: planning to learn Go",
        "TECHNICAL SKILLS\nFrontend: React, TypeScript, planning to learn Vue",
        # A declared scope that is not the student's own still holds after a section heading.
        "Target job requirements\nTECHNICAL SKILLS\nFrontend: React, TypeScript",
        "Hedef iş gereksinimleri:\nTECHNICAL SKILLS\nFrontend: React, TypeScript",
        # An ownership denial in a later section takes all evidence away.
        "TECHNICAL SKILLS\nFrontend: React, TypeScript\nEXPERIENCE\nNot my qualifications",
        "Not my qualifications\nTECHNICAL SKILLS\nFrontend: React, TypeScript",
        # Unknown text in the skills section blocks it.
        "TECHNICAL SKILLS\nA list of a friend\nFrontend: React, TypeScript",
    ],
)
def test_a_skills_section_with_a_doubt_or_outside_its_scope_fails_closed(cv_text):
    evidence = build_evidence(cv_text, [requirement("skill", {"skill": "TypeScript"})])

    assert evidence.requirement_support == {"req-primary": {}}


# Under a skills heading, a plain line with a list ("Python, Java, SQL", "Docker | Git",
# "• Linux; Bash") is a list of skills too.

CV_WITH_PLAIN_LISTS = """Deniz Aydin
EDUCATION
Istanbul Technical University - B.Sc. Computer Engineering, 2023 - present
TECHNICAL SKILLS
Python, Java, SQL
Docker | Git
• Linux; Bash
Pandas, NumPy.
EXPERIENCE
Rewrote a test service; the old one did not meet the latency requirements."""


@pytest.mark.parametrize(
    ("skill", "source_line"),
    [
        ("SQL", "Python, Java, SQL"),
        ("Git", "Docker | Git"),
        ("Bash", "• Linux; Bash"),
        ("Pandas", "Pandas, NumPy."),
    ],
)
def test_a_plain_list_under_a_skills_heading_is_evidence(skill, source_line):
    evidence = build_evidence(CV_WITH_PLAIN_LISTS, [requirement("skill", {"skill": skill})])

    support = evidence.requirement_support["req-primary"]
    assert list(support.values()) == ["met"]
    [evidence_id] = support
    assert CV_WITH_PLAIN_LISTS[slice(*evidence.source_spans[evidence_id])] == source_line


@pytest.mark.parametrize(
    "cv_text",
    [
        # A plain list outside a skills section is not a list of skills.
        "Deniz Aydin\nEXPERIENCE\nPython, Java, SQL",
        "Deniz Aydin\nPython, Java, SQL",
        # A doubt or a wish to learn in the list takes the section away.
        "TECHNICAL SKILLS\nPython, Java, SQL, planning to learn Rust",
        "TECHNICAL SKILLS\nPython, Java, SQL\nlearning Rust, Go",
        "TECHNICAL SKILLS\nPython, Java, SQL\nNo SQL, only NoSQL",
        # A sentence is not a list, and it blocks the section.
        "TECHNICAL SKILLS\nWrote the reports of a friend in SQL\nPython, Java, SQL",
        "TECHNICAL SKILLS\nPython and SQL.",
        "TECHNICAL SKILLS\nSQL, the reports that a friend wrote",
    ],
)
def test_a_plain_list_with_a_doubt_or_outside_a_skills_section_fails_closed(cv_text):
    evidence = build_evidence(cv_text, [requirement("skill", {"skill": "SQL"})])

    assert evidence.requirement_support == {"req-primary": {}}


# A denial of ownership goes across ordinary headings, until a section of the applicant.


@pytest.mark.parametrize("skill", ["Python", "SQL"])
@pytest.mark.parametrize(
    "cv_text",
    [
        "The following skills are not mine.\nTECHNICAL SKILLS\nPython, SQL",
        "The following skills are not mine.\nSkills: Python, SQL",
        "Here are the skills of my colleague.\nTECHNICAL SKILLS\nPython, SQL",
        "Here are the skills of my colleague.\nSkills: Python, SQL",
        "Aşağıdaki beceriler bana ait değildir.\nTEKNİK BECERİLER\nPython, SQL",
        "İş arkadaşımın becerileri aşağıdadır.\nSkills: Python, SQL",
        "None of these skills are mine.\nTECHNICAL SKILLS\nPython, SQL",
        "Bu becerilere sahip değilim.\nTEKNİK BECERİLER\nPython, SQL",
        "The skills below are not my skills.\nTECHNICAL SKILLS\nPython, SQL",
        # another person has the skills, or the person only wants to learn them
        "My colleague has these skills.\nTECHNICAL SKILLS\nPython, SQL",
        "I want to learn the following skills.\nTECHNICAL SKILLS\nPython, SQL",
        "I am currently learning the skills below.\nTECHNICAL SKILLS\nPython, SQL",
        "These are the skills that I want to learn.\nTECHNICAL SKILLS\nPython, SQL",
        "İş arkadaşım bu becerilere sahip.\nTECHNICAL SKILLS\nPython, SQL",
        "Aşağıdaki becerileri öğrenmek istiyorum.\nTECHNICAL SKILLS\nPython, SQL",
        "Bu becerileri öğreniyorum.\nTECHNICAL SKILLS\nPython, SQL",
        "Öğrenmek istediğim beceriler aşağıdadır.\nTECHNICAL SKILLS\nPython, SQL",
        "I will learn these skills.\nTECHNICAL SKILLS\nPython, SQL",
        "I have no experience with the following skills.\nTECHNICAL SKILLS\nPython, SQL",
        "I have never used the technologies below.\nTECHNICAL SKILLS\nPython, SQL",
        "I do not yet have the following skills.\nTECHNICAL SKILLS\nPython, SQL",
        "The following skills are missing.\nTECHNICAL SKILLS\nPython, SQL",
        "The employer expects the following skills.\nTECHNICAL SKILLS\nPython, SQL",
        "These are skills required for the job.\nTECHNICAL SKILLS\nPython, SQL",
        "The skills below belong to my teammate.\nTECHNICAL SKILLS\nPython, SQL",
        "My supervisor has all of these skills.\nTECHNICAL SKILLS\nPython, SQL",
        "Bu beceriler bende yok.\nTECHNICAL SKILLS\nPython, SQL",
        "Aşağıdaki teknolojileri bilmiyorum.\nTECHNICAL SKILLS\nPython, SQL",
        "Bu teknolojileri hiç kullanmadım.\nTECHNICAL SKILLS\nPython, SQL",
        "Aşağıdaki teknolojileri öğrenmeyi planlıyorum.\nTECHNICAL SKILLS\nPython, SQL",
        "Aşağıdaki yetkinlikler ilanda isteniyor.\nTECHNICAL SKILLS\nPython, SQL",
        "İş arkadaşımın bildiği teknolojiler aşağıdadır.\nTECHNICAL SKILLS\nPython, SQL",
        # also over an empty line and a section between them
        "The following skills are not\nmine.\n\nEDUCATION\nDegree: bachelor\n\nTECHNICAL SKILLS\nPython, SQL",
        "Please note that the technical skills below are not\nmine.\nTECHNICAL SKILLS\nPython, SQL",
        # after the skills, and as a heading
        "TECHNICAL SKILLS\nPython, SQL\nThese skills are not mine.",
        "Skills: Python, SQL\n\nBu beceriler bana ait değildir.",
        "TECHNICAL SKILLS\nSkills I do not have:\n- Python, SQL",
        "TECHNICAL SKILLS\nColleague:\n- Python, SQL",
        "Arkadaşımın becerileri:\nTEKNİK BECERİLER\nPython, SQL",
        "TECHNICAL SKILLS\nFriend: Python, SQL",
    ],
)
def test_skills_of_another_person_are_not_evidence_after_a_heading(cv_text, skill):
    evidence = build_evidence(cv_text, [requirement("skill", {"skill": skill})])

    assert evidence.requirement_support == {"req-primary": {}}


@pytest.mark.parametrize(
    "cv_text",
    [
        "EXPERIENCE\nI did not need a new database.\nTECHNICAL SKILLS\nPython, SQL",
        "EXPERIENCE\nI worked with a colleague on the new API.\nTECHNICAL SKILLS\nPython, SQL",
        "EXPERIENCE\nI helped a friend; the design is not mine.\nTECHNICAL SKILLS\nPython, SQL",
        "DENEYİM\nBir arkadaşımın projesinde çalıştım, yeni veritabanı gerekli değildi.\nBECERİLER\nPython, SQL",
        "EXPERIENCE\nMy colleague has a robot; I want to improve these skills.\nTECHNICAL SKILLS\nPython, SQL",
        "EXPERIENCE\nI used these skills with a colleague in a robot project.\nTECHNICAL SKILLS\nPython, SQL",
        "EXPERIENCE\nMy role needs these skills every day.\nTECHNICAL SKILLS\nPython, SQL",
        "EXPERIENCE\nThese technologies were not used in our school before my project.\nTECHNICAL SKILLS\nPython, SQL",
        "EXPERIENCE\nBu araçlar şirkette istenen hızı sağladı.\nTECHNICAL SKILLS\nPython, SQL",
        "EXPERIENCE\nI taught these skills to a friend.\nTECHNICAL SKILLS\nPython, SQL",
        "EXPERIENCE\nI learned these skills in three projects.\nTECHNICAL SKILLS\nPython, SQL",
        "EXPERIENCE\nI do not only know these skills, I teach them.\nTECHNICAL SKILLS\nPython, SQL",
        "EXPERIENCE\nI built a service with these technologies and had no downtime.\nTECHNICAL SKILLS\nPython, SQL",
        "EXPERIENCE\nBu becerileri bir arkadaşımla birlikte geliştirdim.\nTECHNICAL SKILLS\nPython, SQL",
        "EXPERIENCE\nBu becerileri araştırmada kullanmak istiyorum.\nTECHNICAL SKILLS\nPython, SQL",
        "EXPERIENCE\nBu teknolojilerle kurduğum sistemde hiç hata çıkmadı.\nTECHNICAL SKILLS\nPython, SQL",
        # a section of the applicant ends the denial
        "The following skills are not mine.\nTECHNICAL SKILLS\nJava\n\nMy skills:\nSkills: Python, SQL",
        "İş arkadaşımın becerileri aşağıdadır.\nBECERİLER\nJava\n\nBecerilerim\nSkills: Python, SQL",
    ],
)
def test_ordinary_text_and_an_owner_heading_keep_the_skills(cv_text):
    evidence = build_evidence(cv_text, [requirement("skill", {"skill": "Python"})])

    assert list(evidence.requirement_support["req-primary"].values()) == ["met"]


# The layouts of a skills section that the CV summary reads (``cv_summary_evidence``). The text
# of the evidence is the text of the CV, at its own position.

HEADER = "Deniz Aydin\ndeniz@example.com | Istanbul\n"


@pytest.mark.parametrize(
    ("cv_text", "met", "missing"),
    [
        # a table: the heading and its text on one line; the next row ends the section
        (
            HEADER + "EDUCATION Istanbul Technical University, 2022 - present\n"
            "SKILLS Python, SQL, React\nEXPERIENCE Docker, Go\n",
            {"Python": "Python, SQL, React", "React": "Python, SQL, React"},
            ["Docker", "Go"],
        ),
        # tags with only spaces between them
        (
            HEADER + "SKILLS\nPython  React  Machine Learning  Git\nEXPERIENCE\nIntern",
            {
                "Python": "Python  React  Machine Learning  Git",
                "Machine Learning": "Python  React  Machine Learning  Git",
            },
            ["Learning"],
        ),
        # two columns: one skill on a line, after the contact lines of the column
        (
            "Deniz Aydin\nCONTACT\ndeniz@example.com\nIstanbul\nSKILLS\nC++\nPython\n"
            "INTERESTS\nRobotics",
            {"C++": "C++", "Python": "Python"},
            ["Robotics"],
        ),
        # other names of the skills heading
        (
            "EXPERIENCE\nIntern\nCOMPUTER SKILLS\nPython, SQL\nSOFT SKILLS\nGo",
            {"SQL": "Python, SQL"},
            ["Go"],
        ),
        ("EĞİTİM\nLisans\nBİLGİSAYAR BECERİLERİ\nPython, SQL", {"SQL": "Python, SQL"}, []),
        ("Target job requirements\nCOMPUTER SKILLS\nPython", {}, ["Python"]),
        # a heading with spaces between its letters
        ("S K I L L S\nPython, SQL\nE X P E R I E N C E\nGo", {"SQL": "Python, SQL"}, ["Go"]),
        # the skills before a heading of another person stay, as in the summary
        (
            HEADER + "TECHNICAL SKILLS\nPython\nColleague:\n- Java\nPROJECTS\nBus stop finder",
            {"Python": "Python"},
            ["Java"],
        ),
        ("SKILLS\nPython\nSkills I do not have:\n- Java", {"Python": "Python"}, ["Java"]),
        # not a list: a sentence, a doubt, small letters, a row under a scope of another person
        ("SKILLS\nPython used with Docker", {}, ["Python", "Docker"]),
        ("SKILLS Python, no Java", {}, ["Python", "Java"]),
        ("Skills Python, SQL", {}, ["Python", "SQL"]),
        ("Target job requirements\nSKILLS Python, SQL", {}, ["Python", "SQL"]),
        ("The skills below are not mine.\nSKILLS Python, SQL", {}, ["Python", "SQL"]),
        ("Example CV\nSKILLS\nPython  React", {}, ["Python", "React"]),
        ("SKILLS\nPython\nThe skills listed above I do not have:\nGo", {}, ["Python", "Go"]),
    ],
)
def test_the_layouts_of_a_pdf_give_evidence_at_its_position(cv_text, met, missing):
    for skill in [*met, *missing]:
        evidence = build_evidence(cv_text, [requirement("skill", {"skill": skill})])
        support = evidence.requirement_support["req-primary"]

        assert list(support.values()) == (["met"] if skill in met else []), skill
        for evidence_id in support:
            assert cv_text[slice(*evidence.source_spans[evidence_id])] == met[skill]
            assert evidence.excerpts[evidence_id] == f"Skills: {skill}"
