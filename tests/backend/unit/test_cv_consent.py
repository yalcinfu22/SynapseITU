"""Explicit and versioned CV processing consent (FR-19, FR-71)."""

from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.profiles.cv_consent import (
    CvConsentError,
    CvConsentPolicy,
    CvConsentRequest,
    confirm_cv_consent,
    require_consent_policy,
)

NOW = datetime(
    2026,
    12,
    8,
    12,
    0,
    tzinfo=UTC,
)


@pytest.fixture
def policy():
    """Synthetic recipients, not production provider configuration."""
    return CvConsentPolicy(
        revision="2026-12-08-v1",
        external_services=(
            "Example LLM Provider",
            "Example Processing Provider",
        ),
    )


def test_disclosure_names_every_configured_external_service(
    policy,
):
    disclosure = policy.disclosure()

    assert disclosure.external_services == (
        "Example LLM Provider",
        "Example Processing Provider",
    )

    assert disclosure.consent_version == policy.version

    assert len(disclosure.consent_version) == 64


def test_policy_version_is_deterministic(policy):
    equivalent = CvConsentPolicy(
        revision=policy.revision,
        external_services=policy.external_services,
    )

    assert equivalent.version == policy.version


def test_policy_version_changes_when_revision_changes(
    policy,
):
    changed = CvConsentPolicy(
        revision="2026-12-08-v2",
        external_services=policy.external_services,
    )

    assert changed.version != policy.version


def test_policy_version_changes_when_recipient_is_added(
    policy,
):
    changed = CvConsentPolicy(
        revision=policy.revision,
        external_services=(
            *policy.external_services,
            "Another External Service",
        ),
    )

    assert changed.version != policy.version


def test_policy_version_changes_when_recipient_is_removed(
    policy,
):
    changed = CvConsentPolicy(
        revision=policy.revision,
        external_services=("Example LLM Provider",),
    )

    assert changed.version != policy.version


def test_explicit_consent_returns_server_timestamp(policy):
    request = CvConsentRequest(
        accepted=True,
        consent_version=policy.version,
    )

    receipt = confirm_cv_consent(
        policy,
        request,
        now=NOW,
    )

    assert receipt.consent_version == policy.version
    assert receipt.consented_at == NOW


def test_declined_consent_is_rejected(policy):
    request = CvConsentRequest(
        accepted=False,
        consent_version=policy.version,
    )

    with pytest.raises(CvConsentError) as error:
        confirm_cv_consent(
            policy,
            request,
            now=NOW,
        )

    assert error.value.code == "cv_consent_required"


def test_old_policy_consent_is_rejected(policy):
    previous = CvConsentPolicy(
        revision="previous-policy",
        external_services=policy.external_services,
    )

    request = CvConsentRequest(
        accepted=True,
        consent_version=previous.version,
    )

    with pytest.raises(CvConsentError) as error:
        confirm_cv_consent(
            policy,
            request,
            now=NOW,
        )

    assert error.value.code == "cv_consent_outdated"


def test_changed_recipients_require_new_consent(policy):
    previous = CvConsentPolicy(
        revision=policy.revision,
        external_services=("Example LLM Provider",),
    )

    request = CvConsentRequest(
        accepted=True,
        consent_version=previous.version,
    )

    with pytest.raises(CvConsentError) as error:
        confirm_cv_consent(
            policy,
            request,
            now=NOW,
        )

    assert error.value.code == "cv_consent_outdated"


def test_unconfigured_policy_fails_closed():
    with pytest.raises(CvConsentError) as error:
        require_consent_policy(None)

    assert error.value.code == "cv_consent_not_configured"


def test_unconfigured_policy_cannot_accept_consent(policy):
    request = CvConsentRequest(
        accepted=True,
        consent_version=policy.version,
    )

    with pytest.raises(CvConsentError) as error:
        confirm_cv_consent(
            None,
            request,
            now=NOW,
        )

    assert error.value.code == "cv_consent_not_configured"


def test_configured_policy_is_returned_unchanged(policy):
    assert require_consent_policy(policy) is policy


def test_explicit_local_only_policy_is_supported():
    local_policy = CvConsentPolicy(
        revision="local-processing-v1",
        external_services=(),
    )

    disclosure = local_policy.disclosure()

    assert disclosure.external_services == ()

    request = CvConsentRequest(
        accepted=True,
        consent_version=disclosure.consent_version,
    )

    receipt = confirm_cv_consent(
        local_policy,
        request,
        now=NOW,
    )

    assert receipt.consent_version == local_policy.version


@pytest.mark.parametrize(
    "accepted",
    [
        "true",
        "yes",
        1,
        None,
    ],
)
def test_consent_does_not_coerce_non_boolean_values(
    policy,
    accepted,
):
    with pytest.raises(ValidationError):
        CvConsentRequest.model_validate(
            {
                "accepted": accepted,
                "consent_version": policy.version,
            }
        )


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"accepted": True},
        {"consent_version": "a" * 64},
    ],
)
def test_consent_requires_explicit_fields(payload):
    with pytest.raises(ValidationError):
        CvConsentRequest.model_validate(payload)


@pytest.mark.parametrize(
    "version",
    [
        "",
        "invalid-version",
        "A" * 64,
        "a" * 63,
        "a" * 65,
    ],
)
def test_rejects_invalid_consent_version(version):
    with pytest.raises(ValidationError):
        CvConsentRequest(
            accepted=True,
            consent_version=version,
        )


def test_client_cannot_supply_consent_timestamp(policy):
    with pytest.raises(ValidationError):
        CvConsentRequest.model_validate(
            {
                "accepted": True,
                "consent_version": policy.version,
                "consented_at": NOW.isoformat(),
            }
        )


def test_client_cannot_override_external_recipients(policy):
    with pytest.raises(ValidationError):
        CvConsentRequest.model_validate(
            {
                "accepted": True,
                "consent_version": policy.version,
                "external_services": [],
            }
        )


@pytest.mark.parametrize(
    "recipients",
    [
        ("",),
        ("   ",),
        (
            "Example Provider",
            "example provider",
        ),
    ],
)
def test_rejects_invalid_recipient_configuration(
    recipients,
):
    with pytest.raises(ValidationError):
        CvConsentPolicy(
            revision="v1",
            external_services=recipients,
        )


def test_policy_requires_explicit_recipient_configuration():
    with pytest.raises(ValidationError):
        CvConsentPolicy.model_validate({"revision": "v1"})


def test_policy_is_immutable(policy):
    with pytest.raises(ValidationError):
        policy.revision = "modified"


def test_consent_requires_timezone_aware_server_time(policy):
    request = CvConsentRequest(
        accepted=True,
        consent_version=policy.version,
    )

    with pytest.raises(ValueError):
        confirm_cv_consent(
            policy,
            request,
            now=NOW.replace(tzinfo=None),
        )


def test_consent_timestamp_is_normalized_to_utc(policy):
    local_time = NOW.astimezone(timezone(timedelta(hours=3)))

    request = CvConsentRequest(
        accepted=True,
        consent_version=policy.version,
    )

    receipt = confirm_cv_consent(
        policy,
        request,
        now=local_time,
    )

    assert receipt.consented_at == NOW
    assert receipt.consented_at.tzinfo is UTC
