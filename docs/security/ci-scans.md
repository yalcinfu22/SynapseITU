# WBS-15.3 — CI scanner operation (draft)

Refs #78 and #118/#121. Incremental implementation; not a security certification.

The independent Security scans workflow runs on PRs/pushes into dev/main and manual dispatch. No deployment secrets or write permissions. The existing CI/deploy workflows are unchanged. Report fixture tests precede scanners.

| Scope | Input | Gate |
|---|---|---|
| frontend-all | committed npm lock, include dev | high/critical block |
| frontend-runtime | same lock, omit dev | high/critical block |
| backend-all | locked uv export, all groups, strict pip-audit without dependency resolution | any reported advisory blocks pending severity triage |
| backend-runtime | locked uv export, no default groups | same |
| zap | frontend root and backend docs; passive baseline | high risk or rule failure blocks |

Lower findings require ownership. Missing/invalid reports and tool failures block. No automatic ignores or fixes. The Python policy is conservative because severity is not supplied consistently. Linux/Python markers apply; no Windows/platform reachability guarantee or OS/base-image audit. Confirm CI gating policy with Furkan. #121 is independent and its unmerged fix is not assumed to be present.

## Isolation and reproducibility

Build production app images; use a new internal Docker network with no published ports, shared DB, mounted secrets, deployment credentials or personal data. Only a new report directory is writable by ZAP. Fixed internal targets only, health and entry-point checks before passive baseline. Clean up containers/network. The ZAP image is pinned by digest (`ghcr.io/zaproxy/zaproxy@sha256:d0fa70b1d435b883ed66ab97f8b50a5406dc75e9fbaeef80a8884293c8f9437c`, ZAP 2.17.1, verified from run 48835120647) and its image ID and digest are still recorded for each run; change the pin only after re-verification. Node, Python, uv and pip-audit versions are specified; scanner-only transitive dependencies are not fully locked.

Current dev has a partial mounted API. Anonymous passive coverage does not establish authenticated workflow, all-route, TLS, JS-browser, database or AI-provider coverage. Confirm crawl coverage from scan output and review raw alerts; a site entry alone does not establish all routes were reached. Extend the fixture with isolated synthetic DB/services as modules integrate. Never substitute shared or external services. The first complete scans are recorded below.

## Evidence and triage

Artifacts retain metadata (actual checkout commit, UTC query time, lock hashes, image IDs/digests), result JSON, raw audit/baseline reports, scanner diagnostics and exit codes, plus uv export. Advisory queries are live. Distinguish tool error from findings; retain freeze evidence beyond the 30-day artifact retention where necessary. Review report content before further sharing.

