"""Private PDF parser subprocess.

The worker receives PDF bytes through stdin and returns one
JSON response through stdout.

All other stdout and stderr output is discarded. Linux
resource limits are applied before processing the document.
"""

import json
import os
import sys

MEMORY_LIMIT_BYTES = 512 * 1024 * 1024
CPU_SOFT_LIMIT_SECONDS = 8
CPU_HARD_LIMIT_SECONDS = 9


def _apply_resource_limits() -> None:
    """Apply process-local restrictions on Linux."""
    if sys.platform != "linux":
        return

    import resource

    def cap(
        kind: int,
        soft: int,
        hard: int,
    ) -> None:
        current_soft, current_hard = resource.getrlimit(kind)

        if current_hard != resource.RLIM_INFINITY:
            hard = min(hard, current_hard)

        soft = min(soft, hard)

        if current_soft != resource.RLIM_INFINITY:
            soft = min(soft, current_soft)

        resource.setrlimit(
            kind,
            (soft, hard),
        )

    cap(
        resource.RLIMIT_AS,
        MEMORY_LIMIT_BYTES,
        MEMORY_LIMIT_BYTES,
    )

    cap(
        resource.RLIMIT_CPU,
        CPU_SOFT_LIMIT_SECONDS,
        CPU_HARD_LIMIT_SECONDS,
    )

    resource.setrlimit(
        resource.RLIMIT_CORE,
        (0, 0),
    )


def _process_document() -> dict[str, str]:
    """Return only extracted text or an approved error code."""
    from app.profiles.cv_pdf import (
        MAX_CV_BYTES,
        CvPdfError,
        PypdfTextExtractor,
    )

    try:
        content = sys.stdin.buffer.read(MAX_CV_BYTES + 1)

        extracted = PypdfTextExtractor().extract(content)

        return {"text": extracted}

    except CvPdfError as error:
        return {"error": error.code}

    except Exception:
        return {"error": "pdf_processing_failed"}


def main() -> int:
    """Isolate parser diagnostics from the response channel."""

    # Preserve a separate descriptor for the JSON protocol.
    response_descriptor = os.dup(sys.stdout.fileno())

    with (
        os.fdopen(
            response_descriptor,
            "wb",
        ) as response_stream,
        open(os.devnull, "wb") as diagnostic_sink,
    ):
        sys.stdout.flush()
        sys.stderr.flush()

        # Redirect both OS-level descriptors. This catches
        # Python logging, warnings, print calls and raw writes.
        os.dup2(
            diagnostic_sink.fileno(),
            sys.stdout.fileno(),
        )

        os.dup2(
            diagnostic_sink.fileno(),
            sys.stderr.fileno(),
        )

        try:
            _apply_resource_limits()

            response = _process_document()

        except Exception:
            response = {"error": "pdf_processing_failed"}

        payload = json.dumps(
            response,
            ensure_ascii=True,
            separators=(",", ":"),
        ).encode("ascii")

        response_stream.write(payload)
        response_stream.flush()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
