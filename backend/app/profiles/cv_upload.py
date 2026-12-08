"""Bounded multipart input for private CV uploads.

Parse only the expected file and consent fields.

Private upload data remains in bounded application memory.
No temporary upload files or client-supplied filesystem paths
are created by this parser.

Authentication must be completed before calling read_cv_upload.
"""

import re
from dataclasses import dataclass

from fastapi import Request
from python_multipart import MultipartParser
from python_multipart.exceptions import MultipartParseError
from python_multipart.multipart import parse_options_header
from starlette.requests import ClientDisconnect

from app.errors import ApiError
from app.profiles.cv_consent import CvConsentRequest
from app.profiles.cv_pdf import MAX_CV_BYTES

# Allow limited multipart framing and headers in addition to the PDF.
MAX_CV_REQUEST_BYTES = MAX_CV_BYTES + 16_384

MAX_HEADER_BYTES = 2048
MAX_PARTS = 3
MAX_CONSENT_FIELD_BYTES = 64

PARSER_CHUNK_BYTES = 65_536

EXPECTED_FIELDS = frozenset(
    {
        b"file",
        b"accepted",
        b"consent_version",
    }
)

ALLOWED_HEADERS = frozenset(
    {
        b"content-disposition",
        b"content-type",
    }
)


@dataclass(frozen=True, slots=True)
class CvUpload:
    """Validated multipart fields awaiting lifecycle processing."""

    content: bytes
    consent: CvConsentRequest


def _invalid_upload() -> ApiError:
    return ApiError(
        422,
        "invalid_cv_upload",
        "Provide one PDF file and valid consent fields.",
    )


def _request_too_large() -> ApiError:
    return ApiError(
        413,
        "cv_request_too_large",
        "The CV upload request exceeds the permitted size.",
    )


def _file_too_large() -> ApiError:
    return ApiError(
        413,
        "pdf_too_large",
        "The CV must not exceed 10 MB.",
    )


def _parse_header(
    value: str | bytes,
) -> tuple[bytes, dict[bytes, bytes]]:
    try:
        return parse_options_header(value)

    except ValueError:
        raise _invalid_upload() from None


def _request_boundary(request: Request) -> bytes:
    """Validate request framing before reading private body data."""

    content_types = request.headers.getlist("content-type")

    if len(content_types) != 1:
        raise _invalid_upload()

    content_type = content_types[0]

    if len(content_type) > MAX_HEADER_BYTES:
        raise _invalid_upload()

    media_type, options = _parse_header(content_type)

    if media_type.lower() != b"multipart/form-data":
        raise _invalid_upload()

    boundary = options.get(b"boundary")

    if (
        not boundary
        or not re.fullmatch(
            rb"[0-9A-Za-z'()+_,./:=? -]{1,70}",
            boundary,
        )
        or boundary.endswith(b" ")
    ):
        raise _invalid_upload()

    encodings = request.headers.getlist("content-encoding")

    if encodings and encodings != ["identity"]:
        raise _invalid_upload()

    return boundary


def _declared_content_length(
    request: Request,
) -> int | None:
    """Reject invalid or oversized declared body lengths."""

    values = request.headers.getlist("content-length")

    if not values:
        return None

    if len(values) != 1:
        raise _invalid_upload()

    value = values[0]

    if not value.isascii() or not value.isdigit():
        raise _invalid_upload()

    # Avoid converting arbitrarily long attacker-controlled integers.
    if len(value) > 12:
        raise _request_too_large()

    size = int(value)

    if size > MAX_CV_REQUEST_BYTES:
        raise _request_too_large()

    return size