Runs: [48392920193](https://github.com/yalcinfu22/SynapseITU/actions/runs/48392920193) (this PR head `46ec3e0`, before #121) and [48835120647](https://github.com/yalcinfu22/SynapseITU/actions/runs/48835120647) (rehearsal branch `najib/security-integration-rehearsal` at `da315af`: dev `662e3b3` + #121 `9b3696e` + this PR + a temporary trigger). Raw artifacts were inspected independently; counts below are from that inspection. A passing job is not evidence of zero alerts, and the ZAP gate only blocks high-risk alerts.

**Dependency audits.** Run 48392920193: the frontend-all audit failed and listed one critical and seven moderate affected package entries (the other three scopes were clean). Run 48835120647, with #121's lockfile: all four scopes (frontend-all, frontend-runtime, backend-all, backend-runtime) are clean, and the 10 report classification tests passed. #121 stays open and unmerged; the clean result depends on its lockfile.

**ZAP 2.17.1 passive baseline, run 48835120647.** Zero high alerts; five medium, four low and one informational alert group. Coverage: anonymous HTTP, 12 frontend endpoints and four backend endpoints, GET only; no authenticated workflow, no TLS, no browser JavaScript execution, no database or AI-provider paths. ZAP rule IDs are the documented ones for these alert names and should be confirmed against the raw report.

| Advisory/rule | Package/version/path or route | Environment | Severity/source | Owner | Remediation/due date | Verification | Status |
|---|---|---|---|---|---|---|---|
| CSP header not set (ZAP 10038) | Frontend, all 12 endpoints | Production image, internal network | Medium, ZAP | Frontend owner (Ahmet Yusuf, shell/config) with WBS-15.3 owner | Header candidate `najib/security-headers-candidate`; CSP needs owner agreement | Re-scan after merge | Open |
| Missing anti-clickjacking header (ZAP 10020) | Frontend | same | Medium, ZAP | same | `X-Frame-Options`/`frame-ancestors` in the candidate | Re-scan | Open |
| CSP header not set (ZAP 10038) | Backend `/docs` | same | Medium, ZAP | Backend owner (Yavuz, `app/main.py`) | Candidate; Swagger assets need owner agreement | Re-scan | Open |
| Missing anti-clickjacking header (ZAP 10020) | Backend `/docs` | same | Medium, ZAP | same | Candidate | Re-scan | Open |
| Sub-resource integrity attribute missing (ZAP 90003) | Backend `/docs` (Swagger CDN assets) | same | Medium, ZAP | same | Self-host or pin Swagger assets with integrity; owner agreement | Re-scan | Open |
| `X-Content-Type-Options` missing (ZAP 10021) | Frontend | same | Low, ZAP | Frontend owner | Candidate | Re-scan | Open |
| `X-Content-Type-Options` missing (ZAP 10021) | Backend `/docs` | same | Low, ZAP | Backend owner | Candidate | Re-scan | Open |
| `X-Powered-By` disclosed (ZAP 10037) | Frontend | same | Low, ZAP | Frontend owner | `poweredByHeader: false` in the candidate | Re-scan | Open |
| Cross-domain JavaScript source inclusion (ZAP 10017) | Backend `/docs` (external Swagger script) | same | Low, ZAP | Backend owner | With the Swagger asset decision | Re-scan | Open |
| One informational alert group | Not itemized in the supplied inspection | same | Informational, ZAP | WBS-15.3 owner to assign | Attach the item from `security-zap-1` | Review | Open |

**Header candidate re-scan.** Re-scan of the candidate ([run 48838119215](https://github.com/yalcinfu22/SynapseITU/actions/runs/48838119215), rehearsal branch `najib/security-integration-rehearsal` at `27bf0bb`: dev + #121 + #123 + the header candidate `najib/security-headers-candidate` (`9c96229`); same pinned ZAP image, same anonymous GET-only coverage). All six jobs passed and all four dependency scopes were clean. ZAP found zero high alerts. The nosniff, anti-clickjacking, `X-Powered-By`, backend CSP, Swagger integrity and cross-domain script alerts are no longer reported. Remaining: backend, one informational "Modern Web Application" (10109); frontend, three medium CSP-quality alerts (10055: wildcard directive, `script-src` unsafe-inline, `style-src` unsafe-inline), reported on three URIs because the CSP defines no `script-src`, `style-src` or `default-src`. These three are real, are not suppressed, and stay open until the owners agree a nonce or hash policy. The result was read from job annotations added by a temporary step on the rehearsal branch; the artifacts were not downloaded. The pinned image digest was confirmed in the run metadata.

Assign package/application owners, verify fixes on re-scan, and peer-review false positive or not-affected claims. At freeze run all required scopes on the actual release commit; retain reports, close high findings, classify unknown severity, review coverage and finish mounted authorization tests. NFR-05/D-08 remains pending until real evidence is accepted. No pass claimed in this draft.

References: [Security guideline](../security-guideline.md#6-security-verification), [npm audit](https://docs.npmjs.com/cli/npm-audit/), [uv export](https://docs.astral.sh/uv/reference/cli/#uv-export), [pip-audit](https://github.com/pypa/pip-audit), [ZAP baseline](https://www.zaproxy.org/docs/docker/baseline-scan/).
