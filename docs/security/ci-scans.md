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

Build production app images; use a new internal Docker network with no published ports, shared DB, mounted secrets, deployment credentials or personal data. Only a new report directory is writable by ZAP. Fixed internal targets only, health and entry-point checks before passive baseline. Clean up containers/network. ZAP's documented stable tag is resolved to an image ID and digest for each run; select a fixed verified digest before making this a required release check. Node, Python, uv and pip-audit versions are specified; scanner-only transitive dependencies are not fully locked.

Current dev has a partial mounted API. Anonymous passive coverage does not establish authenticated workflow, all-route, TLS, JS-browser, database or AI-provider coverage. Confirm crawl coverage from scan output and review raw alerts; a site entry alone does not establish all routes were reached. Extend the fixture with isolated synthetic DB/services as modules integrate. Never substitute shared or external services. No live application scans have been executed in authoring.

## Evidence and triage

Artifacts retain metadata (actual checkout commit, UTC query time, lock hashes, image IDs/digests), result JSON, raw audit/baseline reports, scanner diagnostics and exit codes, plus uv export. Advisory queries are live. Distinguish tool error from findings; retain freeze evidence beyond the 30-day artifact retention where necessary. Review report content before further sharing.

| Advisory/rule | Package/version/path or route | Environment | Severity/source | Owner | Remediation/due date | Verification | Status |
|---|---|---|---|---|---|---|---|
| Pending first complete scan | — | — | — | WBS-15.3 owner to assign | — | — | Pending |

Assign package/application owners, verify fixes on re-scan, and peer-review false positive or not-affected claims. At freeze run all required scopes on the actual release commit; retain reports, close high findings, classify unknown severity, review coverage and finish mounted authorization tests. NFR-05/D-08 remains pending until real evidence is accepted. No pass claimed in this draft.

References: [Security guideline](../security-guideline.md#6-security-verification), [npm audit](https://docs.npmjs.com/cli/npm-audit/), [uv export](https://docs.astral.sh/uv/reference/cli/#uv-export), [pip-audit](https://github.com/pypa/pip-audit), [ZAP baseline](https://www.zaproxy.org/docs/docker/baseline-scan/).
