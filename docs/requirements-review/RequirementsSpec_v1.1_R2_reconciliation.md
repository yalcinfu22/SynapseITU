# Requirements Specification v1.1 — reconciliation and review log

9 December 2026 · Najib / WBS-16.1 · proposed, not approved

## Decisions requiring explicit confirmation

| ID | Sources and conflict | Proposed handling / required owner action |
|---|---|---|
| D1 | Specification FR-06 revokes tokens at logout without a clear multi-session scope; Analysis FR-06 and UC-02 explicitly end all sessions. Design §4.1 records configurable scope. | Retain all-session logout from released Analysis FR-06/UC-02 in R2. Any proposed active-session-only behavior requires an explicit approved change. Password reset and deletion revoke all sessions. Do not infer approval from code. |
| D2 | Specification FR-09/UC-20 and FR-61/N-05 differ on confirmation order; Analysis UC-20 sends confirmation before erasure. #76 has outstanding credit, audit, owner retention, CV fencing and cleanup contracts. | Retain released Analysis pre-erasure confirmation pending approval; confirm its channel and post-commit receipt policy, retained records and free-text anonymization; do not retain deleted addresses just to send notices. Keep acceptance blocked where policy is unresolved. |
| D3 | Specification FR-19/NFR-06 names Anthropic, Voyage AI, Langfuse; Analysis FR-19 names every actual external recipient; ADR-0001/0002 and #43 change model/hosting context. | Obtain explicit consent before any CV upload or processing; verify actual recipients and approved text, including fallbacks and tracing. Do not drop privacy obligations or send real CV data while unresolved. |
| D4 | Specification FR-15 requires unavailable UI/no LLM call when off; Analysis FR-15 says no AI call. Knowledge search and discovery have feature-specific non-AI fallbacks or hiding behavior. | Confirm switch-by-feature matrix with AI owners, including whether embedding is prohibited and whether a non-AI fallback is allowed. R2 retains unavailable/no AI behavior and explicit FR-42.2 discovery hiding. Other exceptions require approval. |
| D5 | TA approval of local demo in #43 removes cloud staging/production; MC-03–06 use demo computer. Specification NFR-04, 15, 17, 21 and Plan still mention deployment/staging/production, fixed timeouts and monitoring. | Ahmed to update Plan/ADRs/Design; record environment, model, hardware and exact measurement window. Confirm HTTPS, monitoring/availability, SUS environment and timeout implications separately. Do not relax thresholds automatically. |
| D6 | Specification has detailed failure rules and older scenario numbering; Analysis shortened requirements and renumbered SC identifiers, omitted contingent UCs. TA #29 requests one behavior per ID, #30 consistent diagrams. | Team approve dotted clause IDs as independent IDs and alias mapping, review every clause and use-case association; retain all eight contingent requirements and existing story IDs. R2 includes individual actor edges and six functionality-specific Mermaid diagrams; verify rendered layout, exact actor associations and notation against course guide and released Analysis. |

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
