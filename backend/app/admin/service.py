"""Admin settings and read-only access for AI and credit services."""

from collections.abc import Callable, Mapping
from datetime import UTC, datetime

from app.admin.models import CreditParameters, SettingsAuditEvent, SettingValue
from app.admin.repository import SettingsReadRepository, SettingsRepository, SettingsWriteError
from app.auth.current_user import CurrentUser
from app.errors import ApiError, FieldError, validation_error

# N-09 defaults. Persisted key spellings and the feature prefix are proposed for integration.
_CREDIT_DEFAULTS = {
    "monthly_limit": 10,
    "answer_upvote_reward": 2,
    "accepted_answer_reward": 5,
    "profile_completion_reward": 10,
    "verified_user_post_reward": 1,
    "minimum_question_boost": 5,
    "extra_cv_adaptor_run_cost": 10,
}
# Match the logical ai_runs.feature values and the ai_search consumer in PR #52.
_FEATURE_KEYS = {
    name: f"ai_feature.{name}"
    for name in (
        "ai_search",
        "cv_adaptor",
        "cv_summary",
        "discovery",
        "candidate_ranking",
        "chatbot",
    )
}
_CV_ADAPTOR_KEY = _FEATURE_KEYS["cv_adaptor"]
# Technical ceiling shared by all seven fields in WBS-11.1 CreditSettings (#88).
_MAX_CREDIT_VALUE = 2_147_483_647


class SettingsReader:
    def __init__(self, repository: SettingsReadRepository) -> None:
        self._repository = repository

    async def is_on(self, feature: str) -> bool:
        """Read a feature switch. Only a stored boolean True enables a known feature."""
        key = _FEATURE_KEYS.get(feature)
        if key is None:
            return False
        values = await self._repository.read_settings((key,))
        return values.get(key) is True

    async def credit_parameters(self) -> CreditParameters:
        """Get the active limits, credit amounts and CV Adaptor switch in one snapshot."""
        values = await self._repository.read_settings((*_CREDIT_DEFAULTS, _CV_ADAPTOR_KEY))
        return CreditParameters(
            **_credit_values(values), cv_adaptor_enabled=values.get(_CV_ADAPTOR_KEY) is True
        )


class AdminSettingsService:
    def __init__(
        self,
        repository: SettingsRepository,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._repository = repository
        self._clock = clock

    async def get_settings(self, actor: CurrentUser) -> dict[str, SettingValue]:
        _require_admin(actor)
        values = await self._repository.read_settings((*_CREDIT_DEFAULTS, *_FEATURE_KEYS.values()))
        return _credit_values(values) | {
            key: values.get(key) is True for key in _FEATURE_KEYS.values()
        }

    async def set_setting(self, actor: CurrentUser, key: str, value: object) -> None:
        _require_admin(actor)
        if key in _CREDIT_DEFAULTS:
            number = _credit_value(key, value)
            if number is None:
                minimum = 1 if key == "minimum_question_boost" else 0
                message = f"Enter a whole number between {minimum} and {_MAX_CREDIT_VALUE}."
                raise validation_error(
                    [FieldError(field="value", code="invalid_setting_value", message=message)]
                )
            validated: SettingValue = number
        elif key in _FEATURE_KEYS.values():
            if not isinstance(value, bool):
                raise validation_error(
                    [
                        FieldError(
                            field="value",
                            code="invalid_setting_value",
                            message="Enter true or false.",
                        )
                    ]
                )
            validated = value
        else:
            raise validation_error(
                [FieldError(field="key", code="unknown_setting", message="Choose a known setting.")]
            )

        audit = SettingsAuditEvent(admin_id=actor.id, target_ref=key, occurred_at=self._clock())
        try:
            await self._repository.set_with_audit(validated, audit)
        except SettingsWriteError:
            pass
        else:
            return
        raise ApiError(503, "settings_unavailable", "Settings are temporarily unavailable.")


def _require_admin(actor: CurrentUser) -> None:
    if actor.suspended:
        raise ApiError(403, "account_suspended", "This account is suspended.")
    if actor.role != "admin":
        raise ApiError(403, "forbidden", "Administrator access is required.")


def _credit_value(key: str, value: object) -> int | None:
    # Credits and run counts are whole numbers. A boost must reserve a positive amount.
    minimum = 1 if key == "minimum_question_boost" else 0
    if type(value) is int and minimum <= value <= _MAX_CREDIT_VALUE:
        return value
    return None


def _credit_values(values: Mapping[str, SettingValue]) -> dict[str, int]:
    result = {}
    for key, default in _CREDIT_DEFAULTS.items():
        value = _credit_value(key, values.get(key, default))
        if value is None:
            raise ApiError(503, "settings_unavailable", "Settings are temporarily unavailable.")
        result[key] = value
    return result
