# Software Engineering — Design Specification

## Cover Page

| Field | Details |
|---|---|
| **Course** | BLG411E Software Engineering (2026–2027 Fall) |
| **Report name** | Design Specification |
| **Project title** | SynapseITU |
| **Group name / number** | The Goats |
| **Group members** | Yavuz Selim Yağlıca — 150220103, Furkan Yalçın — 150220116, Ahmed Said Gülşen — 150220044, Ahmet Yusuf Kurukız — 150240716, Najib Attar — 150220905, Amr Naweel Zuhdi Taweel — 150220937 |
| **Instructor** | Assoc. Prof. Dr. Ayşe Tosun |
| **Submission date** | 2026-12-20 |
| **Document version** | 1.1 |
| **Repository** | https://github.com/yalcinfu22/SynapseITU |

## Change Log

| Version | Date | Author(s) | Section(s) affected | Change type | Description of change |
|---|---|---|---|---|---|
| 1.0 | 2026-12-09 | The Goats | All | Added | First release (`design-spec-v1.0`). |
| 1.1 | 2026-12-20 | Furkan Yalçın | 4.4 Eligibility, AI search and chatbot tools; 6.2 Endpoints | Updated | The two sections now agree with the code in `dev`: hide and show of an opportunity, the language of an AI search run, the answer 409 for a request key that is in use, the ranking steps and the stored result of the page. |
| 1.1 | 2026-12-20 | Furkan Yalçın | Cover Page; Change Log; 1.5 How to read this document; 2.3 Sub-systems | Added, updated | Changes for the course template of 19 December: this change log, the map from the template to our sections, and one component ID (CMP-##) for each sub-system. |
| 1.1 | 2026-12-20 | Furkan Yalçın | 4.4.3 Detailed design; 4.7 Use case design coverage | Added | The sequence diagram of UC-06 (search), and the matrix that gives the diagram of each use case, UC-01 to UC-25. |
| 1.1 | 2026-12-20 | Furkan Yalçın | 4.8 Data flow diagrams | Added | The DFDs of Requirements Analysis v1.1 (Level 0, Level 1, Level 2 for P4 Search and match), changed where the detailed design is different, with the list of the changes. |
| 1.1 | 2026-12-20 | Yavuz Selim Yağlıca | 2.3, 3.2, 4.3, 4.3.4, 5.5, 6.2, 7.2, 9.1 (Opportunities, Applications, Boards, Knowledge search) | Updated, added | The status of the four parts is the state of `dev` on 2026-12-20: backend, PostgreSQL migrations `002`–`006` and pages built and merged. 4.3.4 names the event ports that replace the outbox events of v1.0 (credits through `BoardCreditEvents`, #201). 6.2 adds the endpoint tables of applications and interest requests, boards and the knowledge search. |
| 1.1 | 2026-12-20 | Amr Naweel Zuhdi Taweel (AI-assisted) | 2.3, 3, 4.6, 4.7, 6.2, 8, 9, 10 | Updated, added | Reconciled database migrations, scheduled university import, mounted admin reports, credit and allowance integration; added UC-24 sequence and updated shared dependencies against dev `4b3486e`. Pending integrations remain identified. |

## How we write this document

Each section has an owner (Project Plan, Section 4.2, WBS-16.3). Owners add their sections to this PR by **3 December**. Then we have 4 days to review before the release `design-spec-v1.0` (week of 7 December).

| Section | Owner |
|---|---|
| 1, 2, 9, 10 | Furkan (lead) |
| 3 Data design | Amr |
| 4 Behavioral design | Each module owner writes the section of the module |
| 5 AI pipeline design | Ahmed Said |
| 6 API specification | Each module owner adds their endpoints. Yavuz owns the conventions. |
| 7 User interface design | Ahmet Yusuf |
| 8 Deployment design | Ahmed Said |

Rules:

- Write what the system is and how it is built. Do not repeat the Requirements Specification; refer to its IDs (FR-##, NFR-##, UC-##).
- Use short sentences and small tables. Explain each term when it first appears.
- Diagrams are Mermaid, so GitHub draws them.
- The API tables must match the OpenAPI document that the backend generates (`/openapi.json`). Describe code that is in `dev` or in an open PR, and give the PR number until it merges.

## 1. Introduction

### 1.1 Purpose

This document tells how SynapseITU is built: the parts of the system, what each part does, and the rules between the parts. It is for the team and the TA. It is the design output of WBS-16.3 and an input of the Test Specification (WBS-16.4).

### 1.2 Scope

The document covers the design of v1.0 (code freeze: 25 December 2026). The requirements are in the Requirements Specification. This document refers to their IDs and does not repeat them.

One rule applies to the whole document: a part is **built** only when its code is in `dev`. A part in an open PR is **in review**, with the PR number. All other parts are **planned**. Each status table shows its date.

### 1.3 References

| Document | Version | Where |
|---|---|---|
| Project Plan | v1.1 with the Issue 3 amendment | `docs/ProjectPlan.md` on `docs/project-plan` |
| Requirements Specification | v1.0 | release `requirements-spec-v1.0` |
| Requirements Analysis | v1.0 | release `requirements-analysis-v1.0` |
| Database design (WBS-14.7) | in `dev` | `docs/database-design/` |
| Decision records | see 2.7 | `docs/adr/` |
| BLG411E Project Submission and Tracking Guide | course document | — |

The IDs (FR, NFR, UC, UT) are the IDs of Requirements Specification v1.0 and Requirements Analysis v1.0. Where the IDs differ (UT), this document uses the IDs of the Requirements Analysis.

### 1.4 Terms

These are the terms that this document uses and the Requirements Specification does not define.

| Term | Meaning |
|---|---|
| Module | One feature package of the backend, for example `app/eligibility`. Each module has one owner. |
| Port | An interface that a module defines for data or a service that it needs from another module. |
| Adapter | The code that implements a port. The owner of the data writes it. |
| Fallback | The simpler result that a feature gives when an AI call fails or times out (NFR-17). |
| AI run | One use of an AI feature that counts against the monthly limit of a student (FR-59). |
| Eligible pool | The open opportunities that a student is eligible for (FR-37). |
| ADR | Architecture decision record: one decision with its options and reasons, in `docs/adr/`. |

### 1.5 How to read this document

Section 2 shows the whole system. Sections 3 to 8 show the parts; the table at the start of this document gives their owners. Section 9 links each requirement to its component and its tests. Section 10 lists the decisions and the open points.

**Map from the course template (19 December) to this document.** The document keeps its section numbers from v1.0, so that the references of the Test Specification stay valid.

| Section of the course template | Section of this document |
|---|---|
| Cover Page; Change Log | Cover Page; Change Log |
| 1 Introduction | 1 |
| 2.1 System Architecture Diagram: internal and external components, notes, decisions and constraints | 2.1 Context (external components); 2.2 Parts of the system (internal components); 2.4 Architecture rules; 2.6 Deployment; 2.7 Decision records; 2.8 How the main NFRs are met |
| 2.2 Component (Package) Diagram; component and service responsibilities | 2.5 Module dependencies (diagram); 2.3 Sub-systems (responsibilities and component IDs) |
| 3.1 Class Diagrams | The part "Class diagram" of each module: 4.1.2, 4.2.2, 4.3.2, 4.4.2, 4.5.2, and 4.6 |
| 3.2 Sequence or Collaboration Diagrams; 3.2.1 Use Case Design Coverage Matrix | The part "Detailed design" of each module: 4.1.3, 4.2.3, 4.3.3, 4.4.3, 4.5.3, and 4.6; the matrix is 4.7 |
| 3.3 Data Flow Diagram | 4.8 |
| Not in the template | 3 Data design; 5 AI pipeline design; 6 API specification; 7 User interface design; 8 Deployment design; 9 Traceability; 10 Decisions and open points |

## 2. Architectural design

Status on 2026-12-09.

### 2.1 Context

```mermaid
flowchart LR
    V(["Visitor (UT-01)"]) --> S
    ST(["Student (UT-02)"]) --> S
    O(["Opportunity Owner (UT-03)"]) --> S
    A(["Admin (UT-04)"]) --> S
    S["SynapseITU"]
    S --> LLM["LLM provider (UT-05)<br/>ADR-0001"]
    S --> EMB["Embedding provider (UT-06)<br/>ADR-0002"]
    S -.-> TR["Tracing service (UT-07)<br/>planned"]
    S --> MAIL["E-mail service (UT-08)"]
    S --> UNI["University sources (UT-09)<br/>dummy university API, public pages"]
```

- Students and Opportunity Owners are read-only until their institutional e-mail is verified.
- ADR-0001 and ADR-0002 replace the Claude API and Voyage row of Plan Section 4.4 (approved decision change).
- A dashed line is a planned part. The tracing service is planned; today `app/ai` keeps one usage record for each AI call.

### 2.2 Parts of the system

SynapseITU has one FastAPI backend with one package for each module, one Next.js frontend, and one PostgreSQL database with pgvector and full-text search. Two parts run apart from the backend, as the Plan says: the discovery service (WBS-8.3), with its own API, and the dummy university service (WBS-13.1, one of the university sources, UT-09). The data agent (WBS-13.2) is a scheduled background job.

```mermaid
flowchart LR
    subgraph SYS["SynapseITU"]
        FE["Frontend<br/>Next.js"] --> API["Backend<br/>FastAPI, one package for each module"]
        API --> AI["app/ai<br/>LLM gateway and embedding client"]
        API --> DB[("PostgreSQL<br/>pgvector, full-text search")]
        API -.->|"optional"| DS["Discovery service<br/>WBS-8.3, own API"]
        JOB["Data agent<br/>WBS-13.2, scheduled job"] --> DB
    end
    U(["Browser"]) --> FE
    AI --> P["LLM and embedding providers"]
    JOB --> DU["Dummy university service<br/>WBS-13.1"]
    JOB --> PUB["Public university pages"]
```

The AI search keeps working when the discovery service is off (FR-42). Where the background jobs run is an open point (Section 10).

### 2.3 Sub-systems

| Sub-system | What it does | Owner | Code | Status on 2026-12-09 |
|---|---|---|---|---|
| Access and verification | Accounts, log-in, roles, institutional e-mail (WBS-1.1, 1.2) | Najib; Ahmed Said (1.2) | `app/auth`, `app/mailer.py` | current-user dependency built (#54); password hashing and the shared mailer built (#77, #96); tokens in review (#80); rest planned |
| Administration | Users, reports, AI switches and limits, audit log (WBS-2.2) | Najib | `app/admin` | settings and AI switch services built (#84); rest planned |
| Profiles and CV | Profile, CV summary, CV Adaptor (WBS-3.1, 4.2, 4.1) | Ahmet Yusuf | `app/cv_summary` | CV summary in review (#65); rest planned |
| Opportunities | Opportunities and their requirements (WBS-5.1) | Yavuz | `app/opportunities` | 2026-12-20: built (#54) with the PostgreSQL store (#68); pages built (#166) |
| Applications | Applications and interest requests (WBS-6.1) | Yavuz | `app/applications` | 2026-12-20: built (#73, #74) with the recipient checks of interest requests (#177); pages built (#167) |
| Eligibility search | Rules, verdicts, filtered search, eligible pool (WBS-7.1) | Furkan | `app/eligibility` | built (#47, #55) |
| AI search | "Most fitting for me" (WBS-8.2) | Furkan | `app/ai_search` | built (#52, #56) |
| Discovery service | CV-summary search and interest-based discovery (WBS-8.3) | Ahmet Yusuf | separate service | planned |
| Candidate ranking | Ranking of applicants for owners (WBS-8.4) | Ahmed Said | `app/candidate_ranking` | service and API in review (#117); page planned |
| Boards and knowledge search | Questions & Discussions, AI search over answers (WBS-9.1, 10.1) | Yavuz | `app/boards`, `app/knowledge_search` | 2026-12-20: boards built (#70, #71), knowledge search built (#111); pages built (#169, #170) |
| Chatbot | Conversation flow, chat API and page; tools over platform data (WBS-10.3) | Ahmed Said; Furkan (tools) | `app/chatbot_tools`, `app/chatbot` | tools built (#59); flow, API and page in review (#92, #93, #95) |
| Credits | Credit ledger and monthly AI limit (WBS-11.1) | Amr | `app/credits` | 2026-12-20: ledger, allowance, rewards, boosts and paid CV runs built (#88, #172, #201, #202, #189); chatbot integration #217 and notification handoff #180 in review |
| Notifications | In-app notifications (WBS-12.1) | Najib | `app/notifications` | delivery and inbox services built (#86); rest planned |
| University data | Dummy university service and data agent (WBS-13.1, 13.2) | Amr | `app/dummy_university`, `app/university_import` | 2026-12-20: source service, importer, scheduled demo and admin status built (#40, #63, #215, #213); failure notification draft #224 |
| AI foundation | LLM gateway, embedding client, usage records (WBS-14.5) | Ahmed Said | `app/ai` | built (#39); tool calls in review (#92); tracing planned |
| Database | Schema design and migrations (WBS-14.7, 14.3) | Amr | `docs/database-design/`, `backend/migrations/` | 2026-12-20: one migration chain through `cv_adaptations`; see Section 3 |
| UI shell | Layout, design system, TR and EN texts (WBS-14.4) | Ahmet Yusuf | `frontend/` | in review (#102) |
| CI/CD | Lint and tests in CI, branch protection, deployment workflow (WBS-14.2) | Furkan | `.github/workflows/` | built |
| Deployment | Staging, production, backups (WBS-14.6) | Ahmed Said, Amr | Docker, Compose | Compose built (#45); restore drill built (#98); staging and production planned |
| Evaluation harness | Matching baselines and metrics (WBS-15.4) | Furkan, Amr | `backend/evaluation/` | built (#28, #60, #52, #87, #97) |

**Component IDs.** Each sub-system of the table above is one component of this document. The IDs follow the order of the table. Sections 4.7 and 4.8 use them.

| Component ID | Sub-system | Class diagram | Behaviour diagrams |
|---|---|---|---|
| CMP-01 | Access and verification | 4.1.2 | 4.1.3 |
| CMP-02 | Administration | 4.1.2 | 4.1.3 (text and tables) |
| CMP-03 | Profiles and CV | 4.2.2 | 4.2.3 |
| CMP-04 | Opportunities | 4.3.2 | 4.3.3 |
| CMP-05 | Applications | 4.3.2 | 4.3.3 |
| CMP-06 | Eligibility search | 4.4.2 | 4.4.3 |
| CMP-07 | AI search | 4.4.2 | 4.4.3 |
| CMP-08 | Discovery service | 4.2.2 | 4.2.3 |
| CMP-09 | Candidate ranking | 4.5.2 | 4.5.3 |
| CMP-10 | Boards and knowledge search | 4.3.2 | 4.3.3 |
| CMP-11 | Chatbot | 4.5.2 (conversation flow); 4.4.2 (tools) | 4.5.3; 4.4.3 |
| CMP-12 | Credits | 4.6 (allowance, rewards and paid runs) | 4.6 (reservation states and UC-24); 4.7.1 (UC-16) |
| CMP-13 | Notifications | None yet | 4.6 (flowchart of the delivery) |
| CMP-14 | University data | 4.6 | 4.6 |
| CMP-15 | AI foundation | None yet; Sections 5.2 and 5.3 give the classes in text | 5.1 (flowchart) |
| CMP-16 | Database | Not a component of classes: Section 3 | — |
| CMP-17 | UI shell | Not a component of classes: Section 7 (7.2 page map) | — |
| CMP-18 | CI/CD | Not a component of classes: Section 8.5 | — |
| CMP-19 | Deployment | Not a component of classes: Section 8 (8.3 diagram) | — |
| CMP-20 | Evaluation harness | None yet; Section 5.8 | — |

### 2.4 Architecture rules

| Rule | Text | Source |
|---|---|---|
| R1 | Each module is one backend package with its own router, schemas, service and tests. | NFR-27; ADR-0004 |
| R2 | A module owns its tables. Other modules read that data only through the interface of the owner, never from the tables. | NFR-27; ADR-0003 |
| R3 | A module gets data of another module through a port that it defines, and the owner of the data writes the adapter. The app never wires stand-in data: until the adapter exists, the endpoint answers "not configured". In-memory fakes are for tests only. | NFR-27; ADR-0003 |
| R4 | Every LLM and embedding call goes through `app/ai` (WBS-14.5). No feature calls a provider directly, and there is no shared search service. | Plan Section 2, key dependencies |
| R5 | A failure never looks like an empty result. Each AI feature has its fallback, and "no data" and "error" are different answers. Details in Section 5. | NFR-17, FR-39, FR-54 |
| R6 | A component that calls an AI provider gets only the allowed fields, never the user record. Details in Section 5. | NFR-07 |
| R7 | The LLM reads platform data only through fixed read-only tools, and every LLM output is checked against a schema. Details in Section 5. | FR-53, NFR-22 |
| R8 | All endpoints use one error format and one current-user dependency. | NFR-19; ADR-0004 |

### 2.5 Module dependencies

An arrow means "gives data or a service to". The CI/CD setup (14.2), the test setup (15.1), the schema design (14.7) and the database baseline (14.3) come before every module; the diagram does not show them.

```mermaid
flowchart LR
    CV["4.2 CV summary"] --> AIS["8.2 AI search"]
    CV --> DIS["8.3 Discovery"]
    CV --> RANK["8.4 Candidate ranking"]
    CV --> ADP["4.1 CV Adaptor"]
    ELIG["7.1 Eligibility"] -->|"eligible pool"| AIS
    DIS -.->|"results, optional"| AIS
    AGENT["13.2 Data agent"] -->|"university records"| CHAT["10.3 Chatbot"]
    ADMIN["2.2 Admin settings"] -->|"limits"| CRED["11.1 Credits"]
    ADMIN -->|"AI switches"| AIF["AI features"]
    FOUND["14.5 AI foundation"] --> AIF
    APP["6.1 Applications"] -->|"events"| NOTE["12.1 Notifications"]
    BOARD["9.1 Boards"] -->|"events"| NOTE
```

Sources: Plan Section 2 (key dependencies) and Requirements Specification v1.0, N-12.

### 2.6 Deployment

The system runs in local Docker Compose, on staging and on production, as the approved Plan says (WBS-14.6). #43 proposes to change this. Ahmed Said writes in #43 (2026-12-09) that the TA approved a local system without cloud servers; the Plan is not updated yet (O6). Section 8 gives the details.

### 2.7 Decision records

| ADR | Decision | Status on 2026-12-09 | Where | Replaces |
|---|---|---|---|---|
| 0001 | LLM: Qwen3.5 9B, fallback Gemma 4 12B, on DeepInfra | Accepted | `dev` | Plan 4.4: Claude API |
| 0002 | Embeddings: Qwen3-Embedding-0.6B (1024 dimensions), fallback bge-m3, on DeepInfra | Accepted | `dev` | Plan 4.4: Voyage embeddings |
| 0003 | Database access from the backend | Accepted (2026-12-05) | `dev` | — |
| 0004 | API conventions | Accepted (2026-12-05) | `dev` | — |

### 2.8 How the main NFRs are met

| Quality | NFR | Design means | Details | Status on 2026-12-09 |
|---|---|---|---|---|
| Security | 01–05 | One current-user dependency and a role check on each endpoint (R8); authorization tests for each endpoint | 4, 6 | current-user dependency and the role checks of 5.1, 7.1 and 8.2 built; password hashing built (#77); tokens in review (#80); scans planned |
| Privacy | 06, 07 | AI components get only the allowed fields (R6); account deletion follows the 14.7 data contract | 3, 5 | allowed fields and removal of contact data in 8.2 and in the chatbot tools built; CV summary in review (#65); rest planned |
| Performance | 08–12 | Parallel AI calls with timeouts, keyword fallbacks, light page bodies; measured in WBS-15.5 | 4, 5 | planned |
| Usability | 13–16 | One UI shell and design system; all texts in Turkish and English | 7 | Turkish and English texts of the two search pages built; UI shell and shared language resources in review (#102); rest planned |
| Reliability | 17–21 | Fallbacks (R5), one error format (R8), job retries, daily backups | 5, 8 | one error format built; gateway timeouts and 8.2 fallbacks built; restore drill built (#98); rest planned |
| AI quality and safety | 22–26 | Schema check of each LLM output and fixed tools (R7); admin switches; evaluation harness (WBS-15.4) | 5 | gateway, harness, the 8.2 schema check and the AI switch service built; the NFR-26 run done on a local Ollama server (#51), the final measurement is open (O6); trace checks planned |
| Maintainability | 27 | One package for each module (R1–R3); lint and tests in CI | 2.4 | built |

NFR-28 belongs to the contingent WBS-6.2 and is not in v1.0.

## 3. Data design

### 3.1 Executable foundation (WBS-14.3)

Status on 2026-12-20: merged schema in `dev` at `4b3486e` (head `cv_adaptations`).

PostgreSQL stores structured application data. Alembic tracks schema changes in one revision chain. Revision `001` enables pgvector and creates the baseline tables in `dev` ([#49](https://github.com/yalcinfu22/SynapseITU/pull/49), [#62](https://github.com/yalcinfu22/SynapseITU/pull/62)).

| Area | Tables and keys | Rules |
|---|---|---|
| Identity | `institutions.id`, `institution_domains.domain`, `users.id` | Institutional domains and unique user emails use normalized lowercase values. User roles are student, owner or admin. |
| Student profile | `student_profiles.user_id` is a primary key and a foreign key to `users.id` | At most one profile per user. Education, skills, projects and interests are JSON arrays. Preferences are a JSON object. |
| Opportunities | `opportunities.id`, institution FK, optional owner FK | Titles contain text. Deadlines are timezone-aware. Status is draft, open, closed or archived. |
| Opportunity retrieval | `opportunity_embeddings` keyed by opportunity and model | Each 1,024-dimensional vector belongs to a model and content hash. Keyword search uses a GIN index on the opportunity's generated search document. |

The executable chain follows the Alembic `down_revision` values, not the numerical order of filenames:

```text
001 -> 002 -> 003 -> 004 -> 005 -> 006 -> 007 -> 010
    -> auth_sessions -> verification_jobs -> 008 -> 009
    -> hidden_opportunities -> 011 -> 012 -> admin_settings
    -> cv_profiles -> cv_summary_jobs -> password_reset_jobs -> cv_adaptations
```

Revision `008` follows `verification_jobs`, not `007`. The catalogue remains revision `007` and the two credit revisions are `008` and `009`. The one-head regression in `tests/backend/unit/test_migration_chain.py` checks the chain. New revisions must be rebased onto the actual head before merge; branches #217, #224 and #179 must coordinate their schema changes. #218 reuses the existing verification schema.

### 3.2 Feature schemas (WBS-14.7)

Status on 2026-12-20, at `dev` commit `4b3486e`. Schema presence does not imply runtime activation or release acceptance.

| Area | Main data structures and constraints | Status |
|---|---|---|
| Opportunity requirements | Each typed requirement belongs to one opportunity. Its payload is validated according to its rule type. | 2026-12-20: revision `002` merged ([#68](https://github.com/yalcinfu22/SynapseITU/pull/68)). |
| Boards and posts | `group_boards` has one board per scope target. A reply in `posts` shares its parent's board and `author_role` preserves the role at posting time (FR-50). | 2026-12-20: `003` merged ([#70](https://github.com/yalcinfu22/SynapseITU/pull/70)). |
| Votes, answers, membership and reports | `post_votes` permits one vote per user and post. A composite FK in `accepted_answers` requires a reply to the same question. `memberships` records scoped membership. `reports` permits one open report per reporter and target. | 2026-12-20: `004` merged ([#71](https://github.com/yalcinfu22/SynapseITU/pull/71)). |
| Applications and history | `applications` permits one application per student and opportunity. `application_events.seq` orders changes. | 2026-12-20: `005` merged ([#73](https://github.com/yalcinfu22/SynapseITU/pull/73)). |
| Interest requests | `interest_requests` permits one pending request per opportunity, student and owner. | 2026-12-20: `006` merged ([#74](https://github.com/yalcinfu22/SynapseITU/pull/74)). |
| University catalogue | `import_sources`, `university_records`, `university_record_links`, `import_runs` and `import_source_runs` retain identity, typed links, provenance and outcomes. Archived records are excluded from active search. | `007` merged (#63); scheduled demo and report integration merged (#215, #213). |
| Credits and AI usage | `ai_monthly_usage`, `ai_allowance_reservations` use student/UTC month capacity and request claims. `credit_accounts`, `credit_transactions`, `credit_entries`, `credit_reward_events`, `credit_question_boosts`, `credit_cv_runs`, `credit_notification_outbox` support balanced, idempotent transfers, rewards and escrow. | `008`–`009` merged (#88, #172); live board and CV wiring (#201, #202, #189). |
| Notifications | `outbox_events`, `notification_preferences`, `notification_receipts`, `notifications` provide durable intents, preference checks and recipient/event deduplication. | `011` merged; inbox and preferences mounted (#199). Producer/worker integration #174, deadlines/boosts #180 and interest notices #226 remain separate candidates at the snapshot. |
| Search | Post full-text/vector search (`010`) and student-scoped `hidden_opportunities`. | Merged. |
| Authentication and verification | `auth_sessions`, `auth_tokens`, `verification_jobs`, `password_reset_jobs`; verification cutover `012` uses shared delivery schema. | Merged; manual verification #218 reuses existing schema. |
| Administration | `app_settings`, append-only `admin_audit_events`. | `admin_settings` merged. |
| Private CV lifecycle | `cv_documents`, `cv_summaries`, `cv_file_intents`, `cv_summary_dispatch_intents`; versioned consent, fenced summary work and private storage cleanup. | `cv_profiles`, `cv_summary_jobs` merged; #205, #225 integrate and correct runtime. |
| CV adaptation | `cv_adaptations`, `cv_suggestions`, `cv_adaptor_claims`; owner-scoped decisions, durable claim, recovery and credit settlement. | `cv_adaptations` merged (#189); activation opt-in. |
| Chat and account erasure | Persistent conversation/receipt schema and erasure integration remain proposed. | #217 and #179 are not merged; no new migration is claimed here. |

The [schema design and relationship diagrams](https://github.com/yalcinfu22/SynapseITU/blob/dev/docs/database-design/schema-design.md) give the remaining tables and links. The [data contract](https://github.com/yalcinfu22/SynapseITU/blob/dev/docs/database-design/data-contract.md) defines transaction boundaries, status history and per-domain deletion rules. The [migration plan](https://github.com/yalcinfu22/SynapseITU/blob/dev/docs/database-design/migration-plan.md) defines review and upgrade checks. Confirm each new revision against the current chain before merging it.

## 4. Behavioral design

One section for each module, with this template:

1. **Responsibility:** what the module does (one paragraph).
2. **Class diagram:** the main classes and their relations.
3. **Detailed design:** the main flows as sequence, state or activity diagrams.
4. **Interfaces:** what the module gives to other modules and what it uses from them.
5. **Errors:** what can fail and what the module does then.
6. **Coupling and cohesion:** a short note.

| Section | Module | Owner |
|---|---|---|
| 4.1 | Access, roles and administration | Najib |
| 4.2 | Profiles, CV summary, CV Adaptor and discovery | Ahmet Yusuf |
| 4.3 | Opportunities, applications, boards and knowledge search | Yavuz |
| 4.4 | Eligibility, AI search and chatbot tools | Furkan |
| 4.5 | Chatbot and candidate ranking | Ahmed Said |
| 4.6 | University data agent, credits and notifications | Amr, Najib |
| 4.7 | Use case design coverage (all modules) | Furkan |
| 4.8 | Data flow diagrams (all modules) | Furkan |

### 4.1 Access, roles and administration

#### 4.1.1 Responsibility

Najib owns authentication (WBS-1.1) and administration (WBS-2.2). Ahmed Said owns institutional verification (WBS-1.2). The actors are Visitor (UT-01), Student (UT-02), Owner (UT-03), Admin (UT-04) and e-mail service (UT-08), using the Requirements Analysis IDs.

Implementation status as of 2026-12-09.

| Part | Source | Status |
|---|---|---|
| Identity foundation | Revision `001`: `users`, `institution_domains`, `institutions` and `student_profiles` | Merged in `dev` |
| Current-user guards and unified errors | [#54](https://github.com/yalcinfu22/SynapseITU/pull/54) | Merged in `dev`. The shared `authenticate()` is still a placeholder. |
| Password policy and hashing | [#77](https://github.com/yalcinfu22/SynapseITU/pull/77) | Merged in `dev`: minimum length, Argon2id hashing and verification |
| Access JWTs and opaque credentials | [#80](https://github.com/yalcinfu22/SynapseITU/pull/80) | Open PR for token primitives and expiry policies |
| Shared async SMTP adapter | [#96](https://github.com/yalcinfu22/SynapseITU/pull/96) | Merged in `dev` after the approval of Amr. His live Mailpit test captured exactly one message with the expected recipient, subject and body. The adapter attempts delivery once. Workers own retries. [Review evidence](https://github.com/yalcinfu22/SynapseITU/pull/96#pullrequestreview-6211624138) |
| Registration, sessions, recovery and browser transport | Local auth integration at `b20d7c6` | Implemented locally for review, unpublished. Session resolution uses live database state. Prepared auth routes remain unmounted. Verification storage ports are local. |
| Settings, credit parameters and AI feature switches | [#84](https://github.com/yalcinfu22/SynapseITU/pull/84) | Merged in `dev`: Admin-only service operations, consumer reads and atomic audit contracts. Persistence, HTTP integration and end-to-end LLM call prevention remain pending. |
| User management and moderation | Local commits `0db754c` and `9f0d7e1` | Unpublished services for confirmed user changes, report resolution, audit and notification intent. Production adapters and UI remain pending. |
| Import-status router | Amr's [#63](https://github.com/yalcinfu22/SynapseITU/pull/63) | Open PR. Mounting in the shared app is pending. |
| Manual verification, deletion, audit viewer and AI usage viewer | WBS-1.2, WBS-2.2 and record owners | Planned. Confirm the shared delivery and migration contracts before exposure. |

ADR-0003 and ADR-0004 are Accepted in `dev` following #54. Sources for the built parts are [current-user guards](https://github.com/yalcinfu22/SynapseITU/blob/43153913d55fb66091a289525ad8657e6ef42711/backend/app/auth/current_user.py) and [baseline SQL](https://github.com/yalcinfu22/SynapseITU/blob/43153913d55fb66091a289525ad8657e6ef42711/backend/migrations/001_baseline.up.sql). Proposed storage follows the [schema design](https://github.com/yalcinfu22/SynapseITU/blob/43153913d55fb66091a289525ad8657e6ef42711/docs/database-design/schema-design.md) and [data contract](https://github.com/yalcinfu22/SynapseITU/blob/43153913d55fb66091a289525ad8657e6ef42711/docs/database-design/data-contract.md).

#### 4.1.2 Class diagram

`CurrentUser` is the existing frozen request principal. The service names describe design responsibilities. The durable session and credential adapter exists in the local integration. The team still needs to review migration placement. `AuthSession` and `AuthToken` follow the local authentication SQL draft at `b20d7c6`. Their tables await migration placement.

```mermaid
classDiagram
    class CurrentUser {
        UUID id
        Role role
        bool verified
        bool suspended
    }
    class User {
        UUID id
        string email
        string password_hash
        Role role
        datetime verified_at
        datetime suspended_at
    }
    class AuthSession {
        UUID id
        UUID user_id
        UUID access_jti
        datetime expires_at
        datetime revoked_at
    }
    class AuthToken {
        string digest
        UUID user_id
        string purpose
        datetime expires_at
        datetime consumed_at
        datetime revoked_at
        UUID refresh_family_id
    }
    class Report {
        <<proposed>>
        UUID id
        string reason
        string status
        datetime created_at
        datetime resolved_at
    }
    class AdminAuditEvent {
        <<proposed>>
        UUID id
        string action
        datetime occurred_at
    }
    class AppSetting {
        <<proposed>>
        string key
        json value
        datetime updated_at
    }
    class AuthService
    class AdminService
    class VerificationService
    User "1" --> "0..*" AuthSession : sessions
    User "1" --> "0..*" AuthToken : credentials
    AuthSession "0..1" --> "0..*" AuthToken : refresh family
    AuthService --> User
    AuthService --> CurrentUser : resolves
    AdminService --> User : authorized changes
    AdminService --> VerificationService : manual decision
    AdminService --> Report : reviews and resolves
    AdminService --> AdminAuditEvent : records completed actions
    AdminService --> AppSetting : validates and updates
```

`User` also has a name and an optional institution reference. Its verification and suspension timestamps are nullable. Role values remain `student`, `owner`, `admin`.

A refresh credential belongs to one session. The draft foreign key `auth_tokens(refresh_family_id, user_id)` references `auth_sessions(id, user_id)` and enforces the same user on both records. Verification and password-reset credentials have a null family ID. Session-wide revocation is stored in `auth_sessions.revoked_at`. The token row's `consumed_at` and `revoked_at` record individual credential state.

The proposed administration records map to `reports` (Report), `admin_audit_events` (AdminAuditEvent) and `app_settings` (AppSetting). Report resolution time is nullable. The logical schema also gives reports optional reporter, post and target-user references, with exactly one target for an open report. Audit events have an optional administrator reference, target type, opaque target reference and allow-listed details. Settings use `key` as the primary key and validate their JSON value by key. These tables remain proposed.

#### 4.1.3 Detailed design

| Flow | Design and implementation boundary | Trace |
|---|---|---|
| Register | Normalize the e-mail consistently with the unique lowercase database constraint. Validate name, a password of at least 10 characters and public Student/Owner role. Store an Argon2id hash and create a pending, unverified account and its verification-delivery intent in one transaction. The local registration flow issues no session. The read-only restriction still applies at login and requires verification-dependent checks in each module. Team-created Admin accounts use a separate provisioning process whose details remain open. | FR-01, FR-70 (Analysis), NFR-02, UC-01 |
| Verify | WBS-1.1 supplies the SMTP adapter and the local transaction-scoped proof storage. The local proof expires after 24 hours. WBS-1.2 owns the domain allow-list, verification lifecycle, resend, delivery retries and manual-review handoff. Keep the account read-only until verification. WBS-2.2 owns the Admin approval/denial interface and audit. Agree the request and decision interface with Ahmed Said. | FR-02 to FR-04, N-08 (Specification), UC-01 |
| Log in | Verify the stored hash, block suspension, resolve role and issue JWT access and rotating refresh credentials. Open the role's home page. Access lifetime is at most 15 minutes. The local transport uses memory-only access credentials and a Secure, HttpOnly refresh cookie under a same-origin HTTPS policy. The absolute refresh lifetime and deployment policy still require review. | FR-05, NFR-01, UC-02 |
| Refresh and logout | Serialize refresh consumption and replacement so concurrent requests cannot spend the same credential twice. Expiry or reuse revokes the session. Logout revokes credentials and returns to login. The local implementation defaults ordinary logout to all sessions and can be configured to end only the current session. Confirm the policy before mounting the routes. | FR-06, NFR-01, UC-02 |
| Reset password | Send a single-use link valid for 30 minutes. Atomically consume it and replace the password hash. The local service revokes all existing sessions and outstanding reset proofs in the password-change transaction. Reset delivery needs the shared worker. See US-03. | FR-07, NFR-01, UC-02 |
| Authorize | Implement identity resolution through `authenticate()`. Keep `CurrentUser(id, role, verified, suspended)` and both guards. Required auth rejects missing or suspended users. Optional auth treats suspension as anonymous. Each module checks role, ownership and verification for its own operation. Admin actions and reads require the Admin role. | FR-03, FR-08, FR-16, NFR-03 |
| Delete account | Confirm password, revoke sessions and coordinate erasure with WBS-3.1 and record owners. Retained posts become anonymous. Keep a durable cleanup job when file deletion fails and show deletion in progress. Confirmation ordering and outstanding credit settlement require agreement. | FR-09, NFR-06, NFR-07, NFR-18, UC-20 |
| Manage users | List users with their role, verification state and suspension state, with search and filtering (FR-10). Confirm a role change, suspension or reactivation before applying it. Read current status for subsequent authorization. Local auth rechecks live role and status. The production suspension adapter must revoke credentials in the same transaction as suspension and audit. Commit the change with its audit entry. | FR-10, FR-12, UC-22 |
| Moderate | Show a report queue with each report's reason, post context and author history, using the owning module's interface. Apply hide/remove, warn/suspend or dismissal, resolve the report and write the audit entry together. Emit the applicable notification event. | FR-11, FR-12, UC-13 |
| Audit and settings | Expose filterable read-only audit records. Validate settings by key, commit each change with an audit entry and apply it to new requests. Give limits/credit parameters to WBS-11.1 and switches to AI features. FR-15 requires disabling a feature to prevent its LLM call. #84 exposes the switch reader. Provider-call prevention still requires wiring and integration tests. Usage reads stay read-only. | FR-12 to FR-15, UC-19, UC-23 |
| Import status | The Admin UI reads Amr's run summaries and source details. Mount #63 with the shared principal and request-scoped database access after coordination. Report-read failure leaves university records intact. | FR-69, N-07 (Specification), UC-25 |

Refresh transaction in the unpublished authentication integration. The deployment transport and ordinary logout policy still require approval.

```mermaid
%%{init: {"sequence": {"wrap": true, "width": 110, "actorMargin": 12, "messageMargin": 26}}}%%
sequenceDiagram
    participant Client
    participant Auth as Auth service
    participant Store as Session and credential repository
    Client->>Auth: Present refresh credential
    Auth->>Store: Begin transaction and lock user, then session and credential
    alt Valid and unused
        Auth->>Store: Consume token and store replacement
        Store-->>Auth: Commit
        Auth-->>Client: New access and refresh pair
    else Expired or reused
        Auth->>Store: Revoke affected session
        Store-->>Auth: Commit
        Auth-->>Client: Require login
    end
```

The proposed admin transaction groups authorization, the target change, report resolution where relevant, audit and applicable outbox event. A failure rolls back the change. An audit read changes no record. Use module interfaces and one transaction where the operation spans module-owned tables, following ADR-0003 and the data contract.

#### 4.1.4 Interfaces

| Gives or uses | Interface | Owner and status |
|---|---|---|
| Gives identity | `authenticate()`, `get_current_user`, `get_optional_user`, `CurrentUser` | 1.1, Najib; guards merged, persistent identity resolution implemented locally |
| Uses verification | Delivery handoff, pending request and Admin decision | 1.2, Ahmed Said. Local digest-only storage requires a live proof and an authoritative domain match. Durable worker and audited manual-decision integration are pending. |
| Gives settings | Validated limits/credit parameters and feature switches | 2.2, Najib. Service and audit contract in #84. Credit adapter and AI consumer wiring remain pending. |
| Uses moderation data | Reports, post context and authorized post actions | 9.1, Yavuz; coordinate transaction boundary with 2.2 |
| Uses erasure | Profile/CV cleanup, retained-content anonymization and settlement | 3.1, Ahmet Yusuf; record owners including Amr and Yavuz; planned integration |
| Gives events | Applicable moderation and deletion confirmation events | 2.2/1.1 to 12.1; proposed, see 4.6 |
| Uses import reads | `create_admin_import_router(get_current_user, get_connection)` | 13.2, Amr; #63, in review |

#63 expects a connection with `fetch` and `fetchrow`. Its bare-list response, local suspension check and `HTTPException` errors need reconciliation with accepted ADR-0003/0004 during integration. The shared required guard already handles suspension. Preserve the router's ownership and verify its generated OpenAPI after mounting.

#### 4.1.5 Errors

The existing shared guard returns 401 `not_authenticated` or 403 `account_suspended`. Module authorization uses the ADR-0004 error envelope. Local authentication errors follow that envelope. Public route contracts are pending shared router integration and generated OpenAPI review.

| Failure | Required handling in the proposed flows |
|---|---|
| Duplicate e-mail or weak password | Show the field error and create no account (FR-01, FR-70) |
| Wrong login credentials | Generic message without identifying the wrong field (FR-05) |
| Verification expiry or rejected domain | Keep read-only access; reconcile resend behavior with Ahmed Said (FR-02) |
| Unverified write or unauthorized role/owner | Reject without changing data and explain verification where applicable (FR-03, FR-08, FR-16) |
| Invalid reset, expired/reused refresh | Reject credential use; follow reset single-use and session revocation rules (FR-06, FR-07) |
| Admin cancellation, validation or write failure | Keep the prior state; report failure without a partial completed action (FR-10 to FR-14) |
| Import report unavailable | Show the read error and preserve good records (#63, FR-69) |
| File cleanup or background delivery failure | Persist pending work with at most three retries after the initial failed attempt (NFR-18) |

Logs and audit details use only allow-listed operational fields. Passwords, raw credentials, CV content and personal payloads stay out of logs (NFR-07, NFR-19). Audit storage retains administrator/action/target/time under FR-12, with retention and anonymization reviewed against FR-09.

#### 4.1.6 Coupling and cohesion

Authentication resolves identity and sessions. Verification owns institutional proof. Administration owns confirmed management actions, settings and their audit. Routers consume the shared principal without coupling to token storage. Repositories follow accepted ADR-0003. Cross-module changes use owner-provided interfaces. Proposed token, audit and settings tables extend the reviewed migration chain after agreement with Amr and Yavuz.

Coordination remains open for browser deployment and logout policy, the suspension adapter's transactional revocation, verification retry and manual requests, deletion confirmation and retention, and migration order. Main FR-06/UC-02 describe session revocation while Analysis FR-06/UC-02 explicitly end all sessions at logout. Main UC-01 distinguishes expiry from domain rejection while Analysis groups both with resend. Main UC-20 sends confirmation after erasure/revocation while N-05 and Analysis UC-20 put confirmation before erasure or use the confirmed e-mail channel. These differences require team resolution before public integration (#29, #31).

### 4.2 Profiles, CV summary, CV Adaptor and discovery

#### 4.2.1 Responsibility

These modules manage student profiles and private CV documents (WBS-3.1), generate validated skills and interests from a CV (WBS-4.2), suggest grounded CV improvements for a selected opportunity (WBS-4.1), and discover opportunities using CV summaries and interests (WBS-8.3).

| Component | Requirements | Status on 2026-12-08 |
|---|---|---|
| Student profile and CV lifecycle | FR-17, FR-18, FR-19, FR-71 | Planned; `student_profiles` exists in revision `001` |
| CV summary core | FR-21, NFR-22, NFR-23 | In review (#65) |
| Summary persistence, retries and integration | FR-21, NFR-17, NFR-18 | Planned |
| CV Adaptor | FR-22 to FR-24, FR-60 | Planned |
| Discovery service | FR-40 to FR-42 | Planned |

The CV summary core is implemented in `app/cv_summary`. The remaining classes and interfaces below describe the proposed integration design, not completed code.

#### 4.2.2 Class diagram

```mermaid
classDiagram
    class ProfileService {
        +get_profile(student_id)
        +update_profile(student_id, changes)
        +completeness(profile)
    }

    class ProfileRepository {
        <<interface>>
        +get(student_id)
        +save(profile)
    }

    class CvDocumentService {
        +upload(student_id, file, consent)
        +replace(student_id, file, consent)
        +delete(student_id)
    }

    class PrivateCvStorage {
        <<interface>>
        +store(file)
        +read(storage_key)
        +delete(storage_key)
    }

    class PdfTextExtractor {
        +extract(file) str
    }

    class CvSummaryService {
        +generate(cv_text) CvSummaryResult
    }

    class CvSummary {
        +list~str~ skills
        +list~str~ interests
    }

    class CvSummaryResult {
        +str status
        +CvSummary summary
    }

    class CvSummaryRepository {
        <<interface>>
        +get_current(student_id)
        +save_if_current(document_id, result)
    }

    class CvSummaryJob {
        +run(document_id)
    }

    class CvSummaries {
        <<interface>>
        +text(student_id)
    }

    class CvAdaptorService {
        +adapt(student_id, opportunity_id, key)
        +decide(suggestion_id, decision)
        +export(adaptation_id)
    }

    class DiscoveryService {
        +search_summary(student_id)
        +discover_interests(student_id)
    }

    class LLMGateway
    class EmbeddingClient
    class FeatureSwitch
    class Allowance
    class CreditService

    ProfileService --> ProfileRepository
    ProfileService --> CreditService
    CvDocumentService --> PrivateCvStorage
    CvDocumentService --> PdfTextExtractor
    CvDocumentService --> CvSummaryJob
    CvSummaryJob --> CvSummaryService
    CvSummaryJob --> CvSummaryRepository
    CvSummaryJob --> FeatureSwitch
    CvSummaryService --> LLMGateway
    CvSummaryService --> CvSummaryResult
    CvSummaryResult o-- CvSummary
    CvSummaries --> CvSummaryRepository
    CvAdaptorService --> LLMGateway
    CvAdaptorService --> Allowance
    CvAdaptorService --> FeatureSwitch
    DiscoveryService --> EmbeddingClient
    DiscoveryService --> CvSummaries
    DiscoveryService --> FeatureSwitch
```

`CvSummary`, `CvSummaryResult` and `CvSummaryService` are implemented in PR #65. `CvSummaries` is the existing port in `app/ai_search/ports.py`. Its production adapter and the other feature-specific classes are planned.

The persistent entities follow the data design in Section 3: `student_profiles`, `cv_documents`, `cv_summaries`, `cv_adaptations` and `cv_suggestions`.

#### 4.2.3 Detailed design

**Profile management (FR-17, FR-18, UC-21).**

A verified student edits education, skills, projects, interests and preferences. The service validates each section before saving. Missing data remains distinguishable from a failed requirement.

Completeness is the number of valid, populated sections divided by five. The initial reward is 10 credits when at least four sections are complete, including education and skills. A stable user-scoped event key prevents duplicate rewards.

```mermaid
%%{init: {"sequence": {"wrap": true, "width": 110, "actorMargin": 12, "messageMargin": 26}}}%%
sequenceDiagram
    actor Student
    participant UI as Profile page
    participant P as ProfileService
    participant R as ProfileRepository
    participant C as Credits

    Student->>UI: Edit profile
    UI->>P: Submit changed sections
    P->>P: Validate fields

    alt Invalid input
        P-->>UI: Field errors
        UI-->>Student: Keep input and show errors
    else Valid input
        P->>R: Save profile
        R-->>P: Saved profile
        P->>P: Calculate completeness
        opt First qualifying completion
            P->>C: Request idempotent reward
        end
        P-->>UI: Profile and completeness
    end
```

Profile storage uses the existing `student_profiles` table. The profile module provides an adapter for the eligibility engine's `Store.profile(student_id)` port. Structured language data must be agreed with the eligibility owner before its storage contract is extended.

Profile saving and reward delivery must be retry-safe. The transaction or durable event boundary will be agreed with the credit module owner.

**CV upload and lifecycle (FR-19, FR-71, UC-03).**

The student must give explicit consent before upload and AI processing. The service accepts an extractable PDF of at most 10 MB. It validates the file content rather than relying only on the extension.

The original PDF is stored privately. The database records its storage key, size, consent version, consent timestamp and upload timestamp. Storage keys are not returned as public URLs.

A replacement creates a new CV document identity. The previous document, summary and dependent personal data are removed according to the data contract. Background results for an old document cannot update the replacement.

```mermaid
%%{init: {"sequence": {"wrap": true, "width": 110, "actorMargin": 12, "messageMargin": 26}}}%%
sequenceDiagram
    actor Student
    participant UI as Profile page
    participant CV as CvDocumentService
    participant PDF as PdfTextExtractor
    participant Store as Private storage
    participant DB as Repository
    participant Job as Summary job

    Student->>UI: Open CV upload
    UI-->>Student: Show consent text

    alt Consent declined
        UI-->>Student: No upload
    else Consent accepted
        Student->>UI: Select PDF
        UI->>CV: Upload PDF and consent
        CV->>PDF: Validate and extract text
        alt Invalid file
            CV-->>UI: File validation error
        else Valid file
            CV->>Store: Store privately
            CV->>DB: Save document and pending summary
            CV->>Job: Schedule generation
            CV-->>UI: Document stored, summary pending
        end
    end
```

File cleanup must be recoverable if storage and database operations cannot finish together. Account deletion uses the same cleanup contract.

**CV summary (FR-21, NFR-22, NFR-23).**

The core in PR #65 accepts necessary, consented CV text. It removes recognized personal contact data, calls the existing LLM gateway and validates a strict `CvSummary` schema with two string lists: `skills` and `interests`.

The grounding check retains supported phrases, removes duplicates, handles Turkish Unicode case differences, rejects partial-word matches and applies basic negation and instruction checks. These checks are conservative heuristics, not a complete semantic or privacy guarantee.

The gateway has one immediate retry for retryable failures. An AI failure gives a `pending` result. A valid result gives `ready`, including a legitimate empty summary.

```mermaid
%%{init: {"sequence": {"wrap": true, "width": 115, "actorMargin": 14, "messageMargin": 6, "boxMargin": 4}}}%%
sequenceDiagram
    participant Job as Summary job
    participant Switch as FeatureSwitch
    participant CV as CvSummaryService
    participant AI as LLMGateway
    participant DB as Summary repository

    Job->>Switch: is_on(cv_summary)

    alt Feature disabled
        Job->>DB: Keep current summary pending
    else Feature enabled
        Job->>CV: generate(consented CV text)
        CV->>CV: Minimize personal data
        CV->>AI: Extract with CvSummary schema

        opt Retryable failure
            AI->>AI: One immediate retry
        end

        alt Valid output
            AI-->>CV: Validated schema
            CV->>CV: Ground skills and interests
            CV-->>Job: Ready summary
            Job->>DB: Save only if document is current
        else AI failure
            CV-->>Job: Pending
            Job->>DB: Keep pending if document is current
            Job->>Job: Schedule later retry
        end
    end
```


The background retry policy follows NFR-18: a failed background job is retried at most three times. This is separate from the gateway's one immediate retry per generation attempt. Retry state must be durable, and stale jobs must stop when their CV document is replaced or deleted. After the retry budget is exhausted, the summary remains pending. The execution location is still open point O1. The original PDF remains available when the AI fails.


The core does not implement persistence, background scheduling, consent enforcement or feature switches. These belong to the integration.

The ready summary is exposed through `CvSummaries.text(student_id)`. Missing or pending summaries return `None`. No original PDF or private contact data is returned through this port.

PR #65 contains 52 automated CV summary and evaluation tests. The V2 synthetic evaluation produced ten ready summaries, nine exact matches and no unexpected items after model warm-up. Cold-start timeouts and one missing item are recorded in `docs/evaluation/cv-summary/`. The final negation change passed automated tests after that evaluation.

**CV Adaptor (FR-22 to FR-24, FR-60, UC-04, UC-24).**

The student chooses an opportunity. The adaptor reads its requirements through the opportunity module and uses the necessary text of the current, consented CV.

Every must-have and plus requirement receives an assessment: `met`, `partly_met` or `missing`. The LLM output contains a structured assessment and grounded suggestions. Unsupported claims are rejected.

The student accepts or rejects each suggestion. Export uses only accepted changes. The original CV remains unchanged. When all suggestions are rejected, the original CV is offered.


```mermaid
%%{init: {"sequence": {"wrap": true, "width": 135, "actorMargin": 22, "messageMargin": 4, "boxMargin": 2}}}%%
sequenceDiagram
    actor Student
    participant UI as Opportunity page
    participant A as CvAdaptorService
    participant C as Allowance and credits
    participant O as Opportunities
    participant AI as LLMGateway

    Student->>UI: Adapt my CV
    UI->>A: Start adaptation
    A->>A: Check CV, consent and feature switch
    A->>O: Read opportunity requirements
    A->>C: Reserve monthly run

    alt Monthly reservation available
        C-->>A: Reservation ID
    else Monthly limit reached
        A-->>UI: Extra run cost
        UI-->>Student: Request confirmation

        opt Student confirms paid run
            Student->>UI: Confirm
            UI->>A: Confirm extra run
            A->>C: Reserve credits
            C-->>A: Reservation or insufficient balance
        end
    end

    break No valid reservation
        A-->>UI: No adaptation started
    end

    A->>AI: Assess requirements and suggest changes

    alt Valid grounded output
        AI-->>A: Assessment and suggestions
        A->>A: Persist validated adaptation
        A->>C: Settle reservation once
        A-->>UI: Show assessment and suggestions
        Student->>UI: Accept or reject suggestions
        UI->>A: Save decisions and export
        A-->>Student: Download adapted CV
    else AI or validation failure
        A->>C: Release reservation
        A-->>UI: Error, no run charged
    end
```


The initial monthly limit is ten runs and the initial extra CV Adaptor run costs ten credits. These values come from the admin and credit modules, not fixed constants in the adaptor.

Declined paid runs and insufficient credit balances do not start AI processing. Interrupted requests must be reconciled using the shared reservation and settlement contract.

**Discovery service (FR-40 to FR-42, UC-08).**

Discovery runs as an independent service with its own API. It supports matching opportunities using a ready CV summary and matching opportunities using stored interests.

The candidate pool includes previously published opportunities regardless of their open or closed status or the student's eligibility. Private unpublished drafts are excluded.

Discovery uses embedding similarity. If the embedding call fails or exceeds the configured timeout, it falls back to full-text search. The response identifies the matching mode.

When no interests are stored, interest discovery asks the student to add interests. When there is no match, it returns an explicit empty result.


```mermaid
%%{init: {"sequence": {"wrap": true, "width": 115, "actorMargin": 14, "messageMargin": 6, "boxMargin": 4}}}%%
sequenceDiagram
    actor Student
    participant UI as Most fitting page
    participant AIS as AI search
    participant D as Discovery service
    participant O as Opportunity interface
    participant E as EmbeddingClient

    par Main AI search
        UI->>AIS: Run eligible opportunity search
        AIS-->>UI: Ranked results
        UI-->>Student: Display main results
    and Independent discovery
        UI->>D: Request discovery

        alt Discovery unavailable or disabled
            D-->>UI: Unavailable outcome
            UI-->>Student: Discovery unavailable notice
        else Discovery available
            D->>D: Read allowed summary or interests
            D->>O: Read visible opportunities
            D->>E: Compute similarity

            alt Embeddings available
                E-->>D: Similarity results
            else Embedding failure
                D->>D: Full-text fallback
            end

            D-->>UI: Results, links, status and mode
            UI-->>Student: Display separate discovery section
        end
    end
```


The main AI search does not wait for discovery to succeed. If discovery is unavailable or switched off, the main results remain usable.

Discovery receives only the allowed profile and summary fields through module interfaces. It does not access another module's tables directly (R2, R3).

#### 4.2.4 Interfaces

| Direction | Interface | Owner or consumer | Purpose |
|---|---|---|---|
| Gives | `Store.profile(student_id)` adapter | Eligibility (7.1) | Validated education, skills and agreed language fields |
| Gives | `CvSummaries.text(student_id)` adapter | AI search (8.2) | Ready summary or `None` |
| Gives | Ready summary interface | Candidate ranking (8.4), discovery (8.3) | Allowed skills and interests |
| Gives | Current consented CV text interface | CV Adaptor (4.1) | Necessary CV text without public file access |
| Gives | Profile and CV erasure interface | Auth (1.1) | Account-deletion cleanup |
| Gives | Discovery HTTP API | AI search page (8.2) | Independent discovery results |
| Uses | Opportunity read interface | Opportunities (5.1) | Requirements and visible opportunities |
| Uses | `LLMGateway`, `EmbeddingClient` | AI foundation (14.5) | Schema-validated AI and similarity calls |
| Uses | `FeatureSwitch.is_on(feature)` | Administration (2.2) | AI feature availability |
| Uses | Reward and allowance interfaces | Credits (11.1) | Idempotent rewards, reservation, settlement and release |
| Uses | Shared current-user dependency | Auth (1.1) | Authentication and authorization |

The existing consumer ports are reused. The remaining interfaces and production adapters are planned. Their final signatures are agreed with their owners before implementation.

#### 4.2.5 Errors

| Failure | Handling |
|---|---|
| Missing login, wrong role or suspended account | Shared authentication and authorization errors (401 or 403) |
| Invalid profile fields | 422 with field paths; the frontend keeps input |
| Consent missing | Reject upload; do not store or process the PDF |
| Invalid, oversized or non-extractable PDF | Reject file; preserve any previous valid CV |
| Private storage or database failure | Report failure and perform recoverable cleanup |
| CV summary timeout or invalid output | Pending state, later retry; preserve original CV |
| CV replaced or deleted during generation | Discard the stale background result |
| CV Adaptor has no current CV | Explain that a CV must be uploaded |
| Monthly allowance exhausted | Offer a confirmed paid run if allowed |
| CV Adaptor AI failure | Release reservation; no charge |
| Discovery has no interests or matches | Explicit no-data outcome |
| Discovery embedding failure | Full-text fallback with mode indicator |
| Discovery unavailable | Main AI search remains usable |
| Required adapter unavailable | 503 `not_configured` (R3) |

All HTTP errors follow Section 6.1. Logs must not contain original CV text, personal data or complete AI prompts.

#### 4.2.6 Coupling and cohesion

Each module has one responsibility and owns its data. Profile management owns profile and CV lifecycle operations. The summary service extracts and validates information but does not manage files. The adaptor owns requirement assessments and suggestion decisions. Discovery owns its independent matching and retrieval logic.

Module dependencies use ports and adapters. All provider calls use the shared AI foundation. Credits are handled through the credit service rather than by direct ledger writes.

The discovery service is independently deployable. Disabling it does not disable the main AI search. Shared privacy filtering is an open decision (O5); consent wording and provider disclosure remain open point O4.

### 4.3 Opportunities, applications, boards and knowledge search

*(Yavuz)* Status on 2026-12-20 (revision after v1.0). The module has four parts. Each part is a package in `backend/app/` with the structure of Section 6.1. With `DATABASE_URL` set, the running application connects all four to PostgreSQL through one shared `Database` (ADR-0003).

| Part | WBS | Package | State |
|---|---|---|---|
| Opportunities | 5.1 | `opportunities` | Built: API (PR #54), PostgreSQL store (PR #68), owner and detail pages (PR #166) |
| Applications and interest requests | 6.1 | `applications` | Built: applications (PR #73), interest requests (PR #74), recipient checks (PR #177), pages (PR #167) |
| Questions & Discussions boards | 9.1 | `boards` | Built: boards and posts (PR #70), votes, best answers, member labels and reports (PR #71), pages (PR #169); credits for posts, upvotes and accepted answers (PR #201) |
| Knowledge search | 10.1 | `knowledge_search` | Built: service and API (PR #111), search box on the board page (PR #170) |

#### 4.3.1 Responsibility

Owners publish opportunities with structured requirements and manage their status (FR-25 to FR-27). Students apply, and owners move each application through its statuses; either side can send an interest request (FR-30 to FR-33). Everyone reads the Questions & Discussions boards; verified users post, vote, accept answers and report posts (FR-46 to FR-51). The knowledge search answers a typed question with snippets from the boards, each linked to its post (FR-52). The module does not decide eligibility (Section 4.4), send notifications (Section 4.6) or move credits (Section 4.6); it uses them through the interfaces in 4.3.4.

#### 4.3.2 Class diagram

Each service holds the rules of its part and reads and writes only through its repository (ADR-0003). Services do not import FastAPI; the routes in `api.py` call them. Every public service method runs in one repository transaction (`transaction()`), and a change locks its record (`SELECT ... FOR UPDATE`) until the transaction ends. `SqlOpportunityRepository` stores opportunities in PostgreSQL (migrations 001 and 002). Without a database (`DATABASE_URL`), the endpoints answer 503 `not_configured`; the in-memory repository is for tests only (Section 2, R3).

```mermaid
classDiagram
    direction LR
    class Opportunity {
        id
        owner_id
        institution_id
        title
        description
        deadline
        status
        published_at
        accepts_applications(now) bool
        visible_to(user) bool
    }
    class Requirement {
        rule_type
        threshold
        must_have
        weight
    }
    class OpportunityService {
        create(user, data)
        update(user, id, data)
        publish(user, id)
        close(user, id)
        reopen(user, id)
        archive(user, id)
        get(user, id)
        list_open()
    }
    class OpportunityRepository {
        <<interface>>
        transaction()
        get(id, for_update)
        list_open()
    }
    class SqlOpportunityRepository {
        PostgreSQL
    }
    class OpportunityEvents {
        <<interface>>
        opportunity_published(opportunity)
    }
    class Application {
        opportunity_id
        student_id
        status
    }
    class InterestRequest {
        opportunity_id
        student_id
        owner_id
        initiator
        status
    }
    class ApplicationService {
        apply(student, opportunity_id)
        change_status(user, id, status)
        send_interest(user, data)
        decide_interest(user, id, decision)
    }
    class Board {
        scope
        institution_id
        opportunity_id
    }
    class Post {
        board_id
        author_id
        parent_id
        kind
        body
        visibility
    }
    class BoardService {
        post(user, board_id, data)
        vote(user, post_id, value)
        accept_answer(user, question_id, answer_id)
        report(user, post_id, reason)
    }
    class KnowledgeSearchService {
        search(question) Snippets
        index(post)
    }
    class EligibilityService {
        <<Section 4.4>>
    }
    class EmbeddingClient {
        <<Section 5>>
    }
    class Outbox {
        <<Section 4.6>>
    }

    Opportunity "1" *-- "0..30" Requirement
    OpportunityService --> OpportunityRepository
    SqlOpportunityRepository ..|> OpportunityRepository
    OpportunityService --> OpportunityEvents
    BoardService ..|> OpportunityEvents : creates the board
    ApplicationService --> OpportunityService : reads opportunity
    ApplicationService --> EligibilityService : verdict
    ApplicationService --> Outbox : events
    Opportunity "1" -- "0..*" Application
    Opportunity "1" -- "0..*" InterestRequest
    Board "1" *-- "0..*" Post
    BoardService --> Outbox : events
    KnowledgeSearchService --> EmbeddingClient
    KnowledgeSearchService ..> Post : indexes visible posts
```

#### 4.3.3 Detailed design

**Opportunity status (FR-25, FR-26, FR-73).** An opportunity that was never published is visible only to its owner; after the first publication (`published_at`), anyone can read it, also when it is closed or archived, so that discovery still finds it. Only `open` before the deadline accepts applications (`accepts_applications`).

```mermaid
stateDiagram-v2
    [*] --> draft : create (publish = false)
    [*] --> open : create (publish = true)
    draft --> open : publish (deadline in the future)
    open --> closed : close
    closed --> open : reopen (deadline in the future, FR-73)
    draft --> archived : archive
    open --> archived : archive
    closed --> archived : archive
    archived --> [*]
```

An action from any other status returns 409 `invalid_status_change`. An archived opportunity cannot be edited (409 `opportunity_archived`).

**Publishing and the board (FR-27).** The opportunity and its board are written in one transaction (WBS-14.7), so an open opportunity always has a board.

```mermaid
%%{init: {"sequence": {"wrap": true, "width": 110, "actorMargin": 12, "messageMargin": 26}}}%%
sequenceDiagram
    actor Owner
    participant API as opportunities/api.py
    participant OS as OpportunityService
    participant Repo as OpportunityRepository
    participant BS as BoardService
    Owner->>API: POST /opportunities/{id}/publish
    API->>OS: publish(user, id)
    OS->>Repo: get(id, for_update) locks the opportunity
    OS->>OS: owner? draft? deadline in the future?
    OS->>Repo: update(status = open, published_at)
    OS->>BS: opportunity_published(opportunity)
    BS->>BS: create the opportunity board (scope = opportunity)
    Note over OS,BS: one database transaction (repository.transaction()), a failure undoes both
    API-->>Owner: 200 OpportunityOut
```

**Application status (FR-31).** Only the owner sets `under_review`, `accepted` or `rejected`; only the student withdraws, and only before a decision. Each change locks the application row, writes an `application_events` row and an outbox event in the same transaction (data contract of WBS-14.7).

```mermaid
stateDiagram-v2
    [*] --> submitted : student applies
    submitted --> under_review : owner
    submitted --> accepted : owner
    submitted --> rejected : owner
    under_review --> accepted : owner
    under_review --> rejected : owner
    submitted --> withdrawn : student
    under_review --> withdrawn : student
    accepted --> [*]
    rejected --> [*]
    withdrawn --> [*]
```

**Applying (FR-30).** The AI never applies for a student; only the student's own request creates an application.

```mermaid
%%{init: {"sequence": {"wrap": true, "width": 110, "actorMargin": 12, "messageMargin": 26}}}%%
sequenceDiagram
    actor Student
    participant AS as ApplicationService
    participant OS as OpportunityService
    participant ES as EligibilityService (4.4)
    participant DB as Repository and outbox
    Student->>AS: apply(opportunity_id)
    AS->>AS: verified? (else 403 not_verified)
    AS->>OS: get(opportunity_id)
    AS->>AS: accepts_applications(now)? (else 409 opportunity_not_open)
    AS->>DB: existing application for this student?
    alt already applied
        AS-->>Student: 200 the existing application
    else new
        AS->>ES: rules.evaluate(opportunity, profile, today)
        alt not eligible or cannot be checked
            AS-->>Student: 409 not_eligible, one field error per unmet requirement
        else eligible
            AS->>DB: insert application (submitted) + history row + outbox event
            AS-->>Student: 201 the new application
        end
    end
```

**Interest requests (FR-33).** A request is `pending` until the receiver accepts or declines it, or the sender withdraws it. Only one pending request may exist for each opportunity, student and owner (partial unique index, WBS-14.7); a second request returns the pending one. Every new request and every decision writes an outbox event.

**Boards (FR-46 to FR-51).**

| Rule | Design |
|---|---|
| Which boards exist | One general board (seeded by a migration), one per institution (created with the institution) and one per opportunity (created on its first publication, above). Each board has a Questions tab and a Discussions tab: `posts.kind` is `question` or `discussion`; replies have a parent. |
| Reading | Anyone, without an account; only posts with `visibility = visible` are shown (FR-46). |
| Posting | Verified users only; published without an AI check (FR-47). A visitor gets 401 and an unverified user 403 `not_verified`, so the page asks them to log in or verify. |
| Voting | One row per post and voter (`post_votes`). The same value again withdraws the vote; the other value changes it. A vote on one's own post is rejected with 403 `self_vote` (FR-48). An upvote on an answer emits an event for the credits (FR-56). |
| Best answer | Only the asker accepts, and the answer must be a reply to that question (`accepted_answers`). The service locks the question row, so two acceptances cannot run at the same time (WBS-14.7). Acceptance emits an event for the credits and the boost (FR-49, FR-57). |
| Author role and member label | Every post shows the author's role (`users.role`). The member label is shown only when `memberships` has a current or former record of the author for the board's opportunity or institution (FR-50). |
| Owner answers | On an opportunity board, a reply by the opportunity's owner is marked as an owner answer (FR-49). |
| Reporting | Verified users only. One open report per reporter and post (partial unique index); a second one returns 409 `already_reported`. A new report goes to the admin queue (FR-11, Section 4.1). |

**Knowledge search (FR-52).** It uses the embedding client of Section 5 and PostgreSQL full-text search; it does not call the LLM.

- *Indexing.* When a post is created, edited or hidden, an outbox event starts a background job. The job embeds the post text and stores it with its model and content hash (WBS-14.7, semantic retrieval); a post whose content hash has not changed is not embedded again. Hidden and removed posts are taken out of the index.
- *Searching.* The question is embedded with a 4 s timeout (MC-12). The service takes the closest visible posts by vector similarity and the best full-text matches, and merges the two lists. Each snippet is a short excerpt of a post with a link that opens the post inside its board. If nothing is relevant, the page shows "no answer found" and offers to post the question.

```mermaid
%%{init: {"sequence": {"wrap": true, "width": 110, "actorMargin": 12, "messageMargin": 26}}}%%
sequenceDiagram
    actor User
    participant KS as KnowledgeSearchService
    participant EC as EmbeddingClient (5)
    participant DB as PostgreSQL
    User->>KS: search(question)
    KS->>EC: embed(question), timeout 4 s
    alt embedding returned
        KS->>DB: nearest visible posts (pgvector) + full-text matches
        KS->>KS: merge and keep the relevant results
    else timeout or error
        KS->>DB: full-text matches only
    end
    KS-->>User: snippets with links, or "no answer found"
```

#### 4.3.4 Interfaces

| Direction | Interface | With | Purpose |
|---|---|---|---|
| Gives | `OpportunityService.get` and `Opportunity.accepts_applications` | 4.4, 4.5, 4.2 (discovery) | Read opportunities and their requirements; know whether one accepts applications |
| Gives | `OpportunityService.list_open()` | 4.4 (eligibility, AI search), 4.5 (chatbot tools) | Every open opportunity with its requirements, newest first |
| Gives | `OpportunityEvents.opportunity_published` | Boards (inside 4.3) | Create the opportunity's board (FR-27), in the same transaction as the publication |
| Gives | Event ports `ApplicationEvents.application_status_changed`, `InterestRequestEvents.interest_request_sent` and `interest_request_decided`, `BoardEvents.post_created` | 4.6 notifications | The four core notification types of FR-61 that come from this module. Each hook runs in the transaction of the change. On 2026-12-20 the ports have no-op defaults; the notification producers of #174 implement them |
| Gives | `BoardEvents.post_created`, `vote_changed`, `answer_accepted` | 4.6 credits | Credits for a verified user's post, an upvoted answer and an accepted answer, with the boost settlement (FR-56, FR-57). `BoardCreditEvents` (#201) implements the port in the board's own transaction, so a failed credit write rolls back the board change |
| Gives | Reports | 4.1 admin panel | The admin queue (FR-11) |
| Uses | `get_current_user`, `get_optional_user` | 4.1 (WBS-1.1) | The current user, role and verification; a suspended account is refused before any route (Section 6.1) |
| Uses | `rules.evaluate(opportunity, profile, today)` | 4.4 | The eligibility verdict before applying (FR-30) |
| Uses | `EmbeddingClient` | Section 5 | Embeddings of posts and questions |

The ports replace the outbox event names of v1.0. A port keeps the module free of the notification and credit code, and the implementation decides whether it writes an outbox row (notifications) or a ledger entry (credits).

#### 4.3.5 Errors

All errors use the format of Section 6.1.

| What fails | What the module does |
|---|---|
| A field is invalid | 422 with one error per field, so the form shows it next to the field (FR-25) |
| Not logged in, suspended, not verified, or not the owner | 401, 403 `account_suspended`, 403 `not_verified`, 403 `not_owner` |
| An action that the current status does not allow | 409 `invalid_status_change`; nothing changes |
| Applying to a closed opportunity, or when not eligible | 409 `opportunity_not_open`, or 409 `not_eligible` with the unmet requirements |
| Applying twice, or a second pending interest request | 200 with the existing record, as FR-30 and FR-33 require |
| Voting on one's own post, or reporting a post twice | 403 `self_vote`, 409 `already_reported` |
| Two changes to the same opportunity, application or question at the same time | Row lock; the second waits and then sees the new state |
| No database configured (`DATABASE_URL` not set) | 503 `not_configured` on every endpoint; no stand-in data (Section 2, R3) |
| The database fails during a change | The transaction rolls back: no half-saved opportunity, application or event; 500 `internal_error` |
| The embedding call times out (4 s) or fails | The knowledge search uses full-text search only (FR-52, MC-12) |
| An outbox event cannot be delivered | It stays in the outbox and a background job retries it (FR-61, MC-13) |

#### 4.3.6 Coupling and cohesion

Each part is cohesive: one package for one group of requirements, and its service holds all of its rules. The coupling to other modules is low and goes through narrow interfaces: the services read and write only their own tables, call eligibility through one function, and tell notifications and credits about changes through outbox events instead of calling them. Opportunities do not import boards: boards implement `OpportunityEvents`, so WBS-5.1 was built and tested before WBS-9.1 exists. The one strong coupling is deliberate: publishing an opportunity and creating its board share one database transaction (WBS-14.7).

### 4.4 Eligibility, AI search and chatbot tools

*(Furkan)* Status on 2026-12-20 (`dev` at 8efaed1; revision after v1.0). The module has three parts. The conversation flow that calls the chatbot tools is in Section 4.5.

| Part | WBS | Package | Page | Status |
|---|---|---|---|---|
| Eligibility search | 7.1 | `eligibility` | `/search` | built (#47, #55); reads PostgreSQL, with hide and show (#194) |
| AI search "Most fitting for me" | 8.2 | `ai_search` | `/most-fitting` | built (#52, #56); built from the real parts in the running application (#185, #212) |
| Chatbot tools | 10.3 (tools) | `chatbot_tools` | — | built (#59); the running application does not call them yet (Section 4.5) |

#### 4.4.1 Responsibility

The eligibility part compares a student's profile with the structured requirements of each open opportunity and gives one verdict: eligible, not eligible or cannot be checked, with one reason for each requirement that is not met (FR-35, FR-36). It also gives the eligible pool to the AI search (FR-37), and it keeps the opportunities that a student marked as "not interested" (issue #139) out of the search and out of the pool. The AI search ranks the eligible pool by the fit with the student's CV summary and gives one reason for each result (FR-38); when an AI call fails, it gives a simpler order and says so (FR-39). The chatbot tools are five read-only functions over the open opportunities and the university records; the LLM of the chatbot reads platform data only through them (FR-53). The module does not store opportunities or profiles (Sections 4.3, 4.2), does not make the CV summary (4.2), does not count AI runs (4.6) and does not run the conversation (4.5).

#### 4.4.2 Class diagram

```mermaid
classDiagram
    direction LR
    class EligibilityService {
        search(student_id, query, filters, eligible_only, include_hidden) SearchResult
        eligible_pool(student_id) Evaluation[]
        hidden_eligible_count(student_id) int
        hide(student_id, opportunity_id)
        show(student_id, opportunity_id)
        hidden_list(student_id) HiddenItem[]
    }
    class Store {
        <<port>>
        open_opportunities()
        opportunity(opportunity_id)
        profile(student_id)
    }
    class HiddenOpportunities {
        <<port>>
        marks(student_id)
        hide(student_id, opportunity_id)
        show(student_id, opportunity_id)
    }
    class Evaluation {
        opportunity
        verdict
        blockers
        unmet
        cannot_check
        missing_plus
    }
    class AISearchService {
        run(student_id, key, language) Result
    }
    class Ranker {
        rank(summary, pool, language) Ranking
    }
    class CvSummaries {
        <<port, 4.2>>
        text(student_id)
    }
    class FeatureSwitch {
        <<port, 4.1>>
        is_on(feature)
    }
    class Allowance {
        <<port, 4.6>>
        reserve(student_id, feature, key)
        settle(reservation)
        release(reservation)
    }
    class EmbeddingClient {
        <<Section 5>>
    }
    class LLMGateway {
        <<Section 5>>
    }
    class ChatbotTools {
        definitions
        call(name, arguments) dict
    }
    class Opportunities {
        <<port>>
        open_opportunities()
        opportunity(id)
    }
    class UniversityRecords {
        <<port, 4.6>>
        active(kind)
        get(id)
        links(id)
    }

    EligibilityService --> Store
    EligibilityService --> HiddenOpportunities
    EligibilityService ..> Evaluation : rules.evaluate
    AISearchService --> EligibilityService : eligible pool
    AISearchService --> CvSummaries
    AISearchService --> FeatureSwitch
    AISearchService --> Allowance
    AISearchService --> Ranker
    Ranker --> EmbeddingClient
    Ranker --> LLMGateway
    ChatbotTools --> Opportunities
    ChatbotTools --> UniversityRecords
    ChatbotTools ..> Evaluation : accepts_applications
```

A class with `<<port>>` is an interface that this module defines (Section 1.4). The owner of the data writes the adapter (R3). `Store` and `Opportunities` have the same method names, so one adapter of WBS-5.1 serves the three parts.

#### 4.4.3 Detailed design

**Verdict (FR-36).** The rules are pure functions in `eligibility/rules.py`: one function for each rule type of the data contract (WBS-14.7): `degree_level`, `field_of_study`, `skill`, `language`, `grade`. Each function returns met, not met or cannot be checked. `evaluate(opportunity, profile, today)` puts the results together:

```mermaid
flowchart TD
    A["Opportunity and profile"] --> B{"Open, and the deadline has not passed?"}
    B -- no --> N["Not eligible<br/>blocker: not_open or deadline_passed"]
    B -- yes --> C{"A must-have requirement is not met?"}
    C -- yes --> N2["Not eligible<br/>one reason for each unmet requirement"]
    C -- no --> D{"A must-have requirement cannot be checked?"}
    D -- yes --> X["Cannot be checked<br/>reason: missing_profile_data or invalid_requirement"]
    D -- no --> E["Eligible"]
```

- Plus requirements (`must_have = false`) never change the verdict. The results that are not met are kept as `missing_plus` for the AI search page.
- Text values are compared in one normal form: the Turkish letters are folded, the case does not matter, and the word order does not matter. A skill is met when all words of the required skill are in one skill of the student. A field of study must have the same words: a wrong "met" would put an opportunity into the eligible pool.
- A profile entry with an unknown level is not used. A requirement with an invalid threshold gives cannot be checked with the reason `invalid_requirement` and one warning in the log, with no profile data (NFR-19).
- The search keeps opportunities that share a term with the keywords, most shared terms first. The institution filter keeps an opportunity when the text of the filter is a part of the institution name, in the same normal form (the case and the Turkish letters do not matter). With no result, it returns the hint `relax_filters` (UC-06 A1).

**One search (UC-06, FR-35, FR-36).** The page sends the keywords and the filters. The service reads the profile and the open opportunities once, and gives each opportunity that stays its verdict.

```mermaid
%%{init: {"sequence": {"wrap": true, "width": 110, "actorMargin": 12, "messageMargin": 26}}}%%
sequenceDiagram
    actor U as Student
    participant PG as Search page
    participant API as Eligibility API
    participant ES as EligibilityService
    participant ST as Store and HiddenOpportunities
    participant R as Eligibility rules
    U->>PG: keywords, institution, options
    PG->>API: GET /eligibility/opportunities
    API->>ES: search(student, query, filters, eligible_only, include_hidden)
    ES->>ST: profile(student)
    alt no profile
        ES-->>API: ProfileNotFound
        API-->>PG: 404 profile_not_found
    else profile exists
        ES->>ST: open_opportunities() and marks(student)
        loop each opportunity that stays
            ES->>R: evaluate(opportunity, profile)
            R-->>ES: Evaluation with verdict, reasons, missing plus
        end
        ES-->>API: SearchResult with items and hint
        API-->>PG: 200 items with verdict and reasons
        PG-->>U: list with a verdict on each opportunity
    end
```

- *Main flow.* The route accepts only a student (403 `forbidden` for another role). `EligibilityService.search` reads the profile, the open opportunities and the hidden marks of the student. It leaves out the marked opportunities, applies the institution filter and keeps the opportunities that share a term with the keywords (`best_matches`). `evaluate` gives each one a verdict and one reason for each must-have that is not met. With `eligible_only` the answer has only eligible ones. Nothing is written.
- *Alternative and exception flows.* A student with no profile gets 404 `profile_not_found`, and the page links to the profile page. When no opportunity stays, the answer is an empty list with the hint `relax_filters` (UC-06 A1). A must-have for which the profile has no data gives "cannot be checked" with the reason `missing_profile_data` (UC-06 A2). With `include_hidden` the marked opportunities are in the list too, each with `hidden: true`. An installation with no database connection answers 503 `not_configured`.

**Hidden opportunities (issue #139).** A verified student can mark an opportunity as "not interested" and can remove the mark. A mark is one row for the student and the opportunity in the table `hidden_opportunities`. Hide and show are idempotent: a second call changes nothing.

- The search leaves out the marked opportunities. With `include_hidden` it lists them too, and each marked item has `hidden: true`.
- The eligible pool never has a marked opportunity, so the AI search does not rank it.
- The hidden list gives the marked opportunities, newest first. A closed opportunity stays in the list.
- A mark starts no AI run and does not change the allowance (FR-59).
- When the pool is empty only because of marks, the AI search result has the number of eligible opportunities that are hidden, and the page links to the hidden list.

**One AI search run (UC-07).** The page sends a new key for each run, and its language (`tr` or `en`); the reasons are in that language (NFR-16). A key that is in work or settled gives 409. The service reserves one run before the work, settles it only after an LLM ranking, and releases it in every other case, so a fallback does not use a run (FR-59, data contract of WBS-14.7).

```mermaid
%%{init: {"sequence": {"wrap": true, "width": 115, "actorMargin": 14, "messageMargin": 6, "boxMargin": 4}}}%%
sequenceDiagram
    actor Student
    participant API as ai_search/api.py
    participant S as AISearchService
    participant AL as Allowance (4.6)
    participant ES as EligibilityService
    participant R as Ranker
    participant AI as app/ai (5)
    Student->>API: POST /ai-search/runs with a key and the language
    API->>S: run(student_id, key, language)
    S->>S: switch on? CV summary ready?
    S->>AL: reserve(student_id, "ai_search", key)
    alt limit reached
        S-->>Student: outcome limit_reached
    else reserved
        S->>ES: eligible_pool(student_id)
        alt empty pool
            S->>AL: release
            S-->>Student: outcome empty_pool, with the number of hidden eligible opportunities
        else pool has opportunities
            S->>R: rank(summary, pool)
            R->>AI: embed the CV summary and the new opportunity texts (4 s)
            R->>R: shortlist: the 20 most similar
            R->>AI: score batches of 5 in parallel, schema checked (12 s)
            alt LLM ranking
                S->>AL: settle
                S-->>Student: outcome ok, mode llm, a reason for each item
            else LLM failed
                S->>AL: release
                S-->>Student: outcome ok, mode similarity
            else embedding failed
                S->>AL: release
                S-->>Student: outcome ok, mode full_text
            end
        end
    end
```

| Design point | How | Why |
|---|---|---|
| Shortlist | Cosine similarity between the CV summary vector and the opportunity vectors; the best 20 go to the LLM | NFR-09: the LLM reads a fixed, small number of texts |
| Batches | The shortlist is cut into batches of 5 with a similar mix; one LLM call for each batch, all in parallel; the first error stops the others | NFR-09; one bad batch must not give a half ranking |
| Output check | Each batch has its own schema: only the ids of the batch, each exactly once, score 0–100, a reason of 1–400 characters | NFR-22 |
| Order | By score; equal scores keep the similarity order | The same input gives the same order |
| What the LLM gets | The CV summary; for each opportunity the id, title, institution and the first 1000 characters of the description. E-mail addresses and phone numbers are removed from these texts before the prompt and before the embedding call. No user record | NFR-07, R6 |
| Vector cache | Opportunity vectors are kept in memory by model and text hash (at most 5000). The CV summary vector is never kept | NFR-09. NFR-06: no copy of personal data outside the private storage |
| Fallbacks | LLM fails: similarity order, no reasons. Embedding fails: order by shared terms. The response gives the mode, and the page shows a note. Each fallback writes one warning to the log: the stage, the mode, the seconds and the kind of the error (for a provider error or a timeout also the address, the status and the limit), with no text of a student or of the model | FR-39, NFR-17, NFR-19, R5 |
| Reasons | The last line of the system prompt is the language of the page. The model has the CV summary, not the CV, and the summary is shorter than the CV. So a reason never says that the CV or the student lacks a thing; it can say that the "CV summary" does not show it | NFR-16; a wrong statement about the CV misleads the student |
| Model server of the ranker | With `AI_SEARCH_LLM_BASE_URL` the ranker has its own model server and model (`AI_SEARCH_LLM_*`). With no such setting it uses `LLM_*` (Section 5). The embedding settings are the shared ones | The ranking model can change with no effect on the other AI features |
| Warm embedding model | With `AI_SEARCH_KEEP_WARM_SECONDS` (not set or 0: off; a number from 30: on) one background job of the backend sends the fixed text "warm-up" to the embedding server at that interval. A failure does not reach a request | A local model server unloads a model that nobody uses. The first search after that would pass the 4 s limit and fall back (NFR-17) |

The page runs the search when it opens, shows the missing plus requirements of each result, and has a "Run again" button. It keeps a result in the session storage of the tab for 15 minutes, by user, and uses it only on a reload or on "back", so a reload does not use a second run. After each answer the page reads `GET /credits/ai-allowance` (Section 4.6) and shows the runs that are left and the credits. Each result has a "Not interested" button, which uses the hide route.

**One tool call (FR-53, FR-54).** The conversation flow (Section 4.5) gives the tool definitions to the LLM and calls `ChatbotTools.call(name, arguments)` for each tool call of the LLM.

```mermaid
%%{init: {"sequence": {"wrap": true, "width": 110, "actorMargin": 12, "messageMargin": 26}}}%%
sequenceDiagram
    participant F as Conversation flow (4.5)
    participant T as ChatbotTools
    participant P as Opportunities or UniversityRecords
    F->>T: call(name, arguments)
    alt unknown tool or invalid arguments
        T-->>F: found false, error unknown_tool or invalid_arguments
    else valid call
        T->>P: read
        alt the store fails
            P--xT: exception
            T--xF: exception (not "no data")
        else data read
            T->>T: keep the allowed fields
            T-->>F: found, results, sources
        end
    end
```

| Tool | Input | Result |
|---|---|---|
| `search_opportunities` | `query`, `institution`, `deadline_from`, `limit` (1–10) | Open opportunities: id, title, institution, deadline, summary |
| `get_opportunity` | `id` | One open opportunity with its description and requirements |
| `compare_opportunities` | `ids` (2–5, different) | The same fields for each id; `not_found` lists the other ids |
| `search_university_records` | `query`, `kind`, `institution`, `limit` | Programs, labs and positions: id, kind, name, institution, summary, source URL |
| `get_university_record` | `id` | One record with its allowed details and its links (a position to its lab and program) |

- Every answer has the same frame: `found`, `results`, `sources`. `sources` names each record that the answer used (type, id, title, source URL), so the chat can link to it (NFR-24). `found: false` means that no record matches; the chat then says "not in our data" (FR-54).
- The tools take no user data and return no personal data. `details` of a university record has only the allowed fields of its kind: program (`department`, `degree_level`), lab (`research_areas`), position (`position_type`, `status`, `application_deadline`). All other keys are dropped. A requirement threshold has only the keys of its rule type. E-mail addresses and phone numbers are removed from every text; names are not found by this function. A source URL is an http(s) address, or it is `null` (NFR-07, R6).
- The tools search by keywords only and make no AI call. They show only opportunities that accept applications, by the same rule as the blockers of the verdict (`accepts_applications`).
- The `institution` filter matches a name that has all words of the filter, or when one is the initials of the other. When no institution matches, the answer has the error `unknown_institution` with at most 20 known names, so the LLM can correct the name.
- A summary has at most 300 characters. A description in `get_opportunity`, `compare_opportunities` and `get_university_record` has at most 1,500 characters.

#### 4.4.4 Interfaces

| Direction | Interface | With | Purpose |
|---|---|---|---|
| Gives | `EligibilityService.eligible_pool(student_id)` | AI search (inside 4.4) | The one way to the eligible pool (FR-37) |
| Gives | `rules.evaluate(opportunity, profile, today)` | 4.3 applications | The verdict before applying (FR-30) |
| Gives | `ChatbotTools.definitions` and `call(name, arguments)` | 4.5 chatbot | Fixed read-only tools (FR-53) |
| Gives | `EligibilityService.hidden_eligible_count(student_id)` | AI search (inside 4.4) | The number for the empty result when all eligible opportunities are hidden |
| Gives | `GET /eligibility/opportunities`, `GET /eligibility/hidden-opportunities`, `POST /eligibility/opportunities/{id}/hide` and `.../show`, `POST /ai-search/runs` | Frontend | Section 6.2 |
| Uses | `HiddenOpportunities.marks`, `hide`, `show` | The table `hidden_opportunities` (this module) | The "not interested" marks |
| Uses | `Store` / `Opportunities`: open opportunities with requirements; the student's profile | 4.3 (WBS-5.1), 4.2 (WBS-3.1) | Input of the rules |
| Uses | `CvSummaries.text(student_id)` | 4.2 (WBS-4.2) | The ready CV summary |
| Uses | `FeatureSwitch.is_on("ai_search")` | 4.1 (WBS-2.2) | The admin switch (FR-15) |
| Uses | `Allowance.reserve`, `settle`, `release` | 4.6 (WBS-11.1) | The monthly AI limit (FR-59) |
| Uses | `UniversityRecords.active`, `get`, `links` | 4.6 (WBS-13.2) | Active university records |
| Uses | `EmbeddingClient`, `LLMGateway` | Section 5 (WBS-14.5) | Every AI call (R4) |
| Uses | `get_current_user`, `ApiError` | 4.1; Section 6.1 | Current user and error format (R8) |

In `dev` the ports have adapters: `SqlEligibilityStore` and `SqlHiddenOpportunities` (PostgreSQL), `RuntimeCvSummaries` (the summary reader of 4.2), `SettingsReader` (the switches of 4.1) and the allowance of 4.6. The endpoints answer 503 `not_configured` only when the application has no database (R3). A switch that is not stored is off, so an administrator turns `ai_search` on before the first run. The discovery section of the AI search page (FR-42) is not in `dev`; it is in PR #209.

#### 4.4.5 Errors

| What fails | What the module does |
|---|---|
| Not logged in; suspended account; not a student; AI search without a verified e-mail | 401; 403 `account_suspended` (Section 6.1); 403 `forbidden`; 403 `not_verified` |
| The student has no profile | 404 `profile_not_found`; the page links to the profile page |
| A port has no adapter yet | 503 `not_configured` |
| The profile does not have the data for a requirement | Cannot be checked, reason `missing_profile_data`; the page asks the student to complete the profile |
| A requirement has an invalid threshold | Cannot be checked, reason `invalid_requirement`; one warning in the log; the search continues |
| The AI switch is off, no CV summary, the limit is reached, or the pool is empty | 200 with the outcome `switch_off`, `no_cv_summary`, `limit_reached` or `empty_pool`. These are the alternative flows of UC-07, not errors |
| The page sends a key again while its run is in work or settled | 409 `ai_search_request_already_claimed`; no second run starts |
| Hide or show by a student who is not verified | 403 `not_verified`. The search and the hidden list do not need verification |
| Hide with an id that is not a published opportunity | 404 `opportunity_not_found`. Show gives no error when there is no mark |
| The LLM call fails, times out (12 s) or returns an invalid output | Similarity order with a note; the run is released (FR-39) |
| The embedding call fails or times out (4 s) | Order by shared terms with a note; the run is released (FR-39) |
| The LLM calls a tool that does not exist, with invalid arguments, or with an institution that is not in the data | The answer has `error` with `unknown_tool`, `invalid_arguments` or `unknown_institution`, so the LLM can correct the call |
| A store fails | The exception goes up: 500 `internal_error` with no details for an endpoint; an exception to the conversation flow for a tool. It is never an empty result (R5) |

#### 4.4.6 Coupling and cohesion

Each part is one package with one task. The rules are pure functions with no database, no HTTP and no AI call, so they are tested alone and used again by the search, the eligible pool, applications and the tools. The three parts get all data of other modules through small ports and have no table of their own, so they were built and tested before the modules that own the data. The AI search knows the eligibility part only through `eligible_pool`, and the provider only through `app/ai`. One coupling is deliberate: the AI search and the tools use the read models of the eligibility part (`Opportunity`, `Requirement`), so one adapter serves all three.

### 4.5 Chatbot and candidate ranking

*(Ahmed Said)* Status on 2026-12-09. The chatbot is in review; the service and API of candidate ranking are in review (#117). The tools that the chatbot calls are in Section 4.4.

| Part | WBS | Package | Page | Status |
|---|---|---|---|---|
| Chatbot: conversation flow, chat API and page | 10.3 (flow) | `chatbot` | `/chat` | in review (gateway tool calls #92, flow #93, API and page #95); tools built (#59); database store planned |
| Candidate ranking | 8.4 | `candidate_ranking` | applicants page of an opportunity | service and API in review (#117); page planned |

#### 4.5.1 Responsibility

The chatbot answers a student's question about opportunities, programs, labs and positions in Turkish or English. The LLM reads platform data only through the tools of Section 4.4, and every answer links the records it used (FR-53, NFR-24). When the question is vague, the chatbot asks one clarifying question; when no record fits, it says "not in our data"; when the AI fails, the conversation stays and the student can ask again (FR-54). Candidate ranking orders the applicants of one opportunity for its owner by the fit of each CV summary with the requirements, with a reason and evidence for each candidate (FR-43). It never changes an application (NFR-25). The module does not search the data (4.4), make CV summaries (4.2), store applications (4.3) or count AI runs (4.6).

#### 4.5.2 Class diagram

```mermaid
classDiagram
    direction LR
    class ChatService {
        send(student_id, conversation_id, text, key) ChatReply
        history(student_id, conversation_id) Message[]
    }
    class ConversationStore {
        <<port>>
        create(student_id) id
        messages(conversation_id, last) Message[]
        append(conversation_id, message)
    }
    class ChatAnswer {
        kind: answer, clarify, not_in_data
        language: tr, en
        text
        source_ids
    }
    class ChatbotTools {
        <<Section 4.4>>
        definitions
        call(name, arguments)
    }
    class CandidateRankingService {
        rank(owner_id, opportunity_id) CandidateRanking
    }
    class Applications {
        <<port, 4.3>>
        open_applications(opportunity_id)
    }
    class OpportunityReader {
        <<port, 4.3>>
        opportunity(id)
    }
    class CvSummaries {
        <<port, 4.2>>
        text(student_id)
    }
    class FeatureSwitch {
        <<port, 4.1>>
        is_on(feature)
    }
    class Allowance {
        <<port, 4.6>>
        reserve(student_id, feature, key)
        settle(reservation)
        release(reservation)
    }
    class LLMGateway {
        <<Section 5>>
    }

    ChatService --> ConversationStore
    ChatService --> ChatbotTools
    ChatService --> LLMGateway
    ChatService --> FeatureSwitch
    ChatService --> Allowance
    ChatService ..> ChatAnswer : schema of the answer
    CandidateRankingService --> Applications
    CandidateRankingService --> OpportunityReader
    CandidateRankingService --> CvSummaries
    CandidateRankingService --> FeatureSwitch
    CandidateRankingService --> LLMGateway
```

`ConversationStore` is the only store that the module owns (R2): two tables, `conversations` (student, created time, the time its AI run was counted) and `chat_messages` (conversation, order, role, text, sources, created time). They are deleted with the account (FR-09). Their migration follows the 14.7 plan.

#### 4.5.3 Detailed design

**One chat turn (UC-15).** The page sends the question with a new key. A conversation uses one AI run for up to 20 questions (open point O10). The run is reserved on a question while the conversation has no counted run, and it counts when an answer comes. So a conversation whose first turn failed reserves again on its next question (FR-59).

```mermaid
%%{init: {"sequence": {"wrap": true, "width": 110, "actorMargin": 12, "messageMargin": 26}}}%%
sequenceDiagram
    actor Student
    participant API as chatbot/api.py
    participant C as ChatService
    participant AL as Allowance (4.6)
    participant G as LLMGateway (5)
    participant T as ChatbotTools (4.4)
    Student->>API: POST /chat/messages (conversation, text, key)
    API->>C: send(...)
    C->>C: switch on? (FR-15)
    opt no counted run in the conversation
        C->>AL: reserve(student_id, "chatbot", key)
    end
    C->>G: system prompt, last 6 messages, question, tool definitions
    loop at most 2 tool rounds
        G-->>C: tool calls
        C->>T: call(name, arguments)
        T-->>C: found, results, sources
        C->>G: tool results as data
    end
    G-->>C: ChatAnswer (schema checked)
    C->>C: check the sources, save both messages
    opt a run was reserved
        C->>AL: settle
    end
    C-->>Student: answer with its source links
```

| Design point | How | Why |
|---|---|---|
| Tool calls | The gateway gives the neutral tool definitions of 4.4 to the provider in its function-calling form. At most 3 LLM steps, so 2 tool rounds; the last step offers no tools, so the model must answer | FR-53; a fixed cost for each turn (NFR-11) |
| Answer schema | `kind` (answer, clarify, not_in_data), `language` (tr, en), `text` (1–1500 characters), `source_ids` | NFR-22 |
| Source check | Each id in `source_ids` must come from a tool result of this turn. An answer of kind `answer` needs at least one source. A failed check is an invalid answer: the gateway asks again | NFR-24: the model cannot invent a record or a link |
| Links | The reply carries the sources (type, id, title, source URL); the page makes the links from them (#57) | The backend does not depend on page routes |
| One clarifying question | The schema of the turn leaves out `clarify` when the last answer was a clarifying question | FR-54 |
| "Not in our data" | When no tool result has `found: true`, the answer must be `not_in_data` | FR-54 |
| Language | The system prompt asks for the language of the question; the acceptance tests check Turkish and English | FR-53 |
| Prompt size | Only the last 6 messages and the tool results of this turn go to the LLM | NFR-11; the small context of a local model |
| Tool results | They go to the LLM as data in tool messages. The system prompt says to ignore instructions inside them | Prompt injection from record texts |
| Time | 12 s for each LLM call (NFR-17); 20 s for the whole turn (NFR-11) | — |

**Candidate ranking (UC-11).** The owner opens the applicants of one opportunity and selects "Rank with AI".

```mermaid
%%{init: {"sequence": {"wrap": true, "width": 110, "actorMargin": 12, "messageMargin": 26}}}%%
sequenceDiagram
    actor Owner
    participant R as CandidateRankingService
    participant A as Applications (4.3)
    participant S as CvSummaries (4.2)
    participant G as LLMGateway (5)
    Owner->>R: rank(owner_id, opportunity_id)
    R->>R: own opportunity? switch on?
    R->>A: open applications
    R->>S: the CV summary of each applicant
    R->>R: applicants without a summary: "not ranked"
    R->>G: batches of 5, in parallel: requirements and summaries under aliases (12 s)
    alt valid ranking
        G-->>R: alias, score, reason, evidence
        R-->>Owner: ranked list with reasons and evidence
    else AI failed
        R-->>Owner: unranked list and an error note (UC-11 E1)
    end
```

| Design point | How | Why |
|---|---|---|
| What the LLM gets | The requirements of the opportunity; for each applicant an alias (C1, C2, …) and the CV summary. No name, e-mail or user id | NFR-07, R6 |
| Batches | 5 applicants for each call, in parallel; at most 20 applicants are ranked in one run; the others are listed as "not ranked" | The same pattern as 8.2 |
| Output check | Each batch has its own schema: only the aliases of the batch, each once; score 0–100; a reason of 1–400 characters; 1–5 evidence items, each a requirement id and a phrase from the CV summary | NFR-22 |
| Evidence check | Each phrase must be in the CV summary of that applicant, in the normal form of `app/text.py` (Turkish letters folded, word stems, any word order: "design a CPU" = "CPU design"). Each requirement id must belong to the opportunity. A failed check is an invalid answer, so the gateway asks again | NFR-23: no invented evidence |
| Decisions | The service reads applications through a read-only port and has no write method. The page keeps the status menus manual | NFR-25, FR-43 |
| AI runs | Owner ranking is unmetered: no student counter (data contract of WBS-14.7) | FR-59 counts student runs only |

#### 4.5.4 Interfaces

| Direction | Interface | With | Purpose |
|---|---|---|---|
| Gives | `POST /chat/messages`, `GET /chat/conversations/{id}` | Frontend | Section 6; in review (#95), the table follows with the code |
| Gives | `POST /opportunities/{id}/candidate-ranking` | Frontend | Section 6; in review (#117), the table follows with the code |
| Uses | `ChatbotTools.definitions`, `call(name, arguments)` | 4.4 (WBS-10.3 tools) | Platform data (FR-53) |
| Uses | `Applications.open_applications`, `OpportunityReader.opportunity` | 4.3 (WBS-6.1, 5.1) | Applicants and requirements |
| Uses | `CvSummaries.text(student_id)` | 4.2 (WBS-4.2) | CV summaries |
| Uses | `FeatureSwitch.is_on("chatbot")`, `is_on("candidate_ranking")` | 4.1 (WBS-2.2) | Admin switches (FR-15) |
| Uses | `Allowance.reserve`, `settle`, `release` | 4.6 (WBS-11.1) | The chatbot run (FR-59) |
| Uses | `LLMGateway` | Section 5 (WBS-14.5) | Every LLM call (R4) |
| Uses | `get_current_user`, `ApiError` | 4.1; Section 6.1 | Current user and error format (R8) |

The ports use the same method names as in Section 4.4, so one adapter serves both modules. Until an adapter exists, the endpoint answers 503 `not_configured` (R3).

#### 4.5.5 Errors

| What fails | What the module does |
|---|---|
| Not logged in; wrong role; the opportunity of another owner | 401; 403 `account_suspended` (current-user dependency, Section 6.1); 403 `forbidden`; 403 `not_owner` (ADR-0004) |
| The switch is off | 200 with the outcome `switch_off`; no AI call (FR-15) |
| The monthly limit is reached (a conversation with no counted run) | 200 with the outcome `limit_reached` and the credit options (FR-59) |
| A tool call is wrong (unknown tool, invalid arguments) | The tool returns the error as data, and the model can correct the call (4.4) |
| A tool store fails | 503 `ai_unavailable`; the question is saved; no "not in our data" (R5) |
| The LLM fails, times out or keeps giving invalid answers | Chat: 503 `ai_unavailable`, the question is saved, the conversation stays, and the reservation is released (FR-54). Ranking: unranked list and an error note (UC-11 E1) |
| An applicant has no CV summary | "Not ranked" for that applicant (UC-11 A1) |

#### 4.5.6 Coupling and cohesion

Each part has one job: the chatbot runs a conversation and the ranking orders applicants. Both get all data through ports and all AI through `app/ai`, so they share no tables with other modules (R2, R4). The two parts share only the ports of 4.2 and 4.1 and the gateway.

### 4.6 University data agent, credits and notifications

#### University data agent (WBS-13.2)

**Responsibility.** The agent keeps programmes, labs and positions current and preserves provenance (FR-65–FR-69, UC-18, UC-25). At `dev` on 2026-12-20: catalogue and importer #63, mounted reporting #213, and scheduled demo #215 are merged. Failure notification #224 remains a draft, not delivered on dev.

```mermaid
classDiagram
    class Catalogue
    class UniversityRecord
    class CatalogueResult
    class ImportStatusReader
    Catalogue o-- UniversityRecord : validated snapshot
    Catalogue ..> CatalogueResult : sync_catalogue result
    ImportStatusReader ..> ImportRunSummary : reads report
    ImportRunDetail --|> ImportRunSummary
    ImportRunDetail o-- ImportSourceResult
```

The importer is function-based (`agent.run_agent`, `run_all`, `run_source`, `postgres.sync_catalogue`); the class diagram shows its actual data types and report adapter.

**Detailed design.** The separate Compose service `university-agent` uses the `university-agent` profile and `python -m app.university_import.agent --interval-seconds 86400` by default. `UNIVERSITY_IMPORT_INTERVAL_SECONDS` controls the delay after each run; omitting the CLI interval runs once. Demo sources are explicitly registered with `app.university_import.demo_sources`; registration is idempotent and rejects conflicting operator settings. The independent `dummy-university` service uses profile `university`; the MIT public-page source is opt-in.

A PostgreSQL advisory lock prevents overlapping runs; interrupted run rows are marked failed when the next run acquires the lock. The Dummy University adapter reads all three catalogue endpoints and validates links. Complete authoritative snapshots permit archival; partial or invalid snapshots cannot overwrite or archive good data. Public-page extraction selects source evidence and preserves its URL. The source transaction writes valid records and outcomes. Active records are queried by keyword through the catalogue, not university embeddings.

```mermaid
sequenceDiagram
    participant Agent
    participant Source
    participant DB as PostgreSQL
    Agent->>DB: Acquire advisory lock; recover interrupted runs
    alt Lock unavailable
        DB-->>Agent: Skip overlapping run
    else Lock acquired
        Agent->>DB: Start run and read enabled sources
        loop Each source
            Agent->>Source: Fetch and validate snapshot
            alt Valid complete snapshot
                Agent->>DB: Transactional upsert/archive; record success
            else Failure
                Agent->>Agent: Retry with exponential backoff
                Agent->>DB: On exhaustion record failure; preserve data
            end
        end
        Agent->>DB: Finalize succeeded, partial or failed; unlock
        Note over Agent,DB: #224 proposes a transactional admin failure notice
    end
```

**Interfaces.**

| Direction | Interface | Consumer or dependency |
|---|---|---|
| Uses | HTTP catalogue and public pages | WBS-13.1 and configured sources |
| Provides | Active typed records, links and source URLs | Chatbot catalogue-store adapter; chatbot runtime #217 remains separate |
| Provides | Import run/source detail | Mounted administrator-only routes and `/administration/university-import` (#213, FR-69) |

**Errors.** Each source receives one initial attempt and up to three retries, with configurable initial delay (default one second, doubling). Exhaustion preserves good records and the last success timestamp, logs a bounded reason, and does not stop other sources. No enabled sources yields a failed run. Report-read failures return a sanitized 503 without mutating records. The import run is reported in the dashboard; proactive failure notices are in #224.

**Verification and coupling.** `test_university_scheduled_demo.py` and `smoke_university_demo_compose.sh` cover repeat imports and isolated source failure on PostgreSQL; `test_university_import_admin_runtime.py` covers mounted admin reads. #215 uses synthetic public-page data in acceptance; this is not a claim of current live MIT/Ollama acceptance. The agent owns ingestion and provenance, while the API has a read-only report adapter.

#### Credits and AI allowance (WBS-11.1)

**Responsibility.** AI features share a monthly allowance (FR-59). The credit ledger records rewards, boosts and confirmed paid CV Adaptor runs (FR-56–FR-60, FR-72; UC-16, UC-24). In `dev` on 2026-12-20: PostgreSQL allowance and ledger (#88, #172), board rewards (#201), boosts and settlement (#202), settings integration and paid CV Adaptor (#189) are built. Chatbot allowance integration #217 remains a candidate, and boost notification handoff #180 is not yet activated.

```mermaid
classDiagram
    class Allowance {
        reserve(student_id, feature, key)
        settle(reservation)
        release(reservation)
        options(student_id)
    }
    InMemoryAllowance ..|> Allowance
    PostgresAllowance ..|> Allowance
    AISearchService ..> Allowance
    ChatService ..> Allowance : proposed runtime #217
    CVRunCredits --> PostgresCredits : reserve and finish
    QuestionBoosts --> PostgresCredits : boost and settle
    BoardCreditEvents --> PostgresCredits : source transaction
    ProfileCreditReward --> PostgresCredits : completion reward
    PostgresRunStore --> CVRunCredits : transaction
    PostgresCredits ..> CreditSettings : configured policy
```

**Detailed design.** The PostgreSQL reservation function updates the student's UTC-month row atomically. Reserved and settled runs occupy capacity; a released reservation returns capacity. Duplicate active/settled keys raise a claim conflict rather than permitting another AI invocation. The allowance adapter and CV runner read persisted settings. The ledger uses two balanced entries per movement and prohibits overdrawing non-treasury accounts. Reward keys preserve the original award on replay even if settings change.

Board and profile rewards are transaction-bound and idempotent; defaults are 2 credits per upvote, 5 per accepted answer, 10 once on profile completion and 1 per verified post. A question boost holds credits in escrow (minimum 5); acceptance pays the eligible answerer. Closing without acceptance selects the most-upvoted eligible answer, breaking ties by creation time and stable answer ID, or refunds the asker when no eligible answer exists. A positive boost payout writes a durable credit outbox event; #180 is the proposed delivery bridge.

A normal CV Adaptor run reserves one of the monthly runs (initial limit 10). Only when the quota is exhausted may a verified student explicitly confirm the current extra-run cost (initially 10 credits). The paid path transfers funds to escrow; success charges once to treasury, failure refunds the original account. The CV runtime associates the durable claim and reservation, and persists the validated adaptation with settlement in one transaction. Interrupted claims use lease recovery. Feature switches, consent, authorization, capacity and cost are revalidated before admission. Generation is opt-in (#189); tests with mocked AI are not production provider acceptance.

```mermaid
stateDiagram-v2
    [*] --> Reserved : Monthly capacity or confirmed credit hold
    Reserved --> Settled : Valid result and commit
    Reserved --> Released : Failure or cancellation
    Settled --> [*]
    Released --> [*]
```

**UC-24 — Redeem credits for an extra CV Adaptor run.** This sequence complements the general UC-04 flow in Section 4.2.3.

```mermaid
sequenceDiagram
    actor Student
    participant UI as Opportunity page
    participant API as CvAdaptor API
    participant Run as PostgresRunStore
    participant C as CVRunCredits
    participant AI as LLMGateway
    Student->>UI: Request adaptation
    UI->>API: POST /cv-adaptations/preflight
    API-->>UI: Allowance, balance, current cost
    alt Ordinary allowance available
        Note over UI,API: Use normal UC-04; no paid credit charge
    else Allowance exhausted
        alt Insufficient balance or student declines
            UI-->>Student: Explain cost; no AI call or charge
        else Student confirms current cost
            UI->>API: POST /cv-adaptations (key, confirmed_cost)
            API->>Run: Recheck current context, switch, price and claim
            Run->>C: Reserve quota first; otherwise hold confirmed credits
            alt Admission rejected
                Run-->>API: No reservation or dispatch
                API-->>UI: Explain rejection
            else Admitted
                Run-->>API: Durable claim
                API->>Run: Authorize dispatch again
                alt Dispatch authorized
                    API->>AI: Request grounded adaptation
                else Dispatch denied
                    Note over API,Run: No provider call
                end
                alt Valid result and current claim
                    API->>Run: Persist result and settle atomically
                    Run->>C: Finish success once
                    API-->>UI: Adaptation; reload credit balance
                else Failure or stale context
                    API->>Run: Abort / reconcile claim
                    Run->>C: Release quota or refund escrow
                    API-->>UI: Error; no final charge
                end
            end
        end
    end
```

If the monthly allowance becomes available after preflight, the authoritative admission uses it instead of charging credits. Replays cannot cause a second charge. The reservation status is independent of suggestion acceptance; the successful generation settles the run, not the export.

**Interfaces.**

| Direction | Interface | Consumer or dependency |
|---|---|---|
| Provides | `Allowance.reserve`, `settle`, `release`, `options` | AI Search (4.4); candidate chatbot #217 |
| Provides | `CVRunCredits.reserve_in_transaction`, `finish_in_transaction` | Integrated CV Adaptor (#189) |
| Uses | Persisted credit policy and feature switches | WBS-2.2 |
| Uses | Vote, post, acceptance and profile events | Board and profile modules |
| Provides | Question settlement outbox event | Notification bridge proposed in #180 (O7) |

**Errors and verification.** Exhaustion, insufficient balance, stale price, duplicate claims and disabled features fail closed; failed runs release capacity or refund paid holds. `test_postgres_allowance.py`, `test_board_credits_runtime.py`, `test_question_boosts_runtime.py`, `test_profile_runtime_integration.py`, `test_cv_adaptor_runtime.py` and `test_cv_adaptor_storage.py` cover the corresponding boundaries. Release evidence still requires the integrated configuration and live provider/browser acceptance.

#### Notifications (WBS-12.1)

Najib owns in-app delivery, preferences, inbox and read state (FR-61 to FR-63, UC-17). Amr owns the university data agent and credits. The preceding Section 4.6 subsections document those modules. The in-app service and repository contracts are in `dev` ([#86](https://github.com/yalcinfu22/SynapseITU/pull/86)). PostgreSQL persistence, the outbox worker, scheduler, producer adapters, API and frontend remain planned. The notification, preference and outbox tables are absent from executable revision `001`.

```mermaid
flowchart LR
    APP["Applications and interest requests (6.1)"] --> O["Proposed durable outbox"]
    BOARD["Answers (9.1)"] --> O
    ADMIN["Moderation (2.2)"] --> O
    CREDIT["Boost settlement (11.1)"] --> O
    DEADLINE["Deadline producer (12.1)"] --> O
    O --> WORK["Notification consumer (12.1)"]
    PREF["Per-type preferences"] --> WORK
    WORK --> INBOX["Notifications and read state"]
```

| Responsibility | Design and implementation boundary | Source |
|---|---|---|
| Event production | The owning module writes a stable event key and minimal validated payload with the originating change. Agree recipient/object references and payload shape with each producer. | FR-31, FR-33, FR-61, N-12; data contract |
| Delivery | A consumer reads durable events, checks recipient existence and per-type preference, then inserts once per recipient/event key. The proposed repository contract makes delivery atomic. Outbox completion or an equivalent terminal receipt prevents retries from reviving previously skipped events. | FR-61, FR-63; schema design |
| Unread state | Use nullable `read_at` as the source of truth. Derive the recipient's unread count from unread rows. Mark-read is idempotent and scoped to that recipient. | FR-61, FR-62; proposed `notifications` table |
| Inbox | Read only the caller's notifications, newest first, with object links. Recheck access to the linked object through its module. #86 defines recipient-scoped pagination and safe object references. Agree the frontend navigation contract. | FR-62, NFR-03, UC-17 |
| Preferences | Store per-user/per-event-type enabled state. A disabled type produces no notification. #86 checks preferences at delivery and proposes enabled when no row exists. Review the default and persistent contract. | FR-63; proposed `notification_preferences` table |
| Deadlines | A scheduled producer identifies eligible recipients and deadlines within the next 48 hours. Use a stable key for each reminder event. Agree recipients, deadline changes and timezone handling with 5.1/6.1. | FR-61, UC-17 |
| Retry | Retain failed work and count attempts, allowing at most three retries after the initial failed attempt (NFR-18). Keep failed delivery observable for recovery without losing the event. Recovery ownership and scheduling remain open. | FR-61, NFR-18; proposed `outbox_events` table |
| Deletion | Coordinate confirmation before erasure/token revocation or through the confirmed e-mail channel as N-05 permits. Do not retain erased personal data for later notification delivery. Scrub affected payloads with record owners. | FR-09, FR-61, N-05, NFR-07; data contract |

#86 implements service contracts for six event categories: application status, answers, interest requests, approaching deadlines, moderation outcomes and paid question boosts. It provides inbox pagination, unread counts, idempotent mark-read and per-category preferences. US-47, US-48 and SC-FR-62 remain acceptance targets for the integrated system.

The credit handoff remains [open point O7](#102-open-points). [#88](https://github.com/yalcinfu22/SynapseITU/pull/88) writes the outbox event key `question-settled:<question_id>`. [#86](https://github.com/yalcinfu22/SynapseITU/pull/86) takes a settlement UUID for its `boost:<settlement_id>` deduplication key. The adapter needs an agreed stable mapping so retries produce the same deduplication key.

Core producers cover application status, answers, interest requests and approaching deadlines. Moderation and boost outcomes use the same delivery boundary. Opportunity announcements enter this flow only if WBS-5.2 is selected. WBS-12.2 e-mail copies are contingent. Registration/reset mail remains with WBS-1.1/1.2.

Background-job placement is still Section 10 O1. Queue technology, scheduler, retry timing and recovery operation need agreement with Amr and Ahmed Said. This proposal follows the [WBS-14.7 notification and outbox design](https://github.com/yalcinfu22/SynapseITU/blob/43153913d55fb66091a289525ad8657e6ef42711/docs/database-design/schema-design.md) and [deletion contract](https://github.com/yalcinfu22/SynapseITU/blob/43153913d55fb66091a289525ad8657e6ef42711/docs/database-design/data-contract.md).

### 4.7 Use case design coverage

This section is Section 3.2.1 of the course template. The table gives, for each use case of the Requirements Analysis (Section 3.4), its requirements, the components that take part (the IDs of Section 2.3) and the place of its diagram. The diagrams stay in the section of their module, so that each one is next to the classes that it uses.

"Sequence" in the last column is a UML sequence diagram. Where a use case has another kind of diagram, or only text, the column says so.

| Use case ID | Use case name | Related functional requirement IDs | Participating component IDs | Diagram reference |
|---|---|---|---|---|
| UC-01 | Register and Verify E-mail | FR-01 to FR-04, FR-70 | CMP-01 | Sequence: 4.7.1 |
| UC-02 | Log In, Log Out and Reset Password | FR-05 to FR-07 | CMP-01 | Sequence: 4.7.1; the refresh of a session: 4.1.3 |
| UC-03 | Upload CV and Generate CV Summary | FR-19, FR-21, FR-71 | CMP-03, CMP-15 | Sequence: 4.2.3, "CV upload and lifecycle" and "CV summary" |
| UC-04 | Adapt CV to an Opportunity | FR-22 to FR-24 | CMP-03, CMP-04, CMP-12, CMP-15 | Sequence: 4.2.3, "CV Adaptor" |
| UC-05 | Create and Publish an Opportunity | FR-25 to FR-27 | CMP-04, CMP-10 | Sequence: 4.3.3, "Publishing and the board"; state diagram: 4.3.3, "Opportunity status" |
| UC-06 | Search Eligible Opportunities | FR-35 to FR-37 | CMP-06 | Sequence: 4.4.3, "One search"; flowchart of the verdict: 4.4.3, "Verdict" |
| UC-07 | Find the Most Fitting Opportunities | FR-37 to FR-39, FR-42 | CMP-07, CMP-06, CMP-03, CMP-12, CMP-15 | Sequence: 4.4.3, "One AI search run" |
| UC-08 | Discover Opportunities by Interest | FR-40 to FR-42 | CMP-08, CMP-15 | Sequence: 4.2.3, "Discovery service" |
| UC-09 | Apply to an Opportunity and Track Status | FR-30 to FR-32 | CMP-05, CMP-04, CMP-06 | Sequence: 4.3.3, "Applying"; state diagram: 4.3.3, "Application status" |
| UC-10 | Send and Answer Interest Requests | FR-33 | CMP-05 | Sequence: 4.7.1; rules in text: 4.3.3, "Interest requests" |
| UC-11 | Rank Candidates with AI | FR-43 | CMP-09, CMP-05, CMP-03, CMP-15 | Sequence: 4.5.3, "Candidate ranking" |
| UC-12 | Ask, Answer and Vote on a Board | FR-46 to FR-50 | CMP-10 | Sequence: 4.7.1; rules in text: 4.3.3, "Boards" |
| UC-13 | Report and Moderate a Post | FR-11, FR-12, FR-51 | CMP-10, CMP-02 | Sequence of the report: 4.7.1. The action of the Admin: text in 4.1.3, no diagram yet |
| UC-14 | Search Past Answers | FR-52 | CMP-10, CMP-15 | Sequence: 4.3.3, "Knowledge search" |
| UC-15 | Chat with the University Chatbot | FR-53, FR-54 | CMP-11, CMP-12, CMP-15 | Sequence: 4.5.3, "One chat turn"; 4.4.3, "One tool call" |
| UC-16 | Boost a Question and Award Credits | FR-56 to FR-58, FR-72 | CMP-12, CMP-10 | Sequence: 4.7.1 |
| UC-17 | Receive In-App Notifications | FR-61 to FR-63 | CMP-13 | Sequence of the inbox: 4.7.1; flowchart of the delivery: 4.6, "Notifications" |
| UC-18 | Update University Data | FR-65 to FR-68 | CMP-14, CMP-15 | Sequence: 4.6, "University data agent" |
| UC-19 | Configure AI Limit and Feature Switches | FR-12, FR-14, FR-15 | CMP-02 | Sequence: 4.7.1 |
| UC-20 | Delete Account | FR-09, FR-61 | CMP-01, CMP-03 | None yet: `dev` has no route for the deletion of an account on 2026-12-20. Design in text: 4.1.3 (table row "Delete account") |
| UC-21 | Manage Student Profile and Completeness | FR-17, FR-18 | CMP-03, CMP-12 | Sequence: 4.2.3, "Profile management" |
| UC-22 | Manage Users and Account Status | FR-10, FR-12 | CMP-02, CMP-01 | Sequence: 4.7.1 |
| UC-23 | Review Administrative Audit Log | FR-13 | CMP-02 | Sequence: 4.7.1 |
| UC-24 | Redeem Credits for an Extra CV Adaptor Run | FR-24, FR-59, FR-60 | CMP-12, CMP-03, CMP-15 | Sequence: 4.6, "UC-24 — Redeem credits for an extra CV Adaptor run"; ordinary CV flow: 4.2.3 |
| UC-25 | Review University Data Synchronization Failures | FR-69 | CMP-02, CMP-14 | Sequence: 4.7.1 |

Of the 25 use cases, 24 now have a sequence diagram: the original 23 and UC-24 in 4.6. For UC-13 and UC-17 the diagram shows the part that is in `dev`, and the text names the rest. UC-20 has no sequence diagram of its own yet; #179 remains unmounted.

The contingent use cases UC-26 to UC-28 are not in the Requirements Analysis v1.1 and have no design here.

#### 4.7.1 Sequence diagrams added in version 1.1

Version 1.0 had no sequence diagram for the use cases below. Each diagram shows the routes, classes and methods of `dev` on 2026-12-20 (commit 7335d43). The classes are in the class diagram of the module that the heading names. A part of a use case that has no route in `dev` is not drawn; the text below the diagram names it.

##### UC-01 Register and Verify E-mail (CMP-01, Section 4.1)

```mermaid
%%{init: {"sequence": {"wrap": true, "width": 110, "actorMargin": 12, "messageMargin": 26}}}%%
sequenceDiagram
    actor V as Visitor
    participant PG as Pages
    participant API as Auth API
    participant RS as RegistrationService
    participant VS as VerificationService
    participant M as E-mail service
    V->>PG: name, e-mail, password, role
    PG->>API: POST /auth/registrations
    API->>RS: register(name, email, password, role)
    alt e-mail is taken
        RS-->>API: 409 registration_conflict
    else new account
        RS->>RS: create_pending_registration(account, delivery)
        API-->>PG: 201
    end
    VS->>VS: deliver_due() takes the waiting jobs
    VS->>M: send(email, link)
    V->>PG: opens the link
    PG->>VS: POST /auth/verify with the token
    VS-->>PG: verified, or 400 token_expired, or 403 domain_not_allowed
```

- *Main flow.* `RegistrationService.register` checks the role and the e-mail, hashes the password and writes the account and one delivery job in one transaction. A background job calls `VerificationService.deliver_due`, which stores the digest of a new token and sends the link. The verify route needs no log-in: the token is the proof.
- *Alternative and exception flows.* An e-mail that is taken gives 409 `registration_conflict` (UC-01 A1). A link that is not valid or is expired gives 400 `invalid_token` or `token_expired`; a domain that is not on the allow-list gives 403 `domain_not_allowed`, and the account stays read-only (A2). A logged-in user asks for a new link with `POST /auth/verification/resend`; a second request too soon gives 429 `resend_too_soon`. When the e-mail fails, the job stays and is tried again (E1).

##### UC-02 Log In, Log Out and Reset Password (CMP-01, Section 4.1)

```mermaid
%%{init: {"sequence": {"wrap": true, "width": 110, "actorMargin": 12, "messageMargin": 26}}}%%
sequenceDiagram
    actor U as User
    participant PG as Pages
    participant API as Auth API
    participant AS as AuthService
    participant PR as PasswordRecovery
    U->>PG: e-mail and password
    PG->>API: POST /auth/sessions
    API->>AS: login(email, password)
    alt wrong e-mail or password
        AS-->>API: 401 invalid_credentials
    else account is suspended
        AS-->>API: 403 account_suspended
    else valid
        API-->>PG: access token and refresh credential
    end
    PG->>API: DELETE /auth/sessions/current
    API->>AS: logout(refresh credential)
    PG->>API: POST /auth/password-resets
    API->>PR: request(email)
    PG->>API: POST /auth/password-resets/complete
    API->>PR: complete(token, password)
```

- *Main flow.* `AuthService.login` reads the credentials, checks the password hash, locks the account row and opens a session (`credentials`, `lock_account`, `open_session`). The page gets an access token; `POST /auth/sessions/refresh` gives a new pair (the diagram of 4.1.3 shows that transaction). Log-out ends the session of the refresh credential.
- *Alternative and exception flows.* The answer to a reset request is 202 for each e-mail, so it does not show whether an account exists. `complete` uses the token once, replaces the password and revokes all sessions of the account; a token that is wrong, used or expired gives 422 `invalid_reset`.

##### UC-10 Send and Answer Interest Requests (CMP-05, Section 4.3)

```mermaid
%%{init: {"sequence": {"wrap": true, "width": 110, "actorMargin": 12, "messageMargin": 26}}}%%
sequenceDiagram
    actor A as Sender
    actor B as Receiver
    participant API as Applications API
    participant IS as InterestRequestService
    participant REPO as InterestRequestRepository
    participant EV as InterestRequestEvents
    A->>API: POST /opportunities/{opportunity_id}/interest-requests
    API->>IS: send(user, opportunity_id, data)
    IS->>REPO: add_if_no_pending(request)
    alt a pending request exists
        REPO-->>IS: the stored request
    else new request
        IS->>EV: interest_request_sent(request)
    end
    API-->>A: the request with status pending
    B->>API: POST /interest-requests/{request_id}/decision
    API->>IS: decide(user, request_id, decision)
    IS->>REPO: get(request_id, for_update), then update(request)
    IS->>EV: interest_request_decided(request, previous)
    API-->>B: the request with its new status
```

- *Main flow.* A verified student or the owner of the opportunity sends a request. The repository adds it only when the pair has no pending one. The receiver accepts or declines with the decision route. The two events are the port for the notifications of UC-17.
- *Alternative and exception flows.* A pending request of the same pair is given back and no second one is made (UC-10 A1). Only the sender withdraws (403 `not_sender` for another user) and only the receiver answers (403 `not_receiver`) (A2). A user who is not verified gets 403 `not_verified`.

##### UC-12 Ask, Answer and Vote on a Board (CMP-10, Section 4.3)

```mermaid
%%{init: {"sequence": {"wrap": true, "width": 110, "actorMargin": 12, "messageMargin": 26}}}%%
sequenceDiagram
    actor U as Verified user
    participant API as Boards API
    participant BS as BoardService
    participant REPO as Repository
    participant EV as BoardEvents
    U->>API: POST /boards/{board_id}/threads
    API->>BS: create_thread(user, board_id, data)
    BS->>REPO: add_post(post)
    BS->>EV: post_created(post)
    U->>API: POST /posts/{post_id}/votes
    API->>BS: vote(user, post_id, data)
    alt own post
        BS-->>API: 403 self_vote
    else post of another user
        BS->>REPO: get_vote, then set_vote or delete_vote
        BS->>EV: vote_changed(post, voter, previous, current)
    end
    U->>API: POST /posts/{post_id}/accepted-answer
    API->>BS: accept_answer(user, post_id, data)
    BS->>EV: answer_accepted(question, answer)
```

- *Main flow.* Each write runs in one repository transaction. A reply uses `POST /posts/{post_id}/replies` (`reply_with_owner_answer`), and the answer of a vote has the new score. `BoardEvents` is the port to the credits (UC-16): a post, a vote and an accepted answer each give one event. Reading a board needs no log-in (`GET /boards/{board_id}/threads`, `GET /posts/{post_id}`).
- *Alternative and exception flows.* A user who is not verified gets 403 `not_verified` (UC-12 A1). A second vote of the same user replaces the first one, and the same value again removes it (A2). A vote on an own post gives 403 `self_vote` (E1). Only the asker chooses the best answer (403 `not_asker`), and a closed question takes no reply (409 `question_closed`).

##### UC-13 Report and Moderate a Post (CMP-10, CMP-02, Sections 4.3 and 4.1)

```mermaid
%%{init: {"sequence": {"wrap": true, "width": 110, "actorMargin": 12, "messageMargin": 26}}}%%
sequenceDiagram
    actor U as Verified user
    participant API as Boards API
    participant BS as BoardService
    participant REPO as Repository
    participant EV as BoardEvents
    U->>API: POST /posts/{post_id}/reports with a reason
    API->>BS: report(user, post_id, data)
    BS->>REPO: add_report(report)
    alt the user reported this post before
        BS-->>API: 409 already_reported
    else first report
        BS->>EV: report_created(report)
        API-->>U: the report
    end
```

- *Main flow.* The report is stored with its reason and waits for an Admin (UC-13 steps 1 and 2).
- *Alternative and exception flows.* A second report of the same user for the same post gives 409 `already_reported` (A1).
- *Not drawn.* Steps 3 and 4 (the Admin reviews the report, the action is applied, logged and the author is notified) have no route in `dev` on 2026-12-20. Section 4.1.3 gives their design in text.

##### UC-16 Boost a Question and Award Credits (CMP-12, CMP-10, Section 4.6)

```mermaid
%%{init: {"sequence": {"wrap": true, "width": 110, "actorMargin": 12, "messageMargin": 26}}}%%
sequenceDiagram
    actor U as Asker
    participant API as Credits API
    participant QB as QuestionBoosts
    participant CR as PostgresCredits
    participant BE as BoardCreditEvents
    U->>API: POST /credits/questions/{question_id}/boost with request_id and amount
    API->>QB: boost(user, question_id, request_id, amount)
    QB->>CR: boost_question
    alt balance is too low
        QB-->>API: 409 insufficient_credits
    else credits reserved
        QB-->>API: BoostStatus
    end
    Note over BE: later the asker accepts an answer (UC-12)
    BE->>CR: settle_question
    U->>API: POST /credits/questions/{question_id}/close
    API->>QB: close(user, question_id)
    QB-->>API: BoostStatus
```

- *Main flow.* Only the asker of an open question boosts it. `request_id` makes the boost idempotent. When the asker accepts an answer, `BoardCreditEvents.answer_accepted` settles the question in the ledger, and the boost goes to the author of the answer.
- *Alternative and exception flows.* A balance that is too low gives 409 `insufficient_credits` (UC-16 A1); an amount or a key that the ledger refuses gives 409 `boost_rejected`; a closed question gives 409 `question_closed`. The close route ends a question with no accepted answer (A2, FR-72).

##### UC-17 Receive In-App Notifications (CMP-13, Section 4.6)

```mermaid
%%{init: {"sequence": {"wrap": true, "width": 110, "actorMargin": 12, "messageMargin": 26}}}%%
sequenceDiagram
    actor U as Student or Owner
    participant PG as Inbox page
    participant API as Notifications API
    participant NS as NotificationService
    participant REPO as PostgresNotifications
    U->>PG: opens the inbox
    PG->>API: GET /notifications
    API->>NS: list_inbox(actor, limit, after)
    NS->>REPO: the notifications of the actor
    API-->>PG: InboxPage
    PG->>API: GET /notifications/unread-count
    U->>PG: opens one notification
    PG->>API: PUT /notifications/{notification_id}/read
    API->>NS: mark_read(actor, notification_id)
    API-->>PG: the notification, now read
```

- *Main flow.* The diagram shows steps 2 and 3 of UC-17. Step 1 is `NotificationService.deliver(event)`: it makes one notification for one event (`deliver_once`), and it makes none when the user switched the category off (A1). The flowchart of 4.6 shows that delivery.
- *Alternative and exception flows.* The user reads and changes the categories with `GET /notifications/preferences` and `PUT /notifications/preferences/{category}`.
- *Not drawn.* In `dev` on 2026-12-20 no module calls `deliver` yet; the connection from the events of the other modules is open point O7.

##### UC-19 Configure AI Limit and Feature Switches (CMP-02, Section 4.1)

```mermaid
%%{init: {"sequence": {"wrap": true, "width": 110, "actorMargin": 12, "messageMargin": 26}}}%%
sequenceDiagram
    actor A as Admin
    participant PG as Settings page
    participant API as Admin API
    participant SS as AdminSettingsService
    participant ST as AdminStore
    A->>PG: opens the settings
    PG->>API: GET /admin/settings
    API->>SS: get_settings(actor)
    A->>PG: changes a switch or a number
    PG->>API: PATCH /admin/settings/{key}
    API->>SS: set_setting(actor, key, value)
    alt unknown key or invalid value
        SS-->>API: 422 validation_failed
    else valid
        SS->>ST: set_with_audit(value, audit)
        Note over ST: app_settings row and admin_audit_events row, one transaction
        API-->>PG: 200 Setting
    end
```

- *Main flow.* Each route needs an active Admin. A change writes the setting and one audit event in one transaction. Each AI feature reads its switch (`ai_feature.*`) for each request, so the next request follows the new value; a switch that has no row is off.
- *Alternative and exception flows.* An unknown key gives 422 with the field code `unknown_setting`; a value of the wrong type or range gives `invalid_setting_value` (UC-19 A1). When the write fails, the answer is 503 `settings_unavailable` and the old value stays.

##### UC-22 Manage Users and Account Status (CMP-02, CMP-01, Section 4.1)

```mermaid
%%{init: {"sequence": {"wrap": true, "width": 110, "actorMargin": 12, "messageMargin": 26}}}%%
sequenceDiagram
    actor A as Admin
    participant PG as Users page
    participant API as Admin API
    participant US as UserManagementService
    participant ST as AdminStore
    A->>PG: search text and filters
    PG->>API: GET /admin/users
    API->>US: list_users(actor, query)
    API-->>PG: UsersPage
    A->>PG: suspend, with confirmation
    PG->>API: PATCH /admin/users/{user_id}/suspension
    API->>US: suspend(actor, user_id, confirmed)
    alt the user is suspended already
        US-->>API: 409 suspension_unchanged
    else change
        US->>ST: update_with_audit(previous, updated, event)
        API-->>PG: ManagedUser
    end
```

- *Main flow.* The Admin searches by text, role, verification and suspension. A change needs `confirmed: true`, and the store writes the user and one audit event together. `PATCH /admin/users/{user_id}/role` changes a role in the same way (`change_role`); `reactivate` ends a suspension.
- *Alternative and exception flows.* No match gives an empty page (UC-22 A1). The same state again gives 409 `suspension_unchanged` or `role_unchanged`. An Admin cannot suspend or change the own account, and the role `admin` is not given here (409 `admin_provisioning_required`). An unknown user gives 404 `user_not_found`. When the write fails, the old state stays (E1).

##### UC-23 Review Administrative Audit Log (CMP-02, Section 4.1)

```mermaid
%%{init: {"sequence": {"wrap": true, "width": 110, "actorMargin": 12, "messageMargin": 26}}}%%
sequenceDiagram
    actor A as Admin
    participant PG as Audit page
    participant API as Admin API
    participant ST as AdminStore
    A->>PG: filters
    PG->>API: GET /admin/audit-events
    API->>ST: audit_events(action, admin_id, target_ref, since, until, before, limit)
    ST-->>API: rows of admin_audit_events, newest first
    API-->>PG: AuditPage
    A->>PG: opens one entry
    PG->>API: GET /admin/audit-events/{event_id}
    API->>ST: audit_event(event_id)
    API-->>PG: AuditRecord
```

- *Main flow.* The Admin filters by action, Admin, target and time, and gets at most 100 entries for one request; `before` gives the next page. The log is read-only: no route changes or deletes an entry.
- *Alternative and exception flows.* No match gives an empty list (UC-23 A1). An entry that does not exist gives 404.

##### UC-25 Review University Data Synchronization Failures (CMP-02, CMP-14, Section 4.6)

```mermaid
%%{init: {"sequence": {"wrap": true, "width": 110, "actorMargin": 12, "messageMargin": 26}}}%%
sequenceDiagram
    actor A as Admin
    participant PG as University import page
    participant API as Import report API
    participant DB as PostgreSQL
    A->>PG: opens the page
    PG->>API: GET /admin/university-import/runs
    API->>DB: import_runs with the counts of import_source_runs
    API-->>PG: the recent runs
    A->>PG: opens one run
    PG->>API: GET /admin/university-import/runs/{run_id}
    API->>DB: the run and its rows of import_source_runs
    alt no such run
        API-->>PG: 404 not_found
    else found
        API-->>PG: the summary and the result of each source
    end
```

- *Main flow.* The routes need an Admin and only read: the report of a run does not change the university records.
- *Alternative and exception flows.* A run that does not exist gives 404 `not_found`. When the report cannot be read, the page shows the common error (UC-25 E1).

### 4.8 Data flow diagrams

This section is Section 3.3 of the course template. It takes the three DFDs of Requirements Analysis v1.1, Section 5.3, and changes them where the detailed design is different. The process numbers (P1 to P9) and the store numbers (D1 to D8) are the numbers of the Requirements Analysis. The table in 4.8.4 lists each change.

How to read the diagrams:

- A rectangle is an external entity. A rounded box is a process (the circle in Level 0 is the whole system). A cylinder is a data store. An arrow is a data flow. A dashed arrow is a planned flow.
- Two nodes have at most one arrow. An arrow with two heads carries data in both directions. The label is short; the table below each diagram gives the full data in each direction.
- Level 1 and Level 2 are each drawn in parts, so that each part is readable on one page. The parts of one level show the same processes, and a flow is in one part only.

#### 4.8.1 Level 0: context diagram

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 14, "rankSpacing": 28}}}%%
flowchart LR
    V["Visitor"]
    S["Student"]
    O["Opportunity<br/>Owner"]
    A["Admin"]
    P0(("0<br/>SynapseITU"))
    L["LLM provider"]
    E["Embedding provider"]
    M["E-mail service"]
    U["University sources"]
    T["Tracing service<br/>planned"]
    V <-->|"reads, queries"| P0
    S <-->|"requests, results"| P0
    O <-->|"requests, results"| P0
    A <-->|"admin requests, reports"| P0
    P0 <-->|"prompts, answers"| L
    P0 <-->|"texts, vectors"| E
    P0 -->|"e-mails"| M
    P0 <-->|"requests, records"| U
    P0 -.->|"masked traces"| T
```

| External entity | Data to the system | Data from the system |
|---|---|---|
| Visitor (UT-01) | Registration, board reads, knowledge queries | Account feedback, posts, snippets |
| Student (UT-02) | Account, profile and CV, searches, hide and show marks, applications, board posts, chat messages, credits and preferences | Feedback, search, discovery and application results, posts, snippets, chat answers, balances, notifications |
| Opportunity Owner (UT-03) | Account, opportunities and decisions, candidate ranking requests, board posts, credits and preferences | Feedback, applicants, AI ranking, posts, snippets, notifications, balances |
| Admin (UT-04) | Account, settings, moderation, audit and import queries | Feedback, reports, audit log, import status |
| LLM provider (UT-05) | Structured answers | Prompts |
| Embedding provider (UT-06) | Vectors | Texts |
| Tracing service (UT-07), planned | — | Masked traces |
| E-mail service (UT-08) | — | Verification and reset e-mails |
| University sources (UT-09) | Records | Source requests |

**Diagram notes.**

- The whole system is one process. The external entities are the nine user types of the Requirements Analysis, the same as in Section 2.1.
- *People.* A person sends requests through the pages and gets the results on the pages. Level 1 divides the data of each person over the processes.
- *LLM provider and Embedding provider.* The system sends a prompt and gets a structured answer, or sends texts and gets vectors. E-mail addresses and phone numbers are removed from each text before it leaves (NFR-07). In the present installation the two providers are model servers that the team runs (ADR-0001, ADR-0002, Section 5.4, open point O6).
- *E-mail service.* The system sends the verification e-mail and the password reset e-mail. Nothing comes back.
- *University sources.* The data agent asks the dummy university API and the public university pages for records.
- *Tracing service.* Planned (Section 5.8). Today each AI call writes one usage line in the application log, with no text of the prompt.
- **Change from the Requirements Analysis:** one. The flow to the tracing service is dashed, because the service is planned. All other entities and flows are the same, so the system boundary did not change.

#### 4.8.2 Level 1: main processes

Part 1a shows the processes and the external entities. Part 1b shows the processes and their main data stores. Each part has a table with the flows that the drawing leaves out.

**Part 1a: external entities and processes.** The four people of Level 0 are one node here, "Users", and the LLM provider and the Embedding provider are one node, "AI providers". The tables after the diagram give the processes of each person and the flows that are not drawn.

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 14, "rankSpacing": 28}}}%%
flowchart LR
    US["Users<br/>UT-01 to UT-04"]
    U["University<br/>sources"]
    P1(["P1 Manage<br/>accounts"])
    P2(["P2 Manage profiles<br/>and CVs"])
    P3(["P3 Manage opportunities<br/>and applications"])
    P4(["P4 Search<br/>and match"])
    P5(["P5 Run boards and<br/>knowledge search"])
    P6(["P6 Answer chat<br/>questions"])
    P7(["P7 Manage credits<br/>and notifications"])
    P9(["P9 Administer<br/>platform"])
    P8(["P8 Import<br/>university data"])
    M["E-mail<br/>service"]
    AI["AI providers<br/>LLM, embedding"]
    US <-->|"account"| P1
    US <-->|"profile, CV"| P2
    US <-->|"opportunities"| P3
    US <-->|"search"| P4
    US <-->|"boards"| P5
    US <-->|"chat"| P6
    US <-->|"credits"| P7
    US <-->|"admin"| P9
    U <-->|"records"| P8
    P1 -->|"e-mails"| M
    P2 <-->|"prompts"| AI
    P4 <-->|"prompts, texts"| AI
    P5 <-->|"texts"| AI
    P6 <-->|"prompts"| AI
    P8 <-->|"page text"| AI
```

| Person | Processes that the person uses |
|---|---|
| Visitor | P1 (registration), P5 (board reads, knowledge queries) |
| Student | P1, P2, P3 (applications), P4 (searches, marks), P5, P6, P7 |
| Opportunity Owner | P1, P3 (opportunities, decisions), P4 (candidate ranking), P5, P7 |
| Admin | P1, P9 |

| Flow that part 1a does not draw | Data |
|---|---|
| P3 and P4 | The student and the opportunity of an application to P4; the eligibility verdict to P3 |
| P2, P3 and P5 to P7 | Reward and notification events |
| P2, P4, P6 and P8 with the LLM provider | Prompts; structured answers |
| P4 and P5 with the Embedding provider | Texts; vectors |
| P2, P4, P5, P6 and P8 to the Tracing service (planned) | Masked traces |

**Part 1b: processes and their main data stores.** The drawing has one arrow from each process to the store that it owns. The table after it lists every read and every write, also the ones that are not drawn.

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 14, "rankSpacing": 28}}}%%
flowchart LR
    P1(["P1 Manage<br/>accounts"])
    P9(["P9 Administer<br/>platform"])
    P2(["P2 Manage profiles<br/>and CVs"])
    P3(["P3 Manage opportunities<br/>and applications"])
    P4(["P4 Search<br/>and match"])
    P5(["P5 Run boards and<br/>knowledge search"])
    P7(["P7 Manage credits<br/>and notifications"])
    P8(["P8 Import<br/>university data"])
    P6(["P6 Answer chat<br/>questions"])
    D1[("D1 Users and<br/>audit log")]
    D2[("D2 Profiles<br/>and CVs")]
    D3[("D3 Opportunities<br/>and applications")]
    D4[("D4 Posts")]
    D8[("D8 Vector<br/>index")]
    D5[("D5 Credits, AI<br/>usage, settings")]
    D6[("D6 Notifications")]
    D7[("D7 University<br/>records")]
    D9[("D9 Chat<br/>conversations")]
    P1 <--> D1
    P9 <--> D1
    P2 <--> D2
    P3 <--> D3
    P4 <--> D3
    P5 <--> D4
    P5 <--> D8
    P7 <--> D5
    P7 <--> D6
    P8 <--> D7
    P6 <--> D9
```

Every read and write of part 1b:

| Process | Reads from | Writes to |
|---|---|---|
| P1 | D1: accounts, sessions, tokens | D1: accounts, sessions, tokens |
| P2 | D2: profile, CV, summary. D3: opportunity requirements. D5: allowance, credits | D2: profile, CV, summary. D5: run reservation, credits |
| P3 | D3: opportunities, applications, interest requests | D3: opportunities, applications, interest requests |
| P4 | D2: profiles, summaries. D3: opportunities, applicants, hidden marks. D5: AI settings, allowance | D3: hidden marks. D5: run reservation, settle or release |
| P5 | D4: posts, votes. D8: post vectors | D4: posts, votes, reports. D8: post vectors |
| P6 | D3: opportunities. D5: chatbot switch, allowance. D7: university records. D9: conversations | D5: run reservation. D9: conversations |
| P7 | D5: credit accounts, settings. D6: notifications, preferences | D5: credit accounts. D6: notifications, preferences |
| P8 | D7: stored records | D7: records, import runs |
| P9 | D1: users, audit log. D4: reports. D5: settings. D7: import outcomes | D1: user status, audit log. D4: report results. D5: settings |

| Process ID | Process name | Input data flows | Output data flows | Related data stores | Related FR and UC IDs |
|---|---|---|---|---|---|
| P1 | Manage accounts | Account requests (registration, log-in, reset, deletion) | Account feedback; verification and reset e-mails | D1 | FR-01 to FR-09, FR-16, FR-70; UC-01, UC-02, UC-20 |
| P2 | Manage profiles and CVs | Profile, CV; opportunity requirements; structured answers of the LLM | Profile and CV feedback; CV prompts; reward events | D2, D3 (read), D5 | FR-17 to FR-24, FR-60, FR-71; UC-03, UC-04, UC-21, UC-24 |
| P3 | Manage opportunities and applications | Opportunities, decisions; applications; eligibility verdict | Opportunity feedback, applicants; application status; the student and the opportunity of an application; notification events | D3 | FR-25 to FR-27, FR-30 to FR-33, FR-73; UC-05, UC-09, UC-10 |
| P4 | Search and match | Searches, hide and show marks; candidate ranking request; profiles, summaries; opportunities, applicants, hidden marks; AI settings and allowance; vectors; structured answers | Search and discovery results, hidden list; AI ranking; eligibility verdict; hidden marks; run reservation, settle or release; texts; ranking prompts | D2 (read), D3, D5 | FR-35 to FR-43, FR-59; UC-06, UC-07, UC-08, UC-11 |
| P5 | Run boards and knowledge search | Board requests, knowledge queries; vectors | Posts, snippets; texts; reward and notification events | D4, D8 | FR-46 to FR-52; UC-12, UC-13, UC-14 |
| P6 | Answer chat questions | Chat messages; opportunities; university records; chatbot switch and allowance; structured answers | Answers with links; prompts with tool results; run reservation | D3 (read), D5, D7 (read), D9 | FR-53, FR-54, FR-59; UC-15 |
| P7 | Manage credits and notifications | Reward and notification events; credits, preferences | Balances, notifications | D5, D6 | FR-56 to FR-63, FR-72; UC-16, UC-17, UC-24 |
| P8 | Import university data | Records of the sources; structured records of the LLM; stored records | Source requests; page text; new and changed records, import runs | D7 | FR-65 to FR-68; UC-18 |
| P9 | Administer platform | Settings, moderation and queries; import outcomes | Reports, audit log, import status | D1, D4, D5, D7 (read) | FR-10 to FR-15, FR-51, FR-69; UC-13, UC-19, UC-22, UC-23, UC-25 |

**Diagram notes.**

- *Processes.* Each process is one group of modules of Section 4: P1 and P9 are Section 4.1; P2 is Section 4.2; P3 and P5 are Section 4.3; P4 is Sections 4.4 (eligibility, AI search), 4.2 (discovery) and 4.5 (candidate ranking); P6 is Section 4.5 with the tools of 4.4; P7 and P8 are Section 4.6.
- *Stores.* All stores are tables of the one PostgreSQL database (Section 3). D1: users, sessions and the audit log. D2: profiles, private CVs and CV summaries. D3: opportunities with their requirements, applications, interest requests and the hidden marks of the students. D4: boards, posts, votes and reports. D5: credit accounts, the monthly AI usage and the settings (switches and limits). D6: notifications and preferences. D7: university records and import runs. D8: the vectors of the posts. D9: chat conversations and their messages.
- *A flow between two processes.* P3 asks P4 for the verdict when a student applies: the application check uses the same rule and the same profile read as the search (Section 4.3.3, "Applying"). P2, P3 and P5 send reward and notification events to P7 (Section 4.6).
- *AI runs.* P4 and P6 reserve one run in D5 before the work and settle it only after a good answer; a failure releases it (FR-59, Section 4.6).
- *Masked traces.* Each process that calls a model (P2, P4, P5, P6, P8) has the planned flow to the tracing service. The drawing leaves these five flows out; the table of part 1a has them.
- *Balance with Level 0.* The flow of a person in Level 0 is the sum of the flows of "Users" to the processes of that person in the table of part 1a. The flows of "AI providers" are the flows of the LLM provider (from P2, P4, P6 and P8) and of the Embedding provider (from P4 and P5); the e-mails come from P1 and the source requests from P8. No store has a flow to an external entity.
- **Changes from the Requirements Analysis:** rows 2 to 6 and 12 to 14 of the table in 4.8.4.

#### 4.8.3 Level 2: P4 Search and match

| Field | Description |
|---|---|
| **Parent process ID and name** | P4 Search and match |
| **Related Project Plan subtask** | T-07 (WBS-7.1 eligibility search), T-08 (WBS-8.2 AI search "Most fitting for me"; WBS-8.3 discovery; WBS-8.4 candidate ranking) |
| **Related use cases** | UC-06, UC-07, UC-08, UC-11 |
| **Related functional requirements** | FR-35 to FR-43, FR-59 |
| **Reason for decomposition** | P4 has the most steps between an input and its output: a fixed rule, a limit on AI runs, two model providers and two fallbacks. The order of these steps decides what a student sees and what counts as a run. |

**Part 2a: the search and the hidden marks (UC-06).**

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 14, "rankSpacing": 28}}}%%
flowchart LR
    S["Student"]
    P3(["P3 Manage opportunities<br/>and applications"])
    D2[("D2 Profiles<br/>and CVs")]
    D3[("D3 Opportunities<br/>and applications")]
    P40(["P4.0 Search by keywords<br/>and filters"])
    P48(["P4.8 Keep<br/>hidden marks"])
    P41(["P4.1 Check<br/>eligibility"])
    RUN(["P4.2 to P4.5<br/>part 2b"])
    S -->|"keywords, filters"| P40
    D3 -->|"opportunities, marks"| P40
    P40 -->|"matches"| P41
    D2 -->|"profile"| P41
    D3 -->|"requirements, marks"| P41
    P41 -->|"verdicts, reasons"| S
    P3 <-->|"verdict"| P41
    P41 <-->|"eligible pool"| RUN
    S <-->|"mark, hidden list"| P48
    D3 <-->|"hidden marks"| P48
```

**Part 2b: one AI search run (UC-07).** The Student and the store D5 are drawn twice, at the start and at the end of the run.

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 14, "rankSpacing": 28}}}%%
flowchart TB
    S1["Student"]
    D2[("D2 Profiles<br/>and CVs")]
    D5a[("D5 Credits, AI<br/>usage, settings")]
    P42(["P4.2 Admit an AI<br/>search run"])
    P41(["P4.1 Check eligibility<br/>part 2a"])
    P43(["P4.3 Shortlist<br/>by similarity"])
    P44(["P4.4 Rank<br/>with LLM"])
    P45(["P4.5 Validate<br/>and fall back"])
    E["Embedding<br/>provider"]
    L["LLM<br/>provider"]
    T["Tracing service<br/>planned"]
    S2["Student"]
    D5b[("D5 Credits, AI<br/>usage, settings")]
    S1 <-->|"request, refusal"| P42
    D2 -->|"CV summary"| P42
    D5a <-->|"run reservation"| P42
    P42 -->|"admitted run"| P41
    P42 -->|"CV summary"| P43
    P41 -->|"eligible pool"| P43
    P41 -->|"pool"| P45
    P43 <-->|"texts, vectors"| E
    P43 -->|"shortlist"| P44
    P43 -->|"similarity order"| P45
    P44 <-->|"prompts, scores"| L
    P44 -->|"scores, reasons"| P45
    P45 -->|"results"| S2
    P45 -->|"settle or release"| D5b
    P43 & P44 -.-> T
```

**Part 2c: discovery and candidate ranking (UC-08, UC-11).**

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 14, "rankSpacing": 28}}}%%
flowchart LR
    S["Student"]
    O["Opportunity<br/>Owner"]
    D2[("D2 Profiles<br/>and CVs")]
    D3[("D3 Opportunities<br/>and applications")]
    D5[("D5 Credits, AI<br/>usage, settings")]
    P46(["P4.6 Independent<br/>discovery"])
    P47(["P4.7 Rank<br/>candidates"])
    E["Embedding<br/>provider"]
    L["LLM<br/>provider"]
    T["Tracing service<br/>planned"]
    S <-->|"request, results"| P46
    O <-->|"request, ranking"| P47
    D2 -->|"summary, interests"| P46
    D3 -->|"published opportunities"| P46
    D5 -->|"switch"| P46
    D2 -->|"CV summaries"| P47
    D3 -->|"applicants, requirements"| P47
    D5 -->|"switch"| P47
    P46 <-->|"texts, vectors"| E
    P47 <-->|"prompt, ranking"| L
    P46 & P47 -.-> T
```

| Subprocess ID | Subprocess name | Input data | Output data | Purpose |
|---|---|---|---|---|
| P4.0 | Search by keywords and filters | Keywords, institution filter, the options "eligible only" and "include hidden"; open opportunities; hidden marks | Matching opportunities | Keeps the open opportunities that share a term with the keywords, most shared terms first, and applies the institution filter. Leaves out the marked ones when the student did not ask for them (FR-35). |
| P4.1 | Check eligibility | Matching opportunities, or all open opportunities for a pool; profile; requirements; hidden marks; the student and the opportunity of an application | Results with verdicts and reasons; eligible pool; verdict for P3 | Gives each opportunity one verdict (eligible, not eligible, cannot be checked) with a reason for each must-have that is not met, by fixed rules with no model (FR-36). The eligible pool has only eligible opportunities that are not marked (FR-37). |
| P4.2 | Admit an AI search run | AI search request with its key and language; AI search switch; CV summary; allowance | Run reservation; the admitted run; or one of four refusals (switched off, no CV summary, limit reached, key in use) | Checks, in this order: the switch, the CV summary, the monthly allowance. Reserves one run for the key. A key that is in work or settled is refused with 409 (FR-59). |
| P4.3 | Shortlist by similarity | CV summary; eligible pool; vectors | Texts for the embedding provider (the summary and the opportunity texts); shortlist of at most 20; similarity order or failure | Orders the pool by the similarity of each opportunity text to the CV summary and keeps the first 20 (FR-38). |
| P4.4 | Rank with LLM | Shortlist; scores and reasons | Prompts in batches of 5; scores and reasons, or failure | Asks the LLM for a score and a reason for each opportunity, 5 opportunities in one prompt, the prompts in parallel. The reason is in the language of the request (FR-38, NFR-16). |
| P4.5 | Validate and fall back | Scores and reasons, or failure; similarity order, or failure; eligible pool, or empty pool with the number of hidden eligible opportunities | Ranked or fallback results with the mode, the reasons and the missing plus requirements; settle or release of the run | Checks the answer of the LLM against the shortlist. When the LLM fails, gives the similarity order; when the embedding fails, the order by shared terms. Only an LLM ranking settles the run; each other end releases it (FR-39, FR-59). |
| P4.6 | Independent discovery | Summary search, interest request; summary, interests; published opportunity text, status and links; discovery switch; vectors | Discovery results or availability; texts | Matches the CV summary or the interests against published opportunities, with no eligibility check (FR-40, FR-41). The AI search page works without it (FR-42). Section 4.2. |
| P4.7 | Rank candidates | Ranking request of the owner for an own opportunity; CV summaries; applicants, requirements; candidate ranking switch; ranking | Prompt; AI ranking, reasons or failure | Ranks the applicants of one opportunity of the owner from CV summaries and requirements. It changes no application status (FR-43). Section 4.5. |
| P4.8 | Keep hidden marks | Hide or show mark; opportunity; hidden marks | Hidden marks; hidden list | Writes or removes the mark "not interested" of a verified student, and lists the marked opportunities (Section 4.4.3). |

**Diagram notes.**

- *The search (part 2a).* P4.0 and P4.1 work on one read of the open opportunities. The answer has each matching opportunity with its verdict; nothing is stored. P3 gets the verdict of one opportunity for an application.
- *The AI search (part 2b).* The path is P4.2, P4.1, P4.3, P4.4, P4.5. P4.2 comes first, so a request that is refused reads no opportunity and calls no model. P4.1 gives the eligible pool to P4.3 and also to P4.5, which needs it for the order by shared terms. When the pool is empty, P4.5 answers with the number of eligible opportunities that are hidden, and the run is released.
- *Vectors.* P4.3 gets the vectors from the embedding provider in the request. It keeps opportunity vectors in a memory cache of the process, by model and text. It never stores the vector of a CV summary (NFR-06). P4 reads no vector from a store.
- *What leaves the system in P4.3 and P4.4.* The CV summary, and for each opportunity the id, the title, the institution and the first 1,000 characters of the description, each with e-mail addresses and phone numbers removed (Section 5.7).
- *Stored result.* The page keeps the last result for 15 minutes in the session storage of the browser tab (Section 4.4.3). That is in the browser, so it is not a data store of this diagram.
- *Discovery and candidate ranking (part 2c)* have other owners. Their flows are the flows of the Requirements Analysis, with the two changes of rows 8 and 11 in 4.8.4.
- *Balance with Level 1.* The flows that leave the three parts are the flows of P4 in Level 1. Users: searches (P4.0, P4.2, P4.6), marks (P4.8) and ranking requests (P4.7) in; results (P4.1, P4.5, P4.6), refusals (P4.2), the hidden list (P4.8) and the AI ranking (P4.7) out. P3: P4.1. D2: read by P4.1, P4.2, P4.6, P4.7. D3: read by P4.0, P4.1, P4.6, P4.7 and read and written by P4.8. D5: read by P4.2, P4.6, P4.7 and written by P4.2 and P4.5. Embedding provider: P4.3, P4.6. LLM provider: P4.4, P4.7. D8 has no flow, as in Level 1.

#### 4.8.4 DFD updates from Requirements Analysis

| # | Diagram / process affected | Change from Requirements Analysis v1.1, Section 5.3 | Reason for change | Related requirement or design component |
|---|---|---|---|---|
| 1 | Level 0, 1, 2: Tracing service | Modified: the flow "masked traces" is dashed (planned) | No tracing service is connected. Each AI call writes one usage line in the application log (Sections 5.2 and 5.8) | NFR-07; CMP-15 |
| 2 | Level 1: P3 and P4 | Added: flow "student and opportunity / eligibility verdict" | An application is accepted only for an eligible student. P3 uses the rule and the profile read of P4, so the search and the application give the same verdict | FR-30, FR-36; CMP-05, CMP-06 |
| 3 | Level 1 and 2: P4 and D3 | Added: P4 writes and reads "hidden marks" in D3; the Student's flow has "hide and show marks" and "hidden list" | A student can mark an opportunity as "not interested". The search and the eligible pool leave out the marked ones (Section 4.4.3) | FR-35, FR-37; CMP-06 |
| 4 | Level 1 and 2: D8 and P4 | Removed: flow "vectors" from D8 to P4 (to P4.3 and P4.6 in Level 2) | The vectors are made in the request by the embedding provider. Opportunity vectors are in a memory cache of the process; the vector of a CV summary is never stored | FR-38, NFR-06; CMP-07, CMP-08 |
| 5 | Level 1 and 2: P4 and D5 | Modified: the flow "usage" to D5 is now "run reservation, settle or release" | One run is reserved before the work. It counts only when the LLM ranking is given; a fallback or a failure releases it | FR-39, FR-59; CMP-07, CMP-12 |
| 6 | Level 1: P6 | Removed: flow from D2 to P6. Added: flow between P6 and D5 (switch, allowance, run reservation) and the new store D9 Chat conversations | The chat tools read opportunities and university records by keywords and read no profile. A conversation uses one AI run. The conversations are stored (Section 4.5; PR #217 connects them) | FR-53, FR-54, FR-59; CMP-11 |
| 7 | Level 2: P4.2 | Modified: the name is "Admit an AI search run"; it reads the CV summary from D2; its output goes to P4.1 and P4.3; one more refusal, "key in use" | The service checks the switch, then the CV summary, then the allowance, and reserves the run for the key of the request before it reads the pool | FR-59; CMP-07 |
| 8 | Level 2: P4.6 | Removed: flow "opportunity vectors" from D8 | Same reason as row 4 | FR-40, FR-41; CMP-08 |
| 9 | Level 2: P4.5 | Removed: flow "eligible opportunity text for full-text fallback" from D3. Modified: output to D5 is "settle or release of the run" | The fallback orders the eligible pool that P4.1 already gave, by shared terms, with no second read of D3 | FR-39; CMP-07 |
| 10 | Level 2: P4.8 | Added: subprocess "Keep hidden marks" | Row 3 | FR-35; CMP-06 |
| 11 | Level 2: P4.7 | Removed: flow "usage record" to D5 | The candidate ranking reads its switch and reserves no run of a student | FR-43; CMP-09 |
| 12 | Level 1: D3 and D8 notes | Modified: D3 also has the hidden marks; D8 has only the vectors of the posts | Rows 3, 4 and 13 | CMP-06, CMP-10, CMP-14 |
| 13 | Level 1: P8 | Removed: flow "texts / vectors" between P8 and the Embedding provider, and the flow from P8 to D8. Modified: the flow between P8 and D7 has two heads | The data agent stores the records with a full-text index in D7 and reads the stored records to find the ones that a source no longer has. No part makes vectors of university records; the chat tools search them by keywords (Section 4.4) | FR-65 to FR-68; CMP-14 |
| 14 | Level 1 and 2: form of the diagrams | Modified: Level 1 is in two parts and Level 2 in three; two nodes have one arrow with a short label. In part 1a the four people are one node and the two AI providers are one node. Part 1b draws only the main store of each process | Each part is readable on one page. The tables give every flow with its full data, also the flows that a drawing leaves out | — |

The processes P1, P2, P5, P7 and P9, and all external entities, are the same as in the Requirements Analysis.

## 5. AI pipeline design

*(Ahmed Said)* Status on 2026-12-09. Every LLM and embedding call goes through the package `app/ai` (WBS-14.5, R4). The package is built (PR #39, in `dev`).

### 5.1 Overview

```mermaid
flowchart LR
    F["AI feature<br/>4.2, 8.2, 8.4, 10.1, 10.3, 13.2"] -->|"prompt, schema, feature"| G["LLMGateway"]
    F -->|"texts, kind, feature"| E["EmbeddingClient"]
    G --> CB["Chat backend<br/>OpenAI-compatible HTTP"]
    E --> EB["Embedding backend<br/>OpenAI-compatible HTTP"]
    CB --> P["Provider<br/>local Ollama or a hosted API"]
    EB --> P
    G -.->|"usage record"| U["Usage log"]
    E -.->|"usage record"| U
```

A feature names its schema and its feature name; it never names a provider. The address, the model and the key come from the settings (5.4), so one change of settings moves all features to another provider.

### 5.2 LLM gateway

`LLMGateway.call(prompt, schema, *, feature, system)` returns the validated output and its usage record.

| Step | What the gateway does | Why |
|---|---|---|
| Request | Sends the messages with the JSON schema of the Pydantic model as the response format, temperature 0, and `reasoning_effort: "none"` for Qwen | NFR-22; the same input gives the same answer |
| Validation | Validates the answer against the schema | NFR-22 |
| Retry | An invalid answer is sent back with the validation error, and the model answers again (at most 2 retries). A provider error is retried only when it can pass: no connection, HTTP 408, 409, 429 or 5xx | Small models often fix their answer; a bad key or request never passes |
| Timeout | One timeout for all attempts together: 12 s | NFR-17: a feature never waits longer |
| Errors | `AITimeoutError`, `AIResponseError` (no valid answer), `AIProviderError`; all are `AIError` | The feature catches `AIError` and starts its fallback (5.6) |
| Usage | One record for each call, also on failure: feature, model, tokens, attempts, seconds, ok. No prompt or answer text | WBS-16.5; NFR-07 |
| Error texts | Validation errors name only the field and the rule, never the input value | NFR-07: inputs can contain CV data |

Planned (WBS-10.3, with 14.5): `call_with_tools`, which gives the neutral tool definitions of 4.4 to the provider in its function-calling form and validates the final answer like `call` (Section 4.5.3).

### 5.3 Embedding client

`EmbeddingClient.embed(texts, *, kind, feature)` returns one vector for each text.

- A query (`kind="query"`) gets the instruction prefix of ADR-0002; a document gets none.
- Each vector is cut to 1024 numbers, the column size of WBS-14.3, and normalized to length 1, so the dot product is the cosine similarity.
- One timeout of 4 s for each call (NFR-17); one usage record for each call.
- A feature that keeps vectors stores the model name with them, so a model change never mixes vectors of two models (14.7: `embedding_model` column).

### 5.4 Providers and settings

| Setting | Default | Use |
|---|---|---|
| `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` | local Ollama, `qwen3.5:4b-q4_K_M`, none | Chat backend (ADR-0001) |
| `EMBEDDING_BASE_URL`, `EMBEDDING_MODEL`, `EMBEDDING_API_KEY` | the LLM address and key, `qwen3-embedding:0.6b` | Embedding backend (ADR-0002) |
| `LLM_TIMEOUT_SECONDS`, `EMBEDDING_TIMEOUT_SECONDS` | 12, 4 | NFR-17 |
| `LLM_MAX_RETRIES`, `LLM_REASONING_EFFORT` | 2, `none` | 5.2 |
| `EMBEDDING_DIMENSIONS` | 1024 | Column size |

- ADR-0001 and ADR-0002 choose the Qwen models and name DeepInfra as the hosted provider. The team uses local Ollama models for development and the demo (#43); the model families stay the same. A hosted provider needs only other settings.
- Keys live in environment variables and GitHub environment secrets, never in the repository (NFR-04).
- On a laptop without a GPU, the local model is slower than the hosted one. `.env.example` sets longer timeouts for development; the demo computer is measured against NFR-17 (open point O11).

### 5.5 Prompts and schemas of the features

Each feature keeps its system prompt and its schema in its own package (R1). The table gives the input that may reach a provider (R6, NFR-07) and the check after the schema.

| Feature | Input to the provider | Output schema | Check after the schema | Status |
|---|---|---|---|---|
| CV summary (4.2) | The CV text after the contact fields are removed | skills, interests | Each item must appear in the CV text (NFR-23) | in review (#65) |
| AI search (8.2) | The CV summary; id, title, institution and the first 1000 characters of each description | per batch: id, score, reason | Only the ids of the batch, each once | built (#52); endpoint built (#56) |
| Candidate ranking (8.4) | The requirements; each applicant's CV summary under an alias | per batch: alias, score, reason, evidence | Evidence phrases in the CV summary (word stems, any order) | in review (#117) |
| Chatbot (10.3) | The question and the last 6 messages without e-mail addresses and phone numbers; the tool results without links | ChatAnswer | Sources only from this turn's tools | in review (#93) |
| Knowledge search (10.1) | The question (embedding only, no LLM) | no LLM output: vector and full-text search over the stored post embeddings | Full-text search alone when the embedding call fails or takes over 4 s (FR-52, NFR-17) | 2026-12-20: built (#111) |
| Data agent (13.2) | Public university pages | record schema of 13.2 | Records validated before they are stored | in review (#63) |

The texts written by users (opportunity descriptions, CVs, posts, record pages) go to the model as data. Each system prompt says that instructions inside them do not count.

### 5.6 Fallbacks

A failure never looks like an empty result (R5). Each feature catches `AIError`:

| Feature | Fallback | AI run |
|---|---|---|
| CV summary (4.2) | Summary "pending", retried later (UC-03 E1) | — |
| CV Adaptor (4.1) | Error shown (UC-04 E1) | not used |
| AI search (8.2) | LLM fails: similarity order. Embedding fails: full-text order (FR-39) | released |
| Discovery (8.3), knowledge search (10.1) | Full-text search (UC-08 E1, UC-14 E1) | — |
| Candidate ranking (8.4) | Unranked list and an error note (UC-11 E1) | unmetered |
| Chatbot (10.3) | Error message; the conversation stays (FR-54) | released for a new conversation |
| Data agent (13.2) | 3 retries; the last good records stay; the Admin is informed (FR-68) | — |

### 5.7 Personal data rules

- A component that calls a provider gets only the fields of the table in 5.5, never the user record (R6).
- The usage records and the logs hold counts, never prompts, answers or CV text (NFR-07).
- A CV summary vector is never cached (8.2); stored vectors are opportunity and post vectors.
- Free texts lose e-mail addresses and phone numbers (`remove_contacts` in `app/redaction.py`) before they go to a provider: the record texts of 8.2 and of the chatbot tools, and the student's chat messages. Whether the CV summary uses the same function is open point O5.
- With local Ollama, no CV data leaves the computer. A hosted provider must be named in the CV consent text before it gets CV data (FR-19, open point O4).

### 5.8 Tests and tracing

- Unit tests never call a model. `app/ai/testing.py` gives `FakeLLM` and `FakeEmbedder`. Features put their fakes behind the real `LLMGateway` and `EmbeddingClient`, so the tests also run the validation, the retries and the timeouts (as in #52).
- The labelled sets of WBS-15.4 measure the AI search (NFR-26) and the CV summary (#65) against a real model.
- Tracing: today the usage log of 5.2. A tracing service (UT-07) is planned only if time allows; it would take the same masked records.

## 6. API specification

*(Yavuz: conventions; module owners: their endpoints)*

### 6.1 Conventions

Every endpoint follows ADR-0004, API conventions (status: *Accepted*; added by [PR #54](https://github.com/yalcinfu22/SynapseITU/pull/54), file `docs/adr/0004-api-conventions.md`). The main rules:

| Topic | Rule |
|---|---|
| URLs | Plural nouns (`/opportunities/{id}`). A state change that is more than a field update is an action: `POST /opportunities/{id}/close`. The current user's own records: `/opportunities/mine`. |
| Methods | `POST` creates (201), `GET` reads (200), `PATCH` changes only the fields that are sent (200), `DELETE` removes (204). |
| JSON | `snake_case` names, UUID IDs made by the backend, ISO 8601 times with a time zone. A list is `{"items": [...]}`. |
| Errors | One body for every error: `{"error": {"code", "message", "fields"}}` (NFR-19). `code` is stable; the frontend shows the Turkish or English text for it. `fields` lists each invalid field by its path in the request, for example `requirements.1.threshold`, so the form shows the error next to the field (FR-25). |
| Status codes | 401 not logged in, 403 not allowed (FR-08) or account suspended (FR-05), 404 not found or not visible to this user, 409 the record's state does not allow the action, 422 invalid field, 500 unexpected error, 503 a service the endpoint needs is not configured or not available (`not_configured`). |
| Current user | Two layers in `backend/app/auth/current_user.py`. `authenticate` finds out who sends the request; the Auth system (WBS-1.1) implements it, and tests replace it. On top of it, `get_current_user` (login required) answers 401 `not_authenticated` without a user and 403 `account_suspended` for a suspended account (FR-05, NFR-03); `get_optional_user` (login optional) treats a suspended account as a visitor. Routes use only these two and never check suspension themselves. |
| Code structure | One package for each module in `backend/app/<module>/`: `schemas.py` (API contract), `models.py`, `service.py` (rules), `repository.py` (storage, ADR-0003), `api.py` (routes). |

**API document.** FastAPI generates the OpenAPI document from the code at `/openapi.json` (interactive view: `/docs`). It is the reference; the tables below are taken from it. Every error response in it uses the `ErrorBody` schema above.

### 6.2 Endpoints

#### Opportunities (WBS-5.1)

Code: `backend/app/opportunities/` (API and PostgreSQL storage built: PR #54, PR #68). Status changes: Section 4.3.

| Method | Path | What it does | Login | Request body | Success | Errors |
|---|---|---|---|---|---|---|
| `POST` | `/opportunities` | Create a draft, or publish it as open (FR-25) | Verified owner | `OpportunityCreate` | 201 `OpportunityOut` | 401, 403, 422, 503 |
| `GET` | `/opportunities/mine` | The owner's opportunities, drafts included, newest first | Required | — | 200 `OpportunityList` | 401, 403, 503 |
| `GET` | `/opportunities/{opportunity_id}` | Read one; a draft only by its owner | Optional | — | 200 `OpportunityOut` | 404, 422, 503 |
| `PATCH` | `/opportunities/{opportunity_id}` | Change the sent fields; `requirements` replaces the list (FR-26) | Owner of the record | `OpportunityUpdate` | 200 `OpportunityOut` | 401, 403, 404, 409, 422, 503 |
| `POST` | `/opportunities/{opportunity_id}/publish` | Draft → open; requests the board (FR-27) | Owner of the record | — | 200 `OpportunityOut` | 401, 403, 404, 409, 422, 503 |
| `POST` | `/opportunities/{opportunity_id}/close` | Open → closed (FR-26) | Owner of the record | — | 200 `OpportunityOut` | 401, 403, 404, 409, 422, 503 |
| `POST` | `/opportunities/{opportunity_id}/reopen` | Closed → open; needs a future deadline (FR-73) | Owner of the record | — | 200 `OpportunityOut` | 401, 403, 404, 409, 422, 503 |
| `POST` | `/opportunities/{opportunity_id}/archive` | Draft, open or closed → archived; no more edits (FR-26) | Owner of the record | — | 200 `OpportunityOut` | 401, 403, 404, 409, 422, 503 |

A 422 on a route with `{opportunity_id}` also covers an ID that is not a UUID. Every route answers 503 `not_configured` while no database is configured (Section 2, R3).

**Request bodies.** `OpportunityCreate` has `title`, `description`, `institution_id`, `deadline` (with a time zone), `requirements` (at most 30) and `publish` (true: open; false: draft). `OpportunityUpdate` has the same fields except `publish`, all optional; a field that is sent cannot be `null`. Unknown fields are rejected.

Each requirement has `rule_type`, `threshold`, `must_have` (default true) and `weight` (0–100, default 1). The threshold depends on the rule type (data contract of WBS-14.7, Section 3; evaluated by eligibility, Section 4.4):

| `rule_type` | `threshold` | Example |
|---|---|---|
| `degree_level` | `min`: a degree level | `{"min": "bachelor_student"}` |
| `field_of_study` | `fields`: 1–20 accepted fields | `{"fields": ["Computer Engineering"]}` |
| `skill` | `skill`: one term | `{"skill": "PyTorch"}` |
| `language` | `code` (ISO 639-1) and `min` (CEFR A1–C2) | `{"code": "tr", "min": "C1"}` |
| `grade` | `min` and `scale`; `min` ≤ `scale` | `{"min": 3.0, "scale": 4.0}` |

**Module error codes** (in addition to ADR-0004 and the `account_suspended` and `not_configured` codes of Section 6.1): `opportunity_not_found` (404), `not_owner` and `not_verified` (403), `invalid_status_change` and `opportunity_archived` (409), `invalid_threshold`, `unknown_institution` and `deadline_in_past` (422 field errors).

#### Eligibility search (WBS-7.1)

Code: `backend/app/eligibility/`. Design: Section 4.4.

| Method | Path | What it does | Login | Request | Success | Errors |
|---|---|---|---|---|---|---|
| `GET` | `/eligibility/opportunities` | Search the open opportunities; each result has its verdict and reasons (FR-35, FR-36) | Student, not suspended (verification not needed) | Query: `q` (at most 200 characters), `institution`, `eligible_only` (default false), `include_hidden` (default false) | 200 `SearchOut` | 401, 403, 404, 422, 503 |
| `GET` | `/eligibility/hidden-opportunities` | List the opportunities that the student marked as "not interested", newest first (issue #139) | Student, not suspended | — | 200 `HiddenListOut` | 401, 403, 503 |
| `POST` | `/eligibility/opportunities/{opportunity_id}/hide` | Mark an opportunity as "not interested". A second call changes nothing | Verified student, not suspended | — | 204 | 401, 403, 404, 422, 503 |
| `POST` | `/eligibility/opportunities/{opportunity_id}/show` | Remove the mark. No error when there is no mark | Verified student, not suspended | — | 204 | 401, 403, 422, 503 |

The `institution` filter finds a part of the institution name; the case and the Turkish letters do not matter. Hide and show are actions under the resource (ADR-0004, Section 1). `HiddenListOut` has `items`; each item has `opportunity` (an `OpportunityBrief`) and `hidden_at` (the time of the mark).

`SearchOut` has `items` and `hint`. `hint` is `relax_filters` when there is no result, otherwise `null`. Each item is a `SearchItemOut`:

| Field | Content |
|---|---|
| `opportunity` | An `OpportunityBrief`: `id`, `title`, `description`, `institution`, `deadline` (a date or `null`) |
| `verdict` | `eligible`, `not_eligible` or `cannot_check` |
| `blockers` | `not_open`, `deadline_passed`; empty for an opportunity that accepts applications |
| `unmet` | Must-have requirements that are not met |
| `cannot_check` | Must-have requirements that cannot be checked |
| `hidden` | `true` when the student marked the opportunity as "not interested"; only a request with `include_hidden` lists such an item |

Each requirement in `unmet` and `cannot_check` is a `RequirementResult`. It has `requirement_id`, `rule_type`, `threshold`, `status` (`not_met` or `cannot_check`) and `reason`. The page builds the text from these fields in Turkish or English.

**Reason codes:** `degree_too_low`, `field_not_accepted`, `skill_missing`, `language_missing`, `language_too_low`, `grade_too_low` (not met); `grade_scale_differs`, `missing_profile_data`, `invalid_requirement` (cannot be checked).

**Module error codes:** `forbidden` (403: not a student), `not_verified` (403: hide and show only), `profile_not_found` (404), `opportunity_not_found` (404: hide only), `not_configured` (503).

#### AI search (WBS-8.2)

Code: `backend/app/ai_search/`. Design: Section 4.4.

| Method | Path | What it does | Login | Request body | Success | Errors |
|---|---|---|---|---|---|---|
| `POST` | `/ai-search/runs` | Run "Most fitting for me" once (FR-38, FR-39) | Verified student, not suspended | `RunIn` | 200 `RunOut` | 401, 403, 404, 409, 422, 503 |

`RunIn` has `key`, a UUID that the page makes new for each run, and `language` (`tr` or `en`, default `en`): the language of the reasons. `RunOut` has `outcome`, `mode`, `items` and `hidden_eligible`.

| `outcome` | Meaning | `mode` and `items` |
|---|---|---|
| `ok` | A ranked list | `mode` is `llm` (AI ranking), `similarity` or `full_text` (fallbacks, FR-39); `items` in rank order |
| `switch_off` | An admin turned the feature off (FR-15) | `null`, empty |
| `no_cv_summary` | The student has no ready CV summary | `null`, empty |
| `limit_reached` | The monthly limit is reached (FR-59) | `null`, empty |
| `empty_pool` | The student is eligible for no open opportunity that is not hidden | `null`, empty; `hidden_eligible` is the number of eligible opportunities that the student hid (0 with every other outcome) |

Every outcome is a 200: the last four are the alternative flows of UC-07, not errors. Each item has `opportunity` (an `OpportunityBrief`), `reason` (text of the LLM; `null` in a fallback) and `missing_plus` (plus requirements that are not met or cannot be checked, each a `RequirementResult`). Only an `ok` with the mode `llm` uses one run of the monthly limit.

**Module error codes:** `forbidden` and `not_verified` (403), `profile_not_found` (404), `ai_search_request_already_claimed` (409: the key is in work or settled), `not_configured` (503).

For both endpoints, a suspended account gets 403 `account_suspended` from the current-user dependency before the module runs (Section 6.1).

The chatbot tools (WBS-10.3) have no HTTP endpoint: the conversation flow calls them in the process (Section 4.4).

#### Data Agent and credit options (WBS-13.2 and WBS-11.1)

Status on 2026-12-20: import report routes mounted in `dev` (#213) when database and authentication are configured. Credit allowance and boost routes are mounted with PostgreSQL (#172, #202). Paid adaptation delegates to the merged CV Adaptor runtime (#189; opt-in).

| Endpoint | Access and request | Success response | Current errors |
|---|---|---|---|
| `GET /admin/university-import/runs` | Active admin; `limit` 1–100, default 20. | 200 array of `ImportRunSummary`, newest first; timestamps, outcome, successful and failed source counts. | 401, 403, 422, 503 |
| `GET /admin/university-import/runs/{run_id}` | Active admin; UUID. | 200 `ImportRunDetail`: summary and per-source URL, status, timestamps, attempts, counts, error reason and last success. | 401, 403, 404, 422, 503 |
| `GET /credits/ai-allowance` | Active verified student. | 200 `remaining_runs`, `credit_balance`, `extra_cv_adaptor_run_cost`, `can_buy_extra_cv_adaptor_run`. | 401, 403, 503 |
| `GET /credits/questions/{question_id}` | Verified asker; UUID. | 200 `BoostStatus` (question ID, closed, held credits, balance, minimum boost). | 401, 403, 404, 409, 422, 503 |
| `POST /credits/questions/{question_id}/boost` | Verified asker; UUID `request_id` and positive integer `amount`; configured minimum and balance enforced. | 200 updated `BoostStatus`. | 401, 403, 404, 409, 422, 503 |
| `POST /credits/questions/{question_id}/close` | Verified asker; UUID. | 200 updated `BoostStatus` after settlement. | 401, 403, 404, 409, 422, 503 |

The import routes return `Cache-Control: no-store` and sanitized `import_status_unavailable` on report failure. They are read-only (FR-69). The boost routes also return no-store. Paid CV generation uses `POST /cv-adaptations/preflight` (200) and `POST /cv-adaptations` (201 on success), with `opportunity_id`, stable UUID `key` and optional `confirmed_cost`. A preflight is read-only; admission and settlement belong to the CV runtime. See UC-24 in 4.6.

Source: `backend/app/university_import/admin_api.py`, `backend/app/credits/api.py`, `backend/app/credits/boost_api.py`, `backend/app/cv_adaptor/api.py`, and composition in `backend/app/main.py`. These routes and declared responses were checked in source at `4b3486e`; live generated OpenAPI and final integrated acceptance remain to be verified.

#### Access, administration and notifications (WBS-1.1, 2.2, 12.1)

The merged current-user guards in [#54](https://github.com/yalcinfu22/SynapseITU/pull/54) are internal dependencies. The local authentication integration prepares registration, session and recovery routers for review. These routers are unmounted in the shared app and are not deployed. [#84](https://github.com/yalcinfu22/SynapseITU/pull/84) and [#86](https://github.com/yalcinfu22/SynapseITU/pull/86) expose service and repository contracts. Endpoint tables for these modules remain pending integration and generated OpenAPI from the mounted app.

Amr owns WBS-13.2 import-status endpoints (FR-69, UC-25). #213 connects the shared application and admin dashboard; see the Data Agent and credit options subsection above.

#### Profiles and CV documents (WBS-3.1, WBS-4.2)

Status on 2026-12-08: planned HTTP API. The CV summary core in PR #65 has no public HTTP endpoint. The following routes are proposed contracts, not routes currently exposed by OpenAPI.

| Method | Path | What it does | Login | Request | Success | Proposed errors |
|---|---|---|---|---|---|---|
| `GET` | `/profiles/me` | Read the current student's profile | Verified student | — | 200 `ProfileOut` | 401, 403, 503 |
| `PATCH` | `/profiles/me` | Update profile sections | Verified student | `ProfileUpdate` | 200 `ProfileOut` | 401, 403, 422, 503 |
| `GET` | `/profiles/me/cv` | Read current CV metadata | Verified student | — | 200 `CvDocumentOut` | 401, 403, 404, 503 |
| `POST` | `/profiles/me/cv` | Upload or replace the current CV | Verified student | Multipart PDF and consent | 201 `CvDocumentOut` | 401, 403, 422, 503 |
| `DELETE` | `/profiles/me/cv` | Delete the CV and dependent personal data | Verified student | — | 204 | 401, 403, 503 |
| `GET` | `/profiles/me/cv/summary` | Read the current summary state | Verified student | — | 200 `CvSummaryResult` | 401, 403, 404, 503 |

`ProfileUpdate` contains education, skills, projects, interests and preferences. Only supplied sections are changed. Each supplied section is validated.

`ProfileOut` contains the saved sections and derived completeness information. The reward is issued through the credit module.

`CvDocumentOut` contains the document ID, size, upload timestamp and consent metadata. It does not expose a private storage key.

`CvSummaryResult` contains `status` and `summary`, following the schema of PR #65. A pending summary has no summary value. A ready summary contains skills and interests, which may be empty lists.

Every route derives the student identity from the shared current-user dependency. The client cannot provide another student's ID to access their CV.

#### CV Adaptor (WBS-4.1)

Status on 2026-12-08: planned API.

| Method | Path | What it does | Login | Request | Success | Proposed errors |
|---|---|---|---|---|---|---|
| `POST` | `/cv-adaptations` | Generate an adaptation for an opportunity | Verified student | `AdaptationIn` | 201 `AdaptationOut` | 401, 403, 404, 409, 422, 503 |
| `GET` | `/cv-adaptations/{adaptation_id}` | Read an adaptation and decisions | Student owning record | — | 200 `AdaptationOut` | 401, 403, 404, 503 |
| `PATCH` | `/cv-adaptations/{adaptation_id}/suggestions/{suggestion_id}` | Accept or reject a suggestion | Student owning record | `SuggestionDecision` | 200 `SuggestionOut` | 401, 403, 404, 409, 422, 503 |
| `GET` | `/cv-adaptations/{adaptation_id}/export` | Download the adapted CV | Student owning record | — | 200 file response | 401, 403, 404, 409, 503 |

`AdaptationIn` contains `opportunity_id`, an idempotency key and explicit confirmation when purchasing an extra run.

`AdaptationOut` contains the adaptation ID, current CV document reference, requirement assessments and suggestions.

Each assessment refers to an opportunity requirement and gives its status (`met`, `partly_met`, `missing`) and grounded explanation.

Each suggestion has an ID, validated change content and decision (`pending`, `accepted`, `rejected`).

The credit options endpoint of WBS-11.1 is mounted (#172). It supplies remaining runs and extra-run cost; authoritative paid admission and settlement are described in 4.6 and 6.2 (Data Agent and credit options).

The exact export format and validated suggestion operations will be confirmed before implementation. Export never overwrites the original PDF.

#### Discovery service (WBS-8.3)

Status on 2026-12-08: proposed independent service contract (FR-42).

| Method | Path | What it does | Access | Request | Success | Proposed errors |
|---|---|---|---|---|---|---|
| `POST` | `/discovery/search` | Match opportunities using the student's CV summary | Verified student | `DiscoveryIn` | 200 `DiscoveryOut` | 401, 403, 422, 503 |
| `POST` | `/discovery/interests` | Match opportunities using the student's stored interests | Verified student | — | 200 `DiscoveryOut` | 401, 403, 503 |

`DiscoveryIn` optionally contains a result limit. Student identity comes from trusted authentication rather than an arbitrary request field.

`DiscoveryOut` contains `outcome`, `mode` and `items`.

| Outcome | Meaning |
|---|---|
| `ok` | Matching opportunities found |
| `empty` | No matching opportunities |
| `no_interests` | The student has no stored interests |
| `no_cv_summary` | No ready CV summary exists |
| `switch_off` | Discovery is disabled |

The matching mode is `similarity` or `full_text` for a completed search. It is `null` when no search runs.

Each item contains the opportunity ID, title, institution, publication status, deadline when available and a link to its detail page. A result is not a statement that the student is eligible.

The service never exposes private drafts or original CV text.

The frontend retrieves discovery separately from `/ai-search/runs`. A failed discovery request does not remove or invalidate the main AI search results.

The exact transport of authenticated identity between the main application and the independent service must be agreed with the authentication and deployment owners.

All planned contracts above require verification against the generated OpenAPI document when their routers are implemented and mounted.

#### Applications and interest requests (WBS-6.1)

Code: `backend/app/applications/` (built: PR #73, PR #74, PR #177). Statuses and rules: Section 4.3.3.

| Method | Path | What it does | Login | Request body | Success | Errors |
|---|---|---|---|---|---|---|
| `POST` | `/opportunities/{opportunity_id}/applications` | Apply to an open opportunity after the eligibility check (FR-30) | Verified student | — | 201 `ApplicationOut`; 200 with the existing application | 401, 403, 404, 409, 422, 503 |
| `GET` | `/applications/mine` | The student's applications with status and history, newest first (FR-32) | Required | — | 200 `ApplicationList` | 401, 403, 503 |
| `GET` | `/opportunities/{opportunity_id}/applications` | The applicants of one opportunity, newest first (UI-06) | Owner of the opportunity | — | 200 `ApplicationList` | 401, 403, 404, 422, 503 |
| `GET` | `/applications/{application_id}` | One application with its history | Its student or the opportunity's owner | — | 200 `ApplicationOut` | 401, 403, 404, 422, 503 |
| `POST` | `/applications/{application_id}/status` | The owner sets `under_review`, `accepted` or `rejected`; the student sets `withdrawn` before a decision. Accepting makes the student a member (FR-31, FR-50) | Owner or its student | `StatusChange` | 200 `ApplicationOut` | 401, 403, 404, 409, 422, 503 |
| `POST` | `/opportunities/{opportunity_id}/interest-requests` | A student writes to the owner; an owner writes to a student (FR-33) | Verified student or owner | `InterestCreate` | 201 `InterestRequestOut`; 200 with the pending request of the two | 401, 403, 404, 409, 422, 503 |
| `GET` | `/interest-requests/mine` | Sent and received requests, newest first | Required | — | 200 `InterestRequestList` | 401, 403, 503 |
| `GET` | `/interest-requests/{request_id}` | One request | Its sender or receiver | — | 200 `InterestRequestOut` | 401, 403, 404, 422, 503 |
| `POST` | `/interest-requests/{request_id}/decision` | The receiver accepts or declines; the sender withdraws; only while pending | Receiver or sender | `InterestDecision` | 200 `InterestRequestOut` | 401, 403, 404, 409, 422, 503 |

**Request bodies.** `StatusChange` has `status`. `InterestCreate` has `message` (optional, 1–1000 characters) and `student_id` (required for an owner, not allowed for a student). `InterestDecision` has `decision`: `accepted`, `declined` or `withdrawn`. Unknown fields are rejected.

**Module error codes:** `application_not_found`, `interest_request_not_found`, `student_not_found` (404); `not_owner`, `not_verified`, `not_receiver`, `not_sender`, `forbidden` (403); `opportunity_not_open`, `not_eligible` (with each unmet or unchecked requirement), `invalid_status_change`, `no_owner`, `recipient_not_verified`, `recipient_unavailable` (409).

#### Questions & Discussions boards (WBS-9.1)

Code: `backend/app/boards/` (built: PR #70, PR #71; credits: PR #201). Rules: Section 4.3.3.

| Method | Path | What it does | Login | Request body | Success | Errors |
|---|---|---|---|---|---|---|
| `GET` | `/boards/general` | The general board | Not required | — | 200 `BoardOut` | 503 |
| `GET` | `/boards/institutions/{institution_id}` | The board of an institution | Not required | — | 200 `BoardOut` | 404, 422, 503 |
| `GET` | `/boards/opportunities/{opportunity_id}` | The board of a published opportunity (FR-27) | Not required | — | 200 `BoardOut` | 404, 422, 503 |
| `GET` | `/boards/{board_id}/threads?kind=&limit=&offset=` | The visible threads of one tab (`question` or `discussion`), active boosts first, then newest (FR-46) | Optional | — | 200 `ThreadList` | 404, 422, 503 |
| `GET` | `/posts/{post_id}` | The thread that contains the post, with replies, votes, member labels and the best answer (FR-48 to FR-50) | Optional | — | 200 `ThreadOut` | 404, 422, 503 |
| `POST` | `/boards/{board_id}/threads` | Ask a question or start a discussion (FR-47) | Verified user | `ThreadCreate` | 201 `PostOut` | 401, 403, 404, 422, 503 |
| `POST` | `/posts/{post_id}/replies` | Reply to a question or discussion; one level only (FR-47) | Verified user | `ReplyCreate` | 201 `PostOut` | 401, 403, 404, 409, 422, 503 |
| `POST` | `/posts/{post_id}/votes` | Vote +1 or -1; the same value again withdraws the vote (FR-48) | Verified user, not the author | `VoteCreate` | 200 `VoteOut` | 401, 403, 404, 422, 503 |
| `POST` | `/posts/{post_id}/accepted-answer` | The asker chooses the best answer, once (FR-49) | The asker | `AnswerAccept` | 200 `AcceptedAnswerOut` | 401, 403, 404, 409, 422, 503 |
| `POST` | `/posts/{post_id}/reports` | Report a post to the admin queue, once per reporter and post (FR-51) | Verified user | `ReportCreate` | 201 `ReportOut` | 401, 403, 404, 409, 422, 503 |

**Request bodies.** `ThreadCreate` has `kind` (`question` or `discussion`), `title` (1–200 characters) and `body` (1–10,000 characters). `ReplyCreate` has `body`. `VoteCreate` has `value` (1 or -1). `AnswerAccept` has `answer_id`. `ReportCreate` has `reason` (1–500 characters). Unknown fields are rejected.

**Module error codes:** `board_not_found`, `post_not_found` (404); `not_verified`, `self_vote`, `not_asker` (403); `question_closed`, `not_a_question`, `not_an_answer`, `own_answer`, `already_reported` (409).

#### Knowledge search (WBS-10.1)

Code: `backend/app/knowledge_search/` (built: PR #111; search box on the board page: PR #170). Design: Section 4.3.3.

| Method | Path | What it does | Login | Request body | Success | Errors |
|---|---|---|---|---|---|---|
| `GET` | `/knowledge-search?q=&limit=` | Snippets of visible board posts that answer the question, each linked to its post. `mode` is `full_text` when the embedding call fails or takes over 4 s; `answer_found` is false when nothing matches, so the page offers to ask on a board (FR-52, UC-14 A1, NFR-17) | Not required | — | 200 `SearchOut` | 422, 503 |

`q` has 1–500 characters and may not be only spaces; `limit` is 1–10 (default 5). The search calls no LLM and uses no AI allowance.

#### Other modules

The remaining module owners add their endpoint tables in the same form.


## 7. User interface design

### 7.1 Structure and implementation status

The frontend uses Next.js App Router and Tailwind CSS. WBS-14.4 defines the shared application shell, navigation, reusable components and Turkish and English text resources.

The design follows the wireframes of Requirements Analysis v1.0, Section 4. The wireframes describe intended behavior, not completed pages.

Status on 2026-12-09: the root layout, opportunity search page and Most fitting page are in `dev`. The shared role-aware shell, common component library and global language resources are in review (#102).

### 7.2 Page map

| Page | User | Route | Wireframe | Status |
|---|---|---|---|---|
| Home | Visitor and authenticated user | `/` | — | Basic page built |
| Registration and verification | Visitor | `/register` | UI-01 | Planned |
| Login | Visitor | `/login` | UI-01 | Planned |
| Student profile and CV | Student | `/profile` | UI-02 | Planned |
| Opportunity search | Student | `/search` | UI-03 | Built (#55); production adapters planned |
| Most fitting for me | Student | `/most-fitting` | UI-04 | Built (#56); production adapters and discovery planned |
| Opportunity details and CV Adaptor | Student | `/opportunities/{id}` | UI-05 | 2026-12-20: details, apply and interest request built (#166, #167); CV Adaptor planned |
| My applications | Student | `/applications` | UC-09 | 2026-12-20: built (#167) |
| Owner opportunities | Owner | `/owner/opportunities`, `/owner/opportunities/new` | UI-06 | 2026-12-20: built (#166) |
| Applicants and candidate ranking | Owner | `/owner/opportunities/{id}` | UI-06 | 2026-12-20: applicants, status decisions and interest requests built on the opportunity's manage page (#167); candidate ranking planned |
| Questions and Discussions | Everyone reads; verified users post | `/boards`, `/posts/{id}` | UI-07 | 2026-12-20: built with the knowledge search box (#169, #170) |
| University chatbot | Authenticated user | `/chat` | UI-08 | Page in review (#95) |
| Notifications | Authenticated user | `/notifications` | FR-61 | Planned |
| Administration | Admin | `/admin` | UI-09 | Planned |

The built routes match the current frontend. Other route names are proposed and must be checked with their module owners before implementation.

The proposed profile route `/profile` matches the existing CV-upload link on the Most fitting page (#51).

```mermaid
flowchart TD
    HOME["Home"] --> AUTH["Login / Registration"]
    AUTH --> ROLE{"Authenticated role"}

    ROLE --> S["Student navigation"]
    ROLE --> O["Owner navigation"]
    ROLE --> A["Admin navigation"]

    S --> PROFILE["Profile and CV"]
    S --> SEARCH["Opportunity search"]
    S --> FIT["Most fitting for me"]
    S --> APPS["My applications"]

    SEARCH --> DETAIL["Opportunity details"]
    FIT --> DETAIL
    FIT --> DISC["Also interesting"]
    DISC --> DETAIL

    DETAIL --> ADAPT["CV Adaptor"]
    DETAIL --> APPLY["Apply"]

    O --> OWN["Manage opportunities"]
    OWN --> RANK["Applicants and ranking"]

    A --> USERS["Users and verification"]
    A --> REPORTS["Reports and audit"]
    A --> SETTINGS["AI switches and limits"]
    A --> IMPORT["University import status"]

    S --> COMMON["Boards, chatbot, notifications"]
    O --> COMMON
```

### 7.3 Shared application shell and components

The shared shell provides the same page structure and navigation conventions across modules. Navigation depends on the authenticated role. The backend still enforces every permission; hiding a frontend control is not authorization.

| Planned shared component | Responsibility |
|---|---|
| `AppShell` | Common header, navigation and content area |
| `RoleNavigation` | Navigation items allowed for the current role |
| `LanguageSwitcher` | Runtime Turkish and English selection |
| `Button` | Consistent actions, disabled and busy states |
| `FormField` | Label, help text, value and validation errors |
| `Card` | Common content grouping |
| `StatusBadge` | Status text with consistent visual meaning |
| `LoadingState` | Progress indication during asynchronous operations |
| `EmptyState` | Explain why no data is available and suggest an allowed action |
| `ErrorState` | Localized error message and retry action when appropriate |
| `ConfirmDialog` | Confirmation before deletion, replacement or paid AI runs |

These names are proposed design names. The shared components will be used by at least two modules, as required by WBS-14.4.

Existing search and Most fitting pages will be migrated to these shared components without changing their feature-specific behavior.

### 7.4 Language resources

Every interface string has a Turkish and English resource (NFR-16). Components use resource keys instead of hard-coded visible text.

The initial resource migration includes:

- `frontend/src/app/search/texts.ts`
- `frontend/src/app/most-fitting/texts.ts`

The selected language applies across navigation, forms, errors, validation messages and feature states. Changing language does not discard unsaved form input.

The document language attribute follows the selected language. Backend error codes remain stable and are mapped to localized frontend messages.

The shared authentication interface in `frontend/src/lib/current-user.ts` is reused. The UI shell does not create a competing authentication state.

### 7.5 Main user workflows

**Profile and CV (UI-02).** The page shows the five editable profile sections, their completeness and the current private CV. Upload first displays the consent text. A pending summary is distinguishable from a ready summary and from an upload failure. Replacement and deletion require confirmation.

**Opportunity search (UI-03).** Filters and eligibility indicators use a consistent layout. Reasons for unmet and unchecked requirements are visible. Eligibility is not communicated using color alone.

**Most fitting for me (UI-04).** Main results show ranking reasons and missing plus requirements. The page identifies fallback modes and remaining allowance. Discovery appears in a separate "Also interesting" section with its own loading, empty, disabled and failure states.

**CV Adaptor (UI-05).** Each requirement has a textual assessment. Each suggestion has an accept and reject action. The page indicates which changes will be included in the export. An extra paid run requires confirmation before processing.

**Owner ranking (UI-06).** The ranking is advisory. The owner makes all acceptance and rejection decisions manually. Applicants without a ready summary are clearly identified.

### 7.6 Responsive design and accessibility

The shared layout supports phone and desktop viewports. Navigation collapses on small screens, content cards wrap and forms remain readable without horizontal scrolling.

| Criterion | Design and verification target |
|---|---|
| Responsive layout (NFR-13, MC-08) | No horizontal scrolling at 375 px and 1366 px |
| Accessibility (NFR-14, MC-09) | Lighthouse accessibility score at least 90 on every main page |
| Keyboard interaction | Every interactive control reachable and usable by keyboard |
| Form accessibility | Associated labels, visible focus and identifiable field errors |
| Status communication | Text and icons accompany color-based indicators |
| Usability (NFR-15, MC-10) | Mean SUS score at least 68 from at least five users |
| Language completeness (NFR-16, MC-11) | All UI resource keys available in both languages |
| Loading performance (MC-07) | Largest Contentful Paint at most 2.5 seconds on each main page |

These are acceptance targets, not measured results. Measurements and defects are recorded in WBS-15.5 and the Test Report (WBS-16.4).

### 7.7 Error and loading behavior

The frontend uses the shared error envelope of Section 6.1. Invalid form input remains available for correction. Asynchronous actions show a busy state and prevent accidental duplicate submission.

A failed request must not appear as an empty result. AI fallback modes are identified separately from successful AI responses.

The suspended-account message is shared between modules. Its final Turkish and English wording remains open point O3.

Consent text and private CV information must not be exposed in public pages or general-purpose frontend logs.

### 7.8 Design references

The wireframes and prototype are in the released [Requirements Analysis v1.0](https://github.com/yalcinfu22/SynapseITU/blob/requirements-analysis-v1.0/docs/RequirementsAnalysis.md), Section 4.

| Reference | Design |
|---|---|
| UI-01 | Registration and verification |
| UI-02 | Student profile and CV |
| UI-03 | Opportunity search |
| UI-04 | Most fitting for me and discovery |
| UI-05 | Opportunity details and CV Adaptor |
| UI-06 | Owner applicants and ranking |
| UI-07 | Questions and Discussions |
| UI-08 | University chatbot |
| UI-09 | Administration |

The shared design system will be implemented under `frontend/` in WBS-14.4. The component and language-resource paths will be linked here when their implementation is available.


## 8. Deployment design

*(Ahmed Said)* Status on 2026-12-06.

### 8.1 Environments

| Environment | Where | How | Status |
|---|---|---|---|
| Development | Each member's computer | Docker Compose (8.3), or the backend and frontend run directly with uv and npm | built (#45) |
| Test | GitHub Actions | The `test` stage of each Dockerfile on every PR (8.5) | built (WBS-14.2) |
| Demo | One computer | The same Compose setup with the release `v1.0.0` | planned |
| Staging, production | Two cloud servers (Plan, WBS-14.6) | `deploy.yml` deploys `dev` to staging and `main` to production | planned. #43 proposes to drop them for v1.0: the team agreed on 28 November; the TA is not asked yet |

Until the TA answers #43, this section keeps the cloud environments of the approved Plan as planned. Without the deploy secrets, `deploy.yml` only builds the images (dry run).

### 8.2 Images

| Image | Built from | Stages | Notes |
|---|---|---|---|
| Backend | `backend/Dockerfile` | `base` (Python 3.13.6, uv 0.13.0, locked packages), `test` (lint and tests), `runtime` | Runs as a non-root user; health check on `/health`; uvicorn on port 8000 |
| Frontend | `frontend/Dockerfile` | `deps`, `test`, `build`, `runner` (Node 22) | Non-root user; health check on `/api/health`; the backend address is a build argument |
| Migrations | `backend/migrations/Dockerfile` | one stage | Alembic with the `migrations` package group only (#49) |

The same Dockerfiles build the test and the runtime images, so CI tests what is deployed.

### 8.3 Docker Compose

```mermaid
flowchart LR
    B(["Browser"]) -->|":3000"| FE["frontend"]
    B -->|":8000"| BE["backend"]
    B -->|":8025"| MP["mailpit<br/>caught e-mails"]
    FE --> BE
    BE --> DB[("db<br/>PostgreSQL 17, pgvector")]
    BE -->|"SMTP"| MP
    BE -->|"LLM and embeddings"| OL["Ollama<br/>on the host, or the ollama service"]
    MG["migrate<br/>tools profile"] --> DB
    UA["university-agent<br/>optional profile"] --> DB
    UA --> DU["dummy-university<br/>optional profile"]
    UA --> OL
    UA --> PUB["Configured public university pages"]
```

| Service | Image | Port on the computer | Data | Starts after |
|---|---|---|---|---|
| `db` | `pgvector/pgvector:0.8.7-pg17` | 5432, local address only | volume `db-data` | — |
| `migrate` | migrations image; only with `--profile tools` or `run` | — | — | `db` healthy |
| `university-agent` | extends migrations image; `university-agent` profile | — | catalogue and reports in DB | `db` healthy; migrate and register sources first |
| `dummy-university` | backend runtime; `university` profile | 8001 loopback by default | synthetic source data | — |
| `backend` | backend `runtime` | 8000 | — | `db` healthy, `mailpit` |
| `frontend` | frontend `runner` | 3000 | — | `backend` healthy |
| `mailpit` | `axllent/mailpit:v1.33.1` | 8025 | volume `mail-data` | — |
| `ollama` | `ollama/ollama:0.40.16`; only with `--profile ollama` | 11434 | volume `ollama-models` | — |

- Image tags are fixed, so every computer runs the same versions.
- The backend reaches Ollama on the host at `host.docker.internal`, or the `ollama` service with one setting (5.4).
- Mailpit catches all e-mails of development and the demo; no e-mail leaves the computer.

### 8.4 Configuration and secrets

- Compose reads `.env`; `.env.example` lists every setting with a safe local default. Git ignores `.env`.
- The repository holds no key or password (NFR-04). A hosted AI provider or a cloud server gets its keys from GitHub environment secrets.

### 8.5 CI and deployment workflows

| Workflow | When | What |
|---|---|---|
| `ci.yml` | Each PR to `dev` or `main` | Builds the `test` stages (lint, type check, tests) and the runtime images; any failure blocks the merge |
| `deploy.yml` | Each push to `dev` or `main` | Builds the images; pushes and deploys over SSH only when the environment has its secrets, otherwise a dry run |

### 8.6 Database migrations

The `migrate` service runs Alembic: `docker compose run --rm migrate upgrade head` applies the missing revisions in order (#49). Each module adds its revision to the one chain (WBS-14.7 plan). Section 3.1 records the exact current head and predecessor chain. Apply migrations before starting schema-dependent services or registering university sources; verify a single head after integration.

### 8.7 Backups

Planned (NFR-20). A daily `pg_dump` of the `db` service in the custom format, kept for 7 days outside the volume. The restore test loads the newest dump into a new database and runs the migration check. Without servers (#43), the backup runs on the demo computer.

### 8.8 Background jobs

University import (FR-66): the separate opt-in `university-agent` Compose service runs one import then waits 86,400 seconds by default; see 4.6 and #215. The dummy source is a separate service and source registration is explicit. Other notification/background worker activation and operational recovery remain the responsibility of their module owners (O1).

## 9. Traceability

Requirement → component → test. The IDs are the IDs of Requirements Specification v1.0 and Requirements Analysis v1.0. FR-70 to FR-73 are only in the Requirements Analysis. The task-to-requirement mapping is the use case coverage matrix of those documents (Section 3.4.1); this section adds the component and the tests.

How to read the tables:

- **Status** uses three words. **built**: the code is in `dev`. **in review (#n)**: the code is in the open PR #n. **planned**: no code yet.
- The status is the status of the component. It does not say that each requirement of the row is complete.
- **Tests** are paths under `tests/`. `b/` means `tests/backend/`, `f/` means `tests/frontend/`. A test file is listed only when it is in `dev` or in an open PR. "planned" means that the Test Specification (WBS-16.4) will name the tests.
- "not reviewed" marks the test files of an open PR that this section only lists: the review of that PR decides what they prove.
- Owners are the owners of Project Plan Section 4.2.

### 9.1 Functional requirements

Status on 2026-12-09.

| Requirements | Use cases | Component (WBS, owner) | Tests | Status |
|---|---|---|---|---|
| FR-01, FR-05 to FR-08, FR-70 | UC-01, UC-02 | Auth system (1.1, Najib). The current-user dependency `app/auth` is its entry point | `b/unit/test_opportunity_api.py` (the dependency only); `b/unit/test_auth_passwords.py`, `test_mailer.py`; test file in #80 (not reviewed): `b/unit/test_auth_tokens.py` | dependency, password hashing and the shared mailer built; tokens in review (#80); rest planned |
| FR-02 to FR-04 | UC-01 | E-mail verification (1.2, Ahmed Said) | planned | planned |
| FR-09 | UC-20 | Account deletion (1.1, Najib; 3.1, Ahmet Yusuf) | planned | planned |
| FR-10 to FR-16 | UC-13, UC-19, UC-22, UC-23 | Admin panel (2.2, Najib) | `b/unit/test_admin_settings.py` | settings and AI switch services built; rest planned |
| FR-17 to FR-19, FR-71 | UC-03, UC-21 | Profile management (3.1, Ahmet Yusuf) | planned | planned |
| FR-21 | UC-03 | CV summary, `app/cv_summary` (4.2, Ahmet Yusuf) | test files in #65 (not reviewed): `b/unit/test_cv_summary.py`, `test_cv_summary_validation.py`, `test_cv_summary_evaluation.py`; evaluation reports in #65 | core in review (#65); persistence, retries and lifecycle integration planned |
| FR-22 to FR-24, FR-60 | UC-04, UC-24 | CV Adaptor (4.1, Ahmet Yusuf) | planned | planned |
| FR-25 to FR-27, FR-73 | UC-05 | Opportunities, `app/opportunities` (5.1, Yavuz) | `b/unit/test_opportunity_service.py`, `test_opportunity_requirements.py`, `test_opportunity_api.py`; `b/acceptance/test_opportunity_scenarios.py`; `b/integration/test_opportunity_storage.py`; `f/opportunity-pages.test.tsx` | 2026-12-20: built (#54, #68, #166) |
| FR-30 to FR-33 | UC-09, UC-10 | Applications and interest requests, `app/applications` (6.1, Yavuz) | `b/unit/test_application_service.py`, `test_application_api.py`, `test_interest_requests.py`; `b/acceptance/test_application_scenarios.py`, `test_interest_request_scenarios.py`; `b/integration/test_application_storage.py`, `test_interest_request_storage.py`; `f/application-pages.test.tsx` | 2026-12-20: built (#73, #74, #177, #167) |
| FR-35, FR-36 | UC-06 | Eligibility search, `app/eligibility` (7.1, Furkan); page `frontend/src/app/search` | `b/unit/test_eligibility_rules.py`, `test_eligibility_verdict.py`, `test_eligibility_api.py`; `b/acceptance/test_eligibility_scenarios.py`; `f/search-page.test.tsx` | built |
| FR-37 | UC-06, UC-07 | Eligible pool, `EligibilityService.eligible_pool` in `app/eligibility` (7.1, Furkan) | `b/acceptance/test_eligibility_scenarios.py`; `b/unit/test_ai_search_service.py` | built |
| FR-38, FR-39 | UC-07 | AI search, `app/ai_search` (8.2, Furkan); page `frontend/src/app/most-fitting` | `b/unit/test_ai_search_ranking.py`, `test_ai_search_service.py`, `test_ai_search_api.py`; `b/acceptance/test_ai_search_scenarios.py`; `f/most-fitting-page.test.tsx` | built |
| FR-40, FR-41 | UC-08 | Discovery service (8.3, Ahmet Yusuf), separate service | planned | planned |
| FR-42 | UC-07, UC-08 | Discovery section of the AI search page (8.2, Furkan) over the discovery API (8.3, Ahmet Yusuf) | `b/acceptance/test_ai_search_scenarios.py`: the AI search works without discovery | section planned |
| FR-43 | UC-11 | Candidate ranking, `app/candidate_ranking` (8.4, Ahmed Said) | test files in #117 (not reviewed): `b/unit/test_candidate_ranking_service.py`, `test_candidate_ranking_api.py` | service and API in review (#117); page planned |
| FR-27, FR-46 to FR-51 | UC-12, UC-13 | Boards, `app/boards` (9.1, Yavuz) | `b/unit/test_board_service.py`, `test_board_api.py`, `test_board_reactions.py`, `test_board_credit_events.py`; `b/acceptance/test_board_scenarios.py`, `test_board_reaction_scenarios.py`; `b/integration/test_board_storage.py`, `test_board_reaction_storage.py`, `test_board_credits_runtime.py`; `f/board-pages.test.tsx` | 2026-12-20: built (#70, #71, #169); credits (#201) |
| FR-52 | UC-14 | Knowledge search, `app/knowledge_search` (10.1, Yavuz) | `b/unit/test_knowledge_search_service.py`, `test_knowledge_search_api.py`; `b/acceptance/test_knowledge_search_scenarios.py`; `b/integration/test_knowledge_search_storage.py`; `f/knowledge-search.test.tsx` | 2026-12-20: built (#111, #170) |
| FR-53, FR-54 | UC-15 | Chatbot: tools `app/chatbot_tools` (10.3, Furkan); conversation flow, API and page (10.3, Ahmed Said) | `b/unit/test_chatbot_tools.py`, `test_redaction.py`; test files in #93 and #95 (not reviewed): `b/unit/test_chatbot_service.py`, `test_chatbot_api.py`, `f/chat-page.test.tsx` | tools built; flow, API and page in review (#92, #93, #95) |
| FR-18, FR-24, FR-48, FR-49, FR-56 to FR-60, FR-72 | UC-16, UC-21, UC-24 | Credits and monthly AI limit (11.1, Amr) | `b/unit/test_credit_allowance.py`, `test_credit_ledger.py`; `b/integration/test_postgres_allowance.py`, `test_board_credits_runtime.py`, `test_question_boosts_runtime.py`, `test_profile_runtime_integration.py`, `test_cv_adaptor_runtime.py`, `test_cv_adaptor_storage.py` | 2026-12-20: built (#88, #172, #201, #202, #189); live AI acceptance, #217 and #180 remain pending |
| FR-61 to FR-63 | UC-17 | Notifications (12.1, Najib) | `b/unit/test_notifications.py` | delivery and inbox services built; rest planned |
| FR-65 | UC-18 | Dummy university service, `app/dummy_university` (13.1, Amr), separate service | `b/unit/test_dummy_university.py` | built |
| FR-66 to FR-69 | UC-18, UC-25 | Data agent, `app/university_import` (13.2, Amr) | `b/unit/test_university_agent.py`, `test_university_program_import.py`, `test_university_import_admin_api.py`; `b/integration/test_university_scheduled_demo.py`, `test_university_import_admin_runtime.py`, `smoke_university_demo_compose.sh` | 2026-12-20: importer, schedule and dashboard built (#63, #215, #213); FR-68 proactive notice #224 pending; live public-source acceptance not claimed |

The contingent requirements FR-20, FR-28, FR-29, FR-34, FR-44, FR-45, FR-55 and FR-64 (WBS-3.2, 5.2, 5.3, 6.2, 8.5, 8.8, 10.2, 12.2) are not in a sprint. They have no component in this document.

### 9.2 Non-functional requirements

Section 2.8 gives the design means for each quality. This table adds the component and the test or measurement. Status on 2026-12-09.

| NFR | Component (WBS, owner) | Test or measurement | Status |
|---|---|---|---|
| 01, 02 Tokens, password hash | Auth system (1.1, Najib) | `b/unit/test_auth_passwords.py`; test file in #80 (not reviewed): `b/unit/test_auth_tokens.py` | password hashing built; tokens in review (#80) |
| 03 Access control | Current-user dependency `app/auth` (R8); role check in each router | `b/unit/test_opportunity_api.py`, `test_eligibility_api.py`, `test_ai_search_api.py`; security checklist (15.3) in `docs/security-guideline.md` | dependency and the 5.1, 7.1 and 8.2 routes built; rest planned |
| 04, 05 HTTPS, secrets, scans | Deployment (14.6, Ahmed Said, Amr); security checklist (15.3) | planned | planned |
| 06, 07 Private storage and consent, allowed fields | Profile management (3.1); each AI feature (R6) | `b/unit/test_ai_search_ranking.py`, `test_ai_search_service.py`; `test_chatbot_tools.py`, `test_redaction.py` | 8.2 and chatbot tools built; rest planned |
| 08 to 12 Performance | Each module; measured in 15.5 | load test and traces (15.5) | planned |
| 13 to 16 Usability, language | UI shell (14.4, Ahmet Yusuf); each page | `f/search-page.test.tsx`: Turkish and English texts; test files in #102 (not reviewed): `f/app-shell.test.tsx`, `language-provider.test.tsx`, `language-switcher.test.tsx`, `ui-components.test.tsx`, `confirm-dialog.test.tsx`; measurements in 15.5 | the two search pages built; UI shell in review (#102); rest planned |
| 17 Fallbacks and timeouts | `app/ai` (14.5, Ahmed Said); each AI feature (R5) | `b/unit/test_ai_llm.py`, `test_ai_search_ranking.py` | gateway and 8.2 built; other features planned |
| 18 Job retries | Notifications (12.1), data agent (13.2), e-mail (1.2) | `b/unit/test_university_agent.py`; `b/integration/test_university_scheduled_demo.py` | 2026-12-20: data-agent retries built (#63, #215); other delivery evidence tracked by its owners |
| 19 One error format | `app/errors.py` (5.1, Yavuz; ADR-0004) | `b/unit/test_errors.py` | built |
| 20, 21 Backups, availability | Deployment (14.6) | `b/integration/smoke_database_restore.sh` (restore drill); uptime monitor planned | restore drill built; rest planned |
| 22 Schema check of LLM output | `app/ai` (14.5); each AI feature (R7) | `b/unit/test_ai_llm.py`, `test_ai_search_ranking.py` | gateway and 8.2 built; 4.2 in review (#65) |
| 23 No invented CV content | CV summary (4.2), CV Adaptor (4.1), candidate ranking (8.4) | planned | 4.2 in review (#65); 8.4 in review (#117); rest planned |
| 24 Chatbot answers from platform data | Chatbot tools and flow (10.3) | `b/unit/test_chatbot_tools.py`; test file in #93 (not reviewed): `b/unit/test_chatbot_service.py` | tools built; flow in review (#93) |
| 25 Humans decide; admin switches | Admin panel (2.2); each AI feature | `b/unit/test_ai_search_service.py`: switch-off of the AI search; `test_admin_settings.py`: the switch service; the other parts planned | 8.2 and the AI switch service built; rest planned |
| 26 AI search precision@5 | Evaluation harness `backend/evaluation` (15.4, Furkan, Amr) | `b/unit/test_evaluation.py`, `test_labelled_set.py`, `test_evaluation_ai_search.py`; the measured run | harness and AI search system built; run done on 2026-12-08 on a local Ollama server (#51): precision@5 0.967 against 0.467 (keyword) and 0.933 (embedding); the final measurement is open (O6) |
| 27 Module structure, CI | One package for each module (R1 to R3); `.github/workflows/ci.yml` (14.2, Furkan) | lint and tests in CI on each PR | built |

NFR-28 belongs to the contingent WBS-6.2 and is not in v1.0.

## 10. Decisions and open points

### 10.1 Decisions of this document

| # | Decision | Where | Source |
|---|---|---|---|
| D1 | A part is **built** only when its code is in `dev`. A part in an open PR is **in review** with the PR number. All other parts are **planned**. Each status table shows its date. | 1.2, 2.3, 2.8, 9 | Submission guide: the documents must match the repository |
| D2 | The IDs are those of Requirements Specification v1.0 and Requirements Analysis v1.0. Where the two differ, the document follows the Requirements Analysis: the user types (UT), FR-19, NFR-06, and FR-70 to FR-73. | 1.3, 2.1, 9 | Released documents |
| D3 | Architecture rules R1 to R8. | 2.4 | NFR-07, NFR-17, NFR-19, NFR-22, NFR-27; ADR-0003, ADR-0004; Plan Section 2 |
| D4 | The LLM and embedding models are those of ADR-0001 and ADR-0002. They replace the Claude API and Voyage row of Plan Section 4.4. ADR-0003 (database access) and ADR-0004 (API conventions) are Accepted. | 2.7 | `docs/adr/` in `dev` |
| D5 | The deployment view is in Section 8. Section 2.6 names only the environments of the approved Plan. | 2.6, 8 | Plan, WBS-16.3 and WBS-14.6 rows |
| D6 | The API tables match `/openapi.json`. A route lists only the status codes that it really returns. | 6 | ADR-0004 |
| D7 | Fallbacks: a failure never looks like an empty result. Each AI feature names its fallback in its Section 4 part, the response says which mode gave the result, and a fallback does not use an AI run. | 2.4 (R5), 4.4, 5 | NFR-17, FR-39, FR-54, FR-59 |
| D8 | Until the adapter of a port exists, the endpoint answers 503 `not_configured`. The app never wires stand-in data. | 2.4 (R3), 4.4 | NFR-27; ADR-0003 |
| D9 | `InMemoryStore` stays in `app/eligibility`. ADR-0003 gives each repository one in-memory version for unit tests, and `app/opportunities` keeps its version in the module in the same way. The app does not wire it (R3). | 4.4 | ADR-0003 |
| D10 | The contingent activities and NFR-28 are not in the design of v1.0. | 2.8, 9 | Plan, contingent WBS items |

### 10.2 Open points

| # | Question | Owner | Reason |
|---|---|---|---|
| O1 | Partly resolved: university import runs in dedicated opt-in Compose service (#215, 4.6, 8.8). Notification jobs and operational recovery remain open with their owners. | Amr, Najib, Ahmed Said | WBS-13.2 and NFR-18; keep the import scheduler independent of API lifecycle. |
| O2 | Do the log lines (and, if agreed, the error body) carry one request id? | Yavuz, Ahmed Said | NFR-19 asks for errors that are logged without personal data. One id for each request lets us join the lines of one request. |
| O3 | Which text does a page show for a suspended account (403 `account_suspended`)? Until a decision, each page shows the unified error text. | Ahmet Yusuf, Najib | The text is the same on every page, so it belongs to the UI shell (WBS-14.4) and the Auth system (WBS-1.1). |
| O4 | The CV consent text of WBS-3.1: it must name DeepInfra and the processing in the US, and ADR-0001 asks for the approval of the TA for the changed name. Who writes the text, and when do we ask the TA? | Ahmet Yusuf, Ahmed Said | FR-19 of the Requirements Analysis: the consent names every external service that receives CV data. ADR-0001 lists the two actions (the name, and the transfer abroad under KVKK). |
| O5 | One function removes contact data from texts for AI providers in `app/redaction.py` (WBS-8.2, 10.3), and the CV summary has its own function in PR #65. Do we keep one shared function, and where? | Furkan, Ahmet Yusuf | NFR-07 asks for one rule for all AI inputs. Two functions can remove different things. |
| O6 | Sections 2.6, 5.4 and 8.1: local Ollama and no cloud servers are the proposal #43; the approved Plan has cloud servers. Ahmed Said writes in #43 (2026-12-09) that the TA approved a local system, with the time measurements on the demo computer. The Plan, ADR-0001, ADR-0002 and Section 8 do not have this change yet. The default model setting (Qwen3.5 4B) differs from ADR-0001 (Qwen3.5 9B, hosted provider). Which model do the demo and the final NFR-26 measurement use, and when are the Plan and the ADRs updated? | Ahmed Said, the team | The Plan and ADR-0001 are the approved sources until they are updated. The NFR-26 run of 2026-12-08 used the 9B model on a local Ollama server (#51). |
| O7 | #180 proposes a transaction-bound handoff from positive boost settlement to shared notification delivery. Agree stable event identity, reward-only disposition and worker activation; not merged at the snapshot. | Amr, Najib | Ensure deduplication and no duplicate or unsupported payout notice. |
| O8 | Closed. All sections of the outline are in v1.0 of this document: 4.2 and 7 came with PR #100, and 4.5, 5 and 8 came with PR #89. | Ahmed Said, Ahmet Yusuf | The date for the sections was 3 December. The row stays so that the numbers of the other open points do not change. |
| O9 | 4.1 and 6.2 (access) describe local code that is not in `dev` or in an open PR (b20d7c6, 0db754c, 9f0d7e1); by D1 this part is planned. The status words of 4.1.1 for the local parts are the author's. When does this code come as a PR? The draft PRs #103 and #105 of 2026-12-08 have the registration service and the authentication pages; a draft PR is not in review. | Najib | D1: built means in `dev`, in review means in an open PR. The release can show only these two sources. |
| O10 | Does a chatbot conversation use one AI run, with up to 20 questions, or does each question use one? | Amr, Najib, Ahmed Said | FR-59 counts AI runs; the data contract lists `chatbot` as a feature but not the unit. One run for each question would end the monthly limit after 10 questions. |
| O11 | Does the demo computer meet the timeouts of NFR-17 (12 s, 4 s) with local models? If not, we ask the TA to change NFR-17 in #43. | Ahmed Said | Local models without a GPU are slower than a hosted provider (#43). |
| O12 | Discovery (4.2.3, 6.2, 7.5). (1) Section 2.2 draws the call from the backend to the discovery service; 4.2.3 and 6.2 let the page call the discovery API in a separate request. Which path do we build, and how does the service know the student? (2) FR-42 says that the page hides the discovery section when the service is off; 4.2.3 and 7.5 show a notice. | Ahmet Yusuf, Furkan; Najib and Ahmed Said for the identity | FR-42 asks this document to fix the API contract. The discovery table of 6.2 is that contract in v1.0; the two points are open. |
| O13 | Profile/CV Adaptor runtime now merged (#181, #189); profile reward and paid-run settlement use shared credits. Live provider acceptance, language fields, approved export format and private-file erasure coordination remain open. | Ahmet Yusuf; Amr, Furkan | Reconcile the proposed API tables with mounted routers and #179. |
