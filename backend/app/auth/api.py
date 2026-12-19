"""Review-only session routes. The deployment must supply an approved browser transport."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Protocol
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.current_user import CurrentUser, get_current_user
from app.auth.lifecycle import AuthService, SessionPolicy, TokenPair
from app.auth.recovery import PasswordRecovery, WriteResetIntent
from app.auth.registration import RegistrationResult, RegistrationService
from app.auth.storage import SqlAuthRepository, SqlRegistrationRepository, WriteVerificationIntent
from app.auth.tokens import AccessTokenConfig
from app.errors import ApiError, ErrorBody, ErrorDetail, error_responses


def service_factory(
    sessions: async_sessionmaker[AsyncSession], config: AccessTokenConfig, policy: SessionPolicy
):
    @asynccontextmanager
    async def service() -> AsyncIterator[AuthService]:
        async with sessions() as db:
            yield AuthService(SqlAuthRepository(db), config, policy=policy)

    return service


class BrowserTransport(Protocol):
    """Check origin/CSRF before writes, read a refresh credential and deliver/clear it securely."""

    def check_request(self, request: Request) -> None: ...
    def optional_refresh_credential(self, request: Request) -> str | None: ...
    def refresh_credential(self, request: Request) -> str: ...
    def set_refresh(self, response: Response, token: str) -> None: ...
    def clear_refresh(self, response: Response) -> None: ...


class AuthBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    @model_validator(mode="before")
    @classmethod
    def reject_unknown_fields(cls, value: object) -> object:
        # The shared error envelope includes field paths. Keep arbitrary client keys out.
        if isinstance(value, dict) and value.keys() - cls.model_fields.keys():
            raise ValueError("Unexpected request field.")
        return value


class EmailBody(AuthBody):
    email: str = Field(repr=False)


class LoginBody(EmailBody):
    password: SecretStr


class ResetCompletionBody(AuthBody):
    token: SecretStr
    password: SecretStr


class AccessBody(BaseModel):
    access_token: str = Field(repr=False)
    token_type: str = "Bearer"
    session_id: UUID


class RegistrationBody(LoginBody):
    name: str = Field(repr=False)
    role: str


def recovery_router(
    sessions: async_sessionmaker[AsyncSession],
    delivery_key: bytes,
    enqueue: WriteResetIntent,
    transport: BrowserTransport,
) -> APIRouter:
    """Review-only routes. No default mail writer or transport."""
    router = APIRouter(prefix="/auth/password-resets", tags=["authentication"])

    @router.post("", status_code=202, responses=error_responses(403, 422, 503))
    async def request_reset(data: EmailBody, request: Request) -> Response:
        transport.check_request(request)
        async with sessions() as db:
            await PasswordRecovery(SqlAuthRepository(db), delivery_key).request(data.email, enqueue)
        return Response(status_code=202, headers={"Cache-Control": "no-store"})

    @router.post("/complete", status_code=204, responses=error_responses(403, 422, 503))
    async def complete_reset(data: ResetCompletionBody, request: Request) -> Response:
        transport.check_request(request)
        async with sessions() as db:
            await PasswordRecovery(SqlAuthRepository(db), delivery_key).complete(
                data.token.get_secret_value(), data.password.get_secret_value()
            )
        response = Response(status_code=204, headers={"Cache-Control": "no-store"})
        transport.clear_refresh(response)
        return response

    return router


def registration_router(
    sessions: async_sessionmaker[AsyncSession],
    enqueue: WriteVerificationIntent,
    transport: BrowserTransport,
) -> APIRouter:
    """Compose only when the transaction-bound outbox writer and browser policy are supplied."""
    router = APIRouter(tags=["authentication"])

    @router.post(
        "/auth/registrations", status_code=201, responses=error_responses(403, 409, 422, 503)
    )
    async def register(data: RegistrationBody, request: Request) -> RegistrationResult:
        transport.check_request(request)
        async with sessions() as db:
            return await RegistrationService(SqlRegistrationRepository(db, enqueue)).register(
                name=data.name,
                email=data.email,
                password=data.password.get_secret_value(),
                role=data.role,
            )

    return router


async def _service(request: Request) -> AsyncIterator[AuthService]:
    factory = getattr(request.app.state, "auth_service_factory", None)
    if factory is None:
        raise ApiError(503, "not_configured", "Authentication is unavailable.")
    async with factory() as service:
        yield service


Service = Annotated[AuthService, Depends(_service)]


def session_router(transport: BrowserTransport) -> APIRouter:
    router = APIRouter(prefix="/auth/sessions", tags=["authentication"])

    @router.get("/me", responses=error_responses(401, 403, 503))
    async def me(
        response: Response, user: Annotated[CurrentUser, Depends(get_current_user)]
    ) -> CurrentUser:
        response.headers["Cache-Control"] = "no-store"
        return user

    def deliver(pair: TokenPair, response: Response) -> AccessBody:
        response.headers["Cache-Control"] = "no-store"
        transport.set_refresh(response, pair.refresh_token)
        return AccessBody(access_token=pair.access_token, session_id=pair.session_id)

    def expected_session(request: Request) -> UUID:
        values = request.headers.getlist("x-synapse-session")
        if len(values) == 1:
            try:
                return UUID(values[0])
            except ValueError:
                pass
        raise ApiError(409, "browser_session_changed", "Select the browser account again.")

    def terminal_denial(error: ApiError) -> Response:
        if error.status != 401 and error.code != "account_suspended":
            raise error
        detail = ErrorDetail(code=error.code, message=error.message)
        result = JSONResponse(
            ErrorBody(error=detail).model_dump(exclude_none=True),
            status_code=error.status,
            headers={"Cache-Control": "no-store"},
        )
        transport.clear_refresh(result)
        return result

    @router.post(
        "",
        status_code=201,
        response_model=AccessBody,
        responses=error_responses(401, 403, 422, 503),
    )
    async def login(
        data: LoginBody, request: Request, response: Response, service: Service
    ) -> AccessBody | Response:
        transport.check_request(request)
        try:
            previous = transport.optional_refresh_credential(request)
            if previous is not None:
                await service.retire_browser_session(previous)
            pair = await service.login(data.email, data.password.get_secret_value())
        except ApiError as error:
            return terminal_denial(error)
        return deliver(pair, response)

    @router.post(
        "/refresh", response_model=AccessBody, responses=error_responses(401, 403, 409, 503)
    )
    async def refresh(
        request: Request, response: Response, service: Service
    ) -> AccessBody | Response:
        transport.check_request(request)
        try:
            pair = await service.refresh(
                transport.refresh_credential(request), expected_session=expected_session(request)
            )
        except ApiError as error:
            return terminal_denial(error)
        return deliver(pair, response)

    @router.delete("/current", status_code=204, responses=error_responses(401, 403, 409, 503))
    async def logout(request: Request, service: Service) -> Response:
        transport.check_request(request)
        try:
            await service.logout(
                transport.refresh_credential(request), expected_session=expected_session(request)
            )
        except ApiError as error:
            return terminal_denial(error)
        response = Response(status_code=204, headers={"Cache-Control": "no-store"})
        transport.clear_refresh(response)
        return response

    return router
