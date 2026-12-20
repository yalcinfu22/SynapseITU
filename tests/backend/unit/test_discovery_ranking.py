"""Deterministic Discovery fallback tests (FR-40, FR-41, NFR-17)."""

from datetime import UTC, datetime
from uuid import UUID

import pytest
from pydantic import ValidationError

from app.discovery.ports import OpportunityCandidate
from app.discovery.privacy import UnsafeSearchText
from app.discovery.ranking import rank_full_text

PUBLISHED_AT = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def make_candidate(index=1, **changes):
    values = {
        "opportunity_id": UUID(int=index),
        "title": "Research Assistant",
        "institution": "ITU",
        "description": "Python and robotics research.",
        "status": "open",
        "published_at": PUBLISHED_AT,
        "deadline": None,
    }

    values.update(changes)

    return OpportunityCandidate(**values)


def result_ids(result):
    return [item.opportunity_id for item in result.items]


def test_matching_title_returns_opportunity():
    candidate = make_candidate(
        title="Python Developer",
        description="Software development.",
    )

    result = rank_full_text(
        ("Python",),
        [candidate],
    )

    assert result.outcome == "ok"
    assert result.mode == "full_text"
    assert result_ids(result) == [UUID(int=1)]


def test_matching_description_returns_opportunity():
    result = rank_full_text(
        ("Robotics",),
        [make_candidate()],
    )

    assert result.outcome == "ok"
    assert result_ids(result) == [UUID(int=1)]


def test_matching_institution_returns_opportunity():
    result = rank_full_text(
        ("ITU",),
        [make_candidate()],
    )

    assert result.outcome == "ok"
    assert result_ids(result) == [UUID(int=1)]


def test_no_matching_opportunities_returns_empty():
    result = rank_full_text(
        ("Biochemistry",),
        [make_candidate()],
    )

    assert result.outcome == "empty"
    assert result.mode == "full_text"
    assert result.items == []


@pytest.mark.parametrize(
    "status",
    ["open", "closed", "archived"],
)
def test_matching_previously_published_statuses(status):
    candidate = make_candidate(status=status)

    result = rank_full_text(
        ("Python",),
        [candidate],
    )

    assert result.outcome == "ok"
    assert result.items[0].status == status


def test_open_closed_and_archived_results_can_coexist():
    candidates = [
        make_candidate(1, status="open"),
        make_candidate(2, status="closed"),
        make_candidate(3, status="archived"),
    ]

    result = rank_full_text(
        ("Python",),
        candidates,
    )

    assert set(result_ids(result)) == {
        UUID(int=1),
        UUID(int=2),
        UUID(int=3),
    }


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
def test_nonpublic_records_are_excluded(
    status,
    published_at,
):
    candidate = make_candidate(
        status=status,
        published_at=published_at,
    )

    result = rank_full_text(
        ("Python",),
        [candidate],
    )

    assert result.outcome == "empty"
    assert result.items == []


@pytest.mark.parametrize(
    ("term", "description"),
    [
        ("Java", "JavaScript development"),
        ("SQL", "PostgreSQL database research"),
        ("C", "C++ programming"),
        ("C++", "C# programming"),
        ("NET", ".NET development"),
        ("Node", "Node.js development"),
        ("R", "Research assistant position"),
    ],
)
def test_partial_word_matches_are_rejected(
    term,
    description,
):
    candidate = make_candidate(description=description)

    result = rank_full_text(
        (term,),
        [candidate],
    )

    assert result.outcome == "empty"


@pytest.mark.parametrize(
    "term",
    [
        "C++",
        "C#",
        ".NET",
        "Node.js",
        "CI/CD",
    ],
)
def test_technical_terms_match_exactly(term):
    candidate = make_candidate(description=f"Experience with {term} is useful.")

    result = rank_full_text(
        (term,),
        [candidate],
    )

    assert result.outcome == "ok"
    assert len(result.items) == 1


def test_multiword_terms_require_contiguous_words():
    matching = make_candidate(
        1,
        description="Machine learning research.",
    )

    nonmatching = make_candidate(
        2,
        description=("Machine maintenance and language learning."),
    )

    result = rank_full_text(
        ("Machine learning",),
        [matching, nonmatching],
    )

    assert result_ids(result) == [UUID(int=1)]


def test_phrase_cannot_span_separate_document_fields():
    candidate = make_candidate(
        title="Machine",
        institution="Learning",
        description="Research position.",
    )

    result = rank_full_text(
        ("Machine learning",),
        [candidate],
    )

    assert result.outcome == "empty"


def test_matching_is_case_insensitive():
    candidate = make_candidate(description="PYTHON programming.")

    result = rank_full_text(
        ("python",),
        [candidate],
    )

    assert result.outcome == "ok"


