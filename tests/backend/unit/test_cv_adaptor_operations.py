"""Source-preserving CV operations (FR-22, FR-23, NFR-23)."""

from collections import Counter

import pytest

from app.cv_adaptor.operations import reorder_section


@pytest.fixture
def cv_text():
    return (
        "Name: Synthetic Student\n"
        "Email: private@example.test\n"
        "\n"
        "Education\n"
        "Degree: bachelor\n"
        "\n"
        "Skills\n"
        "Skills: Python, SQL\n"
        "\n"
        "Projects\n"
        "Research database"
    )


def source_span(text, evidence):
    start = text.index(evidence)

    return start, start + len(evidence)


def test_reorder_moves_complete_section(cv_text):
    result = reorder_section(
        cv_text,
        source_span(
            cv_text,
            "Skills: Python, SQL",
        ),
    )

    assert result == (
        "Name: Synthetic Student\n"
        "Email: private@example.test\n"
        "\n"
        "Skills\n"
        "Skills: Python, SQL\n"
        "\n"
        "Education\n"
        "Degree: bachelor\n"
        "\n"
        "Projects\n"
        "Research database"
    )


def test_reorder_preserves_every_character(cv_text):
    result = reorder_section(
        cv_text,
        source_span(
            cv_text,
            "Skills: Python, SQL",
        ),
    )

    assert len(result) == len(cv_text)

    assert Counter(result) == Counter(cv_text)


def test_reorder_preserves_original_header(cv_text):
    result = reorder_section(
        cv_text,
        source_span(
            cv_text,
            "Research database",
        ),
    )

    assert result.startswith("Name: Synthetic Student\nEmail: private@example.test\n\nProjects\n")


def test_reorder_preserves_crlf_line_endings(cv_text):
    text = cv_text.replace("\n", "\r\n")

    result = reorder_section(
        text,
        source_span(
            text,
            "Skills: Python, SQL",
        ),
    )

    assert result.index("Skills\r\n") < result.index("Education\r\n")

    assert "\n" not in result.replace("\r\n", "")

    assert Counter(result) == Counter(text)


def test_reorder_preserves_trailing_newline(cv_text):
    text = cv_text + "\n"

    result = reorder_section(
        text,
        source_span(
            text,
            "Research database",
        ),
    )

    assert result.endswith("\n")

    assert Counter(result) == Counter(text)


def test_already_first_section_remains_unchanged(cv_text):
    result = reorder_section(
        cv_text,
        source_span(
            cv_text,
            "Degree: bachelor",
        ),
    )

    assert result == cv_text


def test_unrecognized_section_is_rejected(cv_text):
    text = cv_text.replace(
        "Skills\n",
        "Unknown Heading\n",
    )

    with pytest.raises(ValueError):
        reorder_section(
            text,
            source_span(
                text,
                "Skills: Python, SQL",
            ),
        )


def test_duplicate_section_headings_are_rejected(cv_text):
    text = cv_text.replace(
        "Projects\n",
        "Skills\n",
    )

    with pytest.raises(ValueError):
        reorder_section(
            text,
            source_span(
                text,
                "Skills: Python, SQL",
            ),
        )


def test_header_cannot_be_reordered(cv_text):
    with pytest.raises(ValueError):
        reorder_section(
            cv_text,
            source_span(
                cv_text,
                "Name: Synthetic Student",
            ),
        )


@pytest.mark.parametrize(
    "span",
    [
        (-1, 10),
        (0, 0),
        (10000, 20000),
        (20, 10),
    ],
)
def test_invalid_source_span_is_rejected(
    cv_text,
    span,
):
    with pytest.raises(ValueError):
        reorder_section(
            cv_text,
            span,
        )


def test_span_crossing_section_boundaries_is_rejected(cv_text):
    start = cv_text.index("Degree: bachelor")

    end = cv_text.index("Skills: Python, SQL") + len("Skills: Python, SQL")

    with pytest.raises(ValueError):
        reorder_section(
            cv_text,
            (start, end),
        )


def test_section_heading_alone_is_not_evidence(cv_text):
    with pytest.raises(ValueError):
        reorder_section(
            cv_text,
            source_span(
                cv_text,
                "Education",
            ),
        )


def test_learning_context_moves_with_section():
    text = "Education\nDegree: bachelor\n\nSkills\nLearning: Docker\nSkills: Python"

    result = reorder_section(
        text,
        source_span(
            text,
            "Learning: Docker",
        ),
    )

    assert result == ("Skills\nLearning: Docker\nSkills: Python\n\nEducation\nDegree: bachelor")


def test_unknown_first_section_is_not_treated_as_header():
    text = "Unknown Heading\nUnrecognized content\n\nSkills\nSkills: Python"

    with pytest.raises(ValueError):
        reorder_section(
            text,
            source_span(
                text,
                "Skills: Python",
            ),
        )


def test_missing_section_separator_is_rejected():
    text = "Education\nDegree: bachelor\nSkills\nSkills: Python"

    with pytest.raises(ValueError):
        reorder_section(
            text,
            source_span(
                text,
                "Skills: Python",
            ),
        )


def test_reorder_preserves_whitespace_in_separators():
    text = "Education\nDegree: bachelor\n  \nSkills\nSkills: Python"

    result = reorder_section(
        text,
        source_span(
            text,
            "Skills: Python",
        ),
    )

    assert result == ("Skills\nSkills: Python\n  \nEducation\nDegree: bachelor")

    assert Counter(result) == Counter(text)
