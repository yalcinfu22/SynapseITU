"""Discovery result contract tests (WBS-8.3, FR-40–42)."""

from datetime import UTC, datetime
from uuid import UUID

import pytest
from pydantic import ValidationError

from app.discovery.models import (
    DiscoveryIn,
    DiscoveryItem,
    DiscoveryOut,
)

OPPORTUNITY_ID = UUID("00000000-0000-4000-8000-000000000001")
DEADLINE = datetime(2027, 1, 15, 12, 0, tzinfo=UTC)


def make_item(**changes):
    values = {
        "opportunity_id": OPPORTUNITY_ID,
        "title": "Research Assistant in Computer Engineering",
        "institution": "Istanbul Technical University",
        "status": "open",
        "deadline": DEADLINE,
    }
    values.update(changes)
    return DiscoveryItem(**values)


def test_default_search_limit():
    request = DiscoveryIn()

    assert request.limit == 10


@pytest.mark.parametrize("limit", [1, 10, 20])
def test_valid_search_limits(limit):
    assert DiscoveryIn(limit=limit).limit == limit


@pytest.mark.parametrize("limit", [0, -1, 21, True, "10", 2.5])
def test_invalid_search_limits(limit):
    with pytest.raises(ValidationError):
        DiscoveryIn(limit=limit)


def test_request_does_not_accept_student_identity():
    with pytest.raises(ValidationError):
        DiscoveryIn(
            limit=10,
            student_id="another-student",
        )


def test_item_contains_required_public_information():
    item = make_item()

    assert item.opportunity_id == OPPORTUNITY_ID
    assert item.title == "Research Assistant in Computer Engineering"
    assert item.institution == "Istanbul Technical University"
    assert item.status == "open"
    assert item.deadline == DEADLINE


def test_source_link_is_generated_from_opportunity_id():
    item = make_item()

    assert item.link == f"/opportunities/{OPPORTUNITY_ID}"


def test_source_link_is_in_serialized_response():
    data = make_item().model_dump(mode="json")

    assert data["link"] == f"/opportunities/{OPPORTUNITY_ID}"


@pytest.mark.parametrize("status", ["open", "closed", "archived"])
def test_previously_published_statuses_are_supported(status):
    item = make_item(status=status)

    assert item.status == status


@pytest.mark.parametrize("status", ["draft", "private", "unknown"])
def test_nonpublic_or_unknown_status_is_rejected(status):
    with pytest.raises(ValidationError):
        make_item(status=status)


def test_deadline_may_be_unavailable():
    item = make_item(deadline=None)

    assert item.deadline is None


@pytest.mark.parametrize("field", ["title", "institution"])
@pytest.mark.parametrize("value", ["", "   "])
def test_blank_public_fields_are_rejected(field, value):
    with pytest.raises(ValidationError):
        make_item(**{field: value})


@pytest.mark.parametrize(
    "field",
    [
        "student_id",
        "cv_text",
        "eligible",
        "embedding",
        "similarity_score",
        "owner_id",
    ],
)
def test_unapproved_result_fields_are_rejected(field):
    with pytest.raises(ValidationError):
        make_item(**{field: "unexpected-value"})


def test_external_source_link_cannot_be_supplied():
    with pytest.raises(ValidationError):
        make_item(link="https://untrusted.example")


@pytest.mark.parametrize("mode", ["similarity", "full_text"])
def test_successful_discovery_response(mode):
    item = make_item()

    result = DiscoveryOut(
        outcome="ok",
        mode=mode,
        items=[item],
    )

    assert result.outcome == "ok"
    assert result.mode == mode
    assert result.items == [item]


@pytest.mark.parametrize("mode", ["similarity", "full_text"])
def test_completed_search_can_be_empty(mode):
    result = DiscoveryOut(
        outcome="empty",
        mode=mode,
        items=[],
    )

    assert result.outcome == "empty"
    assert result.mode == mode
    assert result.items == []


@pytest.mark.parametrize(
    "outcome",
    ["no_interests", "no_cv_summary", "switch_off"],
)
def test_no_search_outcomes(outcome):
    result = DiscoveryOut(outcome=outcome)

    assert result.outcome == outcome
    assert result.mode is None
    assert result.items == []


def test_success_requires_at_least_one_item():
    with pytest.raises(ValidationError):
        DiscoveryOut(
            outcome="ok",
            mode="similarity",
            items=[],
        )


def test_success_requires_matching_mode():
    with pytest.raises(ValidationError):
        DiscoveryOut(
            outcome="ok",
            items=[make_item()],
        )


def test_empty_outcome_cannot_contain_results():
    with pytest.raises(ValidationError):
        DiscoveryOut(
            outcome="empty",
            mode="full_text",
            items=[make_item()],
        )


def test_empty_outcome_requires_matching_mode():
    with pytest.raises(ValidationError):
        DiscoveryOut(
            outcome="empty",
            items=[],
        )


@pytest.mark.parametrize(
    "outcome",
    ["no_interests", "no_cv_summary", "switch_off"],
)
def test_no_search_outcome_cannot_have_matching_mode(outcome):
    with pytest.raises(ValidationError):
        DiscoveryOut(
            outcome=outcome,
            mode="similarity",
        )


@pytest.mark.parametrize(
    "outcome",
    ["no_interests", "no_cv_summary", "switch_off"],
)
def test_no_search_outcome_cannot_contain_items(outcome):
    with pytest.raises(ValidationError):
        DiscoveryOut(
            outcome=outcome,
            items=[make_item()],
        )


def test_unknown_outcome_is_rejected():
    with pytest.raises(ValidationError):
        DiscoveryOut(outcome="unknown")


def test_unknown_matching_mode_is_rejected():
    with pytest.raises(ValidationError):
        DiscoveryOut(
            outcome="ok",
            mode="llm",
            items=[make_item()],
        )


def test_duplicate_opportunity_ids_are_rejected():
    with pytest.raises(ValidationError):
        DiscoveryOut(
            outcome="ok",
            mode="similarity",
            items=[make_item(), make_item()],
        )


def test_response_cannot_expose_raw_cv():
    with pytest.raises(ValidationError):
        DiscoveryOut(
            outcome="empty",
            mode="full_text",
            cv_text="Private CV content",
        )


def test_serialized_response_contains_only_public_contract():
    result = DiscoveryOut(
        outcome="ok",
        mode="similarity",
        items=[make_item()],
    )

    data = result.model_dump(mode="json")

    assert set(data) == {"outcome", "mode", "items", "coverage_degraded"}
    assert data["coverage_degraded"] is False

    assert set(data["items"][0]) == {
        "opportunity_id",
        "title",
        "institution",
        "status",
        "deadline",
        "link",
    }


@pytest.mark.parametrize("outcome", ["no_interests", "no_cv_summary", "switch_off"])
def test_catalogue_isolation_inactive_outcome_cannot_be_degraded(outcome):
    with pytest.raises(ValidationError):
        DiscoveryOut(outcome=outcome, coverage_degraded=True)


@pytest.mark.parametrize("value", [1, "true"])
def test_catalogue_isolation_coverage_flag_is_strict(value):
    with pytest.raises(ValidationError):
        DiscoveryOut(outcome="empty", mode="full_text", coverage_degraded=value)