def test_turkish_matching_is_supported():
    candidate = make_candidate(description="MAKİNE ÖĞRENMESİ araştırmaları.")

    result = rank_full_text(
        ("Makine öğrenmesi",),
        [candidate],
    )

    assert result.outcome == "ok"


def test_more_distinct_matching_terms_rank_first():
    first = make_candidate(
        1,
        title="Python Developer",
        description="Python programming.",
    )

    second = make_candidate(
        2,
        title="Research Assistant",
        description="Python, robotics and machine learning.",
    )

    result = rank_full_text(
        ("Python", "Robotics", "Machine learning"),
        [first, second],
    )

    assert result_ids(result) == [
        UUID(int=2),
        UUID(int=1),
    ]


def test_title_match_breaks_equal_score_tie():
    description_match = make_candidate(
        1,
        title="Research Assistant",
        description="Python research.",
    )

    title_match = make_candidate(
        2,
        title="Python Research Assistant",
        description="Programming research.",
    )

    result = rank_full_text(
        ("Python",),
        [description_match, title_match],
    )

    assert result_ids(result) == [
        UUID(int=2),
        UUID(int=1),
    ]


def test_repeated_word_does_not_inflate_score():
    repeated = make_candidate(
        1,
        description="Python Python Python Python Python.",
    )

    diverse = make_candidate(
        2,
        description="Python and robotics.",
    )

    result = rank_full_text(
        ("Python", "Robotics"),
        [repeated, diverse],
    )

    assert result_ids(result) == [
        UUID(int=2),
        UUID(int=1),
    ]


def test_duplicate_query_terms_do_not_inflate_score():
    python = make_candidate(
        2,
        description="Python",
    )

    robotics = make_candidate(
        1,
        description="Robotics",
    )

    result = rank_full_text(
        ("Python", "python", "Robotics"),
        [python, robotics],
    )

    assert result_ids(result) == [
        UUID(int=1),
        UUID(int=2),
    ]


def test_equal_scores_have_deterministic_order():
    candidates = [
        make_candidate(3),
        make_candidate(1),
        make_candidate(2),
    ]

    first = rank_full_text(
        ("Python",),
        candidates,
    )

    second = rank_full_text(
        ("Python",),
        list(reversed(candidates)),
    )

    expected = [
        UUID(int=1),
        UUID(int=2),
        UUID(int=3),
    ]

    assert result_ids(first) == expected
    assert result_ids(second) == expected


def test_result_limit_is_respected():
    candidates = [make_candidate(index) for index in range(1, 6)]

    result = rank_full_text(
        ("Python",),
        candidates,
        limit=2,
    )

    assert result_ids(result) == [
        UUID(int=1),
        UUID(int=2),
    ]


def test_default_result_limit_is_ten():
    candidates = [make_candidate(index) for index in range(1, 16)]

    result = rank_full_text(
        ("Python",),
        candidates,
    )

    assert len(result.items) == 10


@pytest.mark.parametrize(
    "limit",
    [0, 21, True, "10"],
)
def test_invalid_result_limits_are_rejected(limit):
    with pytest.raises(ValidationError):
        rank_full_text(
            ("Python",),
            [make_candidate()],
            limit=limit,
        )


def test_duplicate_visible_candidate_ids_are_rejected():
    with pytest.raises(ValueError):
        rank_full_text(
            ("Python",),
            [
                make_candidate(1),
                make_candidate(1),
            ],
        )


def test_unsafe_student_terms_are_rejected():
    with pytest.raises(UnsafeSearchText):
        rank_full_text(
            ("Python", "student@example.com"),
            [make_candidate()],
        )


def test_unsafe_visible_document_is_rejected():
    candidate = make_candidate(description="Python student@example.com")

    with pytest.raises(UnsafeSearchText):
        rank_full_text(
            ("Python",),
            [candidate],
        )


def test_private_document_is_filtered_before_preparation():
    candidate = make_candidate(
        status="draft",
        published_at=None,
        description="Private student@example.com",
    )

    result = rank_full_text(
        ("Python",),
        [
            candidate,
            make_candidate(2),
        ],
    )

    assert result_ids(result) == [UUID(int=2)]


def test_empty_query_is_rejected_by_matching_layer():
    with pytest.raises(ValueError):
        rank_full_text(
            (),
            [make_candidate()],
        )


def test_empty_candidate_pool_returns_empty_result():
    result = rank_full_text(
        ("Python",),
        [],
    )

    assert result.outcome == "empty"
    assert result.mode == "full_text"
    assert result.items == []


def test_ranked_items_expose_only_public_fields():
    result = rank_full_text(
        ("Python",),
        [make_candidate()],
    )

    item = result.items[0].model_dump(mode="json")

    assert set(item) == {
        "opportunity_id",
        "title",
        "institution",
        "status",
        "deadline",
        "link",
    }

    assert item["link"] == (f"/opportunities/{UUID(int=1)}")
