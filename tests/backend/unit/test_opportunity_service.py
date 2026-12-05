"""Rules of opportunity management (WBS-5.1, FR-25, FR-26, FR-08)."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.auth.current_user import CurrentUser
from app.errors import ApiError
from app.opportunities.repository import InMemoryOpportunityRepository
from app.opportunities.schemas import OpportunityCreate, OpportunityUpdate
from app.opportunities.service import OpportunityService

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
ITU = uuid4()


class RecordingEvents:
    def __init__(self):
        self.published = []

    async def opportunity_published(self, opportunity):
        self.published.append(opportunity.id)


def user(role="owner", verified=True, suspended=False):
    return CurrentUser(id=uuid4(), role=role, verified=verified, suspended=suspended)


def new(publish=False, **overrides):
    data = {
        "title": "Research assistant, computer vision lab",
        "description": "Segmentation models for MRI scans.",
        "institution_id": ITU,
        "deadline": NOW + timedelta(days=30),
        "requirements": [{"rule_type": "skill", "threshold": {"skill": "PyTorch"}}],
        "publish": publish,
    }
    return OpportunityCreate.model_validate({**data, **overrides})


@pytest.fixture
def events():
    return RecordingEvents()


@pytest.fixture
def service(events):
    return OpportunityService(
        InMemoryOpportunityRepository(institutions=[ITU]), events=events, clock=lambda: NOW
    )


async def raises(code, coro):
    with pytest.raises(ApiError) as exc:
        await coro
    assert exc.value.code == code
    return exc.value


# --- Create (FR-25) ---


async def test_saving_a_draft_does_not_publish(service, events):
    owner = user()
    o = await service.create(owner, new())
    assert o.status == "draft"
    assert o.owner_id == owner.id
    assert o.created_at == o.updated_at == NOW
    assert events.published == []


async def test_creating_with_publish_opens_the_opportunity_and_emits_the_event(service, events):
    o = await service.create(user(), new(publish=True))
    assert o.status == "open"
    assert events.published == [o.id]


async def test_requirements_are_stored_in_structured_form(service):
    o = await service.create(
        user(),
        new(
            requirements=[
                {"rule_type": "skill", "threshold": {"skill": "PyTorch"}},
                {
                    "rule_type": "language",
                    "threshold": {"code": "EN", "min": "B2"},
                    "must_have": False,
                    "weight": 2,
                },
            ]
        ),
    )
    [skill, language] = o.requirements
    assert (skill.rule_type, skill.threshold, skill.must_have, skill.weight) == (
        "skill",
        {"skill": "PyTorch"},
        True,
        1.0,
    )
    assert (language.rule_type, language.threshold, language.must_have, language.weight) == (
        "language",
        {"code": "en", "min": "B2"},
        False,
        2.0,
    )
    assert skill.id != language.id


@pytest.mark.parametrize(
    ("who", "code"),
    [
        (user(role="student"), "forbidden"),
        (user(role="admin"), "forbidden"),
        (user(verified=False), "not_verified"),
        (user(suspended=True), "forbidden"),
    ],
)
async def test_only_a_verified_active_owner_creates(service, who, code):
    err = await raises(code, service.create(who, new()))
    assert err.status == 403


async def test_an_unknown_institution_is_a_field_error(service):
    err = await raises("validation_failed", service.create(user(), new(institution_id=uuid4())))
    assert [(f.field, f.code) for f in err.fields] == [("institution_id", "unknown_institution")]


async def test_publishing_with_a_past_deadline_is_a_field_error(service):
    err = await raises(
        "validation_failed",
        service.create(user(), new(publish=True, deadline=NOW - timedelta(minutes=1))),
    )
    assert [(f.field, f.code) for f in err.fields] == [("deadline", "deadline_in_past")]


async def test_a_draft_may_keep_a_past_deadline_until_it_is_published(service):
    owner = user()
    o = await service.create(owner, new(deadline=NOW - timedelta(days=1)))
    assert o.status == "draft"
    await raises("validation_failed", service.publish(owner, o.id))


async def test_all_field_errors_are_returned_together(service):
    err = await raises(
        "validation_failed",
        service.create(
            user(), new(publish=True, institution_id=uuid4(), deadline=NOW - timedelta(days=1))
        ),
    )
    assert {f.field for f in err.fields} == {"institution_id", "deadline"}


# --- Status changes (FR-26) ---


async def test_publish_close_archive(service, events):
    owner = user()
    o = await service.create(owner, new())
    assert (await service.publish(owner, o.id)).status == "open"
    assert (await service.close(owner, o.id)).status == "closed"
    assert (await service.archive(owner, o.id)).status == "archived"
    assert events.published == [o.id]


@pytest.mark.parametrize(
    ("steps", "action"),
    [
        ([], "close"),  # a draft is not open
        (["publish"], "publish"),
        (["publish", "close"], "publish"),  # a closed one is reopened, not published
        (["publish", "close"], "close"),
        ([], "reopen"),
        (["publish"], "reopen"),
        (["publish", "close", "archive"], "reopen"),
        (["archive"], "archive"),
        (["archive"], "publish"),
    ],
)
async def test_a_status_change_that_is_not_allowed_is_a_conflict(service, steps, action):
    owner = user()
    o = await service.create(owner, new())
    for step in steps:
        await getattr(service, step)(owner, o.id)
    err = await raises("invalid_status_change", getattr(service, action)(owner, o.id))
    assert err.status == 409


@pytest.mark.parametrize("status_steps", [[], ["publish"], ["publish", "close"]])
async def test_draft_open_and_closed_can_be_archived(service, status_steps):
    owner = user()
    o = await service.create(owner, new())
    for step in status_steps:
        await getattr(service, step)(owner, o.id)
    assert (await service.archive(owner, o.id)).status == "archived"


async def test_the_owner_reopens_a_closed_opportunity(service, events):
    owner = user()
    o = await service.create(owner, new(publish=True))
    await service.close(owner, o.id)
    reopened = await service.reopen(owner, o.id)
    assert reopened.status == "open"
    assert reopened.accepts_applications(NOW)
    assert reopened.published_at == o.published_at
    # The board already exists, so no second "published" event.
    assert events.published == [o.id]


async def test_reopening_needs_a_future_deadline(service):
    owner = user()
    o = await service.create(owner, new(publish=True, deadline=NOW + timedelta(days=1)))
    await service.close(owner, o.id)
    service.clock = lambda: NOW + timedelta(days=2)
    err = await raises("validation_failed", service.reopen(owner, o.id))
    assert [f.field for f in err.fields] == ["deadline"]
    # The owner moves the deadline, then reopens.
    await service.update(owner, o.id, OpportunityUpdate(deadline=NOW + timedelta(days=10)))
    assert (await service.reopen(owner, o.id)).status == "open"


async def test_another_owner_cannot_reopen(service):
    owner = user()
    o = await service.create(owner, new(publish=True))
    await service.close(owner, o.id)
    await raises("not_owner", service.reopen(user(), o.id))


async def test_status_changes_update_the_time(service):
    owner = user()
    o = await service.create(owner, new())
    later = NOW + timedelta(hours=1)
    service.clock = lambda: later
    assert (await service.publish(owner, o.id)).updated_at == later


# --- Edit (FR-26) ---


async def test_edit_changes_only_the_fields_that_are_sent(service):
    owner = user()
    o = await service.create(owner, new())
    edited = await service.update(owner, o.id, OpportunityUpdate(title="New title"))
    assert edited.title == "New title"
    assert edited.description == o.description
    assert edited.requirements == o.requirements


async def test_sending_requirements_replaces_the_whole_list(service):
    owner = user()
    o = await service.create(owner, new())
    edited = await service.update(
        owner,
        o.id,
        OpportunityUpdate.model_validate(
            {"requirements": [{"rule_type": "degree_level", "threshold": {"min": "master"}}]}
        ),
    )
    assert [r.rule_type for r in edited.requirements] == ["degree_level"]


async def test_an_open_opportunity_cannot_get_a_past_deadline(service):
    owner = user()
    o = await service.create(owner, new(publish=True))
    await raises(
        "validation_failed",
        service.update(owner, o.id, OpportunityUpdate(deadline=NOW - timedelta(days=1))),
    )


async def test_an_archived_opportunity_cannot_be_edited(service):
    owner = user()
    o = await service.create(owner, new())
    await service.archive(owner, o.id)
    err = await raises(
        "opportunity_archived", service.update(owner, o.id, OpportunityUpdate(title="x"))
    )
    assert err.status == 409


# --- Who may see and change it (FR-08, FR-25) ---


async def test_another_owner_cannot_change_an_opportunity(service):
    o = await service.create(user(), new(publish=True))
    other = user()
    await raises("not_owner", service.update(other, o.id, OpportunityUpdate(title="x")))
    await raises("not_owner", service.close(other, o.id))
    await raises("not_owner", service.archive(other, o.id))


async def test_a_draft_is_hidden_from_everyone_but_its_owner(service):
    owner = user()
    o = await service.create(owner, new())
    assert (await service.get(owner, o.id)).id == o.id
    for viewer in (None, user(role="student"), user()):
        await raises("opportunity_not_found", service.get(viewer, o.id))
    # Another owner gets "not found" for a draft, not "not owner".
    await raises("opportunity_not_found", service.publish(user(), o.id))


@pytest.mark.parametrize("steps", [["publish"], ["publish", "close"], ["archive"]])
async def test_a_published_opportunity_is_visible_to_anyone(service, steps):
    owner = user()
    o = await service.create(owner, new())
    for step in steps:
        await getattr(service, step)(owner, o.id)
    if steps == ["archive"]:
        # Archived straight from draft: it was never public.
        await raises("opportunity_not_found", service.get(None, o.id))
    else:
        assert (await service.get(None, o.id)).id == o.id


async def test_an_unknown_id_is_not_found(service):
    await raises("opportunity_not_found", service.get(None, uuid4()))


async def test_mine_lists_only_the_owners_opportunities_newest_first(service):
    owner = user()
    first = await service.create(owner, new(title="First"))
    service.clock = lambda: NOW + timedelta(hours=1)
    second = await service.create(owner, new(title="Second"))
    await service.create(user(), new(title="Someone else's"))
    assert [o.id for o in await service.list_mine(owner)] == [second.id, first.id]


async def test_the_repository_keeps_its_own_copy(service):
    owner = user()
    o = await service.create(owner, new())
    o.title = "changed outside the service"
    assert (await service.get(owner, o.id)).title != "changed outside the service"


# --- What applications (WBS-6.1) will check ---


async def test_only_an_open_opportunity_before_its_deadline_accepts_applications(service):
    owner = user()
    o = await service.create(owner, new(publish=True))
    assert o.accepts_applications(NOW)
    assert not o.accepts_applications(o.deadline)
    closed = await service.close(owner, o.id)
    assert not closed.accepts_applications(NOW)


# --- What other modules read (WBS-7.1, 8.2, 10.3) ---


async def test_list_open_gives_only_open_opportunities_with_their_requirements(service):
    owner = user()
    draft = await service.create(owner, new())
    open_ = await service.create(owner, new(publish=True))
    closed = await service.create(owner, new(publish=True))
    await service.close(owner, closed.id)
    listed = await service.list_open()
    assert [o.id for o in listed] == [open_.id]
    assert listed[0].requirements == open_.requirements
    assert draft.id not in [o.id for o in listed]
