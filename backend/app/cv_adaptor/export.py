"""Source-preserving CV export candidate (FR-23, FR-24)."""

from collections.abc import Sequence
from html import escape

from app.cv_adaptor.preview import build_adaptation_preview
from app.cv_adaptor.repository import StoredAdaptation, SuggestionDecision
from app.eligibility.models import Requirement


def render_adapted_html(
    record: StoredAdaptation,
    cv_text: str,
    requirements: Sequence[Requirement],
) -> bytes | None:
    """Return safe HTML, or request the unchanged original PDF.

    No files are created or modified.
    """

    generated = record.restore(cv_text, requirements)

    if len(record.decisions) != len(generated.draft.suggestions):
        raise ValueError("Stored suggestion decisions are inconsistent.")

    accepted = {
        index
        for index, decision in enumerate(record.decisions)
        if decision == SuggestionDecision.ACCEPTED
    }

    if not accepted:
        return None

    segments = build_adaptation_preview(
        cv_text,
        requirements,
        generated,
        accepted_indices=accepted,
    )

    parts = []

    for segment in segments:
        content = escape(segment.text)

        if segment.highlighted:
            content = f"<mark>{content}</mark>"

        parts.append(content)

    document = (
        "<!doctype html>"
        '<html><head><meta charset="utf-8">'
        '<meta http-equiv="Content-Security-Policy" '
        "content=\"default-src 'none'; style-src 'unsafe-inline'; "
        "base-uri 'none'; form-action 'none'\">"
        "<title>Adapted CV</title>"
        "<style>"
        "body{max-width:760px;margin:40px auto;padding:24px;"
        "font:16px/1.6 Arial,sans-serif;color:#17202a}"
        "main{white-space:pre-wrap;overflow-wrap:anywhere}"
        "mark{background:#fff0a8;color:inherit}"
        "@media print{body{margin:0;padding:0}}"
        "</style></head><body><main>" + "".join(parts) + "</main></body></html>"
    )

    return document.encode("utf-8")
