"""HTTP request and response schemas for the isolated administration router."""

from datetime import datetime
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.admin.user_models import ManagedUser
from app.auth.current_user import Role


class AdminBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    @model_validator(mode="before")
    @classmethod
    def known_fields(cls, value: object) -> object:
        if isinstance(value, dict) and value.keys() - cls.model_fields.keys():
            raise ValueError("Unexpected request field.")
        return value


class RoleChange(AdminBody):
    confirmed: bool
    role: Role


class SuspensionChange(AdminBody):
    confirmed: bool
    suspended: bool


class SettingChange(AdminBody):
    value: int | bool


class Setting(BaseModel):
    key: str
    value: int | bool


class SettingsPage(BaseModel):
    items: list[Setting]


class UsersPage(BaseModel):
    items: list[ManagedUser]


class AuditFilter(BaseModel):
    action: str | None = Field(default=None, max_length=100)
    admin_id: UUID | None = None
    target_ref: str | None = Field(default=None, max_length=254)
    since: AwareDatetime | None = None
    until: AwareDatetime | None = None
    before: UUID | None = None
    limit: int = Field(default=50, ge=1, le=100)

    @model_validator(mode="after")
    def ordered_interval(self):
        if self.since and self.until and self.since >= self.until:
            raise ValueError("The start must precede the end.")
        return self


class AuditRecord(BaseModel):
    id: UUID
    admin_id: UUID | None
    action: str
    target_type: str
    target_ref: str
    occurred_at: datetime
    details: dict[str, int | bool | str]


class AuditPage(BaseModel):
    items: list[AuditRecord]
