# WBS-16.4 evidence index — Najib Attar

Evidence IDs are used in the [contributor test report](NajibTestReport.md). The [portable evidence manifest](evidence/najib-manifest.json) records exact revision context, artifact fingerprints and aggregate test counts. It carries no workstation locations, raw test output or credentials. Use the evidence IDs and upstream links when sharing with teammates. Run counts are per run and overlap across scopes. “Controlled” includes test fixtures, fake dependencies, synthetic clocks, or browser component harnesses. Actual database and Mailpit runs are indexed separately.

## Document sources

| Source | Authoritative or review revision | Scope |
| --- | --- | --- |
| [Project Plan](https://github.com/yalcinfu22/SynapseITU/blob/ac34cae208e91d79f2f6eafd3b3dc20936ce8b35/docs/ProjectPlan.md) | Main `ac34cae208e91d79f2f6eafd3b3dc20936ce8b35` | WBS ownership, common DoD, measurements and dates |
| [Requirements Specification](https://github.com/yalcinfu22/SynapseITU/blob/ac34cae208e91d79f2f6eafd3b3dc20936ce8b35/docs/RequirementsSpec.md), [Appendix A](https://github.com/yalcinfu22/SynapseITU/blob/ac34cae208e91d79f2f6eafd3b3dc20936ce8b35/docs/RequirementsSpec_Appendix_A.md) | Same main revision | Functional/NFR IDs, scenarios and acceptance boundaries |
| [Requirements Analysis](https://github.com/yalcinfu22/SynapseITU/blob/687327987e157d83629ceee440498c4d557c49ea/docs/RequirementsAnalysis.md) | PR #66 `687327987e157d83629ceee440498c4d557c49ea` | Draft v1.0 supplements the specification, including FR-70–73 |
| [Design Specification](https://github.com/yalcinfu22/SynapseITU/blob/b56dca73b90ed5973cb2cd1effa0f947a6c871f3/docs/DesignSpec.md) | PR #53 `b56dca73b90ed5973cb2cd1effa0f947a6c871f3` | Reviewed design branch. #75 is merged there. O7's description predates the [authoritative payout decision](https://github.com/yalcinfu22/SynapseITU/pull/86#pullrequestreview-6241843173), which governs the later local bridge. |
| [Test Specification and Report](https://github.com/yalcinfu22/SynapseITU/blob/2cfeb238b14e75e6d2d6abb4203dcf4c7ae9b666/docs/testing/TestSpecification.md) | PR #99 `2cfeb238b14e75e6d2d6abb4203dcf4c7ae9b666` | Amr's E01–E10, target table, NFR-26 benchmark and run commands |
| [Test plan](https://github.com/yalcinfu22/SynapseITU/blob/2691fface8ec22503ca58ab01f42ac50b6873377/docs/test-plan.md) | PR #82 `2691fface8ec22503ca58ab01f42ac50b6873377` | Fixture organization, Gherkin and Chromium smoke |

## Evidence records

| ID | Tier and exact tested source | Record and outcome |
| --- | --- | --- |
| CT-A | Controlled password/registration at #77 `bd81c572a161cd10daa176dd46f82be786278606` and stacked #103 `3d5209bed094a1704f5cef41a215972e69ec4050` | [#77](https://github.com/yalcinfu22/SynapseITU/pull/77) password minimum, hash/verify and parameters. [#103](https://github.com/yalcinfu22/SynapseITU/pull/103) pending registration and verification-intent tests. |
| CT-T | Controlled tokens at #80 `ba5e7bef80bc38eb012156cb4421aa180134ae05` | [#80](https://github.com/yalcinfu22/SynapseITU/pull/80) strict JWT and opaque token tests. `test_access_token_round_trip` and `test_access_token_expiry_boundary` cover 15 minutes. |
| CT-D | Scoped admin policy at #84 `c1bad62fa17a695a29152b87cce8d33b5ad1fba2` | [#84](https://github.com/yalcinfu22/SynapseITU/pull/84) verifies validation, role gates, bounded settings and audit contract. Local persistence review commit `3d9d5805be099d651b8195891b445607a27ab0f4` is unpublished. |
| CT-S | Controlled security and worker run on `f47cefb3345d0358ff6f42d493743c385192ec0a` with correction, preserved as `2974eaa7c5907dbced87a66089574d3c547e788e`, tree `d757efbc506906e313419cf972c99317232451dc` | `security-backend.xml`: 446 passed, one importer skip. Includes auth/session, privacy-safe errors, composition, credential revocation and the forced connection failure reaching four total attempts. Red test `ai-switch-before.xml` records a missing switch reaching a composed service before the fix. |
| CT-B | Controlled changed-contract run on `2974eaa7c5907dbced87a66089574d3c547e788e` plus the verified delivery patch, preserved at `106dcdbfff10ce1932a0b925381d9aacc196b528`, tree `269411d9f4c2d994c3e1d7d3b5fef88377403c2d` | `changed-contracts.xml`: 100 passed, 32 PostgreSQL skips. `pinned-current-contracts.xml`: 42 overlapping passes. Current producer callbacks, locked requirements, interests conflict, boost validation/acknowledgement, moderation and suppression. |
| CT-O | Controlled ports with exact #63 `d7fa551e9cda3946bc2c592239ee626bde3a343e` and #88 `251dc6c010fb9bca0ed3d4409950b3b07b7848d0`, same local backend tree as CT-B | `actual-owner-contracts.xml`: three passes for actual importer-router stale authorization and paid/reward-only settlement sources. |
| CT-F | Controlled fixture-compatibility overlay of dev `f42ed99bf4402880b2360ee8526c78443b9a77a0`, #82 and #94 `746500ca235df6d0061fe508d5dcff53959710a8` with reviewed one-line conflict resolution | `pr82-pr94-fixtures.xml`: 54 focused backend passes. [Handoff to Furkan](https://github.com/yalcinfu22/SynapseITU/pull/94#issuecomment-7524732025). Local browser was unexecuted for this overlay. |
| FE-A | Controlled reviewed #105 at `9d2b6c3e4f83fd3ccd6e8d6f242077f327ddf92e` | `pr105-focused.xml`: 32 passes, including navigation, login/registration and localized feedback. |
| FE-D | Controlled reviewed #106 at earlier `21f184c1d850a5b7b7a66a45554086adb72dd51f` | `pr106-focused.xml`: 53 passes including shell language, authorization and pending-form feedback. |
| FE-N | Controlled combined frontend at earlier #107 `b866be02ac24abc537e006e467dd114eb6017e7e`, tree `47f12e6706442041717928c4def2fdb58db3e6af` | `pr107-regression.xml`: 157 passes. Earlier Turbopack, ESLint and TypeScript evidence applies to this tree. It includes badge and inbox contract tests. |
| FE-P | Audit regression red on #106 `21f184c1d850a5b7b7a66a45554086adb72dd51f`, corrected tree published as #106 `73ab3af1b3ecb1c99abd285105face024ba47b02` | `before.xml` confirms Next issued no request with invalid draft dates. `after.xml`: 32 component passes. ESLint and TypeScript passed. Correction inherited byte-identically by #107 `629b350dbeb1ce6476202021464dcb5f24a4bc9d`. |
| PG-A | Earlier actual PostgreSQL 16.15/pgvector 0.8.6 on `b20d7c6dfb865056339918137d275747618c714a` | `Preservation-and-auth-postgresql-review.md`: 16 passes, zero failures/skips for auth storage and lifecycle. |
| PG-D | Earlier actual PostgreSQL admin evidence recorded against the implementation preserved at `f5875ef73965c43d5555bed7c965da6a9c33cc1e` | Prior preservation record and contributor review report 10 PostgreSQL cases across administrative concurrency, constraints, audit and revocation. |
| PG-Q | Earlier combined real-database evidence reported at `e943d1b08cfba1177e054680a5f0a3cdf36e3424` | Contributor reports 648 backend passes, including 43 PostgreSQL cases at that revision. Keep this separate from the earlier 640-pass XML and the final 32 explicit PostgreSQL skips. |
| SMTP-A | Earlier real Mailpit on adapter PR #96 `2c395cc95284e4614eef09daad5e701c19ebaa41` | [Amr's independent review](https://github.com/yalcinfu22/SynapseITU/pull/96#pullrequestreview-6211624138) captured one message with expected recipient, subject and body. Reset/verification workers await end-to-end acceptance. |
| REV | Teammate-executed frontend verification and independent ChatGPT artifact verification | Yusuf reports passing standalone tests and failing shell integration checks on #105 `0f4dbac8fb13c4d0c0b7b350507dfa03f5eff311` and #106 `14b44fe208053fb04e19d1f7d8cab318734e9cbb`. [#105 review](https://github.com/yalcinfu22/SynapseITU/pull/105#pullrequestreview-6242531648), [#106 review](https://github.com/yalcinfu22/SynapseITU/pull/106#pullrequestreview-6242697148). Amr reported the separate [audit finding](https://github.com/yalcinfu22/SynapseITU/pull/106#issuecomment-7519372873). Independent ChatGPT verified the corrected blobs, replay and test records. |
| SEC | Earlier local source, dependency and pattern QA scoped to CT-S | `security-qa.md` records zero Python and frontend production advisories in that audit, plus inherited development tooling advisories in cross-spawn and minimatch. Bandit flags were triaged. AI retry/provider-consent and trace handling remain open. ZAP was unexecuted. |
| RECON | Offline Git and SQL only | Approved archive and 23 members verified. Fresh bundle/patch replay reconstructed backend tree `269411d9f4c2d994c3e1d7d3b5fef88377403c2d`. Verified final frontend ancestry and a frontend-only scope check that preserved backend and tests subtrees. The supported handoff uses separate checkouts. Offline SQL across 001–009 was generated in the earlier package. No migrations or services executed here. |

## Published PRs and CI

CI was checked against each published head on 8 December 2026. CI-82 includes the recorded [Chromium job](https://github.com/yalcinfu22/SynapseITU/actions/runs/47561495857). Release acceptance on the final backend/frontend pair remains pending.

| PR | Exact head | Observed state | CI |
| --- | --- | --- | --- |
| [#24](https://github.com/yalcinfu22/SynapseITU/pull/24) | `6895e09de549560013875450b789f70169e47d56` | Merged into `main` | Outside this CI query |
| [#53](https://github.com/yalcinfu22/SynapseITU/pull/53) | `b56dca73b90ed5973cb2cd1effa0f947a6c871f3` | Draft against `main` | Outside this CI query |
| [#66](https://github.com/yalcinfu22/SynapseITU/pull/66) | `687327987e157d83629ceee440498c4d557c49ea` | Open against `main` | Outside this CI query |
| [#75](https://github.com/yalcinfu22/SynapseITU/pull/75) | `07b0701e0a5a9209af78d9491956a148883a59e2` | Merged into `docs/design-spec` | Outside this CI query |
| [#77](https://github.com/yalcinfu22/SynapseITU/pull/77) | `bd81c572a161cd10daa176dd46f82be786278606` | Open against `dev` | [Workflow success](https://github.com/yalcinfu22/SynapseITU/actions/runs/47555323667) |
| [#79](https://github.com/yalcinfu22/SynapseITU/pull/79) | `713106bc0bcd590b911d960fc458d342706c1603` | Open against `dev` | [Workflow success](https://github.com/yalcinfu22/SynapseITU/actions/runs/47556575217) |
| [#80](https://github.com/yalcinfu22/SynapseITU/pull/80) | `ba5e7bef80bc38eb012156cb4421aa180134ae05` | Open against `dev` | [Workflow success](https://github.com/yalcinfu22/SynapseITU/actions/runs/47558358731) |
| [#82](https://github.com/yalcinfu22/SynapseITU/pull/82) | `2691fface8ec22503ca58ab01f42ac50b6873377` | Open against `dev` | [Workflow success](https://github.com/yalcinfu22/SynapseITU/actions/runs/47561495857) |
| [#84](https://github.com/yalcinfu22/SynapseITU/pull/84) | `c1bad62fa17a695a29152b87cce8d33b5ad1fba2` | Open against `dev` | [Workflow success](https://github.com/yalcinfu22/SynapseITU/actions/runs/47859811392) |
| [#86](https://github.com/yalcinfu22/SynapseITU/pull/86) | `f93af73c1b9e5f8e48253899150b85e4d178eaa5` | Open against `dev` | [Workflow success](https://github.com/yalcinfu22/SynapseITU/actions/runs/47859813050) |
| [#96](https://github.com/yalcinfu22/SynapseITU/pull/96) | `2c395cc95284e4614eef09daad5e701c19ebaa41` | Open against `dev` | [Workflow success](https://github.com/yalcinfu22/SynapseITU/actions/runs/47663417314) |
| [#99](https://github.com/yalcinfu22/SynapseITU/pull/99) | `2cfeb238b14e75e6d2d6abb4203dcf4c7ae9b666` | Open against `dev` | [Workflow success](https://github.com/yalcinfu22/SynapseITU/actions/runs/48073606188) |
| [#103](https://github.com/yalcinfu22/SynapseITU/pull/103) | `3d5209bed094a1704f5cef41a215972e69ec4050` | Draft against `najib/76-wbs-1.1-passwords` | No PR workflow recorded |
| [#104](https://github.com/yalcinfu22/SynapseITU/pull/104) | `174c407f5f9362675ef7b08b677946e84f50f36f` | Draft against `najib/76-wbs-1.1-shared-mailer` | No PR workflow recorded |
| [#105](https://github.com/yalcinfu22/SynapseITU/pull/105) | `9d2b6c3e4f83fd3ccd6e8d6f242077f327ddf92e` | Draft against `101-wbs-14.4-ui-shell` | No PR workflow recorded |
| [#106](https://github.com/yalcinfu22/SynapseITU/pull/106) | `73ab3af1b3ecb1c99abd285105face024ba47b02` | Draft against `najib/76-auth-frontend-review` | No PR workflow recorded |
| [#107](https://github.com/yalcinfu22/SynapseITU/pull/107) | `629b350dbeb1ce6476202021464dcb5f24a4bc9d` | Draft against `najib/83-admin-frontend-review` | No PR workflow recorded |

## Acceptance package

The verified archive is `synapseitu-isolated-acceptance.zip`, SHA-256 `6b678e995739184962fa77ca1ec38ba71d2dbc81f30b12ec08a5e709c2050472`. Use the final acceptance addendum for frontend #107 `629b350dbeb1ce6476202021464dcb5f24a4bc9d`, tree `c62e4cdf129c90adc4661590f57a52ade17501bd`. The archive reproduces preserved backend `106dcdbfff10ce1932a0b925381d9aacc196b528` from `2974eaa7c5907dbced87a66089574d3c547e788e` and the reconciliation patch. Do not check out the frontend branch over the backend candidate.

Current PostgreSQL, migration/restore, Mailpit, Chromium, staging and ZAP acceptance are unexecuted. Use authorized isolated services and attach candidate identities, commands, environment and raw result artifacts. Keep producer, verification, erasure and deployment gates in place.
