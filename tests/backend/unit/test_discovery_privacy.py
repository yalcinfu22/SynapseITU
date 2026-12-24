"""Discovery outbound data preparation tests (NFR-07)."""

from datetime import UTC, datetime
from uuid import UUID

import pytest

from app.discovery.ports import OpportunityCandidate
from app.discovery.privacy import (
    UnsafeSearchText,
    prepare_document,
    prepare_terms,
)

OPPORTUNITY_ID = UUID("00000000-0000-4000-8000-000000000001")

PUBLISHED_AT = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def make_candidate(**changes):
    values = {
        "opportunity_id": OPPORTUNITY_ID,
        "title": "Research Assistant",
        "institution": "ITU",
        "description": "Python and robotics.",
        "status": "open",
        "published_at": PUBLISHED_AT,
        "deadline": None,
    }

    values.update(changes)

    return OpportunityCandidate(**values)


def test_prepare_terms_preserves_order():
    result = prepare_terms(("Python", "SQL", "Robotics"))

    assert result == ("Python", "SQL", "Robotics")


def test_terms_are_trimmed_and_normalized():
    result = prepare_terms(
        (
            "  Machine   learning  ",
            "  Python ",
        )
    )

    assert result == ("Machine learning", "Python")


def test_duplicate_terms_are_removed_case_insensitively():
    result = prepare_terms(
        (
            "Python",
            "python",
            "PYTHON",
            "SQL",
            "sql",
        )
    )

    assert result == ("Python", "SQL")


def test_duplicate_multiword_terms_are_removed():
    result = prepare_terms(
        (
            "Machine learning",
            " machine   LEARNING ",
        )
    )

    assert result == ("Machine learning",)


def test_turkish_search_terms_are_preserved():
    result = prepare_terms(
        (
            "Makine öğrenmesi",
            "Yapay zekâ",
            "Görüntü işleme",
        )
    )

    assert result == (
        "Makine öğrenmesi",
        "Yapay zekâ",
        "Görüntü işleme",
    )


def test_technical_punctuation_is_preserved():
    result = prepare_terms(
        (
            "C++",
            "C#",
            ".NET",
            "Node.js",
            "CI/CD",
        )
    )

    assert result == (
        "C++",
        "C#",
        ".NET",
        "Node.js",
        "CI/CD",
    )


def test_empty_terms_are_supported():
    assert prepare_terms(()) == ()


def test_list_input_is_supported():
    assert prepare_terms(["Python", "SQL"]) == ("Python", "SQL")


@pytest.mark.parametrize(
    "term",
    [
        "",
        "   ",
        True,
        123,
        None,
    ],
)
def test_invalid_terms_are_rejected(term):
    with pytest.raises(UnsafeSearchText):
        prepare_terms((term,))


@pytest.mark.parametrize(
    "terms",
    [
        "Python",
        b"Python",
        None,
        True,
    ],
)
def test_invalid_term_collections_are_rejected(terms):
    with pytest.raises(UnsafeSearchText):
        prepare_terms(terms)


@pytest.mark.parametrize(
    "term",
    [
        "student@example.com",
        "Python student@example.com",
        "+90 555 123 45 67",
        "0555 123 45 67",
        "Python +1 202 555 0123",
    ],
)
def test_contact_information_is_rejected(term):
    with pytest.raises(UnsafeSearchText):
        prepare_terms(("Python", term))


@pytest.mark.parametrize(
    "term",
    [
        "https://example.com/profile",
        "http://example.com",
        "www.example.com",
        "mailto:student@example.com",
    ],
)
def test_urls_are_rejected(term):
    with pytest.raises(UnsafeSearchText):
        prepare_terms((term,))


@pytest.mark.parametrize(
    "term",
    [
        "Python\nPrivate note",
        "Python\rPrivate note",
        "Python\x00",
        "Python\u200b",
        "Python\u202e",
    ],
)
def test_control_characters_are_rejected(term):
    with pytest.raises(UnsafeSearchText):
        prepare_terms((term,))


