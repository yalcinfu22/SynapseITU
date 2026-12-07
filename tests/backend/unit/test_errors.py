"""The shared error responses for the OpenAPI document (ADR-0004)."""

import pytest

from app.errors import error_responses


def test_error_responses_documents_each_status_with_the_error_body():
    responses = error_responses(401, 403, 404, 409, 422, 500, 503)
    assert set(responses) == {401, 403, 404, 409, 422, 500, 503}
    for response in responses.values():
        assert response["model"].__name__ == "ErrorBody"
        assert response["description"]


def test_an_unknown_status_names_the_fix():
    with pytest.raises(ValueError, match=r"\[418\].*_DESCRIPTIONS"):
        error_responses(401, 418)
