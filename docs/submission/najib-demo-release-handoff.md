# Najib — demo and submission handoff (WBS-16.7 and 15.6)

## Current status refresh — 24 December 2026

The dated status tables below remain historical. Reviewed against dev `88c8dc8` after #130: #68, #121, #131–135, #105–107, #175, #199, #200, #211/#285, #146, #282 and #284 are merged. #146 closed #119, including dynamic custom-error privacy (codes only). Current bilingual navigation follows #211/#285.

Auth, password reset, admin users/settings/audit, inbox, AI usage and export jobs have runtime paths in current source. Moderation and notification delivery require explicit enable flags; the worker needs the `notifications` profile. The merged demo setup configures these in its loopback overlay. Base Compose delivery remains disabled. Account deletion #179 is review-only and unmounted. #130 merged configured-route authorization and retry privacy evidence; its reviewer reported 150 focused passes at `5cb8ef3`. This is scoped evidence, not production certification.

Final code-freeze scans, deployed configuration, retention, backup/restore and browser acceptance remain pending. MC-14 is unmeasured and HTTPS does not apply to the approved local setup (#43).

Original snapshot 12 December 2026; updated delivery status below on 13 December 2026. Module scope: authentication, administration, notifications; QA and requirements documentation. Project Plan dates: Test Specification/Report 21 Dec; code freeze, AI report and full rehearsal by 25 Dec; demo 26 Dec; presentation 28 Dec. Earlier release planning date is not proof of release. Team decides final demo duration; suggested allocation for our module is 3–4 minutes. All steps below are conditional on a working integrated release, not performed now.

## Demo rehearsal sequence

| Step | Show on the integrated deployment | Expected outcome / fallback |
|---|---|---|
| 1 | Identify exact release SHA, synthetic account roles and approved local URL; open health check | Healthy service and recorded environment. If only dev is available, label it health-only evidence. |
| 2 | Register and verify a synthetic student; login; attempt protected route as anonymous/unverified | Restricted before verification, authorized after verification, safe denial. Do not present Mailpit capture as institutional-mail delivery. |
| 3 | Refresh, logout, and demonstrate denial of retired credentials | No private view after logout; verify agreed all-session scope. Never show tokens/cookies. |
| 4 | Admin searches users, updates approved settings or suspension, checks audit; student denied | Persisted authorized change and corresponding audit entry; no unauthorized mutation. |
| 5 | If moderation integrated, resolve a synthetic report and check public visibility and notification | Intended state, audit and recipient event, no cross-user leakage. Otherwise show clearly labelled previous browser rehearsal evidence, not live functionality. |
| 6 | Recipient opens inbox, marks read, changes preferences; second account cannot view it | Recipient isolation, accurate badge, no duplicate on replay. If producer/worker not integrated, say so. |
| 7 | Present QA evidence and remaining limitations | Link actual run, findings and measured results. No claim of completed physical erasure until cleanup/retention gates close. |

## Presentation outline (not a finished slide deck)

1. **Access and authorization:** short architecture diagram browser -> guarded API -> request-owned database transaction; explain session rotation, role/ownership checks and fail-closed seam.
2. **Administration and notifications:** core settings/audit, per-recipient inbox, event/outbox boundary; distinguish unmounted producers and moderation from validated candidate.
3. **Testing and engineering challenges:** exact-head CI, browser/PG rehearsal, temporary refresh failure and stale-operation regression, #119 privacy fix (#146). Show one representative run, not a sum of overlapping tests.
4. **Release status:** show actual integrated measurements if available; otherwise pending rows and explicit #68/migration/adapter gates. Avoid claiming a fully secure or completed system from candidate CI.

## Release and board handoff

| Gate / record | Status at snapshot | Next responsible action |
|---|---|---|
| #68 database foundation | Unmerged, nonmergeable | Yavuz synchronizes lock and obtains review |
| #94 fixtures | Merged at 6ec2afc | #82 synchronized, CI passed, teammate approval pending |
| #131–135 and #105–107 | Validated candidates; draft | Owners review, synchronize to dev, retarget stacked branches after parents merge; reconcile shared transport and DB |
| #123/#129/#130 | Draft security evidence; reported mergeable on current base | Synchronize, resolve CSP/provider decisions; #119 resolved by #146; final regression validation pending |
| #121 / #118 | Dependency fix unmerged | Review and merge, rerun final lock audit |
| #122 / #29–31 | R4 review candidate, not approved | Whole-team review, D1–D6/O10–O13, UML guide and release approval |
| #149 / #99 / #137 / #144 | Evidence draft; Test Specification merged; two follow-up drafts | Amr consolidates traceability and actuals; all E results pending |
| #76 / #83 / #85 / #78 / #81 | Open implementation and QA issues | Close only after corresponding DoD is satisfied; do not close from candidate evidence |
| #43 | Local setup approved December 9; HTTPS not applicable locally | MC-14 will not be measured under the approved local setup (#43) |
| Code freeze / release | No integrated release confirmed | Team approves exact commit, CI, migrations, backup/restore, security/acceptance, known limitations, then dev-to-main PR and authorized release tag |

No issue, PR, project-board state or release tag is changed by this table. It is a handoff, not a status mutation. Keep old rehearsal branches out of production. Do not treat temporary CI workflows as deliverable code. Demo slides and live rehearsal require the final agreed environment and screenshots; the outline provides content now without fabricated visuals or pass claims.

## Ordered integration handoff — 13 December 2026

The following is an owner-ready dependency order, not authorization to merge. All listed runtime PRs remain unmerged at the checkpoint; GitHub mergeability is not a substitute for review. Recheck exact heads before any action.

| Gate | Inputs / owner | Action and required evidence |
|---|---|---|
| 0: measurement host | Furkan, #43 | Record approved local environment and release identity. MC-14 will not be measured and HTTPS does not apply locally (#43, December 9). |
| 1: foundation | Yavuz #68 `7e285c5` | Synchronize with dev, adopt verified manifest/lock/README from [014b125](https://github.com/yalcinfu22/SynapseITU/tree/najib/stabilization-68-owner-handoff), preserve both dependency sets, obtain review and normal CI. Rehearsal [49078698315](https://github.com/yalcinfu22/SynapseITU/actions/runs/49078698315). |
| 2: shared transactions | Yavuz #70 `c7cb9de` | Reconcile task ownership using [e722011](https://github.com/yalcinfu22/SynapseITU/tree/e722011); settle caught-inner-failure semantics and test actual PG. Rehearsal [49079643335](https://github.com/yalcinfu22/SynapseITU/actions/runs/49079643335). |
| 3: dependent services | #71 → #73 → #74 | Resolve effective visibility, answer-recipient eligibility and owner-initiation gate #109; synchronize each dependent branch after parent integration. Re-run normal CI and application/interest regressions. |
| 4: numbered migration order | #63, #88 → #115 → #127, #111 | Coordinate 007, 008/009, 010; change 010 predecessor to 009 only with owner agreement. Reproduce [49083443202](https://github.com/yalcinfu22/SynapseITU/actions/runs/49083443202) on actual combined candidate, single head and restore. |
| Parallel: test infrastructure | #94 / #121 merged; #82 / #123 published | Obtain reviews, recheck current CI and merge in agreed order; retain corrected fixture, lock pins and bilingual smoke. Re-audit final lock at freeze. |
| Parallel: our deliveries | #131 → #133 → #134; #135 after #131; #132 | Review and synchronize/retarget on actual parents, one browser transport copy, no duplicate DB abstraction. #105 → #106 → #107 frontend chain, re-review corrected heads. |
| 5: runtime schema & wiring | Auth/admin/notification/profile/credit owners | Assign unnumbered drafts only after migration owner agreement. Compose one authoritative identity, settings and transaction boundary; validate producer rollback and actual profile eligibility/credit accounting, including pool saturation. No fake profile fallback or new AI dispatch. |
| 6: security and retention | #119/#146; #76, #114, #127, #123/#129/#130 | Record #146 resolution of #119 (codes only, no values); independently retest dynamic retry privacy at release; decide credit retention and anonymization, CV obligations and consent, CSP/provider boundaries. Reproduce three FK blockers, then verify approved correction. Keep deletion, external processing and continuous delivery workers gated. |
| 7: final acceptance | Amr, Furkan, all module owners | Run final E01–E10 and MC-01–14, MC-15 only if contingent scope accepted. Record actual exact revision, deployment, results and defects; verify TLS, backup/restore, final scans, branch protections. Team approves release and any documented exceptions. |

Do not merge the temporary rehearsal branches or their workflows. If using local Codex, use a disposable checkout of the exact refs and a synthetic database; no dev or teammate writes, no real AI requests, no production worker/deletion activation. The later local B09-B1/B2 reports include structured-profile HTTP composition and pool-capacity tests; see the delivery update below and #149. Approved owner delivery and integrated release acceptance remain outstanding.

The previous demo sequence remains conditional. The newest CI evidence is in the test report contribution. Actual E and MC results are not updated by this handoff.


## Latest delivery status and release gates — 13 December 2026

- #94 and #121 are merged; dev `6ec2afc1`. #82, #123 and #105 have published candidates and green GitHub CI. #106/#107 are published stacked candidates with passing reported local tests; require normal CI after parent integration. Backend #131–135 and the other evidence/requirements PRs are available for scoped review, not approved release.
- Local B09-B2 `862547e80e80ffe0b30a1c93e64ab75f2f682012` reportedly passed 2,567 distinct backend cases (359 PostgreSQL included), 243 frontend cases, 23 Chromium checks plus bilingual smoke, numbered-head 010 restore and three production image builds. These are local synthetic integration results; see #149 and test-report contribution for earlier B09-A/B1 context and evidence limits.
- Owner gates remain: #68/#70 shared Database, reviewed numbered/unnumbered migration placement, actual auth/verification and mail, moderation/notification producers, O10/O12, vote-toggle/paid settlement, credit retention and erasure, destination routes, real AI/privacy and production HTTPS. No restricted features activated.
- MC-14 will not be measured because the TA approved the local setup on December 9 (#43); HTTPS does not apply locally. No uptime or demo execution claimed.
- #139/#140 remain TA customer requests requiring approved scope and owner decisions. All E01–E10 and applicable MC actuals remain Pending; MC-15 contingent.
