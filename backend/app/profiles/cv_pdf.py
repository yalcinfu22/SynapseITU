"""Local PDF validation and isolated extraction (FR-71, NFR-06).

PypdfTextExtractor implements the parsing algorithm.

IsolatedPdfTextExtractor is the adapter intended for untrusted
student uploads. It runs the parser in a separate process.
"""

import json
import os
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from typing import Protocol

from pypdf import PdfReader

MAX_CV_BYTES = 10_000_000
MAX_CV_PAGES = 20
MAX_CV_TEXT_CHARS = 100_000

PDF_TIMEOUT_SECONDS = 10

# JSON escaping can require up to 12 bytes per Unicode character.
MAX_WORKER_OUTPUT_BYTES = MAX_CV_TEXT_CHARS * 12 + 1024

BACKEND_ROOT = Path(__file__).resolve().parents[2]

ERROR_MESSAGES = {
    "pdf_too_large": ("The CV must not exceed 10 MB."),
    "invalid_pdf": ("The uploaded PDF could not be processed."),
    "encrypted_pdf": ("Encrypted PDFs are not supported."),
    "pdf_no_text": ("The PDF must contain extractable text."),
    "pdf_too_many_pages": ("The PDF must not exceed 20 pages."),
    "pdf_text_too_large": ("The extracted PDF text exceeds the processing limit."),
    "pdf_processing_timeout": ("PDF processing exceeded the time limit."),
    "pdf_processing_failed": ("PDF processing could not be completed."),
}

WORKER_ERROR_CODES = frozenset(ERROR_MESSAGES) - {
    "pdf_processing_timeout",
}


class CvPdfError(ValueError):
    """A PDF error with a stable code and sanitized message."""

    def __init__(self, code: str) -> None:
        if code not in ERROR_MESSAGES:
            code = "pdf_processing_failed"

        self.code = code

        super().__init__(ERROR_MESSAGES[code])


class PdfTextExtractor(Protocol):
    """Interface for local PDF validation and extraction."""

    def extract(self, content: bytes) -> str:
        """Validate the document and return extracted text."""
        ...


def _validate_input(content: bytes) -> None:
    if len(content) > MAX_CV_BYTES:
        raise CvPdfError("pdf_too_large")

    if not content.startswith(b"%PDF-"):
        raise CvPdfError("invalid_pdf")


class PypdfTextExtractor:
    """Bounded extraction algorithm for use inside the worker.

    This class alone is not the production security boundary.
    Untrusted uploads must use IsolatedPdfTextExtractor.
    """

    def extract(self, content: bytes) -> str:
        _validate_input(content)

        try:
            with BytesIO(content) as stream:
                reader = PdfReader(
                    stream,
                    strict=True,
                )

                if reader.is_encrypted:
                    raise CvPdfError("encrypted_pdf")

                if len(reader.pages) > MAX_CV_PAGES:
                    raise CvPdfError("pdf_too_many_pages")

                pages: list[str] = []
                total_chars = 0

                for page in reader.pages:
                    extracted = page.extract_text() or ""
                    extracted = extracted.strip()

                    if not extracted:
                        continue

                    separator_size = 2 if pages else 0

                    total_chars += len(extracted) + separator_size

                    if total_chars > MAX_CV_TEXT_CHARS:
                        raise CvPdfError("pdf_text_too_large")

                    pages.append(extracted)

                result = "\n\n".join(pages)

        except CvPdfError:
            raise

        except MemoryError:
            raise CvPdfError("pdf_processing_failed") from None

        except Exception:
            # Never expose raw parser errors containing CV data.
            raise CvPdfError("invalid_pdf") from None

        if not result:
            raise CvPdfError("pdf_no_text")

        return result


def _worker_command() -> list[str]:
    return [
        sys.executable,
        "-E",
        "-B",
        "-m",
        "app.profiles.cv_pdf_worker",
    ]


def _worker_environment() -> dict[str, str]:
    """Do not pass database or external service credentials."""

    allowed = {
        "SYSTEMROOT",
        "WINDIR",
        "TEMP",
        "TMP",
        "TMPDIR",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
    }

    return {name: value for name, value in os.environ.items() if name.upper() in allowed}


def _decode_worker_result(output: bytes) -> str:
    if len(output) > MAX_WORKER_OUTPUT_BYTES:
        raise CvPdfError("pdf_processing_failed")

    try:
        response = json.loads(output)

    except (
        ValueError,
        UnicodeError,
        RecursionError,
    ):
        raise CvPdfError("pdf_processing_failed") from None

    if not isinstance(response, dict):
        raise CvPdfError("pdf_processing_failed")

    if set(response) == {"error"}:
        code = response["error"]

        if isinstance(code, str) and code in WORKER_ERROR_CODES:
            raise CvPdfError(code)

        raise CvPdfError("pdf_processing_failed")

    if set(response) != {"text"}:
        raise CvPdfError("pdf_processing_failed")

    extracted = response["text"]

    if (
        not isinstance(extracted, str)
        or not extracted.strip()
        or len(extracted) > MAX_CV_TEXT_CHARS
    ):
        raise CvPdfError("pdf_processing_failed")

    return extracted


class IsolatedPdfTextExtractor:
    """Run untrusted PDF extraction in a bounded subprocess."""

    def extract(self, content: bytes) -> str:
        _validate_input(content)

        try:
            completed = subprocess.run(
                _worker_command(),
                input=content,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                cwd=BACKEND_ROOT,
                env=_worker_environment(),
                timeout=PDF_TIMEOUT_SECONDS,
                check=False,
            )

        except subprocess.TimeoutExpired:
            raise CvPdfError("pdf_processing_timeout") from None

        except OSError:
            raise CvPdfError("pdf_processing_failed") from None

        if completed.returncode != 0:
            raise CvPdfError("pdf_processing_failed")

        return _decode_worker_result(completed.stdout)
