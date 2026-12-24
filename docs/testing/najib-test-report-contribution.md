# Authentication, administration and notifications — test report contribution (WBS-16.4)

## Current code-freeze evidence status — 24 December 2026

The tables below are dated evidence, not current PR statuses. Dev `88c8dc8` contains merged #68, #121, #131–135, #105–107, #175, #199/#200, #211/#285, #146, #282/#284 and #130. #146 resolved #119; its earlier failed dynamic probe is historical. #130 supplies scoped configured-route authorization and retry privacy coverage (150 focused passes reported by its reviewer). Auth, admin, moderation, notifications, reset, AI usage, export and demo setup have current runtime or opt-in paths, but this document did not rerun release acceptance. #179 deletion remains inactive.

All final E01–E10 and applicable MC outcomes remain Pending. MC-14 was not measured, and local HTTPS does not apply under #43. Record exact release SHA, environment, final scans and individual results at code freeze; do not sum overlapping historical suites.

Original snapshot 12 December 2026; updated 13 December 2026, dev `b5653e45de019bad14c4404fd26894ce22f46a30`. For Amr's consolidated [Test Specification](https://github.com/yalcinfu22/SynapseITU/blob/b5653e4/docs/testing/TestSpecification.md), merged via #99. The existing 35-case supplement remains the detailed baseline ([comment](https://github.com/yalcinfu22/SynapseITU/pull/99#issuecomment-7562876366)); [#149](https://github.com/yalcinfu22/SynapseITU/pull/149) covers readiness and every E/MC row. This contribution indexes our actual results instead of copying the Test Specification. #137 proposes corrected E02/E03 moderation traceability; #144 covers Furkan's component evidence. Neither is assumed merged.