class _CvMultipartCollector:
    """Collect only allowed multipart fields within explicit limits."""

    def __init__(self) -> None:
        self.values: dict[bytes, bytes] = {}

        self.part_count = 0
        self.finished = False

        self._headers: dict[bytes, bytes] = {}

        self._header_name = bytearray()
        self._header_value = bytearray()

        self._field_name: bytes | None = None
        self._part_content = bytearray()

    def on_part_begin(self) -> None:
        self.part_count += 1

        if self.part_count > MAX_PARTS:
            raise _invalid_upload()

        self._headers.clear()

        self._header_name.clear()
        self._header_value.clear()

        self._field_name = None

        self._part_content.clear()

    def on_header_field(
        self,
        data: bytes,
        start: int,
        end: int,
    ) -> None:
        if len(self._header_name) + end - start > MAX_HEADER_BYTES:
            raise _invalid_upload()

        self._header_name.extend(
            data[start:end],
        )

    def on_header_value(
        self,
        data: bytes,
        start: int,
        end: int,
    ) -> None:
        if len(self._header_value) + end - start > MAX_HEADER_BYTES:
            raise _invalid_upload()

        self._header_value.extend(
            data[start:end],
        )

    def on_header_end(self) -> None:
        name = bytes(self._header_name).lower()

        if name not in ALLOWED_HEADERS or name in self._headers:
            raise _invalid_upload()

        self._headers[name] = bytes(self._header_value)

        self._header_name.clear()
        self._header_value.clear()

    def on_headers_finished(self) -> None:
        disposition = self._headers.get(
            b"content-disposition",
        )

        if disposition is None:
            raise _invalid_upload()

        disposition_type, options = _parse_header(
            disposition,
        )

        if disposition_type.lower() != b"form-data":
            raise _invalid_upload()

        name = options.get(b"name")

        if name is None or name not in EXPECTED_FIELDS:
            raise _invalid_upload()

        if name in self.values:
            raise _invalid_upload()

        has_filename = b"filename" in options

        if name == b"file":
            if not has_filename or not options[b"filename"]:
                raise _invalid_upload()

        elif has_filename:
            raise _invalid_upload()

        # The original filename is deliberately not retained.
        # PDF validity is determined by the existing isolated
        # PDF extractor, not by the filename or supplied MIME type.
        self._field_name = name

    def on_part_data(
        self,
        data: bytes,
        start: int,
        end: int,
    ) -> None:
        if self._field_name is None:
            raise _invalid_upload()

        incoming_size = end - start
        resulting_size = len(self._part_content) + incoming_size

        if self._field_name == b"file":
            if resulting_size > MAX_CV_BYTES:
                raise _file_too_large()

        elif resulting_size > MAX_CONSENT_FIELD_BYTES:
            raise _invalid_upload()

        self._part_content.extend(
            data[start:end],
        )

    def on_part_end(self) -> None:
        if self._field_name is None:
            raise _invalid_upload()

        if self._field_name in self.values:
            raise _invalid_upload()

        self.values[self._field_name] = bytes(
            self._part_content,
        )

        self._part_content.clear()

        self._field_name = None

    def on_end(self) -> None:
        self.finished = True

    def result(self) -> CvUpload:
        """Require a complete multipart message and strict fields."""

        if (
            not self.finished
            or self.part_count != MAX_PARTS
            or self.values.keys() != EXPECTED_FIELDS
        ):
            raise _invalid_upload()

        content = self.values[b"file"]

        if not content:
            raise _invalid_upload()

        accepted = self.values[b"accepted"]

        if accepted not in {b"true", b"false"}:
            raise _invalid_upload()

        version = self.values[b"consent_version"]

        if not re.fullmatch(
            rb"[0-9a-f]{64}",
            version,
        ):
            raise _invalid_upload()

        consent = CvConsentRequest(
            accepted=accepted == b"true",
            consent_version=version.decode("ascii"),
        )

        return CvUpload(
            content=content,
            consent=consent,
        )


async def read_cv_upload(
    request: Request,
) -> CvUpload:
    """Read a private multipart upload with bounded memory use.

    Enforce the actual received byte count regardless of the
    presence or value of Content-Length.

    MultipartParser.finalize alone does not establish that the
    closing boundary was received. Require the on_end callback.
    """

    boundary = _request_boundary(request)

    declared_size = _declared_content_length(request)

    collector = _CvMultipartCollector()

    parser = MultipartParser(
        boundary,
        callbacks={
            "on_part_begin": collector.on_part_begin,
            "on_header_field": collector.on_header_field,
            "on_header_value": collector.on_header_value,
            "on_header_end": collector.on_header_end,
            "on_headers_finished": collector.on_headers_finished,
            "on_part_data": collector.on_part_data,
            "on_part_end": collector.on_part_end,
            "on_end": collector.on_end,
        },
        max_size=MAX_CV_REQUEST_BYTES,
        max_header_count=2,
        max_header_size=MAX_HEADER_BYTES,
    )

    received_size = 0

    try:
        async for chunk in request.stream():
            received_size += len(chunk)

            if received_size > MAX_CV_REQUEST_BYTES:
                raise _request_too_large()

            # Limit individual parser input chunks even when an
            # ASGI server delivers a large body event.
            for offset in range(
                0,
                len(chunk),
                PARSER_CHUNK_BYTES,
            ):
                piece = chunk[offset : offset + PARSER_CHUNK_BYTES]

                if parser.write(piece) != len(piece):
                    raise _request_too_large()

        parser.finalize()

    except (MultipartParseError, ClientDisconnect):
        raise _invalid_upload() from None

    if declared_size is not None and received_size != declared_size:
        raise _invalid_upload()

    return collector.result()
