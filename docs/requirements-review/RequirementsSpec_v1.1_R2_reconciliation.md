# Requirements Specification v1.1 — reconciliation and review log

11 December 2026 · Najib / WBS-16.1 · R3 review candidate; proposed, not approved

## Decisions requiring explicit confirmation

| ID | Sources and conflict | Proposed handling / required owner action | Team response recorded (11 Dec 2026) |
|---|---|---|---|
| D1 | Specification FR-06 revokes tokens at logout without a clear multi-session scope; Analysis FR-06 and UC-02 explicitly end all sessions. Design §4.1 records configurable scope. | Retain all-session logout from released Analysis FR-06/UC-02 in R2. Any proposed active-session-only behavior requires an explicit approved change. Password reset and deletion revoke all sessions. Do not infer approval from code. | None recorded. |
| D2 | Specification FR-09/UC-20 and FR-61/N-05 differ on confirmation order; Analysis UC-20 sends confirmation before erasure. #76 has outstanding credit, audit, owner retention, CV fencing and cleanup contracts. | Retain released Analysis pre-erasure confirmation pending approval; confirm its channel and post-commit receipt policy, retained records and free-text anonymization; do not retain deleted addresses just to send notices. Keep acceptance blocked where policy is unresolved. | None recorded. |
| D3 | Specification FR-19/NFR-06 names Anthropic, Voyage AI, Langfuse; Analysis FR-19 names every actual external recipient; ADR-0001/0002 and #43 change model/hosting context. | Obtain explicit consent before any CV upload or processing; verify actual recipients and approved text, including fallbacks and tracing. Do not drop privacy obligations or send real CV data while unresolved. | None recorded. |
| D4 | Specification FR-15 requires unavailable UI/no LLM call when off; Analysis FR-15 says no AI call. Knowledge search and discovery have feature-specific non-AI fallbacks or hiding behavior. | Confirm switch-by-feature matrix with AI owners, including whether embedding is prohibited and whether a non-AI fallback is allowed. R2 retains unavailable/no AI behavior and explicit FR-42.2 discovery hiding. Other exceptions require approval. | None recorded. |
| D5 | TA approval of local demo in #43 removes cloud staging/production; MC-03–06 use demo computer. Specification NFR-04, 15, 17, 21 and Plan still mention deployment/staging/production, fixed timeouts and monitoring. | Ahmed to update Plan/ADRs/Design; record environment, model, hardware and exact measurement window. Confirm HTTPS, monitoring/availability, SUS environment and timeout implications separately. Do not relax thresholds automatically. | None recorded. |
| D6 | Specification has detailed failure rules and older scenario numbering; Analysis shortened requirements and renumbered SC identifiers, omitted contingent UCs. TA #29 requests one behavior per ID, #30 consistent diagrams. | Team approve dotted clause IDs as independent IDs and alias mapping, review every clause and use-case association; retain all eight contingent requirements and existing story IDs. R2 includes individual actor edges and six functionality-specific Mermaid diagrams; verify rendered layout, exact actor associations and notation against course guide and released Analysis. | None recorded. |
| O10 | Design §4.5 and §10.2: does a chatbot conversation use one AI run (up to 20 questions) or does each question use one? FR-59 counts AI runs; one run per question would end the monthly limit after 10 questions. | Proposed FR-59.3–FR-59.5 and AC-FR-59.3–59.5 encode the Design §4.5 proposal (one counted run per conversation, reservation released on a failed first answer, next question reserves again, no repeated charge) and are marked "[Proposed; O10 open]". The accounting policy is not approved and the 20-question limit is not asserted. Owners: Amr, Najib, Ahmed Said. | Amr (PR #122 comment, 10 Dec): asked for a chatbot-specific FR-59 case covering one charge per conversation, release on failure before the first successful answer and one charge after a later success. Najib (11 Dec): agreed to add it as a proposal and leave the policy open. No decision recorded. |

## Traceability safeguards

- Original Specification baseline: main `ac34cae208e91d79f2f6eafd3b3dc20936ce8b35`. Analysis: tag `requirements-analysis-v1.0`.
- Retain all 69 original FR families, plus four released Analysis additions. FR-70 inherits rejection rules from FR-01; FR-71 inherits storage/lifecycle from FR-19; FR-72 inherits unaccepted boost settlement from FR-57. FR-73 is reopening/archive immutability. Existing parent references are aliases to their new clauses, including relocated behaviors.
- No contingent requirement becomes a Must. Preserve older UC-26–28 as historical aliases, not delete their functionality. Internal data/discovery/credit services are not actors.
- Keep numeric defaults, initial credit amounts and admin configurability, verification/reset lifetimes, CV size, completion threshold, ranking limit, deadline window, import period and all MC targets unchanged.
- Implementation-specific details moved out of main requirements should remain in the Design/Test Specification or Plan. Examples requiring owner verification: parallel ranking calls, one eligible-pool interface, independent discovery service and its API, stable error status codes, structured schema details, specific test/CI tools and historical workflow notes. Existing technical contracts are not cancelled by the wording change.
- Additional verification retained: real institutional e-mail delivery, ten sample CV summaries, ten CV/opportunity adaptation pairs, every requirement type, source links, migration and recovery, feature switches, real mounted authorization. Test evidence remains pending.

## Review gates

| Issue | Candidate addresses | Still required |
|---|---|---|
| #29 | Clause IDs, rule/check pairing, strengthened assertions and explicit technical crosswalk | Owner-by-owner semantic diff; decide whether further clause splitting is needed; validate parameter variants and legacy references. |
| #30 | Individual external actor/use-case edges and six specific diagrams; all eight contingent capabilities treated consistently | Check rendered diagrams and course UML notation; reconcile released Analysis images. |
| #31 | Concise structure, admin coverage corrected, duplication reduced | Whole-team read-through; resolve D1–D6; update cover and release only after approval. |

R2 incorporates the independent review findings and preserves original source references. It is not a formal source-equivalence proof or released appendix. Check each owner’s original scenarios and destination technical contracts before replacement. No code changes, tests, branch publication or issue closure are authorized by these files. AI-assisted drafting using ChatGPT GPT-6.2; exact human review duration and token counts not recorded.


## R2 technical-obligation crosswalk

The following source obligations remain in force; the proposed destination is not a claim that its current text already contains every detail. Owners must verify or add the corresponding Design/Test/Plan reference before v1.1 release. This crosswalk deliberately separates the original technical mechanisms from user-facing behavior; no technical commitment is revoked by omission from the normative table.

| Original reference | Retained obligation | Destination / verification |
|---|---|---|
| FR-05/06, NFR-01, MC-01 | JWT access token <=15 min, rotating refresh, old pair revoked per session rules | Design §4.1; auth/security tests |
| FR-08/16, US-11 | Forbidden protected requests return 403, no unauthorized changes or disclosure | Design API/error contract; E09 |
| FR-19, NFR-06, US-13 | Original named consent recipients Anthropic, Voyage AI, Langfuse; reconcile actual recipients, never silently waive consent | D3; ADR-0001/0002, privacy/security guideline, E01 |
| FR-21/22/38/43/66, NFR-22/23 | JSON-schema validation; one immediate summary schema retry; no fabricated skills, interests or experience; grounded ranking; public-page AI extraction | Design AI contracts; 10 sample CVs and 10 CV/opportunity pairs; E04/E05/E07/E09 |
| FR-25, US-19 | Structured opportunity requirement schema including type, threshold, must-have/plus flag, weight | Design/WBS-14.7; tests for every type |
| FR-37, US-32, SC-FR-37 | One interface supplies eligible pool to AI search | Design eligibility contract; E04/E05 |
| FR-38, UC-07 | Embedding shortlist of <=20 eligible opportunities; LLM ranking in parallel calls with validated output | Design WBS-8.2; ranking/fallback tests, MC-04 |
| FR-41/42, US-36, SC-FR-42 | Independent discovery service with its own API; separate UI section, independent failure/off behavior | Design WBS-8.3; contract and UI tests |
| FR-52 | Both embedding and full-text indexes; linked thread/post snippets | Design knowledge search; E05 and fallback tests |
| FR-53/54 | Defined platform-only tools; keep conversation; same-language responses and no unsupported facts | Design chatbot; E05 |
| FR-56–60, N-09 | Ledger balances, reservations, admin-configurable credit values and calendar-month allowance | Design credits; #88/#115 transaction and reservation contract, E02/E04 |
| FR-65/66/68 | Standalone Dummy University REST API, seeded data, LLM extraction and schema validation; daily source synchronization and three retries | Design importer, E07; #63 review |
| FR-09/N-05/NFR-06/07 | Erase personal data, no retained personal data for deletion notification; resolve #76 retention and fencing | D2; E01/E09 |
| FR-02 verification condition | Real institutional e-mail reaches an @itu.edu.tr mailbox; do not substitute local capture as final evidence without TA-approved change | Test Specification E01; D5 environment |
| FR-11/43/65 verification conditions | Real report-to-resolution and ranking workflows; dummy API contract on integrated release environment | Test Specification E02/E05/E07, D5 |
| NFR-04/05/08–18/21/26/27/28, MC-01–15 | Existing numerical targets, tools/measurement methods, daily backups, automated tests, lint/format, branch process remain; MC-14 original Dec 14–20 window and demo continuation | Project Plan, Security guideline, Test Specification; D5 changes only by agreement |
| N-04/N-08/N-10 | Application transition rules, manual verification request following documented delivery failure with admin decision/audit, contingent follower feed/preferences | Normative clauses; Design and Test integration |
| #51 / #88 / #115 | Existing integration contracts (authorized user-scoped cache, no replay of quota-bearing mutation, caller-owned credit transaction) remain engineering obligations, not new approved feature IDs | Design/Test integration, mounted acceptance |

## R2 review record

Restored requirement type/threshold, explicit notification event taxonomy and unread count, verified interest-request parties, public board/search access, persisted audited settings, actual optional e-mail delivery, deterministic zero-vote settlement, source-specific import checks, logout scope, and the original measurement window. Strengthened the related acceptance assertions. Added a source-specific legacy scenario crosswalk and individual actor edges. New clauses have appended suffixes, with all previous draft IDs retained. The revised draft and appendix still require module-owner review, rendering/notation review, full Gherkin variant review, decision approval and a whole-team read-through. Cover names follow the original Specification; student identifiers are omitted from this review copy and must be restored for final release. The course guide was not available for independent notation/format verification. No tests executed, no issues closed, no GitHub write.


## R3 changes (11 December 2026)

Team responses were read from PR #122 and issues #29–#31 on 11 December 2026: the issues have no comments, and the PR has the two comments above. No team member has confirmed or changed D1–D6.

**Split and clarified clauses (existing IDs kept; each new ID is appended to its parent and traced).** FR-01.5 (new accounts start unverified and read-only), FR-09.10 (erased credentials cannot log in), FR-23.3 (stored original CV never modified), FR-30.5 (Owner notification), FR-31.4 (terminal states), FR-33.5 (receiver notification), FR-57.4 (a successful boost reserves and displays its amount), FR-60.6 (failure or disablement releases the reservation) and FR-72.3 (refund the asker when no eligible answer exists). The parent clauses and acceptance cases now carry one behavior each. FR-38.3 was reworded without changing its meaning. Acceptance cases were rewritten to match, so no assertion was lost.

**Chatbot allowance (FR-59.3–59.5, proposed).** See O10. These are the only clauses marked "[Proposed; O10 open]". Release options: approve and remove the marker, or delete the three clauses and cases.

**Review annotations moved out of the normative text.** Decision codes and "released Analysis / pending" wording were removed from the clause, use-case, NFR and acceptance text. The retained behavior is the released Analysis behavior in every case. The clause-to-decision map below keeps the link to each open decision.

**Cover.** Group members with student identifiers, submission date and the document-version field follow the original cover. The version reads "1.1 review candidate R3" and must be changed at release.

**Counts.** 217 clauses and 217 acceptance cases (205 in R2, plus nine splits and three proposals), 73 families, 28 NFRs, 25 use cases and 7 diagrams. FR-69 also lists deliverable D-01, as in R2 (admin coverage requested in #31); all original task and deliverable references are retained. Numerical targets were compared with the original specification and none was altered (FR-01 and FR-19 limits now sit in FR-70.2 and FR-71.2).

## Clause-to-decision map

| Decision | Affected clauses and text | Behavior retained in R3 |
|---|---|---|
| D1 | FR-06.3, AC-FR-06.3, UC-02, NFR-01 | Logout revokes all sessions (released Analysis FR-06). |
| D2 | FR-09.7, FR-61.4, FR-61.1, UC-20, AC-FR-09.7, AC-FR-61.4, NFR-06 | Confirmation before erasure; no deleted data kept to deliver a notice. Channel, receipt, retained records and cleanup are open (#76). |
| D3 | FR-19.1, AC-FR-19.1, NFR-06, NFR-07, UC-03, UC-04, UC-07, UC-08, UC-11, UC-14, UC-15, UC-18, UC-24 and provider actors | Consent names every external recipient; the original Anthropic, Voyage AI and Langfuse names are not restated. The original specification had a tracing actor (UT-09, Langfuse); R3 has none, pending D3. |
| D4 | FR-15, AC-FR-15, FR-42.2, NFR-25 | Off means unavailable and no AI call; discovery hiding follows FR-42.2. |
| D5 | NFR-04, NFR-15, NFR-17, NFR-21, MC-03–MC-06, MC-10, MC-14 | Original targets and measurement window unchanged. |
| D6 | All dotted IDs, §4.2, §4.3–4.4, §5, FR-70–73 | Dotted IDs are independently testable clauses. |
| O10 | FR-59.3–FR-59.5, AC-FR-59.3–59.5, UC-15 | Proposed only. |

## Validation (11 December 2026, R3 files)

`RequirementsSpec_v1.1_R2_validation.json` records the manifest. Checks run by script: unique clause and acceptance IDs; exact clause-to-acceptance join with each row naming its own ID; every acceptance case has Given/when/then; families FR-01–FR-73 with one priority each and contingent priorities unchanged; priorities, tasks and deliverables of the original specification retained; traceability table equal to the actual clauses per parent; NFR-01–28; UC-01–25 with known families; seven Mermaid blocks with actor edges equal to the use-case table, every functional diagram consistent with the overview, and all 25 use cases covered; relative links; table arity. **Mermaid rendering:** all seven blocks rendered with Mermaid CLI and headless Chromium (exit 0, no parse error). The overview shows all edges but is dense; it is grouped in the six functional areas, and D-01–D-06 are the readable views. UC-13, UC-24 and UC-25 appear in two functional diagrams on purpose. **Not verified:** the course UML guide was not available, so notation (Mermaid draws actors as boxes, not stick figures) is unchecked; no acceptance case was executed; no team semantic sign-off.

## Cross-document discrepancy matrix (Requirements Analysis v1.0, Design Specification v1.0 at `58e8c0d`, Test Specification at `3ee51fa`)

| # | Discrepancy | Sections | Proposed correction | Owner |
|---|---|---|---|---|
| 1 | Design traces FR-59 and FR-60 only to UC-16 and UC-24; the specification also uses FR-59 in UC-07, UC-15 and UC-19. | Design §9.1 (credits row) | Add UC-07, UC-15 and UC-19 for FR-59. | Amr, Ahmed Said |
| 2 | Correction of an earlier R3 entry that wrongly said E05 had no allowance-counting step. Test Specification E05 (at #99 head `3ee51fa`) already requires that one conversation uses one run, a failed answer releases its reservation, and the next successful answer charges the conversation once. It does not yet cover boundaries: later questions in a counted conversation, an exhausted allowance at conversation start, and the 20-question limit. | Test Specification E05; Design §4.5, §10.2 (O10) | After O10 is agreed, add only the boundary steps for AC-FR-59.3–59.5 to E05; the existing coverage needs no change. | Amr, Ahmed Said, Najib |
| 3 | E02 (moderation) resolves a reported post as Admin but lists FR-10, FR-13 and FR-16 and not FR-11 or FR-12. E03 lists FR-11–13 under manual verification. | Test Specification E02, E03 | Add FR-11 and FR-12 to E02, or add a moderation step to E03, so FR-11.1–11.5 each have a step. | Najib |
| 4 | FR-61 differs between documents: Analysis lists events without announcements; the specification includes announcements when scheduled. | Analysis FR-61; R3 FR-61.1 | Keep the contingent announcement event, and state it in Analysis at the next release. | Najib |
| 5 | Deletion: Analysis FR-61 and UC-20 confirm before erasure; Design §4.6 allows confirmation before erasure or through the confirmed e-mail channel. | Analysis FR-61, UC-20; Design §4.6 deletion row | Settle D2, then align the three documents and the Test Specification supplement ("retention decisions remain open"). | Najib, Ahmet Yusuf |
| 6 | Logout scope: Analysis FR-06 ends all sessions; Design §4.1 says the local implementation defaults to all sessions and is configurable. | Analysis FR-06; Design §4.1 | Settle D1. Do not ship a configurable scope without an approved requirement. | Najib |
| 7 | FR-11 describes reports on posts and users, FR-51 allows reporting posts only; no clause creates a user report. UC-13 says "reported user". | R3 FR-11.1, FR-51.1, UC-13; original FR-11, FR-51 | Product decision: add a user-report clause, or limit FR-11.1 and UC-13 to posts. Not decided here. | Yavuz, Najib |
| 8 | Test Specification and Design cite requirement IDs of the released specification (families only, FR-70–73); v1.1 adds clause IDs. | Test Specification header and cases; Design §9.1 | Keep family references until release; then map E01–E10 steps to clause IDs. | Amr, all module owners |
| 9 | MC-14 and E08 say "production" checks and "demo HTTPS"; the approved decision (#43) is a local demo. | Test Specification MC-14, E08; R3 NFR-21 | Settle D5; record the real environment and window; do not change the target. | Ahmed Said |
| 10 | Design §10.2 keeps O10–O13 open; the specification mentions O10 only through FR-59. | Design §10.2 | Resolve O10 in both documents together. | Amr, Najib, Ahmed Said |

## Release structure (not executed)

Before publishing `requirements-spec-v1.1`, and only after D1–D6 and O10 are decided: remove the "Status" paragraph, the "[Proposed; O10 open]" markers (or the clauses), the "review candidate" wording and the R2 file-name prefix; set the cover version to the release; delete this log and the validation manifest from the release (keep them in the repository history); keep the acceptance appendix as the companion; replace the baseline links with the released specification. TA criteria from #31 to confirm: whole-team read-through, one place per fact, no copied content, no working notes, cover matches release.
