# Response security headers (WBS-15.3)

Candidate for the passive ZAP baseline findings of Security scans run 48835120647 (anonymous, GET only, ZAP 2.17.1). It is not a security certification.

| Finding | Change | State |
|---|---|---|
| Missing `X-Content-Type-Options` (frontend, backend) | `nosniff` on every response: `next.config.ts` and `app/security_headers.py`. | Fixed in the candidate |
| Missing anti-clickjacking (frontend, backend `/docs`) | `X-Frame-Options: DENY` and CSP `frame-ancestors 'none'` everywhere, including `/redoc`. | Fixed in the candidate |
| `X-Powered-By` (frontend) | `poweredByHeader: false`. | Fixed in the candidate |
| CSP not set (backend) | JSON API: `default-src 'none'; frame-ancestors 'none'`. | Fixed in the candidate |
| SRI missing and external JavaScript (backend `/docs`) | `/docs` is served by the application with Swagger UI pinned to 5.36.0, `integrity` on its script and stylesheet, and a CSP that allows only that CDN path and the page's one inline script by SHA-256. No `unsafe-inline` or `unsafe-eval`. The script still comes from a third-party origin, so ZAP may keep the cross-domain inclusion alert. | Partly fixed; owner decision to self-host the assets (Backend owner) |
| CSP not set (frontend) | Enforced CSP with `frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'`. There is no `script-src` or `default-src`. | Open: script policy needs owner agreement |
| `/redoc` (not scanned) | Still served; its unpinned CDN assets remain, so it gets `frame-ancestors 'none'` only. | Open: pin or drop `/redoc` |

## Why the frontend has no `script-src`

Checked in a production build with headless Chromium. With `script-src 'self'` the App Router's inline bootstrap scripts are blocked (eight violations) and the page does not hydrate. `script-src 'self' 'unsafe-inline'` hydrates but gives no script protection and ZAP reports it. The correct fix is a per-request nonce (or build-time hashes), which needs dynamic rendering and conflicts with `cacheComponents` and the prerendered static pages. That trade-off belongs to the frontend owner and the WBS-15.3 owner and is not decided here.

## Verification

Backend: `tests/backend/unit/test_security_headers.py` (headers on JSON, 404, `/docs`, `/redoc`; integrity attributes; policy allows only the pinned path and the inline hash). Frontend and `/docs`: production build, `node .next/standalone/server.js`, Chromium: headers present, no `X-Powered-By`, hydrated, Swagger rendered 11 operations, no console or CSP errors. Re-scan: see the rehearsal run recorded in `ci-scans.md` on the Security scans PR.
