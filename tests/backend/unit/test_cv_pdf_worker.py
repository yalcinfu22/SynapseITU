"""Isolated PDF parsing, resource limits and privacy verification."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from test_cv_pdf import make_pdf

from app.profiles.cv_pdf import (
    MAX_CV_BYTES,
    MAX_CV_PAGES,
    CvPdfError,
    IsolatedPdfTextExtractor,
    PypdfTextExtractor,
)

BACKEND_ROOT = Path(__file__).resolve().parents[3] / "backend"


@pytest.fixture
def extractor():
    return IsolatedPdfTextExtractor()


def test_real_worker_extracts_bilingual_pdf(extractor):
    original = "İstanbul Teknik Üniversitesi Python Software Engineering"

    content = make_pdf(original)

    assert extractor.extract(content) == original

    assert extractor.extract(content) == (PypdfTextExtractor().extract(content))


@pytest.mark.parametrize(
    "content,expected_code",
    [
        (
            b"%PDF-1.7\nInvalid\n%%EOF",
            "invalid_pdf",
        ),
        (
            make_pdf(""),
            "pdf_no_text",
        ),
        (
            make_pdf(*["Python"] * (MAX_CV_PAGES + 1)),
            "pdf_too_many_pages",
        ),
    ],
)
def test_worker_preserves_sanitized_error_codes(
    extractor,
    content,
    expected_code,
):
    with pytest.raises(CvPdfError) as error:
        extractor.extract(content)

    assert error.value.code == expected_code


def test_rejects_oversized_file_before_starting_worker(
    extractor,
    monkeypatch,
):
    def unexpected_worker(*args, **kwargs):
        pytest.fail("Oversized file reached subprocess.")

    monkeypatch.setattr(
        "app.profiles.cv_pdf.subprocess.run",
        unexpected_worker,
    )

    content = b"%PDF-1.7\n" + bytes(MAX_CV_BYTES)

    with pytest.raises(CvPdfError) as error:
        extractor.extract(content)

    assert error.value.code == "pdf_too_large"


def test_real_subprocess_timeout_is_sanitized(
    extractor,
    monkeypatch,
):
    monkeypatch.setattr(
        "app.profiles.cv_pdf.PDF_TIMEOUT_SECONDS",
        0.2,
    )

    monkeypatch.setattr(
        "app.profiles.cv_pdf._worker_command",
        lambda: [
            sys.executable,
            "-c",
            "import time; time.sleep(60)",
        ],
    )

    with pytest.raises(CvPdfError) as error:
        extractor.extract(make_pdf("Python"))

    assert error.value.code == "pdf_processing_timeout"


def test_worker_crash_does_not_expose_output(
    extractor,
    monkeypatch,
):
    def failed_worker(*args, **kwargs):
        return subprocess.CompletedProcess(
            args=[],
            returncode=1,
            stdout=b"private@example.test",
        )

    monkeypatch.setattr(
        "app.profiles.cv_pdf.subprocess.run",
        failed_worker,
    )

    with pytest.raises(CvPdfError) as error:
        extractor.extract(make_pdf("Python"))

    assert error.value.code == "pdf_processing_failed"

    assert "private@example.test" not in str(error.value)


@pytest.mark.parametrize(
    "response",
    [
        b"not-json",
        b"[]",
        b'{"error":"unknown_internal_error"}',
        b'{"text":""}',
        b'{"text":123}',
        b'{"text":"Python","unexpected":true}',
    ],
)
def test_rejects_invalid_worker_response(
    extractor,
    monkeypatch,
    response,
):
    def invalid_worker(*args, **kwargs):
        return subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout=response,
        )

    monkeypatch.setattr(
        "app.profiles.cv_pdf.subprocess.run",
        invalid_worker,
    )

    with pytest.raises(CvPdfError) as error:
        extractor.extract(make_pdf("Python"))

    assert error.value.code == "pdf_processing_failed"


def test_worker_does_not_inherit_application_secrets(
    extractor,
    monkeypatch,
):
    monkeypatch.setenv(
        "LLM_API_KEY",
        "synthetic-secret",
    )

    monkeypatch.setenv(
        "DATABASE_URL",
        "synthetic-database-secret",
    )

    def inspect_worker(*args, **kwargs):
        environment = kwargs["env"]

        assert "LLM_API_KEY" not in environment
        assert "DATABASE_URL" not in environment

        assert kwargs["stderr"] == subprocess.DEVNULL
        assert kwargs["stdout"] == subprocess.PIPE

        assert (
            b"Python"
            not in json.dumps(
                args,
                default=str,
            ).encode()
        )

        return subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout=b'{"text":"Python"}',
        )

    monkeypatch.setattr(
        "app.profiles.cv_pdf.subprocess.run",
        inspect_worker,
    )

    assert extractor.extract(make_pdf("Python")) == "Python"


def test_worker_discards_parser_diagnostics():
    """Exercise actual subprocess stdout and stderr isolation."""
    script = """
import logging
import os
import sys
import warnings

from app.profiles import cv_pdf
from app.profiles.cv_pdf_worker import main

class LoudParser:
    def extract(self, content):
        logging.warning("PRIVATE_LOG_MARKER")
        warnings.warn("PRIVATE_WARNING_MARKER")
        print("PRIVATE_STDOUT_MARKER")
        print("PRIVATE_STDERR_MARKER", file=sys.stderr)
        os.write(1, b"PRIVATE_FD1_MARKER")
        os.write(2, b"PRIVATE_FD2_MARKER")
        return "Python"

cv_pdf.PypdfTextExtractor = LoudParser

raise SystemExit(main())
"""

    completed = subprocess.run(
        [sys.executable, "-E", "-B", "-c", script],
        input=make_pdf("Python"),
        capture_output=True,
        cwd=BACKEND_ROOT,
        timeout=15,
        check=False,
    )

    assert completed.returncode == 0

    assert json.loads(completed.stdout) == {"text": "Python"}

    assert completed.stderr == b""
    assert b"PRIVATE_" not in completed.stdout


@pytest.mark.skipif(
    sys.platform != "linux",
    reason="Linux resource limits are not available on Windows",
)
def test_worker_applies_linux_resource_limits():
    script = """
import json
import resource

from app.profiles import cv_pdf
from app.profiles.cv_pdf_worker import main

class InspectLimits:
    def extract(self, content):
        return json.dumps({
            "memory": resource.getrlimit(resource.RLIMIT_AS),
            "cpu": resource.getrlimit(resource.RLIMIT_CPU),
            "core": resource.getrlimit(resource.RLIMIT_CORE),
        })

cv_pdf.PypdfTextExtractor = InspectLimits

raise SystemExit(main())
"""

    completed = subprocess.run(
        [sys.executable, "-E", "-B", "-c", script],
        input=make_pdf("Python"),
        capture_output=True,
        cwd=BACKEND_ROOT,
        timeout=15,
        check=False,
    )

    assert completed.returncode == 0

    response = json.loads(completed.stdout)
    limits = json.loads(response["text"])

    assert 0 < limits["memory"][0] <= 512 * 1024 * 1024
    assert 0 < limits["memory"][1] <= 512 * 1024 * 1024

    assert 0 < limits["cpu"][0] <= 8
    assert 0 < limits["cpu"][1] <= 9

    assert limits["core"] == [0, 0]
