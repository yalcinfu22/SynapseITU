"""Scope boundaries between Experience and Skills (#240)."""

import pytest

from app.cv_adaptor.evidence import build_evidence
from app.eligibility.models import Requirement


@pytest.mark.parametrize(
    "experience",
    [
        "EXPERIENCE\nDid not need a database",
        "EXPERIENCE\n- Worked with a colleague",
        "Work experience:\n• Worked without supervision",
        "PROFESSIONAL EXPERIENCE\nBuilt a dashboard without dependencies",
        "EXPERIENCE\r\nI did not require a database\r\n",
        # The heading in a row of a table, and with spaces between its letters.
        "Ada Test\nEXPERIENCE Intern at Ornek 2025, Ankara\n- Worked with a colleague",
        "Ada Test\nE X P E R I E N C E\n- Worked with a colleague",
    ],
)
def test_short_experience_actions_do_not_hide_the_next_skills_section(experience):
    cv_text = f"{experience}\nTECHNICAL SKILLS\nPython, SQL"
    requirements = [
        Requirement(id=skill, rule_type="skill", threshold={"skill": skill})
        for skill in ("Python", "SQL")
    ]
    evidence = build_evidence(cv_text, requirements)
    for skill in ("Python", "SQL"):
        support = evidence.requirement_support[skill]
        assert list(support.values()) == ["met"]
        [evidence_id] = support
        assert cv_text[slice(*evidence.source_spans[evidence_id])] == "Python, SQL"


@pytest.mark.parametrize(
    "prefix",
    [
        "EXPERIENCE\nTarget job requirements",
        "DENEYİM\nHedef iş gereksinimleri",
        "EXPERIENCE\nThe following skills are not mine.",
        "EXPERIENCE\nColleague:",
        "EXPERIENCE\nSkills I do not have",
        "EXPERIENCE\nDid not need these skills",
        "EXPERIENCE\nWorked without SQL",
        "EXPERIENCE\n- Worked without qualifications",
        "EXPERIENCE\nDid not need a skill",
        "EXPERIENCE\n- Worked with a colleague:",
        "EXPERIENCE\n- Worked with a colleague's skills",
        "EXPERIENCE\nDid not need a database\nTarget job requirements",
        "Target job requirements\nEXPERIENCE\n- Worked with a colleague",
        "EXPERIENCE\nEDUCATION\n- Worked with a colleague",
        # A row of a table ends the experience section too.
        "EXPERIENCE\nBuilt a tool\nSKILLS Java, Docker\n- Worked with a colleague",
    ],
)
def test_experience_does_not_override_an_untrusted_scope(prefix):
    cv_text = f"{prefix}\nTECHNICAL SKILLS\nPython, SQL"
    evidence = build_evidence(
        cv_text, [Requirement(id="req-primary", rule_type="skill", threshold={"skill": "SQL"})]
    )
    assert evidence.requirement_support == {"req-primary": {}}
    assert evidence.suggestion_permissions == {}