| Evidence | Revision / run | Observed result and level | Limit |
|---|---|---|---|
| A2 auth resolver #131 | ac5dfd0 / [48852871601](https://github.com/yalcinfu22/SynapseITU/actions/runs/48852871601) | 556 passed, 6 skipped; locked backend lint/format | Synthetic resolution; unmounted persistence |
| A2 auth #133 | 39264b3 / same run | 630 passed, 7 skipped | Unmounted routes; session DB/outbox gates |
| A2 admin #134 | bb48f76 / same run | 655 passed, 7 skipped | Core only; no complete moderation |
| A2 notification #135 | 763c863 / same run | 560 passed, 6 skipped | No real recipient persistence/producer activation |
| A2 CORS #132 | c396a7c / same run | 555 passed, 6 skipped | Local helper only |
| Shared DB compatibility | e722011 / same run | 336 passed, 40 skipped; separate PostgreSQL regression 39 passed | Existing board/opportunity PG cases and 5 synthetic transaction tests; not full auth/admin/notification PG verification |
| A3 frontend #105/#106/#107 | e65ccf8 / 33ae5b8 / 500d71f; [49012477194](https://github.com/yalcinfu22/SynapseITU/actions/runs/49012477194) | 128 / 183 / 202 tests passed; lint, tsc and image builds | Component/protocol; stacked suites overlap, do not sum |
| D1 #82 + #94 fixture compatibility | 2691ffa over 3cdc3a6; [49013551947](https://github.com/yalcinfu22/SynapseITU/actions/runs/49013551947) | 13 focused acceptance tests; full backend 547 passed, 6 skipped | Disposable overlay, pinned supplemental BDD deps; not combined lock or browser CI |
| D3 dependency/header rehearsal | ac731fa / [48840137719](https://github.com/yalcinfu22/SynapseITU/actions/runs/48840137719) | 6 jobs passed; 4 audit scopes clean, 0 high, 3 medium CSP and 1 informational ZAP alert | Anonymous passive HTTP scan, not code-freeze or authenticated/TLS acceptance |
| D4 #130 | 1d1b0d43 | Contributor-reported locked suite 595 passed, 6 PG skipped, 7 strict xfailed; 45 auth and 3 passing privacy tests | No independent rerun of original suite; injected users; xfails are not passes |
| #92 shared AI gateway candidate | ed3c36d / [49013551947](https://github.com/yalcinfu22/SynapseITU/actions/runs/49013551947) | All 10 original D4 privacy cases passed with xfail disabled; new dynamic custom-error probe failed | #119 subsequently closed by #146 (merged December 13), including the dynamic custom-error case; historical result retained |
| Browser rehearsal | 2ccb8e9 / [48790260107](https://github.com/yalcinfu22/SynapseITU/actions/runs/48790260107) | Successful real-service browser rehearsal on synthetic disposable PG/Next/FastAPI | Prior isolated stack, not current dev or full release |
| Credits rehearsal | db72d34 / [48794265931](https://github.com/yalcinfu22/SynapseITU/actions/runs/48794265931) | 31 PostgreSQL tests reported in rehearsal record; successful CI job verified | Separate branch; credit retention/erasure unresolved |
| D5 health smoke #149 | 86c0bc27 (historical dev 662e3b3) | Reported 2 PASS, wrong-service negative control exit 1 | Loopback HTTP; not independently repeated; not HTTPS/restore/uptime |

## Requirement-to-evidence and outstanding actuals

| Release case / requirements | Our evidence references | Latest release result and missing work |
|---|---|---|
| E01 FR-01–09, FR-70/71; NFR-01/02/03/06 | #105, #130, #131/#133; original A01–A11 supplement | Pending — real verification mail, mounted auth, multiple sessions, suspension, password recovery, deletion and private file/credit retention |
| E02/E03 FR-10–16 | #106, #134, #130, browser rehearsal, M01–M11 and S cases; #137 | Pending — complete report actions, manual verification, audit and side effects in shared database |
| E04 FR-14/15/59/60 | #134 settings tests, feature disable tests, S cases | Pending — actual dispatch fence, settings and shared allowance |
| E06 FR-61–63 | #107/#135, browser/credit rehearsals, N01–N08 | Pending — mounted recipient controls, all event producers, retry/outbox/worker and privacy |
| E08 NFR-04/20/21/27 | #149 health smoke, release runbook | Pending — single migration head, isolated restore, branch protection; HTTPS not applicable locally and MC-14 not measured (#43) |
| E09 NFR-01–07/19/22–26 | #121/#123/#129/#130, D4, #119, S cases | Pending — final code-freeze scan, approved recipients, real authorization/erasure and final measurements |
| E10 NFR-08–17 | A3 component tests, #149 | Pending — real workload, Lighthouse, viewport/accessibility, bilingual check, SUS |

MC-01/02 have token/hash component evidence but final configured runtime measurements are Pending. MC-03–13 have no verified complete demo measurement in our contribution; refer to the lead's target table for exact thresholds. MC-14 will not be measured because the local setup was approved on December 9 (#43); HTTPS does not apply locally. MC-15 stays Contingent. Preserve Furkan's separately reported local NFR-26 benchmark (precision@5 0.967 vs 0.933 and 0.467) and its model/dataset limits, not a general release pass. No overall test pass rate or sum across overlapping candidate suites is meaningful.

Before final submission record integrated commit, deployment/configuration identity, date, each individual case's actual result, evidence URL, skips and defects; retain Pending rather than invent a measured value. Amr owns final report integration; Najib supplies the QA records. Re-run on the final candidate after #68, #94, shared DB/migrations, runtime wiring and security review.

## Stabilization evidence — 13 December 2026

At the historical stabilization checkpoint dev remained `b5653e4`. These independently verified CI runs used disposable compositions of pinned, unmerged candidates. The runs are not interchangeable with final integrated release acceptance. Test suites overlap.

| Rehearsal | Evidence | Actual result | Scope boundary |
|---|---|---|---|
| Combined A2/A3 | [49017555782](https://github.com/yalcinfu22/SynapseITU/actions/runs/49017555782) job 150771167335 | 667 backend passed, 7 skipped; 202 frontend passed | Unmounted component composition |
| Corrected browser runtime | [49017792419](https://github.com/yalcinfu22/SynapseITU/actions/runs/49017792419) | 19 logged checks; production frontend build | Prior runtime, corrected A3 tree, synthetic data |
| #82 + #94 | [49018045946](https://github.com/yalcinfu22/SynapseITU/actions/runs/49018045946) | 547 backend passed, 6 skipped; 66 frontend passed; 1 bilingual Playwright smoke; image builds | Regenerated locks preserve versions; actual #82 head unchanged |
| #68 | [49078698315](https://github.com/yalcinfu22/SynapseITU/actions/runs/49078698315) | 578 passed, zero skips; restore at 002; production image | Owner handoff `014b125`, not merged |
| #68 + #70 | [49079643335](https://github.com/yalcinfu22/SynapseITU/actions/runs/49079643335) | 631 passed, zero skips; real transaction probes; restore at 003 | Task-owned Database candidate `e722011`; caught-inner-error policy still open |
| Application chain | [49081755515](https://github.com/yalcinfu22/SynapseITU/actions/runs/49081755515) | 743 passed, zero skips; rollback/restore at 006 | Numbered chain through 006 |
| Shared runtime | [49081667990](https://github.com/yalcinfu22/SynapseITU/actions/runs/49081667990) | 31 contract tests; 19 browser checks; production frontend build | Shared engine; unnumbered runtime drafts in disposable DB only |
| Catalogue, credits, knowledge | [49083443202](https://github.com/yalcinfu22/SynapseITU/actions/runs/49083443202) | 864 passed, zero skips; restore at 010; synthetic importer replay/archival/failure rollback; image | Proposed 010 predecessor 009 only in rehearsal; no profile module or real AI acceptance |
| Erasure/settlement | [49085310351](https://github.com/yalcinfu22/SynapseITU/actions/runs/49085310351) | Three independent FK blockers reproduced; deletion rollback; no-credit control; real paid-boost bridge and ledger checks | Synthetic erasure policy, no production deletion |
| Source notifications | [49087589581](https://github.com/yalcinfu22/SynapseITU/actions/runs/49087589581) | Application/interest/board HTTP; post-enqueue rollback; five recipient deliveries; cross-account denial | Synthetic eligibility profile; deadline scan count bound only, no continuous worker |
| #146 retry privacy | [49017555782](https://github.com/yalcinfu22/SynapseITU/actions/runs/49017555782) job 150771167330 | 10 original D4 cases passed; additional dynamic custom-error probe failed | #119 subsequently closed by merged #146 (codes only, no values); historical failed probe retained; no actual disclosure established |

Failed setup/test history remains visible: initial #82 landing smoke expected English instead of default Turkish; initial #68 run used a service container rather than required Compose; initial producer run reused login cookies and retired preceding sessions. Corrected runs above supersede only those test-environment problems. The historical dynamic privacy failure was resolved by merged #146; account-erasure policy blockers remain.

Yusuf's independent #127 review reports seven real PostgreSQL profile/reward compatibility cases, and 21 combined allowance/reward cases, with synthetic SQL-backed settings and separate bounded pools. The earlier complete structured-profile HTTP rehearsal was not published because the workflow tool blocked it. The later local B09-B1/B2 report reproduces and corrects the pool-capacity issue in its disposable composition; see the delivery update below. No actual full-profile, CV, AI, physical-erasure or production worker result is inferred.

All E01–E10 and applicable release MC results remain Pending. MC-14 will not be measured under the approved local setup (#43, December 9); no uptime measurement is claimed.


## Local B09 and published delivery evidence — 13 December 2026

Current GitHub dev `6ec2afc1b4bbbeefefe4d896b3f29298b556b8ad`; #94 and #121 merged. The local checkpoints below are contributor-reported executions, not independent reruns or integrated release results. The published heads and CI conclusions were independently verified on GitHub.

| Evidence | Revision / source | Reported result | Boundary |
|---|---|---|---|
| B09-A | `98ced2c35cf7aa2234a354f8af6e9a53c2ff5020` | 864 tests passed, PG numbered 010 rollback/re-upgrade/restore, transaction probe | Local pinned integration, unmerged |
| B09-B1 | `94c14a8223a4d00e987ea1d071b4aafb8166626a` | 1,991 distinct tests including 358 PG; profile/reward and pool recovery, real settings/transaction probes | Local composition; draft schemas disposable |
| B09-B2 | `862547e80e80ffe0b30a1c93e64ab75f2f682012` | 2,567 distinct backend incl. 359 PG, 243 Vitest, 23 mounted Chromium + bilingual smoke; all 18 Git-dependent skips resolved in rerun; four clean dependency scopes, three production images, restore at 010 | Synthetic local integration only; no restricted feature activation |
| #82 | `d21044115a33b40e3b741b752afb8f1670c6c61b` | 553 backend incl. six PG and BDD; 66 frontend; bilingual smoke; builds and audits | [CI](https://github.com/yalcinfu22/SynapseITU/actions/runs/49130270527), [matching](https://github.com/yalcinfu22/SynapseITU/actions/runs/49130270623) passed; review pending |
| #123 | `9c059b40b22228891898a8ec1484d06e147f649b` | 11 scanner regressions, four clean audit scopes, ZAP 0 high/5 medium/4 low/1 info | [CI](https://github.com/yalcinfu22/SynapseITU/actions/runs/49130268458), [security](https://github.com/yalcinfu22/SynapseITU/actions/runs/49130268531) passed; findings open |
| #105 | `ea5bea00283b9cac8bc8a59f90ed675f1bd67219` | 81 targeted / 128 full frontend; 9 mounted browser | [CI](https://github.com/yalcinfu22/SynapseITU/actions/runs/49142853097) passed |
| #106 | `16763f7e0e27c5beb244c21504b8ba7c9f176115` | 78 targeted / 183 full frontend; 8 mounted browser | Stacked; no normal CI yet |
| #107 | `a926284f3229617320c96369ce618403c13cc008` | 48 targeted / 203 full frontend; 16 mounted browser | Stacked; no normal CI yet |

All five published trees match validated local candidates; targeted/full suites and successive checkpoints overlap. The mounted frontend checks used the separate reference backend and disposable PG. Reported B09 results cover partial E01–E03 reward/allowance/rollback/pool behavior, all-hidden reservation release with zero allowance/ranker calls, and corrected deadline/inbox recovery. Lost-response reads restored committed state without replay. Initial disk-space failures, ZAP pull timeout, harness syntax error and PG teardown timeout are retained with reruns. No physical-erasure, paid-boost, real-AI, continuous-worker or production HTTPS pass implied. O10/O12, paid settlement, vote toggles, verification-delivery and notification destinations remain owner decisions.

All release E and applicable MC actuals remain Pending. MC-14 will not be measured under the approved local setup (#43, December 9); HTTPS does not apply locally. Final report integration belongs to Amr. Najib's reported manual validation, implementation, analysis and review are separate from automated execution; see the updated AI record. No new test runs performed for this documentation update.
