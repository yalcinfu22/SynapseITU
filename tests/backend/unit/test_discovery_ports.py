"""Discovery data boundary tests (WBS-8.3, NFR-07, NFR-27)."""

from datetime import UTC, datetime
from uuid import UUID

import pytest
from pydantic import ValidationError

from app.discovery.ports import (
    DiscoverySummary,
    OpportunityCandidate,
)

OPPORTUNITY_ID = UUID("00000000-0000-4000-8000-000000000001")

PUBLISHED_AT = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)

DEADLINE = datetime(2027, 1, 15, 12, 0, tzinfo=UTC)


def make_candidate(**changes):
    values = {
        "opportunity_id": OPPORTUNITY_ID,
        "title": "Research Assistant",
        "institution": "Istanbul Technical University",
        "description": "Python and machine learning research.",
        "status": "open",
        "published_at": PUBLISHED_AT,
        "deadline": DEADLINE,
    }

    values.update(changes)

    return OpportunityCandidate(**values)


def test_summary_contains_structured_search_terms():
    summary = DiscoverySummary(
        skills=("Python", "SQL"),
        interests=("Machine learning",),
    )

    assert summary.skills == ("Python", "SQL")
    assert summary.interests == ("Machine learning",)


def test_ready_summary_may_have_no_terms():
    summary = DiscoverySummary(
        skills=(),
        interests=(),
    )

    assert summary.skills == ()
    assert summary.interests == ()


def test_summary_terms_are_trimmed():
    summary = DiscoverySummary(
        skills=("  Python  ",),
        interests=("  Robotics  ",),
    )

    assert summary.skills == ("Python",)
    assert summary.interests == ("Robotics",)


@pytest.mark.parametrize(
    "field",
    [
        "student_id",
        "name",
        "email",
        "cv_text",
    ],
)
def test_summary_rejects_unapproved_fields(field):
    values = {
        "skills": ("Python",),
        "interests": (),
        field: "unexpected-value",
    }

    with pytest.raises(ValidationError):
        DiscoverySummary(**values)


@pytest.mark.parametrize("term", ["", "   ", True])
def test_summary_rejects_invalid_terms(term):
    with pytest.raises(ValidationError):
        DiscoverySummary(
            skills=(term,),
            interests=(),
        )


def test_summary_is_immutable():
    summary = DiscoverySummary(
        skills=("Python",),
        interests=(),
    )

    with pytest.raises(ValidationError):
        summary.skills = ("SQL",)


@pytest.mark.parametrize(
    "status",
    ["open", "closed", "archived"],
)
def test_published_opportunities_are_visible(status):
    candidate = make_candidate(status=status)

    assert candidate.is_visible is True


@pytest.mark.parametrize(
    ("status", "published_at"),
    [
        ("draft", None),
        ("draft", PUBLISHED_AT),
        ("open", None),
        ("closed", None),
        ("archived", None),
    ],
)
def test_nonpublic_candidates_are_not_visible(
    status,
    published_at,
):
    candidate = make_candidate(
        status=status,
        published_at=published_at,
    )

    assert candidate.is_visible is False


@pytest.mark.parametrize(
    "status",
    ["open", "closed", "archived"],
)
def test_visible_candidate_converts_to_discovery_item(status):
    candidate = make_candidate(status=status)

    item = candidate.to_item()

    assert item.opportunity_id == OPPORTUNITY_ID
    assert item.title == "Research Assistant"
    assert item.institution == "Istanbul Technical University"
    assert item.status == status
    assert item.deadline == DEADLINE
    assert item.link == f"/opportunities/{OPPORTUNITY_ID}"


@pytest.mark.parametrize(
    ("status", "published_at"),
    [
        ("draft", None),
        ("draft", PUBLISHED_AT),
        ("open", None),
        ("closed", None),
        ("archived", None),
    ],
)
def test_nonpublic_candidate_cannot_become_result(
    status,
    published_at,
):
    candidate = make_candidate(
        status=status,
        published_at=published_at,
    )

    with pytest.raises(ValueError):
        candidate.to_item()


def test_candidate_requires_publication_history():
    with pytest.raises(ValidationError):
        OpportunityCandidate(
            opportunity_id=OPPORTUNITY_ID,
            title="Research Assistant",
            institution="Istanbul Technical University",
            description="Python research.",
            status="open",
            deadline=DEADLINE,
        )


def test_unknown_candidate_status_is_rejected():
    with pytest.raises(ValidationError):
        make_candidate(status="unknown")


def test_candidate_public_projection_excludes_internal_fields():
    candidate = make_candidate()

    item = candidate.to_item()

    data = item.model_dump(mode="json")

    assert set(data) == {
        "opportunity_id",
        "title",
        "institution",
        "status",
        "deadline",
        "link",
    }


@pytest.mark.parametrize(
    "field",
    [
        "owner_id",
        "owner_email",
        "student_id",
        "eligible",
    ],
)
def test_candidate_rejects_unnecessary_fields(field):
    with pytest.raises(ValidationError):
        make_candidate(**{field: "unexpected-value"})


def test_candidate_without_deadline_is_supported():
    candidate = make_candidate(deadline=None)

    assert candidate.to_item().deadline is None
