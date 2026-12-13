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

Lower findings require ownership. Missing/invalid reports and tool failures block. No automatic ignores or fixes. The Python policy is conservative because severity is not supplied consistently. Linux/Python markers apply; no Windows/platform reachability guarantee or OS/base-image audit. Confirm CI gating policy with Furkan. Dev includes the #121 security lockfile change at a9f9a8d and the #94 fixture changes at 6ec2afc.

## Isolation and reproducibility

Build production app images; use a new internal Docker network with no published ports, shared DB, mounted secrets, deployment credentials or personal data. Only a new report directory is writable by ZAP. Fixed internal targets only, health and entry-point checks before passive baseline. Clean up containers/network. The ZAP image is pinned by digest (`ghcr.io/zaproxy/zaproxy@sha256:d0fa70b1d435b883ed66ab97f8b50a5406dc75e9fbaeef80a8884293c8f9437c`, ZAP 2.17.1, verified from run 48835120647) and its image ID and digest are still recorded for each run; change the pin only after re-verification. Node, Python, uv and pip-audit versions are specified; scanner-only transitive dependencies are not fully locked.

Current dev has a partial mounted API. Anonymous passive coverage does not establish authenticated workflow, all-route, TLS, JS-browser, database or AI-provider coverage. Confirm crawl coverage from scan output and review raw alerts; a site entry alone does not establish all routes were reached. Extend the fixture with isolated synthetic DB/services as modules integrate. Never substitute shared or external services. The local delivery check and earlier rehearsals are recorded below.

## Evidence and triage

Artifacts retain metadata (actual checkout commit, UTC query time, lock hashes, image IDs/digests), result JSON, raw audit/baseline reports, scanner diagnostics and exit codes, plus uv export. Advisory queries are live. Distinguish tool error from findings; retain freeze evidence beyond the 30-day artifact retention where necessary. Review report content before further sharing.

## Local delivery check on 13 December 2026

The scan source was 2b32acaa441289ec92ff20f110a2ce79a4419735, rebased onto dev 6ec2afc1b4bbbeefefe4d896b3f29298b556b8ad. The scanner inputs and rules stayed fixed for this evidence update. All 11 report-classification and audit-environment tests passed. The two npm scopes reported zero advisories. The locked Python audit reported zero advisories across 44 all-group packages and 28 runtime packages, with no skipped packages.

The digest-pinned ZAP 2.17.1 baseline reported 16 frontend URLs and five backend URLs. These counts include static resources and HTTP error responses. The applications returned healthy responses and ran on an internal Docker network with no published ports or mounted secrets. The checks covered anonymous HTTP and passive rules. Authenticated flows, TLS, browser JavaScript, mounted databases and AI workflows remain outside this evidence.

| Surface | High | Medium | Low | Informational | Rule IDs |
|---|---:|---:|---:|---:|---|
| Frontend public root | 0 | 2 | 2 | 0 | 10020, 10021, 10037, 10038 |
| Backend Swagger `/docs` | 0 | 3 | 2 | 1 | 10017, 10020, 10021, 10038, 90003, 10109 |

Both scanners returned warning exit code 2. The existing severity gate passed. The five medium, four low and one informational alert groups remain tracked below. The frontend CSP and `X-Powered-By` observations also included the `/robots.txt` and `/sitemap.xml` 404 responses. No exceptions or rule suppressions were added. The separate header proposal remains outside this branch.

The first cold run exceeded the 600-second image-pull limit before either target was scanned. After the same digest was downloaded and verified, the retry produced the findings above. Keep the cold-pull tool error, final raw reports, tool versions and image IDs with the local delivery evidence. A GitHub Actions result for the updated PR remains pending.

## Historical rehearsals

