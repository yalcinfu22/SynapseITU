# Response security headers (WBS-15.3)

Candidate for the passive ZAP baseline findings of [Security scans run 48835120647](https://github.com/yalcinfu22/SynapseITU/actions/runs/48835120647) (ZAP 2.17.1, anonymous GET only), re-scanned in [run 48838119215](https://github.com/yalcinfu22/SynapseITU/actions/runs/48838119215). Not a security certification.

## Findings and state

| ZAP rule | Finding (original run) | Change | State after re-scan |
|---|---|---|---|
| 10038 | CSP not set (frontend, backend) | Backend: `default-src 'none'; frame-ancestors 'none'`. Frontend: `frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'`. | Backend fixed. Frontend now reports 10055 (below) |
| 10020 | Missing anti-clickjacking (frontend, backend) | `X-Frame-Options: DENY` and `frame-ancestors 'none'` | Fixed |
| 10021 | `X-Content-Type-Options` missing (frontend, backend) | `nosniff` | Fixed |
| 10037 | `X-Powered-By` (frontend) | `poweredByHeader: false` | Fixed |
| 90003 | SRI missing (backend `/docs`) | Swagger UI pinned to 5.36.0 with `integrity` | Fixed |
| 10017 | Cross-domain JavaScript inclusion (backend `/docs`) | Same pinned asset; CSP allows only that path and the page's inline script by SHA-256 | No longer reported; the script is still third-party |
| 10109 | Modern Web Application (informational) | none | Open, informational, backend only |
| 10055 | CSP wildcard directive, `script-src` unsafe-inline, `style-src` unsafe-inline (new, medium, frontend `/`, `/robots.txt`, `/sitemap.xml`) | none | **Open** |

Re-scan result (independently confirmed from the raw artifacts): all six jobs passed, four dependency scopes clean (backend 44 packages all, 28 runtime, none skipped), zero high or low alerts, three medium frontend alert groups, one backend informational group.

The final proposal commit was scanned again in [run 48840137719](https://github.com/yalcinfu22/SynapseITU/actions/runs/48840137719) (rehearsal commit `ac731fa`, read from job annotations written by a temporary step on the rehearsal branch only): all six jobs passed, four dependency scopes clean, and the same remaining alerts (10109 backend informational; three frontend 10055 groups).

## Why the frontend has no `script-src`

In a production build with headless Chromium, `script-src 'self'` blocks the App Router's inline bootstrap scripts (eight violations) and the page does not hydrate. `'unsafe-inline'` hydrates but gives no script protection, so it is not used. The proper fix is a per-request nonce or build-time hashes. That needs dynamic rendering and conflicts with `cacheComponents` and the prerendered static pages. The three 10055 alerts therefore remain open by design until the owners decide.

## Review for unintended changes

Dev and the candidate were compared on the same 30 requests in process (all GET and POST routes of the OpenAPI document, `/docs`, `/docs/oauth2-redirect`, `/redoc`, a 404, a 405, a CORS preflight and a request with an `Authorization` header): status, body hash and every header other than the three added ones are identical, except the `/docs` page, which is intentionally different. The OpenAPI document, the error envelope, `Cache-Control` and `Allow` are unchanged. There is no CORS or authentication middleware on dev, so there is nothing to alter; `Access-Control-*` headers are absent on both. The Swagger OAuth2 redirect route (`/docs/oauth2-redirect`) is kept with its own hash-based policy, the OAuth2 redirect URL and the proxy `root_path` are passed to the page as FastAPI does, and the two routes are hidden from OpenAPI as before. Intentional differences: the Swagger favicon is a blank data URL instead of fastapi.tiangolo.com, and Swagger assets come from a pinned version instead of `swagger-ui-dist@5`.

Frontend: dev and candidate production builds were served and compared on `/`, `/search`, `/most-fitting`, `/api/health`, `/robots.txt`, `/sitemap.xml`, a 404 page, `/favicon.ico` and a static chunk: same statuses and `Cache-Control`; the only differences are the three added headers and the missing `X-Powered-By`.

## Verification and coverage

| Route | Evidence |
|---|---|
| Frontend `/`, `/robots.txt`, `/sitemap.xml` | Scanned by ZAP in run 48838119215 (anonymous, GET). Headers checked locally too |
| Backend `/docs` | Scanned by ZAP; rendered in Chromium (11 operations, an operation expanded, Try it out opens, no CSP or SRI error) |
| Frontend `/search`, `/most-fitting`, a 404 page, `/api/health`, a static chunk | Checked locally only (headers, hydration, no CSP violation); not by ZAP as named routes in the summary. `/most-fitting` logs a refused connection to the API, which was not running |
| Backend `/health`, `/openapi.json`, `/redoc`, 404, 405, API routes | Unit and in-process tests only; `/redoc` rendered in Chromium |
| `/docs/oauth2-redirect` | Unit tests and Chromium (policy allowed its script; its own `window.opener` error when opened directly is the stock behavior) |
| Not tested | Authenticated routes, POST/PUT/DELETE, TLS and proxy headers, a real OAuth2 flow, the unmounted modules on other branches, a browser run of Swagger "Execute" |

Tests: `tests/backend/unit/test_security_headers.py` (12 tests); backend unit and acceptance suites 559 passed; `test_migration_sql.py` needs the `migrations` dependency group (`alembic`), which is missing in some local environments and gives `ModuleNotFoundError: No module named 'alembic'` at collection on unchanged dev and on the candidate alike. With `alembic` installed it passes on both (2 passed).

## ReDoc and Swagger assets (assessment)

`/redoc` still loads ReDoc from an unpinned CDN path and gets `frame-ancestors 'none'` only; it was not in the ZAP scan. Pinning it with SRI is possible, but in Chromium ReDoc renders no content under a style policy without `'unsafe-inline'` (14 violations) and renders with it (27 navigation items). The runtime-injected styles need `unsafe-inline`, so pinning ReDoc cannot reach the same strictness as Swagger. Swagger could be self-hosted by vendoring `swagger-ui-dist` (about 2 MB) or adding a dependency; both are repository decisions. No documentation route is removed.

## Decisions needed

- **Frontend owner (Ahmet Yusuf) with the WBS-15.3 owner:** the script and style policy of the Next.js app. Options: (a) a per-request nonce with dynamic rendering, giving up `cacheComponents` on the affected pages; (b) build-time hashes if Next.js supports them for the inline bootstrap scripts; (c) accept `'unsafe-inline'` as a documented, time-boxed risk. Until chosen, the 10055 alerts stay open.
- **Backend owner (Yavuz):** (1) keep Swagger on the pinned CDN path with SRI, or vendor the assets into the repository (self-hosted, no third-party script); (2) pin ReDoc and accept `style-src 'unsafe-inline'` for `/redoc`, keep it as it is, or document it as development-only; (3) confirm the application, not a proxy, should own these headers when the deployment adds a reverse proxy.
