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
| **Submission date** | 2026-12-07 |
| **Document version** | 1.0 |
| **Repository** | https://github.com/yalcinfu22/SynapseITU |

## How we write this document

Each section has an owner (Project Plan, Section 4.2, WBS-16.3). Owners add their sections to this PR by **3 December**. Then we have 4 days to review before the release `design-spec-v1.0` (7 December).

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

## 2. Architectural design

Status on 2026-11-28. We update the status columns on the release day.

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

| Sub-system | What it does | Owner | Code | Status on 2026-11-28 |
|---|---|---|---|---|
| Access and verification | Accounts, log-in, roles, institutional e-mail (WBS-1.1, 1.2) | Najib; Ahmed Said (1.2) | backend module | planned |
| Administration | Users, reports, AI switches and limits, audit log (WBS-2.2) | Najib | backend module | planned |
| Profiles and CV | Profile, CV summary, CV Adaptor (WBS-3.1, 4.2, 4.1) | Ahmet Yusuf | backend module | planned |
| Opportunities | Opportunities and their requirements (WBS-5.1) | Yavuz | `app/opportunities` | in review (#54) |
| Applications | Applications and interest requests (WBS-6.1) | Yavuz | backend module | planned |
| Eligibility search | Rules, verdicts, filtered search, eligible pool (WBS-7.1) | Furkan | `app/eligibility` | in review (#47, #55) |
| AI search | "Most fitting for me" (WBS-8.2) | Furkan | `app/ai_search` | in review (#52, #56) |
| Discovery service | CV-summary search and interest-based discovery (WBS-8.3) | Ahmet Yusuf | separate service | planned |
| Candidate ranking | Ranking of applicants for owners (WBS-8.4) | Ahmed Said | backend module | planned |
| Boards and knowledge search | Questions & Discussions, AI search over answers (WBS-9.1, 10.1) | Yavuz | backend module | planned |
| Chatbot | Conversation flow, chat API and page; tools over platform data (WBS-10.3) | Ahmed Said; Furkan (tools) | `app/chatbot_tools` | tools in review (#59); flow planned |
| Credits | Credit ledger and the monthly AI limit (WBS-11.1) | Amr | backend module | in review (#88) |
| Notifications | In-app notifications (WBS-12.1) | Najib | backend module | planned |
| University data | Dummy university service and data agent (WBS-13.1, 13.2) | Amr | separate service; job | 13.1 in review (#40), 13.2 in review (#63) |
| AI foundation | LLM gateway, embedding client, usage records (WBS-14.5) | Ahmed Said | `app/ai` | in dev; tracing planned |
| Database | Schema design and baseline (WBS-14.7, 14.3) | Amr | `docs/database-design/` | design in dev; baseline in review (#49) |
| UI shell | Layout, design system, TR and EN texts (WBS-14.4) | Ahmet Yusuf | `frontend/` | planned |
| CI/CD | Lint and tests in CI, branch protection, deployment workflow (WBS-14.2) | Furkan | `.github/workflows/` | in dev |
| Deployment | Staging, production, backups (WBS-14.6) | Ahmed Said, Amr | Docker, Compose | Compose in review (#45) |
| Evaluation harness | Matching baselines and metrics (WBS-15.4) | Furkan, Amr | `backend/evaluation/` | in dev |

### 2.4 Architecture rules

| Rule | Text | Source |
|---|---|---|
| R1 | Each module is one backend package with its own router, schemas, service and tests. | NFR-27; ADR-0004 (Proposed) |
| R2 | A module owns its tables. Other modules read that data only through the interface of the owner, never from the tables. | NFR-27; ADR-0003 (Proposed) |
| R3 | A module gets data of another module through a port that it defines, and the owner of the data writes the adapter. The app never wires stand-in data: until the adapter exists, the endpoint answers "not configured". In-memory fakes are for tests only. | NFR-27; ADR-0003 (Proposed) |
| R4 | Every LLM and embedding call goes through `app/ai` (WBS-14.5). No feature calls a provider directly, and there is no shared search service. | Plan Section 2, key dependencies |
| R5 | A failure never looks like an empty result. Each AI feature has its fallback, and "no data" and "error" are different answers. Details in Section 5. | NFR-17, FR-39, FR-54 |
| R6 | A component that calls an AI provider gets only the allowed fields, never the user record. Details in Section 5. | NFR-07 |
| R7 | The LLM reads platform data only through fixed read-only tools, and every LLM output is checked against a schema. Details in Section 5. | FR-53, NFR-22 |
| R8 | All endpoints use one error format and one current-user dependency. | NFR-19; ADR-0004 (Proposed) |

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

The system runs in local Docker Compose, on staging and on production, as the approved Plan says (WBS-14.6). #43 is an open proposal to change this. Section 8 gives the details.

### 2.7 Decision records

| ADR | Decision | Status on 2026-11-28 | Where | Replaces |
|---|---|---|---|---|
| 0001 | LLM: Qwen3.5 9B, fallback Gemma 4 12B, on DeepInfra | Accepted | `dev` | Plan 4.4: Claude API |
| 0002 | Embeddings: Qwen3-Embedding-0.6B (1024 dimensions), fallback bge-m3, on DeepInfra | Accepted | `dev` | Plan 4.4: Voyage embeddings |
| 0003 | Database access from the backend | Proposed | PR #54 | — |
| 0004 | API conventions | Proposed | PR #54 | — |

### 2.8 How the main NFRs are met

| Quality | NFR | Design means | Details | Status on 2026-11-28 |
|---|---|---|---|---|
| Security | 01–05 | One current-user dependency and a role check on each endpoint (R8); authorization tests for each endpoint | 4, 6 | checks in review; auth planned |
| Privacy | 06, 07 | AI components get only the allowed fields (R6); account deletion follows the 14.7 data contract | 3, 5 | in review (8.2, 10.3); rest planned |
| Performance | 08–12 | Parallel AI calls with timeouts, keyword fallbacks, light page bodies; measured in WBS-15.5 | 4, 5 | planned |
| Usability | 13–16 | One UI shell and design system; all texts in Turkish and English | 7 | planned |
| Reliability | 17–21 | Fallbacks (R5), one error format (R8), job retries, daily backups | 5, 8 | 8.2 fallbacks in review; rest planned |
| AI quality and safety | 22–26 | Schema check of each LLM output and fixed tools (R7); admin switches; evaluation harness (WBS-15.4) | 5 | gateway and harness in dev; trace checks planned |
| Maintainability | 27 | One package for each module (R1–R3); lint and tests in CI | 2.4 | CI in dev |

NFR-28 belongs to the contingent WBS-6.2 and is not in v1.0.

## 3. Data design

### 3.1 Executable foundation (WBS-14.3)

Status on 2026-12-06: built (revision `001`).

PostgreSQL stores structured application data. Alembic tracks schema changes in one revision chain. Revision `001` enables pgvector and creates the baseline tables in `dev` ([#49](https://github.com/yalcinfu22/SynapseITU/pull/49), [#62](https://github.com/yalcinfu22/SynapseITU/pull/62)).

| Area | Tables and keys | Rules |
|---|---|---|
| Identity | `institutions.id`, `institution_domains.domain`, `users.id` | Institutional domains and unique user emails use normalized lowercase values. User roles are student, owner or admin. |
| Student profile | `student_profiles.user_id` is a primary key and a foreign key to `users.id` | At most one profile per user. Education, skills, projects and interests are JSON arrays. Preferences are a JSON object. |
| Opportunities | `opportunities.id`, institution FK, optional owner FK | Titles contain text. Deadlines are timezone-aware. Status is draft, open, closed or archived. |
| Opportunity retrieval | `opportunity_embeddings` keyed by opportunity and model | Each 1,024-dimensional vector belongs to a model and content hash. Keyword search uses a GIN index on the opportunity's generated search document. |

The agreed sequence after `001` is `002`–`006` (WBS-5.1, WBS-9.1 and WBS-6.1), followed by catalogue revision `007` (#63, `down_revision = "006"`) and credit revisions `008`–`009` (#88). Revision `008` follows `007`.

### 3.2 Feature schemas (WBS-14.7)

Status on 2026-12-06.

| Area | Main data structures and constraints | Status |
|---|---|---|
| Opportunity requirements | Each typed requirement belongs to one opportunity. Its payload is validated according to its rule type. | Executable revision `002` is in review in [#68](https://github.com/yalcinfu22/SynapseITU/pull/68). |
| Boards and posts | `group_boards` has one board per scope target. A reply in `posts` shares its parent's board and `author_role` preserves the role at posting time (FR-50). | `003` in review ([#70](https://github.com/yalcinfu22/SynapseITU/pull/70)). |
| Votes, answers, membership and reports | `post_votes` permits one vote per user and post. A composite FK in `accepted_answers` requires a reply to the same question. `memberships` records scoped membership. `reports` permits one open report per reporter and target. | `004` in review ([#71](https://github.com/yalcinfu22/SynapseITU/pull/71)). |
| Applications and history | `applications` permits one application per student and opportunity. `application_events.seq` orders changes. | `005` in review ([#73](https://github.com/yalcinfu22/SynapseITU/pull/73)). |
| Interest requests | `interest_requests` permits one pending request per opportunity, student and owner. | `006` in review ([#74](https://github.com/yalcinfu22/SynapseITU/pull/74)). |
| University catalogue | The source, record type and external ID identify a record. Links connect positions to a required lab and an optional programme. Run and source-run rows retain outcomes and counts. An archival timestamp keeps retired records out of active search (FR-65–FR-69). | `007` in review ([#63](https://github.com/yalcinfu22/SynapseITU/pull/63)). |
| Credits and AI usage | Monthly usage is keyed by student and UTC month. Reserved and settled runs occupy capacity. Ledger entries balance each movement and user or escrow accounts cannot overdraw (FR-56–FR-60, FR-72). | `008`–`009` in review ([#88](https://github.com/yalcinfu22/SynapseITU/pull/88)). |
| Notifications | The logical schema deduplicates inbox records per recipient and event key. Producers write durable events with the originating transaction. | Delivery contract in review ([#86](https://github.com/yalcinfu22/SynapseITU/pull/86)). PostgreSQL adapter and worker planned. |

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

### 4.6 University data agent, credits and notifications

#### University data agent (WBS-13.2)

**Responsibility.** The Data Agent keeps programmes, labs and positions current and preserves provenance (FR-65–FR-69, UC-18, UC-25). Status on 2026-12-06: in review ([#63](https://github.com/yalcinfu22/SynapseITU/pull/63)). The integration smoke test covers live MIT import through local Ollama.

```mermaid
classDiagram
    ImportAgent --> ImportSource : reads enabled sources
    ImportAgent --> CatalogueStore : stores validated snapshots
    CatalogueStore --> UniversityRecord : persists records and links
    ImportAgent --> ImportRun : records outcomes
```

**Detailed design.** PR #63 runs the agent in its own Compose service, `university-agent`, with `python -m app.university_import.agent --interval-seconds 3600` by default. The shared deployment decision is tracked in Section 10.2 (O1). A PostgreSQL advisory lock prevents overlapping runs. The Dummy University adapter reads all three catalogue endpoints, validates ownership and links, then stores parents before positions in one transaction. Only a complete, authoritative catalogue can archive missing records. The MIT adapter asks the LLM gateway to select a numbered passage and stores the selected source text with its URL.

```mermaid
sequenceDiagram
    participant Agent
    participant Source
    participant DB as PostgreSQL
    Agent->>DB: Acquire run lock and read sources
    Agent->>Source: Fetch catalogue
    Agent->>Agent: Validate the complete snapshot
    alt Valid snapshot
        Agent->>DB: Upsert, archive and record source success
    else Fetch or validation fails
        Agent->>Agent: Retry with bounded backoff
        Agent->>DB: Record exhausted attempts
    end
```

**Interfaces.**

| Direction | Interface | Consumer or dependency |
|---|---|---|
| Uses | HTTP catalogue and public page | WBS-13.1 and configured university sources |
| Provides | Active records, typed links and source URLs | Chatbot tools (4.4). The adapter strips email addresses and phone numbers from text and caps descriptions at 300 characters before forwarding them (NFR-07). |
| Provides | Import run status | Admin routes (6.2, FR-69) |

**Errors.** A source gets one initial attempt and up to three retries (NFR-18). Exhaustion keeps stored records and the last success timestamp intact and does not stop the other sources. The smoke test in #63 covers repeat imports, update and archival, chatbot reads, and an HTTP 503 during a partial snapshot.

**Coupling and cohesion.** The worker owns ingestion and provenance. Shared authentication, the API connection dependency, and the mounted chatbot store are integration points.

#### Credits and AI allowance (WBS-11.1)

**Responsibility.** AI features share a monthly allowance (FR-59). The credit ledger records rewards, boosts and confirmed paid CV Adaptor runs (FR-56–FR-60, FR-72, UC-16, UC-24). Status on 2026-12-06: allowance and ledger in review ([#88](https://github.com/yalcinfu22/SynapseITU/pull/88)). PostgreSQL tests cover concurrent reservations and credit spending. Shared app wiring is planned.

```mermaid
classDiagram
    class Allowance {
        reserve(student_id, feature, key)
        settle(reservation)
        release(reservation)
    }
    InMemoryAllowance ..|> Allowance
    PostgresAllowance ..|> Allowance
    AISearch ..> Allowance : feature ai_search
    ChatService ..> Allowance : feature chatbot
    CVRunCredits --> PostgresCredits : uses policy and ledger
```

**Detailed design.** The PostgreSQL reservation operation checks used and reserved runs while updating the student's month row. Repeated reservation keys reuse the active or settled reservation. Settlement moves one reserved run to used. Release returns capacity. The credit posting transaction updates account balances and inserts two balanced entries. Paid CV runs reserve funds only after cost confirmation and settle or refund on completion.

```mermaid
stateDiagram-v2
    [*] --> Reserved : Run capacity available
    Reserved --> Settled : Successful AI result
    Reserved --> Released : Fallback, failure or cancellation
    Settled --> [*]
    Released --> [*]
```

**Interfaces.**

| Direction | Interface | Consumer or dependency |
|---|---|---|
| Provides | `Allowance.reserve`, `settle`, `release` | One adapter serves AI Search (4.4, `ai_search`) and the planned chatbot integration (4.5, `chatbot`). |
| Uses | Credit policy and feature switches | WBS-2.2 ([#84](https://github.com/yalcinfu22/SynapseITU/pull/84)) |
| Uses | Vote, post, acceptance and profile events | Community and profile modules |
| Provides | Question settlement outbox event | Notification delivery (WBS-12.1). The handoff is planned (O6). |

**Errors.** An exhausted allowance returns no reservation. The ledger refuses overdrafts and conflicting reuses of a credit event key. Failed or cancelled work releases its allowance or refunds the paid hold.

**Coupling and cohesion.** Policy reading, credit posting and feature execution use separate interfaces. Recovery of abandoned reservations needs the feature runner's durable result.

## 5. AI pipeline design

*(Ahmed Said)* LLM gateway, embeddings, prompts and schemas, fallbacks, tracing and the personal-data rules.

## 6. API specification

*(Yavuz: conventions; module owners: their endpoints)* The conventions of ADR-0004, one table for each endpoint generated from `/openapi.json`, and the discovery API contract (FR-42).

### 6.2 Endpoints

#### Data Agent and credit options (WBS-13.2 and WBS-11.1)

Status on 2026-12-06: the import status routes are in review ([#63](https://github.com/yalcinfu22/SynapseITU/pull/63)) and shared app mounting is planned. The credit options route is in review ([#88](https://github.com/yalcinfu22/SynapseITU/pull/88)).

| Endpoint | Access and request | 200 response | Current errors |
|---|---|---|---|
| `GET /admin/university-import/runs` | Active admin. Optional `limit` from 1 to 100, default 20. | Array of runs, newest first, with timestamps, outcome and successful and failed source counts. | 401 login required, 403 forbidden, 422 invalid limit, 503 store unavailable. |
| `GET /admin/university-import/runs/{run_id}` | Active admin. `run_id` is a UUID. | Run summary and per-source status, source URL, attempts, counts and last successful sync. | 401 login required, 403 forbidden, 404 unknown run, 422 invalid UUID, 503 store unavailable. |
| `GET /credits/ai-allowance` | Active, verified student. Uses identity from the shared login. | `remaining_runs`, `credit_balance`, `extra_cv_adaptor_run_cost`, `can_buy_extra_cv_adaptor_run`. | 401 login required, 403 forbidden or unverified, 503 credit options unavailable. |

The table describes the route code in the cited branches. The import router's error envelopes and list response still need review against ADR-0004 and verification in the shared app's generated OpenAPI once mounted.

## 7. User interface design

*(Ahmet Yusuf)* Page map, the UI principles we apply, and links to the WBS-14.4 design system and the Requirements Analysis wireframes.

## 8. Deployment design

*(Ahmed Said)* Docker images, Compose, staging and production, continuous deployment and backups. It follows the approved Project Plan (WBS-14.6). If the team accepts #43, update the Plan first.

## 9. Traceability

Requirement → component → test. The IDs are the IDs of Requirements Specification v1.0 and Requirements Analysis v1.0. FR-70 to FR-73 are only in the Requirements Analysis. The task-to-requirement mapping is the use case coverage matrix of those documents (Section 3.4.1); this section adds the component and the tests.

How to read the tables:

- **Status** uses three words. **built**: the code is in `dev`. **in review (#n)**: the code is in the open PR #n. **planned**: no code yet.
- The status is the status of the component. It does not say that each requirement of the row is complete.
- **Tests** are paths under `tests/`. `b/` means `tests/backend/`, `f/` means `tests/frontend/`. A test file is listed only when it is in `dev` or in an open PR. "planned" means that the Test Specification (WBS-16.4) will name the tests.
- "not reviewed" marks the test files of an open PR that this section only lists: the review of that PR decides what they prove.
- Owners are the owners of Project Plan Section 4.2.

### 9.1 Functional requirements

Status on 2026-12-05.

| Requirements | Use cases | Component (WBS, owner) | Tests | Status |
|---|---|---|---|---|
| FR-01, FR-05 to FR-08, FR-70 | UC-01, UC-02 | Auth system (1.1, Najib). The current-user dependency `app/auth` is its entry point | `b/unit/test_opportunity_api.py` (the dependency only) | dependency built; rest planned |
| FR-02 to FR-04 | UC-01 | E-mail verification (1.2, Ahmed Said) | planned | planned |
| FR-09 | UC-20 | Account deletion (1.1, Najib; 3.1, Ahmet Yusuf) | planned | planned |
| FR-10 to FR-16 | UC-13, UC-19, UC-22, UC-23 | Admin panel (2.2, Najib) | planned | planned |
| FR-17 to FR-19, FR-71 | UC-03, UC-21 | Profile management (3.1, Ahmet Yusuf) | planned | planned |
| FR-21 | UC-03 | CV summary, `app/cv_summary` (4.2, Ahmet Yusuf) | test files in #65 (not reviewed): `b/unit/test_cv_summary.py`, `test_cv_summary_evaluation.py` | in review (#65) |
| FR-22 to FR-24, FR-60 | UC-04, UC-24 | CV Adaptor (4.1, Ahmet Yusuf) | planned | planned |
| FR-25 to FR-27, FR-73 | UC-05 | Opportunities, `app/opportunities` (5.1, Yavuz) | `b/unit/test_opportunity_service.py`, `test_opportunity_requirements.py`, `test_opportunity_api.py`; `b/acceptance/test_opportunity_scenarios.py`; in #68 (not reviewed): `b/integration/test_opportunity_storage.py` | built; PostgreSQL store in review (#68) |
| FR-30 to FR-33 | UC-09, UC-10 | Applications and interest requests, `app/applications` (6.1, Yavuz) | test files in #73 and #74 (not reviewed): `b/unit/test_application_service.py`, `test_application_api.py`, `test_interest_requests.py`; `b/acceptance/test_application_scenarios.py`, `test_interest_request_scenarios.py` | in review (#73, #74) |
| FR-35, FR-36 | UC-06 | Eligibility search, `app/eligibility` (7.1, Furkan); page `frontend/src/app/search` | `b/unit/test_eligibility_rules.py`, `test_eligibility_verdict.py`; `b/acceptance/test_eligibility_scenarios.py`; `b/unit/test_eligibility_api.py` and `f/search-page.test.tsx` (#55) | rules, verdicts and search service built; endpoint and page in review (#55) |
| FR-37 | UC-06, UC-07 | Eligible pool, `EligibilityService.eligible_pool` in `app/eligibility` (7.1, Furkan) | `b/acceptance/test_eligibility_scenarios.py`; `b/unit/test_ai_search_service.py` (#52) | built; its use by 8.2 in review (#52) |
| FR-38, FR-39 | UC-07 | AI search, `app/ai_search` (8.2, Furkan); page `frontend/src/app/most-fitting` | `b/unit/test_ai_search_ranking.py`, `test_ai_search_service.py`; `b/acceptance/test_ai_search_scenarios.py` (#52); `b/unit/test_ai_search_api.py`, `f/most-fitting-page.test.tsx` (#56) | in review (#52, #56) |
| FR-40, FR-41 | UC-08 | Discovery service (8.3, Ahmet Yusuf), separate service | planned | planned |
| FR-42 | UC-07, UC-08 | Discovery section of the AI search page (8.2, Furkan) over the discovery API (8.3, Ahmet Yusuf) | `b/acceptance/test_ai_search_scenarios.py` (#52): the AI search works without discovery | section planned |
| FR-43 | UC-11 | Candidate ranking (8.4, Ahmed Said) | planned | planned |
| FR-27, FR-46 to FR-51 | UC-12, UC-13 | Boards, `app/boards` (9.1, Yavuz) | test files in #70 and #71 (not reviewed): `b/unit/test_board_service.py`, `test_board_api.py`, `test_board_reactions.py`; `b/acceptance/test_board_scenarios.py`, `test_board_reaction_scenarios.py` | in review (#70, #71) |
| FR-52 | UC-14 | Knowledge search (10.1, Yavuz) | planned | planned |
| FR-53, FR-54 | UC-15 | Chatbot: tools `app/chatbot_tools` (10.3, Furkan); conversation flow, API and page (10.3, Ahmed Said) | `b/unit/test_chatbot_tools.py` (#59) | tools in review (#59); flow planned |
| FR-18, FR-24, FR-48, FR-49, FR-56 to FR-60, FR-72 | UC-16, UC-24 | Credits and the monthly AI limit (11.1, Amr) | planned | planned |
| FR-61 to FR-63 | UC-17 | Notifications (12.1, Najib) | planned | planned |
| FR-65 | UC-18 | Dummy university service, `app/dummy_university` (13.1, Amr), separate service | test file in #40 (not reviewed): `b/unit/test_dummy_university.py` | in review (#40) |
| FR-66 to FR-69 | UC-18, UC-25 | Data agent, `app/university_import` (13.2, Amr) | test files in #63 (not reviewed): `b/unit/test_university_agent.py`, `test_university_program_import.py`, `test_university_import_admin_api.py` | in review (#63) |

The contingent requirements FR-20, FR-28, FR-29, FR-34, FR-44, FR-45, FR-55 and FR-64 (WBS-3.2, 5.2, 5.3, 6.2, 8.5, 8.8, 10.2, 12.2) are not in a sprint. They have no component in this document.

### 9.2 Non-functional requirements

Section 2.8 gives the design means for each quality. This table adds the component and the test or measurement. Status on 2026-12-05.

| NFR | Component (WBS, owner) | Test or measurement | Status |
|---|---|---|---|
| 01, 02 Tokens, password hash | Auth system (1.1, Najib) | planned | planned |
| 03 Access control | Current-user dependency `app/auth` (R8); role check in each router | `b/unit/test_opportunity_api.py`; `test_eligibility_api.py` (#55), `test_ai_search_api.py` (#56); security checklist (15.3) | dependency built; our routes in review |
| 04, 05 HTTPS, secrets, scans | Deployment (14.6, Ahmed Said, Amr); security checklist (15.3) | planned | planned |
| 06, 07 Private storage and consent, allowed fields | Profile management (3.1); each AI feature (R6) | `b/unit/test_ai_search_ranking.py`, `test_ai_search_service.py` (#52); `test_chatbot_tools.py` (#59) | 8.2 and tools in review; rest planned |
| 08 to 12 Performance | Each module; measured in 15.5 | load test and traces (15.5) | planned |
| 13 to 16 Usability, language | UI shell (14.4, Ahmet Yusuf); each page | `f/search-page.test.tsx` (#55): Turkish and English texts; measurements in 15.5 | planned; our pages in review |
| 17 Fallbacks and timeouts | `app/ai` (14.5, Ahmed Said); each AI feature (R5) | `b/unit/test_ai_llm.py`; `test_ai_search_ranking.py` (#52) | gateway built; 8.2 in review |
| 18 Job retries | Notifications (12.1), data agent (13.2), e-mail (1.2) | planned | planned |
| 19 One error format | `app/errors.py` (5.1, Yavuz; ADR-0004) | `b/unit/test_errors.py` | built |
| 20, 21 Backups, availability | Deployment (14.6) | restore test, uptime monitor | planned |
| 22 Schema check of LLM output | `app/ai` (14.5); each AI feature (R7) | `b/unit/test_ai_llm.py`; `test_ai_search_ranking.py` (#52) | gateway built; 8.2 in review (#52), 4.2 in review (#65) |
| 23 No invented CV content | CV summary (4.2), CV Adaptor (4.1), candidate ranking (8.4) | planned | 4.2 in review (#65); rest planned |
| 24 Chatbot answers from platform data | Chatbot tools and flow (10.3) | `b/unit/test_chatbot_tools.py` (#59) | tools in review; flow planned |
| 25 Humans decide; admin switches | Admin panel (2.2); each AI feature | `b/unit/test_ai_search_service.py` (#52): switch-off of the AI search; the other parts planned | 8.2 in review; rest planned |
| 26 AI search precision@5 | Evaluation harness `backend/evaluation` (15.4, Furkan, Amr) | `b/unit/test_evaluation.py`, `test_labelled_set.py`; `test_evaluation_ai_search.py` (#52); the measured run | harness built; AI search system in review (#52); run planned |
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
| O1 | Where do the background jobs run (data agent, notification jobs, retries)? For example, the backend image with a second start command, or inside the API process. | Amr, Najib, Ahmed Said | The Plan has background work (WBS-13.2, 12.1; NFR-18), and Section 8 must show where it runs. |
| O2 | Do the log lines (and, if agreed, the error body) carry one request id? | Yavuz, Ahmed Said | NFR-19 asks for errors that are logged without personal data. One id for each request lets us join the lines of one request. |
| O3 | Which text does a page show for a suspended account (403 `account_suspended`)? Until a decision, each page shows the unified error text. | Ahmet Yusuf, Najib | The text is the same on every page, so it belongs to the UI shell (WBS-14.4) and the Auth system (WBS-1.1). |
| O4 | The CV consent text of WBS-3.1: it must name DeepInfra and the processing in the US, and ADR-0001 asks for the approval of the TA for the changed name. Who writes the text, and when do we ask the TA? | Ahmet Yusuf, Ahmed Said | FR-19 of the Requirements Analysis: the consent names every external service that receives CV data. ADR-0001 lists the two actions (the name, and the transfer abroad under KVKK). |
| O6 | How does the credit settlement outbox map to the notification worker's event identity and transaction boundary? | Amr, Najib | Credit events and notification delivery must use a consistent deduplication key. |
