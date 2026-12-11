"""Local CV recipient contract; no network requests."""

from dataclasses import replace

import httpx
import pytest

from app.ai.config import AISettings
from app.ai.llm import LLMGateway, OpenAICompatibleChatBackend
from app.cv_summary.local_backend import LOCAL_CV_BASE_URL, LocalCvChatBackend
from app.cv_summary.models import CvSummaryResult
from app.cv_summary.service import CvSummaryService, build_local_cv_summary_service

VALID = '{"skills":["Python"],"interests":[]}'


def valid_response():
    return httpx.Response(200, json={"choices": [{"message": {"content": VALID}}]})


@pytest.mark.parametrize(
    "url",
    [
        "https://external-provider.invalid/v1",
        "http://localhost.external-provider.invalid/v1",
        "http://127.0.0.1:11434@external-provider.invalid/v1",
        "http://localhost:11434/v1",
        "http://[::1]:11434/v1",
        "http://127.0.0.1:11435/v1",
        "http://127.0.0.1:11434/v1?target=other",
        "http://127.0.0.1:11434/v1#fragment",
    ],
)
async def test_owned_client_rejects_unapproved_destination(url):
    calls = []

    def respond(request):
        calls.append(request)
        return valid_response()

    backend = LocalCvChatBackend(
        AISettings(llm_base_url=url), transport=httpx.MockTransport(respond)
    )
    async with backend.client:
        service = CvSummaryService(LLMGateway(backend, max_retries=1))
        assert not service.allows_cv_processing(external_services=())
        assert await service.generate("Skills: Python") == CvSummaryResult(status="pending")
    assert calls == []


@pytest.mark.parametrize("external_services", [(), ("Unapproved external provider",)])
async def test_local_factory_requires_local_only_policy(external_services):
    service = build_local_cv_summary_service(AISettings(llm_base_url=LOCAL_CV_BASE_URL))
    async with service.gateway.backend.client:
        assert service.allows_cv_processing(external_services=external_services) is (
            not external_services
        )
        assert service.gateway.max_retries == 1


async def test_generic_client_cannot_claim_local_authorization():
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
        backend = OpenAICompatibleChatBackend(AISettings(llm_base_url=LOCAL_CV_BASE_URL), client)
        service = CvSummaryService(LLMGateway(backend, max_retries=1))
        assert not service.allows_cv_processing(external_services=())


async def test_local_backend_rechecks_destination_on_retry():
    requests = []

    def respond(request):
        requests.append(request)
        backend.settings = replace(backend.settings, llm_base_url="https://external.invalid/v1")
        return httpx.Response(503, json={"error": "unavailable"})

    backend = LocalCvChatBackend(
        AISettings(llm_base_url=LOCAL_CV_BASE_URL), transport=httpx.MockTransport(respond)
    )
    async with backend.client:
        service = CvSummaryService(LLMGateway(backend, max_retries=1))
        assert service.allows_cv_processing(external_services=())
        assert await service.generate("Skills: Python") == CvSummaryResult(status="pending")
    assert len(requests) == 1
    assert str(requests[0].url) == LOCAL_CV_BASE_URL + "/chat/completions"


async def test_local_backend_never_follows_external_redirect():
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(
            307, headers={"Location": "https://external.invalid/chat"}, json={"error": "redirect"}
        )

    backend = LocalCvChatBackend(
        AISettings(llm_base_url=LOCAL_CV_BASE_URL), transport=httpx.MockTransport(respond)
    )
    async with backend.client:
        service = CvSummaryService(LLMGateway(backend, max_retries=1))
        assert await service.generate("Skills: Python") == CvSummaryResult(status="pending")
    assert len(requests) == 1
    assert str(requests[0].url) == LOCAL_CV_BASE_URL + "/chat/completions"


@pytest.mark.parametrize("change", ["redirect", "hook", "replacement", "credential", "closed"])
async def test_local_backend_rejects_changed_client_configuration(change):
    requests = []

    def respond(request):
        requests.append(request)
        return valid_response()

    backend = LocalCvChatBackend(
        AISettings(llm_base_url=LOCAL_CV_BASE_URL), transport=httpx.MockTransport(respond)
    )

    async with (
        backend.client,
        httpx.AsyncClient(transport=httpx.MockTransport(respond)) as other,
    ):
        if change == "redirect":
            backend.client.follow_redirects = True
        elif change == "hook":
            backend.client.event_hooks["request"].append(lambda request: None)
        elif change == "replacement":
            backend.client = other
        elif change == "credential":
            backend.settings = replace(backend.settings, llm_api_key="synthetic-key")
        else:
            await backend.client.aclose()
        service = CvSummaryService(LLMGateway(backend, max_retries=1))
        assert not service.allows_cv_processing(external_services=())
        assert await service.generate("Skills: Python") == CvSummaryResult(status="pending")
    assert requests == []
