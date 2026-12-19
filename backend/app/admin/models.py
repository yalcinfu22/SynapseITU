"""Settings values and shared audit records for WBS-2.2."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

type SettingValue = int | bool


@dataclass(frozen=True)
class CreditParameters:
    monthly_limit: int
    answer_upvote_reward: int
    accepted_answer_reward: int
    profile_completion_reward: int
    verified_user_post_reward: int
    minimum_question_boost: int
    extra_cv_adaptor_run_cost: int
    cv_adaptor_enabled: bool


@dataclass(frozen=True)
class AdminAuditEvent:
    """Data needed to record a completed admin action (FR-12)."""

    admin_id: UUID
    target_ref: str
    occurred_at: datetime
    action: str
    target_type: str


@dataclass(frozen=True)
class SettingsAuditEvent(AdminAuditEvent):
    action: Literal["settings.update"] = "settings.update"
    target_type: Literal["app_setting"] = "app_setting"
