"""The unified error format of the API (ADR-0004, NFR-19).

Every error response has the body ``{"error": {"code", "message", "fields"?}}``.
Services raise ``ApiError``; ``install_error_handlers`` turns it and FastAPI's own errors
into that body.
"""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.security_headers import response_security_headers

logger = logging.getLogger(__name__)

# Parts of a validation error location that say where the value came from, not which field.
_SOURCES = {"body", "query", "path", "header", "cookie"}

_STATUS_CODES = {
    401: "not_authenticated",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
}


class FieldError(BaseModel):
    field: str
    code: str
    message: str


class ErrorDetail(BaseModel):
    code: str
    message: str
    fields: list[FieldError] | None = None


class ErrorBody(BaseModel):
    """The body of every error response."""

    error: ErrorDetail


class ApiError(Exception):
    """An error that the API returns to the client as it is."""

    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        fields: list[FieldError] | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.fields = fields


def validation_error(fields: list[FieldError]) -> ApiError:
    return ApiError(422, "validation_failed", "Some fields are not valid.", fields)


def _response(status: int, detail: ErrorDetail) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content=ErrorBody(error=detail).model_dump(exclude_none=True),
    )


def _field_path(loc: tuple) -> str:
    parts = list(loc)
    if len(parts) > 1 and parts[0] in _SOURCES:
        parts = parts[1:]
    return ".".join(str(p) for p in parts)


def _clean(message: str) -> str:
    # Pydantic puts "Value error, " in front of messages from ValueError.
    return message.removeprefix("Value error, ")


def field_errors(errors: list[dict]) -> list[FieldError]:
    return [
        FieldError(field=_field_path(e["loc"]), code=e["type"], message=_clean(e["msg"]))
        for e in errors
    ]


async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
    return _response(exc.status, ErrorDetail(code=exc.code, message=exc.message, fields=exc.fields))


async def _request_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    return _response(
        422,
        ErrorDetail(
            code="validation_failed",
            message="Some fields are not valid.",
            fields=field_errors(list(exc.errors())),
        ),
    )


async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    code = _STATUS_CODES.get(exc.status_code, "http_error")
    return _response(exc.status_code, ErrorDetail(code=code, message=str(exc.detail)))


async def _unexpected_error(_: Request, exc: Exception) -> JSONResponse:
    # The type only: the message may contain personal data.
    logger.error("unexpected error: %s", type(exc).__name__)
    response = _response(500, ErrorDetail(code="internal_error", message="Something went wrong."))
    response.headers.update(response_security_headers())
    return response


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, _api_error)
    app.add_exception_handler(RequestValidationError, _request_validation_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(Exception, _unexpected_error)


_DESCRIPTIONS = {
    400: "The request cannot be used, for example an invalid or expired link",
    401: "Not logged in",
    403: "Not allowed",
    404: "Not found",
    409: "The record's state does not allow this",
    410: "The record is gone for good, for example an expired download",
    422: "A field is not valid",
    429: "Too many requests; try again later",
    500: "Unexpected error",
    503: "The service is not configured or not available",
}


def error_responses(*statuses: int) -> dict[int | str, dict]:
    """The ``responses`` argument of a route: the errors it can return, with the error body.

    List only the statuses the route really returns, so that ``/openapi.json`` (the API
    specification of the Design Specification) is correct.
    """
    unknown = sorted(set(statuses) - _DESCRIPTIONS.keys())
    if unknown:
        raise ValueError(f"no description for status {unknown}; add it to _DESCRIPTIONS")
    return {s: {"model": ErrorBody, "description": _DESCRIPTIONS[s]} for s in statuses}