def test_contact_information_split_across_terms_is_rejected():
    with pytest.raises(UnsafeSearchText):
        prepare_terms(
            (
                "+90",
                "555",
                "123",
                "45",
                "67",
            )
        )


def test_maximum_term_length_is_supported():
    term = "a" * 100

    assert prepare_terms((term,)) == (term,)


def test_excessive_term_length_is_rejected():
    with pytest.raises(UnsafeSearchText):
        prepare_terms(("a" * 101,))


def test_maximum_number_of_terms_is_supported():
    terms = tuple(f"Skill {index}" for index in range(50))

    assert prepare_terms(terms) == terms


def test_excessive_number_of_terms_is_rejected():
    terms = tuple(f"Skill {index}" for index in range(51))

    with pytest.raises(UnsafeSearchText):
        prepare_terms(terms)


def test_term_count_limit_applies_before_deduplication():
    with pytest.raises(UnsafeSearchText):
        prepare_terms(("Python",) * 51)


def test_error_does_not_echo_sensitive_input():
    sensitive = "student@example.com"

    with pytest.raises(UnsafeSearchText) as error:
        prepare_terms((sensitive,))

    assert sensitive not in str(error.value)


def test_document_contains_only_matching_fields():
    document = prepare_document(make_candidate())

    assert document == ("Research Assistant\nITU\nPython and robotics.")


@pytest.mark.parametrize(
    "status",
    [
        "open",
        "closed",
        "archived",
    ],
)
def test_published_opportunity_can_be_prepared(status):
    document = prepare_document(make_candidate(status=status))

    assert "Python and robotics." in document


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
def test_nonpublic_opportunities_are_rejected(
    status,
    published_at,
):
    candidate = make_candidate(
        status=status,
        published_at=published_at,
    )

    with pytest.raises(UnsafeSearchText):
        prepare_document(candidate)


def test_document_excludes_internal_identifiers():
    document = prepare_document(make_candidate())

    assert str(OPPORTUNITY_ID) not in document
    assert PUBLISHED_AT.isoformat() not in document


def test_document_whitespace_is_normalized():
    candidate = make_candidate(description=("  Python\n and    robotics.\t "))

    assert prepare_document(candidate) == ("Research Assistant\nITU\nPython and robotics.")


def test_empty_description_is_supported():
    candidate = make_candidate(description="")

    assert prepare_document(candidate) == ("Research Assistant\nITU")


def test_document_description_is_bounded():
    candidate = make_candidate(description="x" * 1500)

    result = prepare_document(candidate)

    assert result == ("Research Assistant\nITU\n" + "x" * 1000)


@pytest.mark.parametrize(
    "field",
    [
        "title",
        "institution",
        "description",
    ],
)
def test_contact_data_in_document_is_rejected(field):
    candidate = make_candidate(**{field: "Contact student@example.com"})

    with pytest.raises(UnsafeSearchText):
        prepare_document(candidate)


def test_document_urls_are_rejected():
    candidate = make_candidate(description=("Python research. https://example.com/profile"))

    with pytest.raises(UnsafeSearchText):
        prepare_document(candidate)


def test_contact_check_happens_before_truncation():
    candidate = make_candidate(description=("x" * 1100 + " student@example.com"))

    with pytest.raises(UnsafeSearchText):
        prepare_document(candidate)


def test_document_hidden_control_character_is_rejected():
    candidate = make_candidate(description="Python\u200brobotics")

    with pytest.raises(UnsafeSearchText):
        prepare_document(candidate)


def test_document_error_does_not_echo_sensitive_input():
    sensitive = "student@example.com"

    candidate = make_candidate(description=sensitive)

    with pytest.raises(UnsafeSearchText) as error:
        prepare_document(candidate)

    assert sensitive not in str(error.value)
