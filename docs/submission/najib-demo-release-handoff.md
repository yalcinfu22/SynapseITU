# Najib — demo and submission handoff (WBS-16.7 and 15.6)

12 December 2026. Module scope: authentication, administration, notifications; QA and requirements documentation. Project Plan dates: Test Specification/Report 21 Dec; code freeze, AI report and full rehearsal by 25 Dec; demo 26 Dec; presentation 28 Dec. Earlier release planning date is not proof of release. Team decides final demo duration; suggested allocation for our module is 3–4 minutes. All steps below are conditional on a working integrated release, not performed now.

## Demo rehearsal sequence

| Step | Show on the integrated deployment | Expected outcome / fallback |
|---|---|---|
| 1 | Identify exact release SHA, synthetic account roles and HTTPS URL; open health check | Healthy service and recorded environment. If only dev is available, label it health-only evidence. |
| 2 | Register and verify a synthetic student; login; attempt protected route as anonymous/unverified | Restricted before verification, authorized after verification, safe denial. Do not present Mailpit capture as institutional-mail delivery. |
| 3 | Refresh, logout, and demonstrate denial of retired credentials | No private view after logout; verify agreed all-session scope. Never show tokens/cookies. |
| 4 | Admin searches users, updates approved settings or suspension, checks audit; student denied | Persisted authorized change and corresponding audit entry; no unauthorized mutation. |
| 5 | If moderation integrated, resolve a synthetic report and check public visibility and notification | Intended state, audit and recipient event, no cross-user leakage. Otherwise show clearly labelled previous browser rehearsal evidence, not live functionality. |
| 6 | Recipient opens inbox, marks read, changes preferences; second account cannot view it | Recipient isolation, accurate badge, no duplicate on replay. If producer/worker not integrated, say so. |
| 7 | Present QA evidence and remaining limitations | Link actual run, findings and measured results. No claim of completed physical erasure until cleanup/retention gates close. |

## Presentation outline (not a finished slide deck)

1. **Access and authorization:** short architecture diagram browser -> guarded API -> request-owned database transaction; explain session rotation, role/ownership checks and fail-closed seam.
2. **Administration and notifications:** core settings/audit, per-recipient inbox, event/outbox boundary; distinguish unmounted producers and moderation from validated candidate.
3. **Testing and engineering challenges:** exact-head CI, browser/PG rehearsal, temporary refresh failure and stale-operation regression, #119 privacy gate. Show one representative run, not a sum of overlapping tests.
4. **Release status:** show actual integrated measurements if available; otherwise pending rows and explicit #68/migration/adapter gates. Avoid claiming a fully secure or completed system from candidate CI.

## Release and board handoff

| Gate / record | Status at snapshot | Next responsible action |
|---|---|---|
| #68 database foundation | Unmerged, nonmergeable | Yavuz synchronizes lock and obtains review |
| #94 fixtures | Mergeable, green CI, unmerged | Furkan obtains review and integrates, then #82 synchronized full CI |
| #131–135 and #105–107 | Validated candidates; draft | Owners review, synchronize to dev, retarget stacked branches after parents merge; reconcile shared transport and DB |
| #123/#129/#130 | Draft security evidence; reported nonmergeable on current base | Synchronize, resolve CSP/provider decisions; #119/#146 remain open gates |
| #121 / #118 | Dependency fix unmerged | Review and merge, rerun final lock audit |
| #122 / #29–31 | R4 review candidate, not approved | Whole-team review, D1–D6/O10–O13, UML guide and release approval |
| #149 / #99 / #137 / #144 | Evidence draft; Test Specification merged; two follow-up drafts | Amr consolidates traceability and actuals; all E results pending |
| #76 / #83 / #85 / #78 / #81 | Open implementation and QA issues | Close only after corresponding DoD is satisfied; do not close from candidate evidence |
| #43 | Local demo direction; HTTPS and monitoring conditions open | Deployment owners confirm host and approved environment; start MC-14 at first stable release and record timestamps |
| Code freeze / release | No integrated release confirmed | Team approves exact commit, CI, migrations, backup/restore, security/acceptance, known limitations, then dev-to-main PR and authorized release tag |

No issue, PR, project-board state or release tag is changed by this table. It is a handoff, not a status mutation. Keep old rehearsal branches out of production. Do not treat temporary CI workflows as deliverable code. Demo slides and live rehearsal require the final agreed environment and screenshots; the outline provides content now without fabricated visuals or pass claims.
