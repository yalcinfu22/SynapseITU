"""Process-local resource limits for private CV processing."""

from collections.abc import Iterator
from contextlib import contextmanager
from threading import BoundedSemaphore

from app.errors import ApiError
from app.profiles.cv_pdf import CvPdfError, PdfTextExtractor


class CvUploadGate:
    """Limit concurrent authenticated multipart uploads.

    The slot is acquired before application-level body parsing.

    This gate is confined to one application event loop. Requests
    are rejected immediately instead of accumulating in a queue.
    """

    def __init__(self, limit: int) -> None:
        if limit < 1:
            raise ValueError("Upload concurrency limit must be positive.")

        self._limit = limit
        self._active = 0

    @contextmanager
    def slot(self) -> Iterator[None]:
        if self._active >= self._limit:
            raise ApiError(
                503,
                "cv_upload_busy",
                "CV upload capacity is busy. Please try again.",
            )

        self._active += 1

        try:
            yield

        finally:
            self._active -= 1


class BoundedPdfTextExtractor:
    """Limit synchronous PDF extraction across worker threads.

    The underlying extraction method retains its slot until it
    actually finishes, even if the awaiting coroutine is cancelled.
    """

    def __init__(
        self,
        extractor: PdfTextExtractor,
        *,
        limit: int,
    ) -> None:
        if limit < 1:
            raise ValueError("PDF extraction concurrency limit must be positive.")

        self._extractor = extractor

        self._slots = BoundedSemaphore(limit)

    def extract(self, content: bytes) -> str:
        acquired = self._slots.acquire(
            blocking=False,
        )

        if not acquired:
            raise CvPdfError(
                "pdf_processing_failed",
            )

        try:
            return self._extractor.extract(
                content,
            )

        finally:
            self._slots.release()