Runs: [48392920193](https://github.com/yalcinfu22/SynapseITU/actions/runs/48392920193) (this PR head `46ec3e0`, before #121), [48835120647](https://github.com/yalcinfu22/SynapseITU/actions/runs/48835120647) (rehearsal of dev `662e3b3` + #121 `9b3696e` + this PR, `da315af`) and [48838119215](https://github.com/yalcinfu22/SynapseITU/actions/runs/48838119215) (same plus the separate header proposal, `27bf0bb`). The raw artifacts of the last two runs were downloaded and inspected independently. A passing job is not evidence of zero alerts, and the ZAP gate blocks only high-risk alerts.

**Dependency audits.** Run 48392920193: the frontend-all audit failed and listed one critical and seven moderate affected package entries; the other three scopes were clean. Runs 48835120647 and 48838119215, with #121's lockfile: all four scopes (frontend-all, frontend-runtime, backend-all with 44 packages, backend-runtime with 28 packages, none skipped) are clean, and the 10 report classification tests passed (11 with the ZAP pin test added in this PR). At the time of these runs, the clean frontend result depended on the independently applied #121 lockfile.

**ZAP 2.17.1 passive baseline.** Image `ghcr.io/zaproxy/zaproxy@sha256:d0fa70b1d435b883ed66ab97f8b50a5406dc75e9fbaeef80a8884293c8f9437c`, confirmed in the run metadata. Coverage: anonymous HTTP, 12 frontend and four backend endpoints, GET only; no authentication, TLS, browser JavaScript execution, database or AI-provider paths. Run 48835120647: zero high alerts, five medium, four low and one informational alert group.

| Rule | Finding | Route | Severity | Owner | Remediation | Status |
|---|---|---|---|---|---|---|
| 10038 | CSP header not set | Frontend | Medium | Frontend owner (Ahmet Yusuf) with WBS-15.3 owner | Header proposal (separate PR) | Open |
| 10020 | Missing anti-clickjacking header | Frontend | Medium | Frontend owner | Header proposal | Open |
| 10038 | CSP header not set | Backend `/docs` | Medium | Backend owner (Yavuz) | Header proposal | Open |
| 10020 | Missing anti-clickjacking header | Backend `/docs` | Medium | Backend owner | Header proposal | Open |
| 90003 | Sub-resource integrity attribute missing | Backend `/docs` (Swagger CDN assets) | Medium | Backend owner | Header proposal pins the assets with integrity | Open |
| 10021 | `X-Content-Type-Options` missing | Frontend | Low | Frontend owner | Header proposal | Open |
| 10021 | `X-Content-Type-Options` missing | Backend `/docs` | Low | Backend owner | Header proposal | Open |
| 10037 | `X-Powered-By` disclosed | Frontend | Low | Frontend owner | Header proposal | Open |
| 10017 | Cross-domain JavaScript source inclusion | Backend `/docs` (Swagger CDN) | Low | Backend owner | Header proposal; self-hosting is an owner decision | Open |
| 10109 | Modern Web Application | Backend | Informational | WBS-15.3 owner | None required; record as reviewed | Open (informational) |

**With the header proposal (run 48838119215):** 10038 (backend), 10020, 10021, 10037, 90003 and 10017 are no longer reported. Remaining: 10109 (backend, informational) and, new on the frontend, three medium 10055 groups on `/`, `/robots.txt` and `/sitemap.xml` (CSP wildcard directive, `script-src` unsafe-inline, `style-src` unsafe-inline), because the frontend CSP defines no `script-src`, `style-src` or `default-src`. No low or high alerts remain. These stay open until the frontend and WBS-15.3 owners choose a script policy (nonce or hashes); no exception was added to pass the scan. Details, verification and owner decisions are in the header proposal's `docs/security/headers.md`; this PR does not depend on it.

Assign package/application owners, verify fixes on re-scan, and peer-review false positive or not-affected claims. At freeze run all required scopes on the actual release commit; retain reports, close high findings, classify unknown severity, review coverage and finish mounted authorization tests. NFR-05/D-08 remains pending until real evidence is accepted. The delivery checks are scoped evidence. Release acceptance remains pending.

References: [Security guideline](../security-guideline.md#6-security-verification), [npm audit](https://docs.npmjs.com/cli/npm-audit/), [uv export](https://docs.astral.sh/uv/reference/cli/#uv-export), [pip-audit](https://github.com/pypa/pip-audit), [ZAP baseline](https://www.zaproxy.org/docs/docker/baseline-scan/).
