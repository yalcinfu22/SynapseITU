"""Security headers and the pinned Swagger UI page (ZAP baseline findings, WBS-15.3)."""

import base64
import hashlib
import re

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import create_app
from app.security_headers import SWAGGER_CSS, SWAGGER_CSS_SRI, SWAGGER_JS, SWAGGER_JS_SRI


@pytest.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=create_app()), base_url="http://t") as c:
        yield c


@pytest.mark.parametrize("path", ["/health", "/openapi.json", "/no-such-route", "/docs", "/redoc"])
async def test_every_response_forbids_sniffing_and_framing(client, path):
    response = await client.get(path)
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]


async def test_the_json_api_allows_nothing(client):
    csp = (await client.get("/health")).headers["content-security-policy"]
    assert csp == "default-src 'none'; frame-ancestors 'none'"


async def test_swagger_assets_are_pinned_with_integrity(client):
    page = await client.get("/docs")
    assert page.status_code == 200
    assert f'src="{SWAGGER_JS}" integrity="{SWAGGER_JS_SRI}"' in page.text
    assert f'href="{SWAGGER_CSS}" integrity="{SWAGGER_CSS_SRI}"' in page.text
    assert "@5/" not in page.text and "fastapi.tiangolo.com" not in page.text


async def test_swagger_policy_allows_only_the_pinned_cdn_path_and_the_inline_script_hash(client):
    page = await client.get("/docs")
    csp = page.headers["content-security-policy"]
    [inline] = re.findall(r"<script>(.*?)</script>", page.text, re.S)
    digest = base64.b64encode(hashlib.sha256(inline.encode()).digest()).decode()
    assert f"'sha256-{digest}'" in csp
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp
    assert "script-src https://cdn.jsdelivr.net/npm/swagger-ui-dist@5.36.0/ " in csp


async def test_redoc_is_still_served(client):
    assert (await client.get("/redoc")).status_code == 200


async def test_the_swagger_oauth2_redirect_page_still_exists_with_its_own_policy(client):
    page = await client.get("/docs/oauth2-redirect")
    assert page.status_code == 200
    [inline] = re.findall(r"<script>(.*?)</script>", page.text, re.S)
    digest = base64.b64encode(hashlib.sha256(inline.encode()).digest()).decode()
    csp = page.headers["content-security-policy"]
    assert f"script-src 'sha256-{digest}'" in csp and "unsafe-inline" not in csp
    assert "oauth2RedirectUrl" in (await client.get("/docs")).text


async def test_swagger_page_follows_the_proxy_root_path(client):
    page = await client.get("/docs")
    assert "url: '/openapi.json'" in page.text
    app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=app, root_path="/api"), base_url="http://t"
    ) as c:
        assert "url: '/api/openapi.json'" in (await c.get("/docs")).text
        assert "'sha256-" in (await c.get("/docs")).headers["content-security-policy"]


async def test_openapi_document_and_error_bodies_are_unchanged_by_the_headers(client):
    plain = create_app()
    plain_schema = plain.openapi()
    assert (await client.get("/openapi.json")).json() == plain_schema
    body = (await client.get("/no-such-route")).json()
    assert body["error"]["code"] and "detail" not in body


async def test_unexpected_error_has_security_headers():
    app = create_app()

    @app.get("/failing")
    async def failing():
        raise RuntimeError("synthetic error")

    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    ) as c:
        response = await c.get("/failing")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert (
        response.headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"
    )
